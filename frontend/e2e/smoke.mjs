import process from 'node:process';
import { connectPage, delay } from './cdp.mjs';
import { signalerEchec } from './harness.mjs';

/**
 * Smoke navigateur piloté par le protocole DevTools.
 *
 * Couvre l'inscription et son approbation administrative, les quatre rôles,
 * les sept formats, les cinq méthodes, le certificat, les gardes
 * RH/administrateur et le tiroir mobile. Le script est lancé par `run.mjs`,
 * qui fournit `APP_ORIGIN` et `CDP_ORIGIN`.
 */

/**
 * Signale un arrêt inattendu à la plateforme d'intégration continue.
 *
 * L'annotation attachée au job reste lisible sans les droits d'administration
 * sur le journal : un échec en intégration continue garde ainsi sa cause.
 */
function signalerCrash(erreur) {
  const message = erreur instanceof Error ? (erreur.stack ?? erreur.message) : String(erreur);
  signalerEchec(message, 'Recette navigateur');
  process.exit(1);
}

process.on('uncaughtException', signalerCrash);
process.on('unhandledRejection', signalerCrash);

const APP_ORIGIN = process.env.APP_ORIGIN ?? 'http://127.0.0.1:4310';
const CDP_ORIGIN = process.env.CDP_ORIGIN ?? 'http://127.0.0.1:9223';

const ACCOUNTS = {
  EMPLOYEE: {
    id: 'usr-0001',
    name: 'Soufiane Mechta',
    email: 'soufiane.mechta@workadapt.demo',
    role: 'EMPLOYEE',
    jobTitle: 'Développeur serveur',
    department: 'Ingénierie',
    initials: 'SM',
    employeeId: 'emp-0001',
  },
  MANAGER: {
    id: 'usr-0002',
    name: 'Ahmed El Fellah',
    email: 'ahmed.elfellah@workadapt.demo',
    role: 'MANAGER',
    jobTitle: 'Responsable ingénierie',
    department: 'Ingénierie',
    initials: 'AE',
  },
  RH: {
    id: 'usr-0003',
    name: 'Kawtar Souiyah',
    email: 'kawtar.souiyah@workadapt.demo',
    role: 'RH',
    jobTitle: 'Responsable développement RH',
    department: 'Ressources humaines',
    initials: 'KS',
  },
  ADMIN: {
    id: 'usr-0004',
    name: 'Yassine Berrada',
    email: 'yassine.berrada@workadapt.demo',
    role: 'ADMIN',
    jobTitle: 'Administrateur plateforme',
    department: 'Systèmes d’information',
    initials: 'YB',
  },
};

const completedRequest = {
  id: 'treq-smoke',
  employeeId: 'emp-0001',
  employeeName: 'Soufiane Mechta',
  gapId: 'gap-emp-0001-docker',
  skillCode: 'docker',
  skillLabel: 'Docker',
  subject: 'Conteneurisation d’applications',
  objective: 'Maîtriser une conteneurisation fiable et reproductible.',
  domain: 'DEV',
  format: 'PRACTICAL',
  levelFrom: 45,
  levelTo: 80,
  status: 'COMPLETED',
  requestedAt: '2026-11-20T08:00:00.000Z',
  trainingId: '',
  progressPercent: 100,
  origin: 'GAP',
};

const certificate = {
  id: 'cert-smoke',
  requestId: 'treq-smoke',
  trainingId: 'training-smoke',
  evaluationId: 'eval-smoke',
  employeeId: 'emp-0001',
  employeeName: 'Soufiane Mechta',
  formationTitle: 'Conteneurisation fiable avec Docker',
  skillLabel: 'Docker',
  method: 'KNOWLEDGE_TEST',
  score: 88,
  levelBefore: 45,
  levelAfter: 80,
  criteriaValidated: ['Architecture des images', 'Réseau et persistance'],
  issuedAt: '2026-11-21',
  format: 'PRACTICAL',
};

const formatLabels = [
  'Multimédia',
  'Interactive',
  'Pratique',
  'Projet',
  'Simulation',
  'Tuteur IA',
  'Collaboratif',
];
const evaluationLabels = [
  'Test de connaissances',
  'Épreuve technique',
  'Analyse de cas',
  'Dossier professionnel',
  'Soutenance professionnelle',
];

