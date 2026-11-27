import process from 'node:process';

/**
 * Smoke navigateur piloté par le protocole DevTools.
 *
 * Couvre l'inscription, les quatre rôles, les sept formats, les cinq méthodes,
 * le certificat, les gardes RH/administrateur et le tiroir mobile. Le script
 * est lancé par `run.mjs`, qui fournit `APP_ORIGIN` et `CDP_ORIGIN`.
 */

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

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

function quote(value) {
  return JSON.stringify(value);
}

async function waitForJson(url, timeoutMs = 20000) {
  const started = Date.now();
  let lastError;
  while (Date.now() - started < timeoutMs) {
    try {
      const response = await fetch(url);
      if (response.ok) {
        return await response.json();
      }
    } catch (error) {
      lastError = error;
    }
    await delay(100);
  }
  throw new Error(`Délai dépassé pour ${url}: ${lastError ?? 'réponse indisponible'}`);
}

const targets = await waitForJson(`${CDP_ORIGIN}/json/list`);
const target = targets.find((candidate) => candidate.type === 'page');
assert(target?.webSocketDebuggerUrl, 'Aucune page Chrome disponible pour le test');

const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, { once: true });
  socket.addEventListener('error', reject, { once: true });
});

let nextId = 1;
const pending = new Map();
const runtimeExceptions = [];

socket.addEventListener('message', (event) => {
  const message = JSON.parse(String(event.data));
  if (message.id) {
    const handler = pending.get(message.id);
    if (!handler) {
      return;
    }
    pending.delete(message.id);
    if (message.error) {
      handler.reject(new Error(`${message.error.code}: ${message.error.message}`));
    } else {
      handler.resolve(message.result);
    }
    return;
  }
  if (message.method === 'Runtime.exceptionThrown') {
    runtimeExceptions.push(
      message.params?.exceptionDetails?.text ?? 'Exception JavaScript inconnue',
    );
  }
});

function send(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Délai CDP dépassé pour ${method}`));
    }, 15000);
    pending.set(id, {
      resolve: (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      reject: (error) => {
        clearTimeout(timer);
        reject(error);
      },
    });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const response = await send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  if (response.exceptionDetails) {
    throw new Error(
      `Erreur dans la page: ${response.exceptionDetails.text ?? 'exception inconnue'}\n${expression}`,
    );
  }
  return response.result?.value;
}

async function waitFor(expression, label, timeoutMs = 15000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const value = await evaluate(expression);
    if (value) {
      return value;
    }
    await delay(100);
  }
  throw new Error(`Délai dépassé: ${label}`);
}

async function navigate(path) {
  await send('Page.navigate', { url: `${APP_ORIGIN}${path}` });
  await waitFor("document.readyState === 'complete'", `chargement ${path}`);
  await waitFor("document.querySelector('main, .auth') !== null", `shell ${path}`);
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

await waitFor("location.pathname === '/app/onboarding'", 'onboarding après inscription');
await waitFor(
  "document.body.innerText.includes('Bienvenue dans votre espace')",
  'écran de prise en main',
);
const onboardingText = await mainText();
assert(onboardingText.includes('Ressources humaines'), 'Le rôle RH n’est pas rappelé');
assert(
  onboardingText.includes('sans validation serveur'),
  'La limite du rôle local n’est pas affichée',
);
assert(
  !onboardingText.includes('Je consens à la collecte permanente'),
  'Un consentement de collecte est demandé à un rôle non employé',
);
const grants = await evaluate(
  "JSON.parse(localStorage.getItem('workadapt.account-roles') || '{}')",
);
assert(
  Object.values(grants).some((grant) => grant.role === 'RH'),
  'Le registre local ne contient pas le rôle RH',
);
pass('Inscription RH en deux étapes', 'aucun consentement de collecte');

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
socket.close();
