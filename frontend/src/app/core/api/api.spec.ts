import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AuthService } from '../auth/auth.service';
import { DataService } from '../data/data.service';
import { ApiError, WorkAdaptApi, apiErrorMessage } from './api.contract';
import { provideWorkAdaptApi } from './api.provider';
import { HttpWorkAdaptApi } from './http.api';

/**
 * Port API : même contrat pour la démonstration et le futur serveur.
 */
describe('Port API', () => {
  describe('adaptateur de démonstration', () => {
    beforeEach(() => {
      localStorage.clear();
      TestBed.configureTestingModule({ providers: [provideWorkAdaptApi()] });
      TestBed.inject(AuthService).login('EMPLOYEE');
    });

    afterEach(() => localStorage.clear());

    it('expose le mode démonstration', () => {
      expect(TestBed.inject(WorkAdaptApi).mode).toBe('demo');
    });

    it('transmet le profil avec le résumé du service d’analyse', async () => {
      const api = TestBed.inject(WorkAdaptApi);
      const profile = TestBed.inject(DataService).profile();

      const result = await api.submitProfile(profile);

      expect(result.accepted).toBe(true);
      // En mode démonstration, la transmission est simulée : le résumé ne
      // doit pas laisser croire qu'un serveur ou un modèle a été contacté.
      expect(result.summary).toContain('transmission simulée localement');
    });

    it('refuse la transmission sans consentement de collecte', async () => {
      const api = TestBed.inject(WorkAdaptApi);
      const data = TestBed.inject(DataService);
      data.saveProfile({
        ...data.profile(),
        consent: { ...data.profile().consent, collect: false },
      });

      const result = await api.submitProfile(data.profile());

      expect(result.accepted).toBe(false);
      expect(result.summary).toContain('consentement');
    });

    it('exécute une collecte puis une reprise après échec simulé', async () => {
      const api = TestBed.inject(WorkAdaptApi);

      const success = await api.runCollection();
      expect(success.status).not.toBe('FAILED');
      expect(success.eventsCount).toBeGreaterThan(0);

      const failure = await api.runCollection({ simulateFailure: true });
      expect(failure.status).toBe('FAILED');

      const retry = await api.retryCollection();
      expect(retry.status).not.toBe('FAILED');
    });
  });

  describe('adaptateur HTTP', () => {
    beforeEach(() => {
      TestBed.configureTestingModule({
        providers: [provideHttpClient(), provideHttpClientTesting()],
      });
    });

    it('convertit une erreur serveur en message affichable', async () => {
      const api = TestBed.runInInjectionContext(() => new HttpWorkAdaptApi());
      const controller = TestBed.inject(HttpTestingController);

      const promise = api.runCollection();
      const request = controller.expectOne('/collection/run');
      request.flush({ message: 'erreur interne' }, { status: 500, statusText: 'Server Error' });

      await expect(promise).rejects.toBeInstanceOf(ApiError);
      await expect(promise).rejects.toMatchObject({
        userMessage: 'Le serveur n’a pas pu traiter la demande. Réessayez dans un instant.',
        status: 500,
      });
      expect(api.mode).toBe('server');
    });

    it('ne divulgue jamais un message technique inconnu', () => {
      expect(apiErrorMessage(new Error('stack trace'))).toBe(
        'La communication avec le service a échoué. Réessayez dans un instant.',
      );
      expect(apiErrorMessage(new ApiError('Message pour l’écran'))).toBe('Message pour l’écran');
    });
  });
});
