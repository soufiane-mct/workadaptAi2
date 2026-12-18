/**
 * Contrôle du build frontend : l'artefact livré est-il le bon ?
 *
 * Le piège classique de ce dépôt est connu : `npm run build` produit le
 * build de **démonstration** (données simulées, aucun serveur), tandis
 * que le build livré à un client est produit par
 * `npm run build:deploiement`. Livrer le mauvais build fonctionne
 * parfaitement — jusqu'au moment où l'utilisateur découvre qu'aucune de
 * ses données n'existe.
 *
 * Ce contrôle refuse ce silence. Il vérifie deux choses :
 *
 * 1. les **fichiers de configuration** sont cohérents (le build de
 *    déploiement appelle bien l'API, ne conserve aucun jeton dans le
 *    navigateur, et porte le bon marqueur) ;
 * 2. l'**artefact produit**, quand il est fourni, porte effectivement le
 *    marqueur `DEPLOIEMENT` — et pas `DEMONSTRATION`.
 *
 * Usage :
 *
 *     node scripts/check-build.mjs                     # sources seules
 *     node scripts/check-build.mjs --dist frontend/dist/frontend
 *
 * Code de sortie : 0 si tout est conforme, 1 sinon.
 */

import { readdir, readFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const RACINE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const FRONTEND = join(RACINE, 'frontend');

const erreurs = [];
const infos = [];

/** Valeurs attendues pour la configuration de déploiement. */
const ATTENDU_DEPLOIEMENT = {
  apiMode: 'server',
  buildMarker: 'DEPLOIEMENT',
  persistSession: 'false',
};

function erreur(message) {
  erreurs.push(message);
}

function info(message) {
  infos.push(message);
}

/** Extrait une valeur simple d'un fichier de configuration TypeScript. */
function valeur(source, cle) {
  // Les commentaires sont retirés : une valeur citée dans une documentation
  // ne doit pas être confondue avec la valeur réellement déclarée.
  const sansCommentaire = source
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1');
  const motif = new RegExp(`${cle}\\s*:\\s*['"]([^'"]*)['"]|${cle}\\s*:\\s*(true|false)`);
  const trouve = sansCommentaire.match(motif);
  if (!trouve) {
    return null;
  }
  return trouve[1] ?? trouve[2];
}

/** Vérifie les fichiers de configuration de l'interface. */
async function verifierSources() {
  const deploiement = join(FRONTEND, 'src', 'environments', 'environment.deploiement.ts');
  if (!existsSync(deploiement)) {
    erreur(`configuration de déploiement introuvable : ${deploiement}`);
    return;
  }
  const source = await readFile(deploiement, 'utf8');
  for (const [cle, attendu] of Object.entries(ATTENDU_DEPLOIEMENT)) {
    const trouve = valeur(source, cle);
    if (trouve !== attendu) {
      erreur(
        `environment.deploiement.ts : ${cle} vaut ${trouve ?? 'absent'}, attendu « ${attendu} »`,
      );
    }
  }
  info('configuration de déploiement : mode serveur, marqueur DEPLOIEMENT, aucune session locale');

  // La configuration de démonstration doit rester une démonstration : c'est
  // la vitrine du produit, pas une erreur tant qu'elle est marquée **et**
  // qu'elle n'est utilisée par aucune configuration par défaut.
  const demo = join(FRONTEND, 'src', 'environments', 'environment.demo.ts');
  if (!existsSync(demo)) {
    erreur(`configuration de démonstration introuvable : ${demo}`);
  } else {
    const sourceDemo = await readFile(demo, 'utf8');
    const marqueurDemo = valeur(sourceDemo, 'buildMarker');
    const modeDemo = valeur(sourceDemo, 'apiMode');
    if (marqueurDemo !== 'DEMONSTRATION' || modeDemo !== 'demo') {
      erreur(
        `environment.demo.ts : apiMode=${modeDemo ?? 'absent'}, buildMarker=${marqueurDemo ?? 'absent'}, attendu « demo » / « DEMONSTRATION »`,
      );
    } else {
      info('configuration de démonstration : isolée et marquée DEMONSTRATION (vitrine assumée)');
    }
  }

  // Le serveur local est la cible de développement : il doit parler à l'API.
  const serveur = join(FRONTEND, 'src', 'environments', 'environment.server.ts');
  if (!existsSync(serveur)) {
    erreur(`configuration serveur introuvable : ${serveur}`);
  } else {
    const sourceServeur = await readFile(serveur, 'utf8');
    const modeServeur = valeur(sourceServeur, 'apiMode');
    if (modeServeur !== 'server') {
      erreur(`environment.server.ts : apiMode vaut ${modeServeur ?? 'absent'}, attendu « server »`);
    } else {
      info('configuration serveur local : mode serveur');
    }
  }

  // **Aucune configuration de build opérationnelle ne doit produire la vitrine.**
  // C'est la garantie centrale : un build livré appelle l'API réelle.
  const angular = JSON.parse(await readFile(join(FRONTEND, 'angular.json'), 'utf8'));
  const build = angular?.projects?.frontend?.architect?.build;
  const configurations = build?.configurations ?? {};
  const parDefaut = build?.defaultConfiguration ?? 'production';
  for (const [nom, configuration] of Object.entries(configurations)) {
    const remplacements = configuration?.fileReplacements ?? [];
    const cible = remplacements.find(
      (remplacement) => remplacement.replace === 'src/environments/environment.ts',
    );
    if (!cible) {
      // La configuration de **test** est la seule exception : elle ne
      // produit aucun artefact livre, elle sert de socle au lanceur de
      // tests, qui n'a pas de mecanisme de remplacement de fichier. Elle
      // doit donc rester sur `environment.ts` - et le dire.
      if (nom === 'test') {
        info('configuration de build "test" : socle de test, sans remplacement');
      } else {
        erreur(
          `angular.json : la configuration de build « ${nom} » ne remplace pas environment.ts (elle pourrait hériter du mode de démonstration)`,
        );
      }
      continue;
    }
    const estDemo = cible.with.endsWith('environment.demo.ts');
    if (estDemo && nom === parDefaut) {
      erreur(
        `angular.json : la configuration par défaut « ${parDefaut} » produit la vitrine de démonstration`,
      );
    } else if (!estDemo && nom !== 'demo') {
      info(`configuration de build « ${nom} » : API réelle (${cible.with})`);
    }
  }
}

/** Recherche récursive des fichiers JavaScript d'un dossier. */
async function fichiersJs(dossier) {
  const trouves = [];
  for (const entree of await readdir(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      trouves.push(...(await fichiersJs(chemin)));
    } else if (entree.name.endsWith('.js')) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

/** Vérifie l'artefact produit, s'il est fourni. */
async function verifierArtefact(dossier) {
  if (!existsSync(dossier)) {
    erreur(`dossier de build introuvable : ${dossier}`);
    return;
  }
  const cible = join(dossier, 'browser');
  const racine = existsSync(cible) ? cible : dossier;
  const fichiers = await fichiersJs(racine);
  if (fichiers.length === 0) {
    erreur(`aucun fichier JavaScript trouvé dans ${racine}`);
    return;
  }
  let deploiement = 0;
  let demonstration = 0;
  for (const fichier of fichiers) {
    const contenu = await readFile(fichier, 'utf8');
    if (contenu.includes('DEPLOIEMENT')) {
      deploiement += 1;
    }
    if (contenu.includes('DEMONSTRATION')) {
      demonstration += 1;
    }
  }
  if (deploiement === 0) {
    erreur(
      `l'artefact ${racine} ne porte pas le marqueur DEPLOIEMENT : ce n'est pas un build de déploiement`,
    );
    return;
  }
  if (demonstration > 0) {
    erreur(
      `l'artefact ${racine} porte aussi le marqueur DEMONSTRATION : les deux builds ont été mélangés`,
    );
    return;
  }
  info(`artefact vérifié : ${deploiement} fichier(s) portent le marqueur DEPLOIEMENT`);
}

async function principal() {
  const argumentDist = process.argv.indexOf('--dist');
  const dossier = argumentDist >= 0 ? resolve(process.argv[argumentDist + 1]) : null;

  await verifierSources();
  if (dossier) {
    await verifierArtefact(dossier);
  } else {
    info('aucun artefact fourni (--dist) : seules les sources ont été contrôlées');
  }

  for (const ligne of infos) {
    console.log(`OK  ${ligne}`);
  }
  for (const ligne of erreurs) {
    console.error(`KO  ${ligne}`);
  }
  if (erreurs.length > 0) {
    console.error('\nContrôle de build : ÉCHEC');
    return 1;
  }
  console.log('\nContrôle de build : conforme');
  return 0;
}

process.exit(await principal());
