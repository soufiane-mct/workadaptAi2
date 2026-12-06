import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { existsSync } from 'node:fs';
import { readFile, stat } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';
import { tmpdir } from 'node:os';

/**
 * Harnais partagé des recettes navigateur.
 *
 * Il fournit ce que les deux recettes ont en commun : la résolution de
 * Chrome, son lancement sans interface, l'arrêt propre du processus et le
 * serveur statique qui sert la build (avec repli sur l'entrée Angular).
 *
 * Le lancement de Chrome est **instrumenté** : la sortie du navigateur est
 * conservée et restituée en cas d'échec. Sans cela, une recette qui échoue
 * dans l'intégration continue ne dit rien de la cause réelle.
 */

const CONTENT_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
};

/** Trouve l'exécutable de Chrome ou de Chromium. */
export function resolveChrome() {
  const candidats =
    process.platform === 'win32'
      ? [
          'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
          'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
          join(process.env['LOCALAPPDATA'] ?? '', 'Google', 'Chrome', 'Application', 'chrome.exe'),
          'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
        ]
      : [
          '/usr/bin/google-chrome',
          '/usr/bin/google-chrome-stable',
          '/usr/bin/chromium',
          '/usr/bin/chromium-browser',
          '/opt/google/chrome/chrome',
          '/usr/bin/microsoft-edge',
        ];

  const impose = process.env.CHROME_BIN;
  if (impose && existsSync(impose)) {
    return impose;
  }
  const trouve = candidats.find((candidat) => candidat && existsSync(candidat));
  if (trouve) {
    return trouve;
  }
  throw new Error(
    'Chrome introuvable. Définissez CHROME_BIN ou installez Google Chrome / Chromium.' +
      (impose ? ` (CHROME_BIN pointe sur un fichier absent : ${impose})` : ''),
  );
}

/**
 * Lance Chrome sans interface, avec un profil neuf et un port DevTools.
 *
 * En intégration continue, le navigateur tourne dans un environnement
 * contraint : le bac à sable et la mémoire partagée y sont désactivés, comme
 * le fait l'action officielle d'installation de Chrome.
 */
export function launchChrome({ profileDir, cdpPort }) {
  const args = [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-extensions',
    '--disable-background-networking',
    '--disable-sync',
    '--mute-audio',
    '--hide-scrollbars',
    `--remote-debugging-port=${cdpPort}`,
    '--remote-debugging-address=127.0.0.1',
    `--user-data-dir=${profileDir}`,
    '--window-size=1440,960',
    'about:blank',
  ];
  if (process.env.CI) {
    args.push('--no-sandbox', '--disable-dev-shm-usage', '--disable-setuid-sandbox');
  }

  const chemin = resolveChrome();
  const enfant = spawn(chemin, args, { stdio: ['ignore', 'pipe', 'pipe'] });
  const sortie = [];
  const erreurs = [];
  const enregistrer = (flux) => {
    flux?.on('data', (bloc) => {
      sortie.push(String(bloc));
      if (sortie.length > 200) {
        sortie.shift();
      }
    });
  };
  enregistrer(enfant.stdout);
  enregistrer(enfant.stderr);
  // Un échec de lancement (binaire absent, droits refusés) remonte par un
  // événement : sans écouteur, le processus Node s'arrête sans message utile.
  enfant.on('error', (erreur) => erreurs.push(erreur));

  return {
    processus: enfant,
    chemin,
    /** Sortie récente du navigateur, utile pour comprendre un échec. */
    journal: () => sortie.join('').trim(),
    /** Erreur de lancement éventuelle. */
    erreur: () => erreurs[0] ?? null,
  };
}

/** Renvoie la version du navigateur, pour documenter l'environnement d'exécution. */
export function versionDuNavigateur(chemin) {
  return new Promise((resoudre) => {
    const enfant = spawn(chemin, ['--version'], { stdio: ['ignore', 'pipe', 'ignore'] });
    let texte = '';
    enfant.stdout?.on('data', (bloc) => {
      texte += String(bloc);
    });
    enfant.on('error', () => resoudre('version inconnue'));
    enfant.on('close', () => resoudre(texte.trim() || 'version inconnue'));
  });
}

