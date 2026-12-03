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
  if (process.env.CHROME_BIN) {
    return process.env.CHROME_BIN;
  }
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
        ];

  const trouve = candidats.find((candidat) => candidat && existsSync(candidat));
  if (!trouve) {
    throw new Error(
      'Chrome introuvable. Définissez CHROME_BIN ou installez Google Chrome / Chromium.',
    );
  }
  return trouve;
}

/** Lance Chrome sans interface, avec un profil neuf et un port DevTools. */
export function launchChrome({ profileDir, cdpPort }) {
  const args = [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-extensions',
    '--hide-scrollbars',
    `--remote-debugging-port=${cdpPort}`,
    `--user-data-dir=${profileDir}`,
    '--window-size=1440,960',
    'about:blank',
  ];
  return spawn(resolveChrome(), args, { stdio: 'ignore' });
}

/** Arrête Chrome et tous ses processus enfants. */
export function stopChrome(child) {
  if (!child || child.killed) {
    return;
  }
  if (process.platform === 'win32') {
    spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
    return;
  }
  child.kill('SIGKILL');
}

/** Attend que Chrome expose son port de débogage. */
export async function waitForCdp(port, timeoutMs = 20000) {
  const debut = Date.now();
  while (Date.now() - debut < timeoutMs) {
    try {
      const reponse = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (reponse.ok) {
        return;
      }
    } catch {
      // Chrome démarre encore.
    }
    await new Promise((resoudre) => setTimeout(resoudre, 150));
  }
  throw new Error('Le protocole DevTools de Chrome n’est pas disponible.');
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
 */
export async function startStaticServer({ dist, port, host }) {
  const serveur = createStaticServer({ dist, origin: `http://${host ?? 'localhost'}:${port}` });
  await new Promise((resoudre) =>
    host ? serveur.listen(port, host, resoudre) : serveur.listen(port, resoudre),
  );
  return () => new Promise((resoudre) => serveur.close(resoudre));
}
