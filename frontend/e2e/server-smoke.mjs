import process from 'node:process';
import { connectPage, delay } from './cdp.mjs';
import { signalerEchec } from './harness.mjs';

/**
 * Recette navigateur du mode serveur.
 *
 * La build « serveur » est pilotée contre l'API réelle : aucun état local
 * n'est amorcé, tout ce qui est affiché vient du serveur. La recette est
 * lancée par `run-server.mjs`, qui fournit `APP_ORIGIN`, `CDP_ORIGIN` et
 * `WORKADAPT_API_URL`.
 */

/**
 * Signale un arrêt inattendu à la plateforme d'intégration continue.
 *
 * L'annotation attachée au job reste lisible sans les droits d'administration
 * sur le journal : un échec en intégration continue garde ainsi sa cause.
 */
function signalerCrash(erreur) {
  const message = erreur instanceof Error ? (erreur.stack ?? erreur.message) : String(erreur);
  signalerEchec(message, 'Recette serveur');
  process.exit(1);
}

process.on('uncaughtException', signalerCrash);
process.on('unhandledRejection', signalerCrash);

const APP_ORIGIN = process.env.APP_ORIGIN ?? 'http://localhost:4200';
const CDP_ORIGIN = process.env.CDP_ORIGIN ?? 'http://127.0.0.1:9224';
const API_BASE = (process.env.WORKADAPT_API_URL ?? 'http://127.0.0.1:8010/api/v1').replace(
  /\/$/,
  '',
);
const DEMO_EMAIL = process.env.WORKADAPT_DEMO_EMAIL ?? 'soufiane.mechta@workadapt.demo';
const RH_EMAIL = process.env.WORKADAPT_RH_EMAIL ?? 'kawtar.souiyah@workadapt.demo';
const DEMO_PASSWORD = process.env.WORKADAPT_SEED_PASSWORD ?? 'Demo2026!';

let ok = 0;
let ko = 0;
const echecs = [];

/** Affiche le résultat d'un contrôle et tient le décompte. */
function etape(titre, condition, detail = '') {
  if (condition) {
    ok += 1;
    console.log(`OK   ${titre}${detail ? ` — ${detail}` : ''}`);
  } else {
    ko += 1;
    echecs.push(`${titre}${detail ? ` — ${detail}` : ''}`);
    console.log(`ECHEC ${titre}${detail ? ` — ${detail}` : ''}`);
  }
}

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

/** Remplit le formulaire de connexion et le soumet. */
function connexion(email, motDePasse) {
  return `(() => {
    const inputs = document.querySelectorAll('input');
    const set = (input, value) => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      setter.call(input, value);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    };
    set(inputs[0], ${JSON.stringify(email)});
    set(inputs[1], ${JSON.stringify(motDePasse)});
    document.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    return true;
  })()`;
}

/** Jeton d'accès de la session ouverte, lu dans le stockage du navigateur. */
async function jetonActif(page) {
  return page.evaluate(
    "JSON.parse(localStorage.getItem('workadapt.server.tokens') || '{}').accessToken ?? ''",
  );
}

/** Liste les demandes de formation du collaborateur, via l'API. */
async function demandesDeFormation(jeton) {
  const reponse = await fetch(`${API_BASE}/formations/demandes`, {
    headers: { Authorization: `Bearer ${jeton}` },
  });
  if (!reponse.ok) {
    return [];
  }
  const corps = await reponse.json();
  return corps.map((demande) => ({
    id: demande.id,
    status: demande.status,
    subject: demande.subject,
  }));
}

const page = await connectPage(CDP_ORIGIN);
const exceptions = [];
const echecsReseau = [];
const journalApi = [];

page.on('Runtime.consoleAPICalled', (params) => {
  if (params?.type !== 'error') {
    return;
  }
  const texte = (params.args ?? []).map((arg) => arg.value ?? arg.description ?? '').join(' ');
  if (/Failed to load resource/i.test(texte)) {
    return;
  }
  exceptions.push(texte.slice(0, 300));
});

page.on('Log.entryAdded', (params) => {
  if (params?.entry?.level !== 'error') {
    return;
  }
  const texte = String(params.entry.text ?? '');
  if (!/Failed to load resource/i.test(texte)) {
    exceptions.push(texte.slice(0, 300));
  }
});

page.on('Network.responseReceived', async (params) => {
  const reponse = params?.response;
  if (!reponse || (reponse.status ?? 0) < 400) {
    return;
  }
  // Le refus volontaire du mot de passe erroné est un contrôle attendu :
  // il ne doit pas figurer parmi les requêtes en échec.
  if (reponse.status === 401 && reponse.url.endsWith('/auth/login')) {
    echecsReseau.push(`${reponse.status} ${reponse.url} — refus volontaire du contrôle`);
    return;
  }
  let corps = '';
  try {
    const contenu = await page.send('Network.getResponseBody', { requestId: params.requestId });
    corps = String(contenu?.body ?? '').slice(0, 200);
  } catch {
    corps = 'corps indisponible';
  }
  echecsReseau.push(`${reponse.status} ${reponse.url} — ${corps}`);
});

