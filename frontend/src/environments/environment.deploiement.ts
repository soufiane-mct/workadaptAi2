import { AppEnvironment } from './environment.model';

/**
 * Configuration de **déploiement** : le build qui sert un vrai client.
 *
 * Trois points la distinguent du build de démonstration :
 *
 * 1. `apiMode: 'server'` — l'interface appelle l'API réelle. Le mode
 *    démonstration reste réservé à la vitrine du produit.
 * 2. `apiBaseUrl: '/api'` — l'API est servie par le même reverse proxy que
 *    les fichiers statiques. L'URL est donc relative : un déploiement dans
 *    un autre domaine ne demande aucune recompilation.
 * 3. `persistSession: false` — la session vit dans un cookie `httpOnly`
 *    posé par le serveur. Le navigateur ne conserve **aucun** jeton, ni en
 *    mémoire, ni dans le stockage local : un script tiers ne peut donc pas
 *    lire la session.
 */
export const environment: AppEnvironment = {
  production: true,
  apiMode: 'server',
  buildMarker: 'DEPLOIEMENT',
  apiBaseUrl: '/api',
  demoLatencyMs: 0,
  persistSession: false,
};
