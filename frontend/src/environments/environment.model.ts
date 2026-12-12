/**
 * Contrat de configuration d'exécution.
 *
 * Il vit dans un fichier distinct des valeurs pour que le remplacement de
 * `environment.ts` en production ne crée pas d'import circulaire.
 */
export interface AppEnvironment {
  production: boolean;
  apiMode: 'demo' | 'server';
  /** Base des routes métier, par exemple `/api` derrière un reverse proxy. */
  apiBaseUrl: string;
  /**
   * Latence simulée de l'adaptateur de démonstration, en millisecondes.
   * Zéro conserve une expérience instantanée.
   */
  demoLatencyMs: number;
  /**
   * Le stockage local des jetons est-il autorisé ?
   *
   * En déploiement, la session vit dans un **cookie httpOnly** : le
   * navigateur n'a alors aucun jeton à conserver, et rien n'est écrit dans
   * le stockage local. Cette bascule n'existe que pour le mode serveur.
   */
  persistSession: boolean;
}