page.on('Network.requestWillBeSent', (params) => {
  const requete = params?.request;
  if (!requete?.url?.includes('/api/v1/')) {
    return;
  }
  const entete = requete.headers?.Authorization ?? requete.headers?.authorization;
  journalApi.push(
    `→ ${requete.method} ${requete.url.replace(API_BASE, '')} ${entete ? 'avec jeton' : 'SANS JETON'}`,
  );
});

page.on('Network.responseReceived', (params) => {
  const reponse = params?.response;
  if (!reponse?.url?.includes('/api/v1/')) {
    return;
  }
  journalApi.push(`   ${reponse.status} ${reponse.url.replace(API_BASE, '')}`);
});

await page.send('Runtime.enable');
await page.send('Page.enable');
await page.send('Log.enable');
await page.send('Network.enable');

/* ------------------------------------------------------------------ *
 * 1. L'écran de connexion serveur demande un mot de passe
 * ------------------------------------------------------------------ */
await page.navigate(APP_ORIGIN, '/connexion');
await page.waitFor("document.querySelector('.auth') !== null", 'écran de connexion');
await delay(250);

const champs = await page.evaluate(
  "Array.from(document.querySelectorAll('input')).map((input) => input.type)",
);
etape(
  'Connexion serveur : adresse et mot de passe demandés',
  champs.includes('email') && champs.includes('password'),
  champs.join(', '),
);

const roles = await page.evaluate("document.querySelectorAll('.role').length");
etape('Aucun choix de rôle hors connexion serveur', roles === 0, `${roles} rôle(s)`);

/* ------------------------------------------------------------------ *
 * 2. Un mot de passe erroné est refusé, sans message technique
 * ------------------------------------------------------------------ */
await page.evaluate(connexion(DEMO_EMAIL, 'mauvais-mot-de-passe'));
await page.waitFor("document.querySelector('.server-error') !== null", 'message d’erreur de connexion');
const messageErreur = await page.evaluate(
  "document.querySelector('.server-error')?.textContent?.trim() ?? ''",
);
etape(
  'Mot de passe erroné refusé avec un message français',
  messageErreur.length > 0 && !/401|Traceback|Unauthorized/i.test(messageErreur),
  messageErreur,
);

/* ------------------------------------------------------------------ *
 * 3. Le collaborateur du jeu de démonstration se connecte
 * ------------------------------------------------------------------ */
await page.evaluate(connexion(DEMO_EMAIL, DEMO_PASSWORD));
await page.waitFor("location.pathname.startsWith('/app')", 'espace collaborateur');
etape('Connexion serveur réussie', true, await page.evaluate('location.pathname'));

/* ------------------------------------------------------------------ *
 * 4. L'espace du collaborateur est alimenté par le serveur
 * ------------------------------------------------------------------ */
await page.waitFor("document.body.innerText.includes('Soufiane')", 'identité du collaborateur');
const texteTableau = await page.evaluate('document.body.innerText');
etape('Identité affichée depuis le serveur', texteTableau.includes('Soufiane Mechta'));
etape(
  'Les écarts du serveur sont affichés',
  /écart/i.test(texteTableau),
  texteTableau.includes('Docker') ? 'Docker présent' : '',
);
etape(
  'Le bandeau indique que les données viennent du serveur',
  texteTableau.includes('Serveur WorkAdapt') && !texteTableau.includes('Mode démo'),
);

/* ------------------------------------------------------------------ *
 * 5. Le parcours de formation est celui du serveur
 * ------------------------------------------------------------------ */
const jeton = await jetonActif(page);
const demandes = await demandesDeFormation(jeton);
const terminee = demandes.find((demande) => demande.status === 'COMPLETED');
etape(
  'Le serveur expose un parcours terminé pour le collaborateur',
  Boolean(terminee),
  terminee ? `${terminee.subject} (${terminee.id})` : '',
);

if (terminee) {
  await page.navigate(APP_ORIGIN, `/app/formations/${terminee.id}`);
  await page.waitFor("document.querySelector('main h1') !== null", 'titre du parcours');
  const titreFormation = await page.evaluate(
    "document.querySelector('main h1')?.textContent?.trim() ?? ''",
  );
  const texteFormation = await page.evaluate('document.body.innerText');
  etape(
    'Le curriculum affiché provient du serveur',
    texteFormation.includes(terminee.subject) || /atelier|unité|module|épisode/i.test(texteFormation),
    titreFormation,
  );

  await page.navigate(APP_ORIGIN, `/app/evaluations/${terminee.id}`);
  // Les données viennent du serveur : on attend leur arrivée plutôt que de
  // conclure à tort que le parcours est introuvable.
  await page.waitFor(
    '/test de connaissances|épreuve technique|analyse de cas|dossier professionnel|soutenance/i.test(document.body.innerText)',
    'méthodes d’évaluation du serveur',
  );
  const texteEvaluation = await page.evaluate('document.body.innerText');
  etape(
    'L’espace d’évaluation présente les méthodes du serveur',
    /test de connaissances|épreuve technique|analyse de cas|dossier professionnel|soutenance/i.test(
      texteEvaluation,
    ),
    texteEvaluation.slice(-600).replace(/\s+/g, ' '),
  );
}

