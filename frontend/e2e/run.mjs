import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createProfile, launchChrome, startStaticServer, stopChrome, waitForCdp } from './harness.mjs';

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
  const profileDir = await createProfile();
  const arreterServeur = await startStaticServer({ dist, port, host: '127.0.0.1' });
  const chrome = launchChrome({ profileDir, cdpPort });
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
    await arreterServeur();
    await rm(profileDir, { recursive: true, force: true }).catch(() => undefined);
  }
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