const rawEnumPattern =
  /\b(EMPLOYEE|MANAGER|ADMIN|IN_PROGRESS|COMPLETED|REUSSI|ECHOUE|PENDING|CORRIGEE|PRETE|EN_COURS|CHANGES_REQUESTED)\b/;

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

function quote(value) {
  return JSON.stringify(value);
}

const page = await connectPage(CDP_ORIGIN);
const { send, evaluate, waitFor, runtimeExceptions } = page;

async function navigate(path) {
  await page.navigate(APP_ORIGIN, path);
  await waitFor(
    "document.querySelector('main, .auth, .pending') !== null",
    `shell ${path}`,
  );
  await delay(250);
}

async function setSession(role) {
  const account = ACCOUNTS[role];
  await evaluate(
    `localStorage.setItem('workadapt.session', ${quote(JSON.stringify(account))}); true`,
  );
}

async function seedState() {
  const envelope = {
    version: 1,
    savedAt: '2026-11-21T05:00:00.000Z',
    data: {
      'training.requests': [completedRequest],
      'certification.certificates': [certificate],
    },
  };
  await evaluate(
    `localStorage.setItem('workadapt.demo-state.v1', ${quote(JSON.stringify(envelope))}); true`,
  );
}

async function mainText() {
  return (await evaluate("document.querySelector('main')?.innerText ?? ''")) ?? '';
}

async function bodyText() {
  return (await evaluate("document.body?.innerText ?? ''")) ?? '';
}

async function assertNoRawEnums(text, context) {
  const match = text.match(rawEnumPattern);
  assert(!match, `Statut technique visible dans ${context}: ${match?.[0] ?? ''}`);
}

const checks = [];
function pass(name, details = '') {
  checks.push({ name, details });
  console.log(`✓ ${name}${details ? ` — ${details}` : ''}`);
}

await send('Runtime.enable');
await send('Page.enable');

/* ------------------------------------------------------------------ *
 * Adresses publiques et inscription
 * ------------------------------------------------------------------ */

await navigate('/login');
await waitFor("location.pathname === '/connexion'", 'redirection /login');
pass('/login redirige vers /connexion');

await navigate('/register');
await waitFor("location.pathname === '/inscription'", 'redirection /register');
pass('/register redirige vers /inscription');

await waitFor("document.querySelectorAll('.role').length === 4", 'quatre rôles');
assert(
  (await evaluate("document.querySelectorAll('input[type=password]').length")) === 0,
  'Un champ mot de passe est présent',
);
assert(
  await evaluate("document.body.innerText.includes('Aucun mot de passe n’est demandé')"),
  'La notice « aucun mot de passe » est absente',
);
pass('Inscription : quatre rôles, aucun mot de passe');

const fill = (id, value) =>
  evaluate(
    `(() => { const el = document.getElementById('${id}'); el.value = ${quote(value)}; el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`,
  );
await fill('reg-firstName', 'Ines');
await fill('reg-lastName', 'Bouchard');
await fill('reg-email', `ines.e2e.${Date.now()}@exemple.test`);
await fill('reg-department', 'Ressources humaines');
await fill('reg-jobTitle', 'Chargée de développement RH');
await evaluate(
  "Array.from(document.querySelectorAll('.role')).find((el) => el.innerText.includes('Ressources humaines'))?.click(); true",
);
await evaluate("document.getElementById('reg-accept').click(); true");
await evaluate(
  "Array.from(document.querySelectorAll('button')).find((el) => el.type === 'submit')?.click(); true",
);

