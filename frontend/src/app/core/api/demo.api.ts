import { Injectable, inject } from '@angular/core';
import { environment } from '../../../environments/environment';
import { CollectionRun, OnboardingProfile } from '../models';
import { DataService } from '../data/data.service';
import {
  AiSubmissionResult,
  CollectionRunOptions,
  WorkAdaptApi,
} from './api.contract';

/**
 * Adaptateur autonome : aucune requête réseau.
 *
 * Les règles restent dans les services de domaine. L'adaptateur se contente
 * de leur donner la forme asynchrone du futur backend, afin que les écrans
 * gèrent déjà le chargement et les erreurs.
 */
@Injectable()
export class DemoWorkAdaptApi extends WorkAdaptApi {
  readonly mode = 'demo' as const;

  private readonly data = inject(DataService);

  async submitProfile(profile: OnboardingProfile): Promise<AiSubmissionResult> {
    await this.latency();
    if (!profile.consent.collect) {
      return {
        accepted: false,
        summary: 'Le consentement de collecte est requis avant toute transmission.',
      };
    }
    return this.data.profileService.submitToAi();
  }

  async runInitialCollection(profile: OnboardingProfile): Promise<CollectionRun> {
    await this.latency();
    return this.data.collectionService.runInitialCollection(profile);
  }

  async runCollection(options: CollectionRunOptions = {}): Promise<CollectionRun> {
    await this.latency();
    return this.data.runDailyCollection(options);
  }

  async retryCollection(): Promise<CollectionRun> {
    await this.latency();
    return this.data.retryCollection();
  }

  private async latency(): Promise<void> {
    if (environment.demoLatencyMs <= 0) {
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, environment.demoLatencyMs));
  }
}
