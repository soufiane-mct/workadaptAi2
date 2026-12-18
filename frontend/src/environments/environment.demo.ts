import { AppEnvironment } from './environment.model';

/**
 * Configuration de **démonstration** (vitrine du produit).
 *
 * Ce build ne parle à aucun serveur : il sert la vitrine du produit avec ses
 * données de démonstration. Il est **isolé** : il ne correspond à aucune
 * configuration par défaut et n'est produit que par une commande explicite
 * (`npm run start:demo`, `npm run build:demo`).
 *
 * Tous les builds opérationnels (`npm start`, `npm run build`,
 * `npm run build:server`, `npm run build:deploiement`) remplacent
 * `environment.ts` par une configuration `apiMode: 'server'` : aucune donnée
 * de démonstration ne peut donc atteindre un écran opérationnel.
 */
export const environment: AppEnvironment = {
  production: true,
  apiMode: 'demo',
  buildMarker: 'DEMONSTRATION',
  apiBaseUrl: '/api',
  demoLatencyMs: 0,
  persistSession: false,
};
