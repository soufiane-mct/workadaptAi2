import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../../environments/environment';
import { CollectionRun, OnboardingProfile } from '../models';
import {
  AiSubmissionResult,
  ApiError,
  CollectionRunOptions,
  WorkAdaptApi,
} from './api.contract';

/**
 * Adaptateur HTTP du futur backend.
 *
 * Le contrat est volontairement minimal et stable :
 * `POST /ai/profile`, `POST /collection/initial`, `POST /collection/run`
 * et `POST /collection/retry`. Les erreurs sont converties en `ApiError`
 * pour que l'interface n'affiche jamais un statut technique.
 */
@Injectable()
export class HttpWorkAdaptApi extends WorkAdaptApi {
  readonly mode = 'server' as const;

  private readonly baseUrl = environment.apiBaseUrl.replace(/\/+$/, '');

  private readonly http = inject(HttpClient);

  submitProfile(profile: OnboardingProfile): Promise<AiSubmissionResult> {
    return this.post<AiSubmissionResult>('/ai/profile', profile);
  }

  runInitialCollection(profile: OnboardingProfile): Promise<CollectionRun> {
    return this.post<CollectionRun>('/collection/initial', profile);
  }

  runCollection(options: CollectionRunOptions = {}): Promise<CollectionRun> {
    return this.post<CollectionRun>('/collection/run', options);
  }

  retryCollection(): Promise<CollectionRun> {
    return this.post<CollectionRun>('/collection/retry', {});
  }

  private async post<T>(path: string, body: unknown): Promise<T> {
    try {
      return await firstValueFrom(this.http.post<T>(`${this.baseUrl}${path}`, body));
    } catch (error) {
      throw new ApiError(
        'Le serveur n’a pas pu traiter la demande. Réessayez dans un instant.',
        this.statusOf(error),
        { cause: error },
      );
    }
  }

  private statusOf(error: unknown): number {
    if (typeof error === 'object' && error !== null && 'status' in error) {
      const status = (error as { status?: unknown }).status;
      return typeof status === 'number' ? status : 0;
    }
    return 0;
  }
}
