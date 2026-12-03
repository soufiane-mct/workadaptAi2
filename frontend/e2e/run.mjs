import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  createProfile,
  launchChrome,
  signalerEchec,
  startStaticServer,
  stopChrome,
  versionDuNavigateur,
  waitForCdp,
} from './harness.mjs';

/**
 * Recette navigateur autonome.
 *
 * Sert le build de production, lance Chrome avec le protocole DevTools puis
 * exécute `smoke.mjs`. Aucune dépendance externe : le même script tourne en
 * local et dans l'intégration continue.
 *
 * En cas d'échec, la sortie du navigateur est affichée : c'est elle qui
 * explique un lancement refusé ou un chargement impossible.
 */

const root = resolve(fileURLToPath(new URL('..', import.meta.url)));
const dist = join(root, 'dist', 'frontend', 'browser');
const port = Number(process.env.E2E_PORT ?? 4310);
const cdpPort = Number(process.env.E2E_CDP_PORT ?? 9223);
const appOrigin = `http://127.0.0.1:${port}`;

function fail(message) {
  console.error(`\nE2E ÉCHEC — ${message}`);
  signalerEchec(`E2E ÉCHEC — ${message}`, 'Recette navigateur');
  process.exitCode = 1;
}

if (!existsSync(join(dist, 'index.html'))) {
  fail('build introuvable. Exécutez `npm run build` avant `npm run e2e`.');
} else {
  await main();
}

async function main() {
  const profileDir = await createProfile();
  let arreterServeur = async () => undefined;
  let chrome = null;
  try {
    arreterServeur = await startStaticServer({ dist, port, host: '127.0.0.1' });
    chrome = launchChrome({ profileDir, cdpPort });
    console.log(`     navigateur : ${await versionDuNavigateur(chrome.chemin)}`);
    await waitForCdp(cdpPort);
    const code = await runSmoke(appOrigin, `http://127.0.0.1:${cdpPort}`);
    if (code !== 0) {
      process.exitCode = code;
      journaliser(chrome, 'la recette a échoué');
    }
  } catch (error) {
    fail(error instanceof Error ? error.message : String(error));
    journaliser(chrome, 'la recette n’a pas pu démarrer');
  } finally {
    stopChrome(chrome);
    await arreterServeur();
    await rm(profileDir, { recursive: true, force: true }).catch(() => undefined);
  }
}

/**
 * Restitue ce que le navigateur a écrit.
 *
 * Sans cette trace, un échec dans l'intégration continue ne dit rien de la
 * cause réelle : ni refus du bac à sable, ni page jamais chargée.
 */
function journaliser(chrome, raison) {
  if (!chrome) {
    return;
  }
  const erreur = chrome.erreur?.();
  if (erreur) {
    console.error(`     lancement du navigateur impossible : ${erreur.message}`);
    return;
  }
  const journal = chrome.journal?.() ?? '';
  if (journal) {
    console.error(`     sortie du navigateur (${raison}) :\n${journal}`);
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
