import { AppEnvironment } from './environment.model';

/**
 * Configuration de production.
 *
 * La démonstration reste autonome : `apiMode` passe à `server` le jour où le
 * contrat OpenAPI est branché, sans toucher aux composants.
 */
export const environment: AppEnvironment = {
  production: true,
  apiMode: 'demo',
  apiBaseUrl: '/api',
  demoLatencyMs: 0,
};
