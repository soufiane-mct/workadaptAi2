import { AppEnvironment } from './environment.model';

/**
 * Configuration de développement.
 *
 * `apiMode` sélectionne l'adaptateur derrière le port `WorkAdaptApi` :
 * `demo` conserve un produit autonome dans le navigateur, `server` branche
 * les appels HTTP sans modifier les écrans.
 */
export const environment: AppEnvironment = {
  production: false,
  apiMode: 'demo',
  buildMarker: 'DEVELOPPEMENT',
  apiBaseUrl: '',
  demoLatencyMs: 0,
  persistSession: true,
};