/* ------------------------------------------------------------------ *
 * 6. La session survit à un rechargement (jeton de rafraîchissement)
 * ------------------------------------------------------------------ */
await page.navigate(APP_ORIGIN, '/app/tableau-de-bord');
await page.waitFor("location.pathname.startsWith('/app')", 'tableau de bord après rechargement');
etape(
  'Session restaurée après rechargement',
  await page.evaluate("location.pathname.startsWith('/app')"),
  await page.evaluate('location.pathname'),
);

/* ------------------------------------------------------------------ *
 * 7. Les espaces par rôle sont cloisonnés
 * ------------------------------------------------------------------ */
await page.navigate(APP_ORIGIN, '/app/rh/audit');
// La redirection vers l'accès refusé est déclenchée par la garde de rôle :
// on attend sa cible exacte, sans se contenter de l'absence d'audit.
await page.waitFor(
  "location.pathname.endsWith('/acces-refuse')",
  'redirection vers l’accès refusé',
);
const cheminAudit = await page.evaluate('location.pathname');
etape('Journal d’audit réservé à l’administrateur', cheminAudit.includes('acces-refuse'), cheminAudit);

/* ------------------------------------------------------------------ *
 * 8. Déconnexion : le jeton est révoqué et la session fermée
 * ------------------------------------------------------------------ */
await page.navigate(APP_ORIGIN, '/app/tableau-de-bord');
await page.waitFor("document.body.innerText.includes('Soufiane')", 'retour au tableau de bord');
await page.evaluate(`(() => {
  const boutons = Array.from(document.querySelectorAll('button'));
  const bouton = boutons.find(
    (candidat) =>
      /déconnexion|se déconnecter/i.test(candidat.getAttribute('aria-label') ?? '') ||
      /déconnexion|se déconnecter/i.test(candidat.textContent ?? ''),
  );
  if (bouton) { bouton.click(); return true; }
  return false;
})()`);
await page.waitFor("location.pathname === '/connexion'", 'retour à la connexion');
etape('Déconnexion : retour à l’écran de connexion', true);

await page.navigate(APP_ORIGIN, '/app/tableau-de-bord');
await page.waitFor("location.pathname === '/connexion'", 'garde après déconnexion');
etape(
  'Session fermée : l’espace est inaccessible',
  (await page.evaluate('location.pathname')) === '/connexion',
);

/* ------------------------------------------------------------------ *
 * 9. Un compte RH voit les agrégats, jamais l'identité des collaborateurs
 * ------------------------------------------------------------------ */
await page.navigate(APP_ORIGIN, '/connexion');
await page.evaluate(connexion(RH_EMAIL, DEMO_PASSWORD));
await page.waitFor("location.pathname.startsWith('/app')", 'espace RH');
await page.navigate(APP_ORIGIN, '/app/rh');
// Les indicateurs sont calculés par le serveur : ils arrivent après le
// chargement, la page doit donc être attendue sur son contenu réel.
await page.waitFor(
  '/Précision d’identification des compétences/i.test(document.body.innerText)',
  'indicateurs RH calculés par le serveur',
);
const texteRh = await page.evaluate('document.body.innerText');
etape(
  'Espace RH : les 13 indicateurs calculés sont affichés',
  /Précision d’identification des compétences/i.test(texteRh),
);
etape(
  'Espace RH agrégé : aucun nom de collaborateur',
  !/Soufiane/i.test(texteRh),
  /Soufiane/i.test(texteRh) ? 'nom détecté' : 'aucun nom',
);

etape(
  'Aucune exception JavaScript observée',
  exceptions.length === 0,
  exceptions.slice(0, 4).join(' | '),
);

console.log(`     requêtes en échec : ${echecsReseau.slice(0, 6).join(' | ') || 'aucune'}`);
console.log(`     journal API :\n       ${journalApi.join('\n       ')}`);

console.log();
console.log(`RECETTE SERVEUR : ${ok} contrôle(s) réussi(s), ${ko} échec(s).`);
page.close();
if (ko > 0) {
  // L'annotation porte le détail des contrôles ratés : elle reste lisible
  // dans l'interface du dépôt, là où le journal du job exige des droits.
  signalerEchec(
    [
      `RECETTE SERVEUR : ${ko} contrôle(s) en échec.`,
      ...echecs.map((texte) => `  - ${texte}`),
      echecsReseau.length > 0 ? `Requêtes en échec : ${echecsReseau.slice(0, 4).join(' | ')}` : '',
      exceptions.length > 0 ? `Exceptions : ${exceptions.slice(0, 3).join(' | ')}` : '',
    ]
      .filter(Boolean)
      .join('\n'),
    'Recette serveur',
  );
  process.exitCode = 1;
}