await waitFor("location.pathname === '/compte-en-attente'", 'écran d’attente après inscription');
await waitFor(
  "document.body.innerText.includes('Votre compte attend une validation')",
  'annonce de l’attente',
);
const pendingText = await bodyText();
assert(pendingText.includes('Ressources humaines'), 'Le rôle demandé n’est pas rappelé');
assert(pendingText.includes('En attente'), 'La mention « En attente » est absente');
assert(
  pendingText.includes('aucun espace de travail n’est accessible'),
  'La limite de l’accès métier n’est pas expliquée',
);
const liensMetier = await evaluate(
  "Array.from(document.querySelectorAll('a')).filter((a) => (a.getAttribute('href') || '').startsWith('/app/')).length",
);
assert(
  liensMetier === 0,
  `Un accès métier est proposé au compte en attente (${liensMetier} lien(s))`,
);
pass('Inscription : le rôle demandé attend une validation', 'aucun accès métier');

// Le compte inscrit est conservé, en attente, et son rôle demandé est consigné.
const registered = await evaluate(
  "JSON.parse(localStorage.getItem('workadapt.accounts') || '[]')",
);
assert(registered.length === 1, `Comptes inscrits conservés : ${registered.length}`);
assert(registered[0].roleValidated === false, 'Le compte inscrit est déjà validé');
assert(registered[0].roleSource === 'SELF', `Origine du rôle : ${registered[0].roleSource}`);
const grants = await evaluate(
  "JSON.parse(localStorage.getItem('workadapt.account-roles') || '{}')",
);
assert(
  Object.values(grants).some((grant) => grant.role === 'RH'),
  'Le registre local ne contient pas le rôle RH',
);

/* ------------------------------------------------------------------ *
 * Approbation administrative : le miroir démo
 * ------------------------------------------------------------------ */

// L'administrateur prend le relais : seule la session change, le compte
// inscrit reste conservé sur l'appareil.
await setSession('ADMIN');
await navigate('/app/admin');
await waitFor(
  "document.querySelector('main')?.innerText.includes('Administration du système')",
  'administration',
);
const pastille = await evaluate(
  "document.querySelector('.page-head__actions .wa-chip--warning')?.textContent?.trim() ?? ''",
);
assert(/\d+ en attente/.test(pastille), `La pastille des comptes en attente est absente : ${pastille}`);
const bandeau = await evaluate(
  "document.querySelector('.approval')?.textContent?.replace(/\\s+/g, ' ').trim() ?? ''",
);
assert(
  bandeau.includes('attendent une validation'),
  `Le bandeau d’approbation est absent : ${bandeau}`,
);
assert(bandeau.includes('Ines Bouchard'), 'Le compte inscrit n’est pas dans le bandeau');
assert((await mainText()).includes('En attente'), 'Le statut « En attente » n’est pas affiché');
pass('Espace administrateur : pastille et bandeau des comptes en attente');

// L'administrateur valide le rôle demandé.
await evaluate(`(() => {
  const ligne = Array.from(document.querySelectorAll('tbody tr')).find((tr) => tr.innerText.includes('Ines Bouchard'));
  const bouton = Array.from(ligne?.querySelectorAll('button') ?? []).find((b) => b.innerText.trim() === 'Valider');
  bouton?.click();
  return true;
})()`);
await waitFor(
  "document.querySelector('main')?.innerText.includes('est validé')",
  'confirmation de la validation',
);
await waitFor(
  "document.querySelector('.page-head__actions .wa-chip--warning') === null",
  'file d’attente vidée',
);
const validated = await evaluate(
  "JSON.parse(localStorage.getItem('workadapt.accounts') || '[]')",
);
assert(validated[0].roleValidated === true, 'Le rôle demandé n’est pas validé');
pass('Validation du rôle demandé', 'la file d’attente est vide');

/* ------------------------------------------------------------------ *
 * Le compte validé retrouve son espace
 * ------------------------------------------------------------------ */

await evaluate("localStorage.removeItem('workadapt.session'); true");
await navigate('/connexion');
await waitFor("document.querySelector('.auth') !== null", 'écran de connexion');
await evaluate(`(() => {
  const bouton = Array.from(document.querySelectorAll('.registered__list button')).find((b) => b.innerText.includes('Ines Bouchard'));
  bouton?.click();
  return true;
})()`);
await waitFor("location.pathname.startsWith('/app')", 'espace du compte validé');
assert(
  !(await evaluate('location.pathname')).includes('compte-en-attente'),
  'Le compte validé reste sur l’écran d’attente',
);
pass('Compte validé : accès à son espace', 'Ressources humaines');

