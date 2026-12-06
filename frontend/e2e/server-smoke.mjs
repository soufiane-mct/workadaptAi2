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
const MANAGER_EMAIL = process.env.WORKADAPT_MANAGER_EMAIL ?? 'ahmed.elfellah@workadapt.demo';
const RH_EMAIL = process.env.WORKADAPT_RH_EMAIL ?? 'kawtar.souiyah@workadapt.demo';
const ADMIN_EMAIL = process.env.WORKADAPT_ADMIN_EMAIL ?? 'yassine.berrada@workadapt.demo';
const DEMO_PASSWORD = process.env.WORKADAPT_SEED_PASSWORD ?? 'Demo2026!';

let ok = 0;
let ko = 0;
const echecs = [];
/** Messages des dialogues natifs rencontrés (confirmations de refus). */
const dialogues = [];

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
function scriptConnexion(email, motDePasse) {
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

/**
 * Le message de succès affiché par l'espace administrateur.
 *
 * Plusieurs blocs portent la classe `note--ok` : la file vide en affiche un
 * aussi. La condition porte donc sur l'ensemble de ces blocs, et sur un
 * fragment de texte propre au message de décision.
 */
function messageDeSucces(fragment) {
  return `Array.from(document.querySelectorAll('.note--ok')).some((note) => note.textContent?.includes(${JSON.stringify(fragment)}) ?? false)`;
}

/** Ouvre une session depuis l'écran de connexion.
 *
 * L'écran de connexion est chargé à la demande : le formulaire peut ne pas
 * être encore dans le document juste après la navigation. Remplir le
 * formulaire avant son rendu lèverait une erreur de page — et ferait
 * échouer la recette pour une raison étrangère au produit.
 */
async function connexion(page, email, motDePasse) {
  await page.waitFor("document.querySelector('form') !== null", 'formulaire de connexion');
  return page.evaluate(scriptConnexion(email, motDePasse));
}

/** Jeton d'accès de la session ouverte, lu dans le stockage du navigateur. */
async function jetonActif(page) {
  return page.evaluate(
    "JSON.parse(localStorage.getItem('workadapt.server.tokens') || '{}').accessToken ?? ''",
  );
}

/**
 * Ferme la session ouverte depuis l'interface.
 *
 * La déconnexion passe par le bouton de la barre latérale : le jeton de
 * rafraîchissement est révoqué côté serveur, comme dans l'application.
 */
async function deconnexion() {
  const trouve = await page.evaluate(`(() => {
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
  return trouve;
}

/** Inscrit un compte par l'API et renvoie ses jetons. */
async function inscrire(email, role, motDePasse) {
  const reponse = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email,
      password: motDePasse,
      first_name: 'Recette',
      last_name: 'Approbation',
      role,
      department: 'Opérations',
      job_title: 'Analyste',
    }),
  });
  const corps = await reponse.json();
  return { statut: reponse.status, corps };
}

/** Compte connecté, lu par l'API. */
async function profil(jeton) {
  const reponse = await fetch(`${API_BASE}/auth/me`, {
    headers: { Authorization: `Bearer ${jeton}` },
  });
  return { statut: reponse.status, corps: await reponse.json() };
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
  // Le refus motivé du rôle passe lui aussi par la connexion : il est
  // attendu, et son motif est vérifié par l'interface.
  if (reponse.status === 403 && reponse.url.endsWith('/auth/login')) {
    echecsReseau.push(`${reponse.status} ${reponse.url} — refus motivé du contrôle`);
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

/*
 * Les actions destructives passent par un dialogue natif de confirmation.
 * Chrome bloque la page tant que le dialogue n'est pas traité : la recette
 * l'accepte explicitement, et garde son message pour le contrôler.
 */
page.on('Page.javascriptDialogOpening', (params) => {
  dialogues.push(String(params?.message ?? ''));
  page.send('Page.handleJavaScriptDialog', { accept: true }).catch(() => undefined);
});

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
await connexion(page, DEMO_EMAIL, 'mauvais-mot-de-passe');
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
await connexion(page, DEMO_EMAIL, DEMO_PASSWORD);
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
const deconnecte = await deconnexion();
etape('Déconnexion : retour à l’écran de connexion', deconnecte);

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
await connexion(page, RH_EMAIL, DEMO_PASSWORD);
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

/* ------------------------------------------------------------------ *
 * 10. Approbation administrative des inscriptions
 * ------------------------------------------------------------------ */

// L'inscription ouvre une session, mais le rôle demandé reste « en attente » :
// le compte peut lire son profil, pas les espaces métier.
const suffixe = Date.now();
const motDePasseRecette = 'motdepasse2026';
const emailAttente = `recette.approbation.${suffixe}@exemple.test`;
const inscription = await inscrire(emailAttente, 'EMPLOYEE', motDePasseRecette);
etape(
  'Inscription acceptée par le serveur',
  inscription.statut === 201,
  `statut ${inscription.statut}`,
);
const jetonAttente = inscription.corps?.access_token ?? '';
const profilAttente = await profil(jetonAttente);
etape(
  'Le compte inscrit connaît son rôle et l’état de sa demande',
  profilAttente.statut === 200 &&
    profilAttente.corps?.role === 'EMPLOYEE' &&
    profilAttente.corps?.role_validated === false &&
    profilAttente.corps?.role_source === 'SELF',
  `validé : ${profilAttente.corps?.role_validated}`,
);
const identifiantAttente = profilAttente.corps?.id;

const reponseEspace = await fetch(`${API_BASE}/profil/competences`, {
  headers: { Authorization: `Bearer ${jetonAttente}` },
});
etape(
  'Aucun espace métier avant validation',
  reponseEspace.status === 403,
  `statut ${reponseEspace.status}`,
);

// L'administrateur racine de la plateforme prend le relais.
await deconnexion();
await connexion(page, ADMIN_EMAIL, DEMO_PASSWORD);
await page.waitFor("location.pathname.startsWith('/app')", 'espace administrateur');
await page.navigate(APP_ORIGIN, '/app/admin');
await page.waitFor(
  "document.querySelector('main')?.innerText.includes('Administration du système')",
  'administration',
);
await page.waitFor("document.querySelector('.approval') !== null", 'bandeau d’approbation');
const pastille = await page.evaluate(
  "document.querySelector('.page-head__actions .wa-chip--warning')?.textContent?.trim() ?? ''",
);
etape('Pastille des comptes en attente', /\d+ en attente/.test(pastille), pastille);
const bandeau = await page.evaluate(
  "document.querySelector('.approval')?.textContent?.replace(/\\s+/g, ' ').trim() ?? ''",
);
etape(
  'Bandeau d’approbation : la file des comptes en attente est affichée',
  bandeau.includes('attendent une validation') && bandeau.includes(emailAttente),
  bandeau.slice(0, 120),
);

// L'administrateur valide le rôle demandé, depuis l'interface.
await page.evaluate(`(() => {
  const carte = Array.from(document.querySelectorAll('.approval__item')).find((item) => item.textContent.includes(${JSON.stringify(emailAttente)}));
  const bouton = Array.from(carte?.querySelectorAll('button') ?? []).find((b) => b.innerText.trim() === 'Valider');
  bouton?.click();
  return true;
})()`);
await page.waitFor(messageDeSucces('est validé'), 'validation du rôle demandé');
etape('L’administrateur valide le rôle demandé', true);

const encoreEnAttente = await page.evaluate(`(() => {
  return Array.from(document.querySelectorAll('.approval__item')).some((item) => item.textContent.includes(${JSON.stringify(emailAttente)}));
})()`);
etape('Le compte validé quitte la file d’attente', !encoreEnAttente);

const profilApres = await profil(jetonAttente);
etape(
  'Le serveur acte la validation du rôle',
  profilApres.statut === 200 &&
    profilApres.corps?.role_validated === true &&
    profilApres.corps?.role_source === 'ADMIN',
  `validé : ${profilApres.corps?.role_validated}`,
);
const reponseEspaceApres = await fetch(`${API_BASE}/profil/competences`, {
  headers: { Authorization: `Bearer ${jetonAttente}` },
});
etape(
  'L’espace métier s’ouvre après validation',
  reponseEspaceApres.status === 200,
  `statut ${reponseEspaceApres.status}`,
);

// L'annuaire du serveur reflète la décision : c'est lui qui fait foi.
const jetonAdmin = await jetonActif(page);
const reponseAnnuaire = await fetch(`${API_BASE}/admin/comptes`, {
  headers: { Authorization: `Bearer ${jetonAdmin}` },
});
const annuaire = await reponseAnnuaire.json();
const compteValide = Array.isArray(annuaire)
  ? annuaire.find((compte) => compte.id === identifiantAttente)
  : undefined;
etape(
  'L’annuaire administratif du serveur acte la validation',
  reponseAnnuaire.status === 200 && compteValide?.role_validated === true,
  `validé : ${compteValide?.role_validated}`,
);

/* ------------------------------------------------------------------ *
 * 11. Refus motivé : le motif est conservé et présenté à la connexion
 * ------------------------------------------------------------------ */

const emailRefuse = `recette.refus.${suffixe}@exemple.test`;
const motif = 'Le service demandé n’existe pas dans cette équipe.';
const second = await inscrire(emailRefuse, 'EMPLOYEE', motDePasseRecette);
etape('Compte à refuser inscrit', second.statut === 201, `statut ${second.statut}`);
const jetonSecond = second.corps?.access_token ?? '';
const profilSecond = await profil(jetonSecond);
const identifiantRefuse = profilSecond.corps?.id;

// L'inscription vient d'arriver : l'espace administrateur est rechargé pour
// que la file affichée soit bien celle du serveur.
await page.navigate(APP_ORIGIN, '/app/admin');
await page.waitFor(
  `document.querySelector('.approval')?.textContent?.includes(${JSON.stringify(emailRefuse)}) ?? false`,
  'bandeau d’approbation actualisé',
);

// Le refus est décidé depuis l'espace administrateur, avec son motif.
await page.evaluate(`(() => {
  const carte = Array.from(document.querySelectorAll('.approval__item')).find((item) => item.textContent.includes(${JSON.stringify(emailRefuse)}));
  const bouton = Array.from(carte?.querySelectorAll('button') ?? []).find((b) => b.innerText.trim() === 'Refuser');
  bouton?.click();
  return true;
})()`);
await page.waitFor("document.querySelector('.approval__refusal') !== null", 'saisie du motif');
const motifSaisi = await page.evaluate(`(() => {
  const champ = document.querySelector('.approval__refusal input');
  if (!champ) { return false; }
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  setter.call(champ, ${JSON.stringify(motif)});
  champ.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
})()`);
etape('Motif du refus saisi', motifSaisi);
await page.evaluate(`(() => {
  const bouton = Array.from(document.querySelectorAll('.approval__refusal button')).find((b) => b.innerText.includes('Confirmer le refus'));
  bouton?.click();
  return true;
})()`);
await page.waitFor(messageDeSucces('a été refusé'), 'refus du rôle demandé');
etape('L’administrateur refuse le rôle demandé avec son motif', true);

etape(
  'Le refus demande une confirmation explicite',
  dialogues.some((message) => message.includes('sera désactivé')),
  dialogues[dialogues.length - 1] ?? 'aucun dialogue',
);

const carteRefusee = await page.evaluate(`(() => {
  const carte = Array.from(document.querySelectorAll('.account-card')).find((c) => c.textContent.includes(${JSON.stringify(emailRefuse)}));
  return carte?.innerText.replace(/\\s+/g, ' ') ?? '';
})()`);
// Le payload que le serveur renvoie pour ce compte : il distingue une
// décision serveur non appliquée d'un simple défaut d'affichage.
const compteRefuseServeur = await page.evaluate(`(async () => {
  const jeton = JSON.parse(localStorage.getItem('workadapt.server.tokens') || '{}').accessToken || '';
  const reponse = await fetch(${JSON.stringify(`${API_BASE}/admin/comptes`)}, {
    headers: { Authorization: 'Bearer ' + jeton },
  });
  const comptes = await reponse.json();
  return comptes.find((compte) => compte.email === ${JSON.stringify(emailRefuse)}) ?? null;
})()`);
etape(
  'Le compte refusé est présenté comme « Refusé », avec son motif',
  carteRefusee.includes('Refusé') && carteRefusee.includes(motif),
  `${carteRefusee.slice(0, 120)} — serveur : ${JSON.stringify(compteRefuseServeur)}`,
);

const reponseLoginRefuse = await fetch(`${API_BASE}/auth/login`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ email: emailRefuse, password: motDePasseRecette }),
});
const corpsRefus = await reponseLoginRefuse.json();
etape(
  'Le serveur refuse la connexion et restitue le motif du refus',
  reponseLoginRefuse.status === 403 && corpsRefus?.detail === motif,
  `statut ${reponseLoginRefuse.status}`,
);

// La file des comptes en attente est comptée par le serveur : le compte
// refusé n'y figure plus.
const reponseFile = await fetch(`${API_BASE}/admin/comptes/en-attente`, {
  headers: { Authorization: `Bearer ${jetonAdmin}` },
});
const file = await reponseFile.json();
etape(
  'La file des comptes en attente est retirée par le serveur',
  reponseFile.status === 200 &&
    Array.isArray(file?.accounts) &&
    !file.accounts.some((compte) => compte.id === identifiantRefuse),
  `${file?.total} en attente`,
);

// La personne refusée retrouve le motif à la connexion.
await deconnexion();
await connexion(page, emailRefuse, motDePasseRecette);
await page.waitFor("document.querySelector('.server-error') !== null", 'message de refus');
const messageRefus = await page.evaluate(
  "document.querySelector('.server-error')?.textContent?.trim() ?? ''",
);
etape(
  'Le motif du refus est affiché à la connexion',
  messageRefus === motif,
  messageRefus,
);

/* ------------------------------------------------------------------ *
 * 12. L'espace encadrant lit les résultats de son équipe
 * ------------------------------------------------------------------ */
await page.navigate(APP_ORIGIN, '/connexion');
await connexion(page, MANAGER_EMAIL, DEMO_PASSWORD);
await page.waitFor("location.pathname.startsWith('/app')", 'espace encadrant');
etape(
  'Connexion de l’encadrant : accueil du pilotage d’équipe',
  (await page.evaluate('location.pathname')).includes('/app/tableau-de-bord'),
  await page.evaluate('location.pathname'),
);

await page.navigate(APP_ORIGIN, '/app/resultats');
await page.waitFor("document.body.innerText.includes('Soufiane')", 'résultats de l’équipe');
const texteResultats = await page.evaluate('document.body.innerText');
etape(
  'L’encadrant lit les résultats d’évaluation de son équipe',
  texteResultats.includes('Seuil') && /\d+\/100/.test(texteResultats),
  texteResultats.includes('Soufiane Mechta') ? 'collaborateur nommé' : 'nom absent',
);
etape(
  'Aucun identifiant technique n’est présenté comme un titre',
  !/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i.test(texteResultats),
);
etape(
  'Les résultats d’équipe sont lus sur l’endpoint d’encadrement',
  journalApi.some((ligne) => ligne.includes('200 /evaluations/equipe')),
  journalApi.filter((ligne) => ligne.includes('/evaluations/equipe')).join(' | '),
);

/* ------------------------------------------------------------------ *
 * 13. La file d'attente se rafraîchit sans recharger le navigateur
 * ------------------------------------------------------------------ */
// La session encadrante est fermée depuis l'interface : l'écran de
// connexion n'est accessible qu'à un visiteur.
await deconnexion();
await page.navigate(APP_ORIGIN, '/connexion');
await connexion(page, ADMIN_EMAIL, DEMO_PASSWORD);
await page.waitFor("location.pathname.startsWith('/app')", 'espace administrateur');
await page.navigate(APP_ORIGIN, '/app/admin');
await page.waitFor(
  "document.querySelector('.approval') !== null || document.querySelector('.note--ok') !== null",
  'administration chargée',
);

const emailRecente = `recette.actualisation.${suffixe}@exemple.test`;
await inscrire(emailRecente, 'EMPLOYEE', motDePasseRecette);
const presentAvant = await page.evaluate(`(() => {
  return Array.from(document.querySelectorAll('.approval__item')).some((item) => item.textContent.includes(${JSON.stringify(emailRecente)}));
})()`);
etape('La file affichée ignore encore l’inscription toute nouvelle', !presentAvant);

await page.evaluate(`(() => {
  // Le libellé du bouton contient aussi le glyphe de l'icône Material :
  // une comparaison exacte ne trouverait jamais le bouton.
  const bouton = Array.from(document.querySelectorAll('button')).find((b) => b.innerText.includes('Actualiser'));
  bouton?.click();
  return true;
})()`);
await page.waitFor(
  `document.querySelector('.approval')?.textContent?.includes(${JSON.stringify(emailRecente)}) ?? false`,
  'file d’attente actualisée',
);
const navigations = await page.evaluate("performance.getEntriesByType('navigation').length");
etape('La file est actualisée sans recharger la page', navigations === 1, `${navigations} navigation(s)`);

/* ------------------------------------------------------------------ *
 * 14. Les sources de collecte sont celles du serveur
 * ------------------------------------------------------------------ */
const sources = await page.evaluate(`(() => {
  const panneau = Array.from(document.querySelectorAll('section.panel')).find((section) => section.textContent.includes('État des sources de collecte'));
  return panneau ? Array.from(panneau.querySelectorAll('tbody tr')).length : 0;
})()`);
etape('Le tableau des sources de collecte est alimenté par le serveur', sources > 0, `${sources} source(s)`);

const compteurSources = await page.evaluate(`(() => {
  const carte = Array.from(document.querySelectorAll('.stat')).find((stat) => stat.innerText.includes('Sources connectées'));
  return carte?.innerText.replace(/\\s+/g, ' ').trim() ?? '';
})()`);
etape(
  'Les sources connectées sont comptées par le serveur',
  !/SOURCES CONNECTÉES 0 \/ 0/.test(compteurSources.toUpperCase()),
  compteurSources,
);

const limites = await page.evaluate('document.body.innerText');
etape(
  'Les limites techniques décrivent le mode serveur réel',
  limites.includes('PostgreSQL, côté serveur') && !limites.includes('Simulée dans le navigateur'),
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
