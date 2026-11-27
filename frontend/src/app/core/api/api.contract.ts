import { CollectionRun, OnboardingProfile } from '../models';

export type ApiMode = 'demo' | 'server';

/** Résultat d'une transmission au service d'analyse des compétences. */
export interface AiSubmissionResult {
  accepted: boolean;
  summary: string;
}

export interface CollectionRunOptions {
  simulateFailure?: boolean;
}

/**
 * Erreur normalisée du port API.
 *
 * L'interface n'affiche jamais un code HTTP ni un message technique :
 * `userMessage` est la seule formulation destinée à l'écran.
 */
export class ApiError extends Error {
  constructor(
    readonly userMessage: string,
    readonly status = 0,
    options?: { cause?: unknown },
  ) {
    super(userMessage, options);
    this.name = 'ApiError';
  }
}

/** Message affichable pour toute erreur remontée par un adaptateur. */
export function apiErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.userMessage;
  }
  return 'La communication avec le service a échoué. Réessayez dans un instant.';
}

/**
 * Port des actions qui appartiendront au backend.
 *
 * L'adaptateur de démonstration exécute les mêmes règles localement ;
 * l'adaptateur HTTP utilise le contrat REST. Les écrans ne connaissent que
 * ce port : basculer de l'un à l'autre ne change ni les règles métier ni la
 * copy française.
 */
export abstract class WorkAdaptApi {
  abstract readonly mode: ApiMode;

  /** Transmet le profil au service d'analyse des compétences. */
  abstract submitProfile(profile: OnboardingProfile): Promise<AiSubmissionResult>;

  /** Collecte initiale après l'onboarding. */
  abstract runInitialCollection(profile: OnboardingProfile): Promise<CollectionRun>;

  /** Collecte quotidienne, éventuellement en échec simulé. */
  abstract runCollection(options?: CollectionRunOptions): Promise<CollectionRun>;

  /** Reprise après un échec de collecte. */
  abstract retryCollection(): Promise<CollectionRun>;
}