await navigate('/app/onboarding');
await waitFor(
  "document.body.innerText.includes('Bienvenue dans votre espace')",
  'écran de prise en main',
);
const onboardingText = await mainText();
assert(onboardingText.includes('Ressources humaines'), 'Le rôle RH n’est pas rappelé');
assert(
  onboardingText.includes('vérifiées côté serveur'),
  'La limite du rôle n’est pas affichée',
);
assert(
  !onboardingText.includes('Je consens à la collecte permanente'),
  'Un consentement de collecte est demandé à un rôle non employé',
);
pass('Prise en main RH', 'aucun consentement de collecte');

await navigate('/inscription');
await waitFor("location.pathname === '/app/tableau-de-bord'", 'page publique fermée');
pass('Pages publiques fermées à un utilisateur connecté');

/* ------------------------------------------------------------------ *
 * Démonstration employé, formation, évaluation et certificat
 * ------------------------------------------------------------------ */

await evaluate('localStorage.clear(); true');
await setSession('EMPLOYEE');
await seedState();

await navigate('/app/profil');
await waitFor("document.querySelectorAll('.pref').length === 7", 'sept préférences de format');
const preferenceTexts = await evaluate(
  "Array.from(document.querySelectorAll('.pref')).map((element) => element.innerText.trim())",
);
assert(preferenceTexts.length === 7, `Nombre de formats profil: ${preferenceTexts.length}`);
for (const label of formatLabels) {
  assert(
    preferenceTexts.some((text) => text.includes(label)),
    `Format absent du profil: ${label}`,
  );
}
const storageState = await evaluate(
  "JSON.parse(localStorage.getItem('workadapt.demo-state.v1') || '{}')",
);
assert(storageState.version === 1, 'Version de stockage de démonstration incorrecte');
pass('7 formats de formation visibles', 'profil et stockage versionné');

await navigate('/app/evaluations/treq-smoke');
await waitFor("document.querySelectorAll('.method').length === 5", 'cinq méthodes');
const methodTexts = await evaluate(
  "Array.from(document.querySelectorAll('.method')).map((element) => element.innerText.trim())",
);
assert(methodTexts.length === 5, `Nombre de méthodes: ${methodTexts.length}`);
for (const label of evaluationLabels) {
  assert(
    methodTexts.some((text) => text.includes(label)),
    `Méthode absente: ${label}`,
  );
}
const evaluationText = await mainText();
assert(
  evaluationText.includes('La méthode se choisit après la fin de la formation'),
  'Le choix post-formation est absent',
);
await assertNoRawEnums(evaluationText, 'évaluation');
pass('5 méthodes d’évaluation proposées après la formation');

await navigate('/app/certificats/cert-smoke');
await waitFor(
  "document.body.innerText.includes('Document de démonstration interne')",
  'certificat de démonstration',
);
await evaluate(
  'window.__printCalls = 0; window.print = () => { window.__printCalls += 1; }; true',
);
await evaluate(
  "Array.from(document.querySelectorAll('button')).find((button) => button.innerText.includes('Imprimer via le navigateur'))?.click(); true",
);
await waitFor('window.__printCalls === 1', 'impression navigateur');
const printCalls = await evaluate('window.__printCalls');
assert(printCalls === 1, `Nombre d'appels d'impression: ${printCalls}`);
const certificateText = await mainText();
assert(
  certificateText.includes('aucune valeur réglementaire'),
  'La limite réglementaire du certificat est absente',
);
pass('Impression native du navigateur déclenchée', 'document de démonstration interne');

/* ------------------------------------------------------------------ *
 * Rôles, gardes et confidentialité
 * ------------------------------------------------------------------ */

await setSession('MANAGER');
await navigate('/app/validations');
await waitFor(
  "document.querySelector('main')?.innerText.includes('Validations de parcours')",
  'validations gestionnaire',
);
await assertNoRawEnums(await mainText(), 'validations gestionnaire');
pass('Espace gestionnaire accessible', 'validation des parcours');

