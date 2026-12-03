import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { readFile, readdir, rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createProfile, launchChrome, startStaticServer, stopChrome, waitForCdp } from './harness.mjs';

/**
 * Recette navigateur du mode serveur.
 *
 * Sert la build « serveur » sur l'origine autorisée par le CORS du backend,
 * lance Chrome puis exécute `server-smoke.mjs`, qui ne suppose aucun état
 * local : tout ce qui est affiché vient de l'API réelle.
 *
 * Prérequis : l'API doit répondre sur `WORKADAPT_API_URL` (par défaut
 * `http://127.0.0.1:8010/api/v1`) et la build serveur doit avoir été produite
 * par `npm run build:server`.
 */

const root = resolve(fileURLToPath(new URL('..', import.meta.url)));
const dist = join(root, 'dist', 'frontend', 'browser');
const port = Number(process.env.SERVER_E2E_PORT ?? 4200);
const cdpPort = Number(process.env.SERVER_E2E_CDP_PORT ?? 9224);
const appOrigin = process.env.SERVER_E2E_ORIGIN ?? `http://localhost:${port}`;
const apiBase = (process.env.WORKADAPT_API_URL ?? 'http://127.0.0.1:8010/api/v1').replace(
  /\/$/,
  '',
);

function fail(message) {
  console.error(`\nRECETTE SERVEUR ÉCHEC — ${message}`);
  process.exitCode = 1;
}

if (!existsSync(join(dist, 'index.html'))) {
  fail('build serveur introuvable. Exécutez `npm run build:server` avant `npm run e2e:server`.');
} else {
  await main();
}

async function main() {
  if (!(await estUneBuildServeur())) {
    fail(
      'la build servie ne cible pas l’API. Exécutez `npm run build:server` avant `npm run e2e:server`.',
    );
    return;
  }
  if (!(await apiDisponible())) {
    fail(
      `l’API ne répond pas sur ${apiBase}. Démarrez-la, puis relancez la recette.`,
    );
    return;
  }

  const profileDir = await createProfile('workadapt-serveur-');
  const arreterServeur = await startStaticServer({ dist, port });
  const chrome = launchChrome({ profileDir, cdpPort });
  try {
    await waitForCdp(cdpPort);
    const code = await lancerRecette(appOrigin, `http://127.0.0.1:${cdpPort}`);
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

/**
 * Vérifie que la build servie est bien la cible serveur.
 *
 * La cible serveur embarque l'adresse de l'API : sa présence dans les
 * fichiers publiés distingue une build serveur d'une build de démonstration.
 */
async function estUneBuildServeur() {
  const fichiers = (await readdir(dist)).filter((nom) => nom.endsWith('.js'));
  for (const nom of fichiers) {
    const contenu = await readFile(join(dist, nom), 'utf8');
    if (contenu.includes('127.0.0.1:8010')) {
      return true;
    }
  }
  return false;
}

/** Vérifie que l'API répond. */
async function apiDisponible() {
  try {
    const reponse = await fetch(`${apiBase}/ping`, { signal: AbortSignal.timeout(5000) });
    return reponse.ok;
  } catch {
    return false;
  }
}

/** Lance la recette et renvoie son code de sortie. */
function lancerRecette(origin, cdpOrigin) {
  return new Promise((resoudre) => {
    const enfant = spawn(process.execPath, [join(root, 'e2e', 'server-smoke.mjs')], {
      stdio: 'inherit',
      env: {
        ...process.env,
        APP_ORIGIN: origin,
        CDP_ORIGIN: cdpOrigin,
        WORKADAPT_API_URL: apiBase,
      },
    });
    enfant.on('exit', (code) => resoudre(code ?? 1));
    enfant.on('error', (error) => {
      fail(error.message);
      resoudre(1);
    });
  });
}