/**
 * Signale un échec à la plateforme d'intégration continue.
 *
 * La commande de workflow `::error::` produit une annotation attachée au job :
 * elle reste lisible dans l'interface et dans l'API publique du dépôt, alors
 * que le journal détaillé du job exige des droits d'administration. Sans
 * elle, un échec en intégration continue ne dit rien de sa cause.
 */
export function signalerEchec(message, titre = 'Recette navigateur') {
  const texte = String(message)
    .replace(/%/g, '%25')
    .replace(/\r/g, '%0D')
    .replace(/\n/g, '%0A')
    .replace(/::/g, '%3A%3A');
  console.log(`::error title=${titre}::${texte}`);
  console.error(String(message));
}

/** Arrête Chrome et tous ses processus enfants. */
export function stopChrome(launch) {
  const enfant = launch?.processus ?? launch;
  if (!enfant || enfant.killed) {
    return;
  }
  if (process.platform === 'win32') {
    spawn('taskkill', ['/pid', String(enfant.pid), '/T', '/F'], { stdio: 'ignore' });
    return;
  }
  enfant.kill('SIGKILL');
}

/** Attend que Chrome expose son port de débogage. */
export async function waitForCdp(port, timeoutMs = 30000) {
  const debut = Date.now();
  let dernierErreur = null;
  while (Date.now() - debut < timeoutMs) {
    try {
      const reponse = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (reponse.ok) {
        return await reponse.json();
      }
    } catch (erreur) {
      dernierErreur = erreur;
    }
    await new Promise((resoudre) => setTimeout(resoudre, 150));
  }
  throw new Error(
    `Le protocole DevTools de Chrome n’est pas disponible sur le port ${port}` +
      (dernierErreur ? ` : ${dernierErreur.message}` : ''),
  );
}

/** Crée un profil temporaire pour une recette. */
export async function createProfile(prefix = 'workadapt-e2e-') {
  const { mkdtemp } = await import('node:fs/promises');
  return mkdtemp(join(tmpdir(), prefix));
}

/**
 * Sert une build Angular en statique.
 *
 * Toute route inconnue rend l'entrée de l'application : c'est le comportement
 * attendu d'une application monopage servie derrière un reverse proxy.
 */
export function createStaticServer({ dist, origin }) {
  return createServer(async (request, response) => {
    const url = new URL(request.url ?? '/', origin);
    const demande = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, '');
    let fichier = join(dist, demande || 'index.html');

    try {
      const infos = await stat(fichier);
      if (infos.isDirectory()) {
        fichier = join(fichier, 'index.html');
      }
      const corps = await readFile(fichier);
      response.writeHead(200, {
        'Content-Type': CONTENT_TYPES[extname(fichier)] ?? 'application/octet-stream',
        'Cache-Control': 'no-store',
      });
      response.end(corps);
    } catch {
      const corps = await readFile(join(dist, 'index.html'));
      response.writeHead(200, {
        'Content-Type': CONTENT_TYPES['.html'],
        'Cache-Control': 'no-store',
      });
      response.end(corps);
    }
  });
}

/**
 * Démarre le serveur statique et renvoie sa promesse d'arrêt.
 *
 * Sans hôte, le serveur écoute sur toutes les interfaces : la recette peut
 * alors joindre l'application par `localhost` comme par `127.0.0.1`, quelle que
 * soit la résolution retenue par le navigateur.
 *
 * Un port déjà occupé est une cause d'échec explicite : sans ce rejet, le
 * serveur émet une erreur `EADDRINUSE` non gérée et le processus Node meurt
 * sans message, ce qui ne dit rien à l'intégration continue.
 */
export async function startStaticServer({ dist, port, host }) {
  const serveur = createStaticServer({ dist, origin: `http://${host ?? 'localhost'}:${port}` });
  await new Promise((resoudre, rejeter) => {
    serveur.once('error', (erreur) => {
      rejeter(
        new Error(
          `Le port ${port} n'est pas disponible (${erreur.code ?? erreur.message}). ` +
            `Fermez le service qui l'occupe, puis relancez la recette.`,
        ),
      );
    });
    serveur.once('listening', resoudre);
    if (host) {
      serveur.listen(port, host);
    } else {
      serveur.listen(port);
    }
  });
  return () => new Promise((resoudre) => serveur.close(resoudre));
}