await setSession('RH');
await navigate('/app/rh');
await waitFor(
  "document.querySelector('main')?.innerText.includes('Pilotage RH')",
  'pilotage RH',
);
const rhText = await mainText();
assert(!rhText.includes('Soufiane Mechta'), 'Un nom nominatif apparaît dans la vue RH');
assert(!rhText.includes('Ahmed El Fellah'), 'Un nom nominatif apparaît dans la vue RH');
assert(
  rhText.includes('Vue agrégée, non nominative'),
  'Le caractère agrégé de la vue RH est absent',
);
await assertNoRawEnums(rhText, 'pilotage RH');
pass('Espace RH agrégé et non nominatif');

await setSession('ADMIN');
await navigate('/app/admin');
await waitFor(
  "document.querySelector('main')?.innerText.includes('Administration du système')",
  'administration',
);
await assertNoRawEnums(await mainText(), 'administration');
pass('Espace administrateur accessible');

await navigate('/app/rh/audit');
await waitFor(
  "document.querySelector('main')?.innerText.includes('Journal d’audit')",
  'journal admin',
);
pass('Journal d’audit réservé à l’administrateur');

await setSession('RH');
await navigate('/app/rh/audit');
await waitFor("location.pathname.endsWith('/acces-refuse')", 'redirection RH vers accès refusé');
assert(
  (await mainText()).includes('Accès refusé'),
  'La page d’accès refusé n’est pas affichée',
);
pass('Garde RH → journal d’audit');

await setSession('EMPLOYEE');
await navigate('/app/admin');
await waitFor(
  "location.pathname.endsWith('/acces-refuse')",
  'redirection employé vers accès refusé',
);
pass('Garde employé → administration');

/* ------------------------------------------------------------------ *
 * Mobile
 * ------------------------------------------------------------------ */

await send('Emulation.setDeviceMetricsOverride', {
  width: 390,
  height: 844,
  deviceScaleFactor: 1,
  mobile: true,
});
await navigate('/app/tableau-de-bord');
await waitFor('window.innerWidth === 390', 'viewport mobile');
await waitFor(
  "document.querySelector('[aria-controls=primary-navigation]') !== null",
  'menu mobile',
);
const mobileInitial = await evaluate(
  "({ expanded: document.querySelector('[aria-controls=primary-navigation]')?.getAttribute('aria-expanded'), hidden: document.querySelector('#primary-navigation')?.getAttribute('aria-hidden'), inert: document.querySelector('#primary-navigation')?.hasAttribute('inert') })",
);
assert(mobileInitial.expanded === 'false', `aria-expanded initial: ${mobileInitial.expanded}`);
assert(mobileInitial.hidden === 'true', `aria-hidden initial: ${mobileInitial.hidden}`);
assert(mobileInitial.inert === true, 'Le tiroir fermé n’est pas inerte');
await evaluate(
  "document.querySelector('[aria-controls=primary-navigation]')?.click(); true",
);
await waitFor(
  "document.querySelector('[aria-controls=primary-navigation]')?.getAttribute('aria-expanded') === 'true'",
  'ouverture du tiroir mobile',
);
const mobileOpen = await evaluate(
  "({ hidden: document.querySelector('#primary-navigation')?.getAttribute('aria-hidden'), inert: document.querySelector('#primary-navigation')?.hasAttribute('inert') })",
);
assert(mobileOpen.hidden === null, `aria-hidden ouvert: ${mobileOpen.hidden}`);
assert(mobileOpen.inert === false, 'Le tiroir ouvert reste inerte');
await evaluate(
  "document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); true",
);
await waitFor(
  "document.querySelector('[aria-controls=primary-navigation]')?.getAttribute('aria-expanded') === 'false'",
  'fermeture du tiroir par Échap',
);
pass('Tiroir mobile accessible', '390 px, aria-expanded, inertie et Échap');

assert(
  runtimeExceptions.length === 0,
  `Exceptions JavaScript dans le navigateur: ${runtimeExceptions.join(' | ')}`,
);
pass('Aucune exception JavaScript observée');

console.log(`\nSMOKE OK — ${checks.length} contrôles réussis`);
page.close();
