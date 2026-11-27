import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { extname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Recette navigateur autonome.
 *
 * Sert le build de production, lance Chrome avec le protocole DevTools puis
 * exécute `smoke.mjs`. Aucune dépendance externe : le même script tourne en
 * local et dans l'intégration continue.
 */

const root = resolve(fileURLToPath(new URL('..', import.meta.url)));
const dist = join(root, 'dist', 'frontend', 'browser');
const port = Number(process.env.E2E_PORT ?? 4310);
const cdpPort = Number(process.env.E2E_CDP_PORT ?? 9223);
const appOrigin = `http://127.0.0.1:${port}`;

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

function fail(message) {
  console.error(`\nE2E ÉCHEC — ${message}`);
  process.exitCode = 1;
}

if (!existsSync(join(dist, 'index.html'))) {
  fail('build introuvable. Exécutez `npm run build` avant `npm run e2e`.');
} else {
  await main();
}

async function main() {
  const profileDir = await mkdtemp(join(tmpdir(), 'workadapt-e2e-'));
  const server = createStaticServer();
  await new Promise((resolveReady) => server.listen(port, '127.0.0.1', resolveReady));

  const chrome = launchChrome(profileDir);
  try {
    await waitForCdp(cdpPort);
    const code = await runSmoke(appOrigin, `http://127.0.0.1:${cdpPort}`);
    if (code !== 0) {
      process.exitCode = code;
    }
  } catch (error) {
    fail(error instanceof Error ? error.message : String(error));
  } finally {
    stopChrome(chrome);
    await new Promise((resolveClose) => server.close(resolveClose));
    await rm(profileDir, { recursive: true, force: true }).catch(() => undefined);
  }
}

function createStaticServer() {
  return createServer(async (request, response) => {
    const url = new URL(request.url ?? '/', appOrigin);
    const requested = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, '');
    let file = join(dist, requested || 'index.html');

    try {
      const info = await stat(file);
      if (info.isDirectory()) {
        file = join(file, 'index.html');
      }
      const body = await readFile(file);
      response.writeHead(200, {
        'Content-Type': CONTENT_TYPES[extname(file)] ?? 'application/octet-stream',
        'Cache-Control': 'no-store',
      });
      response.end(body);
    } catch {
      // Application monopage : toute route inconnue rend l'entrée Angular.
      const body = await readFile(join(dist, 'index.html'));
      response.writeHead(200, { 'Content-Type': CONTENT_TYPES['.html'], 'Cache-Control': 'no-store' });
      response.end(body);
    }
  });
}

function launchChrome(profileDir) {
  const chromePath = resolveChrome();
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
  const child = spawn(chromePath, args, { stdio: 'ignore' });
  child.on('error', (error) => fail(`Chrome n’a pas pu démarrer : ${error.message}`));
  return child;
}

function stopChrome(child) {
  if (!child || child.killed) {
    return;
  }
  if (process.platform === 'win32') {
    spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
    return;
  }
  child.kill('SIGKILL');
}

function resolveChrome() {
  if (process.env.CHROME_BIN) {
    return process.env.CHROME_BIN;
  }
  const candidates =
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

  const found = candidates.find((candidate) => candidate && existsSync(candidate));
  if (!found) {
    throw new Error(
      'Chrome introuvable. Définissez CHROME_BIN ou installez Google Chrome / Chromium.',
    );
  }
  return found;
}

async function waitForCdp(portNumber, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`http://127.0.0.1:${portNumber}/json/version`);
      if (response.ok) {
        return;
      }
    } catch {
      // Chrome démarre encore.
    }
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  throw new Error('Le protocole DevTools de Chrome n’est pas disponible.');
}

function runSmoke(origin, cdpOrigin) {
  return new Promise((resolveRun) => {
    const child = spawn(process.execPath, [join(root, 'e2e', 'smoke.mjs')], {
      stdio: 'inherit',
      env: { ...process.env, APP_ORIGIN: origin, CDP_ORIGIN: cdpOrigin },
    });
    child.on('exit', (code) => resolveRun(code ?? 1));
    child.on('error', (error) => {
      fail(error.message);
      resolveRun(1);
    });
  });
}
