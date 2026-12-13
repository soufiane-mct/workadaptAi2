import { AppEnvironment } from './environment.model';

/**
 * Configuration du **build de démonstration** (produit autonome).
 *
 * Ce build ne parle à aucun serveur : il sert la vitrine du produit, avec
 * ses données de démonstration. Le build de déploiement réel est produit
 * par la configuration `deploiement` (`environment.deploiement.ts`), qui
 * appelle l'API et n'écrit aucun jeton dans le stockage local.
 */
export const environment: AppEnvironment = {
  production: true,
  apiMode: 'demo',
  buildMarker: 'DEMONSTRATION',
  apiBaseUrl: '/api',
  demoLatencyMs: 0,
  persistSession: false,
};
