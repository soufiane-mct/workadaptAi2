import { AppEnvironment } from './environment.model';

/**
 * Configuration « serveur ».
 *
 * Elle est obtenue par remplacement de fichier au moment du build
 * (`ng build --configuration server`). Le produit de démonstration reste
 * autonome : la configuration de production continue de pointer sur
 * l'adaptateur local.
 */
export const environment: AppEnvironment = {
  production: false,
  apiMode: 'server',
  /**
   * Base des routes de l'API. En développement, le serveur tourne sur le
   * port 8010 ; en production, un reverse proxy sert `/api`.
   */
  apiBaseUrl: 'http://127.0.0.1:8010/api/v1',
  demoLatencyMs: 0,
};
