import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiError } from '../api/api.contract';
import { HttpServerApi } from './http-server.api';
import { ServerTokenStore } from './server-token.store';

/**
 * Adaptateur HTTP du serveur.
 *
 * Deux garanties sont vérifiées ici : la rotation automatique du jeton sur un
 * refus d'accès, et l'absence de tout message technique dans les erreurs
 * destinées à l'écran.
 */
describe('Adaptateur HTTP serveur', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ServerTokenStore, useClass: ServerTokenStore },
      ],
    });
  });

  afterEach(() => localStorage.clear());

  function api(): HttpServerApi {
    return TestBed.runInInjectionContext(() => new HttpServerApi());
  }

  function jetons(): ServerTokenStore {
    return TestBed.inject(ServerTokenStore);
  }

  function controller(): HttpTestingController {
    return TestBed.inject(HttpTestingController);
  }

  /** Chemin de la requête, sans sa chaîne de requête. */
  function chemin(url: string): string {
    return url.split('?')[0];
  }

  /** Laisse les promesses en attente se résoudre. */
  function tick(): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, 0));
  }

  it('envoie le jeton d’accès sur les requêtes authentifiées', async () => {
    jetons().save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    const promesse = api().profile();
    const requete = controller().expectOne((candidat) => chemin(candidat.url) === '/profil');

    expect(requete.request.headers.get('Authorization')).toBe('Bearer access-1');
    requete.flush({ employee_id: 'emp-1' });
    await promesse;
  });

  it('n’envoie aucun jeton sur la connexion', async () => {
    const promesse = api().login({ email: 'nora.martin@exemple.fr', password: 'motdepasse1' });
    const requete = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/auth/login',
    );

    expect(requete.request.headers.has('Authorization')).toBe(false);
    requete.flush({ access_token: 'a', refresh_token: 'r', token_type: 'bearer', expires_in: 900 });
    await promesse;
  });

  it('envoie toujours les cookies de session', async () => {
    jetons().save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    const promesse = api().profile();
    const requete = controller().expectOne((candidat) => chemin(candidat.url) === '/profil');

    expect(requete.request.withCredentials).toBe(true);
    requete.flush({ employee_id: 'emp-1' });
    await promesse;
  });

  it('n’envoie aucun jeton d’accès quand la session repose sur un cookie', async () => {
    jetons().save({
      access_token: '',
      refresh_token: '',
      token_type: 'bearer',
      expires_in: 900,
      mode: 'cookie',
    });

    const promesse = api().profile();
    const requete = controller().expectOne((candidat) => chemin(candidat.url) === '/profil');

    expect(requete.request.headers.has('Authorization')).toBe(false);
    expect(requete.request.withCredentials).toBe(true);
    requete.flush({ employee_id: 'emp-1' });
    await promesse;
  });

  it('renouvelle la session et rejoue la requête après un refus d’accès', async () => {
    jetons().save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    const promesse = api().profile();

    const premiere = controller().expectOne((candidat) => chemin(candidat.url) === '/profil');
    premiere.flush({ detail: 'Session expirée.' }, { status: 401, statusText: 'Unauthorized' });

    await tick();

    const renouvellement = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/auth/refresh',
    );
    expect(renouvellement.request.body).toEqual({ refresh_token: 'refresh-1' });
    renouvellement.flush({
      access_token: 'access-2',
      refresh_token: 'refresh-2',
      token_type: 'bearer',
      expires_in: 900,
    });

    await tick();

    const rejeu = controller().expectOne((candidat) => chemin(candidat.url) === '/profil');
    expect(rejeu.request.headers.get('Authorization')).toBe('Bearer access-2');
    rejeu.flush({ employee_id: 'emp-1' });

    await promesse;
    expect(jetons().accessToken()).toBe('access-2');
  });

  it('abandonne la session si le renouvellement est refusé', async () => {
    jetons().save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    const promesse = api().profile();
    const premiere = controller().expectOne((candidat) => chemin(candidat.url) === '/profil');
    premiere.flush({ detail: 'Session expirée.' }, { status: 401, statusText: 'Unauthorized' });

    await tick();

    const renouvellement = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/auth/refresh',
    );
    renouvellement.flush({ detail: 'Jeton invalide.' }, { status: 401, statusText: 'Unauthorized' });

    await expect(promesse).rejects.toBeInstanceOf(ApiError);
    expect(jetons().hasSession()).toBe(false);
  });

  /**
   * Session dont le jeton de rafraîchissement a été perdu.
   *
   * Le jeton d'accès reste valable : les appels protégés partent, mais aucun
   * renouvellement n'est possible.
   */
  function sessionSansRenouvellement(): void {
    localStorage.setItem(
      'workadapt.server.tokens',
      JSON.stringify({ accessToken: 'access-1', refreshToken: '' }),
    );
  }

  /** Session complète : accès et renouvellement disponibles. */
  function sessionComplete(): void {
    jetons().save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });
  }

  it('traduit une session expirée en message affichable', async () => {
    sessionSansRenouvellement();

    const promesse = api().trainingRequests();
    controller()
      .expectOne((candidat) => chemin(candidat.url) === '/formations/demandes')
      .flush({ detail: 'Authentification requise.' }, { status: 401, statusText: 'Unauthorized' });

    await expect(promesse).rejects.toMatchObject({
      userMessage: 'Votre session a expiré. Reconnectez-vous pour continuer.',
      status: 401,
    });
  });

  it('interrompt l’appel protégé quand aucune session n’est ouverte', async () => {
    const promesse = api().profile();

    await expect(promesse).rejects.toMatchObject({
      userMessage: 'Votre session a expiré. Reconnectez-vous pour continuer.',
      status: 401,
    });
    // Aucun appel inutile n'est envoyé au serveur.
    controller().expectNone(() => true);
  });

  it('reprend le message du serveur à la connexion', async () => {
    const promesse = api().login({
      email: 'nora.martin@exemple.fr',
      password: 'mauvais-mot-de-passe',
    });
    controller()
      .expectOne((candidat) => chemin(candidat.url) === '/auth/login')
      .flush(
        { detail: 'Adresse e-mail ou mot de passe incorrect.' },
        { status: 401, statusText: 'Unauthorized' },
      );

    await expect(promesse).rejects.toMatchObject({
      userMessage: 'Adresse e-mail ou mot de passe incorrect.',
      status: 401,
    });
  });

  it('traduit un refus de rôle en message affichable', async () => {
    sessionComplete();

    const promesse = api().auditEntries();
    controller()
      .expectOne((candidat) => chemin(candidat.url) === '/audit')
      .flush(
        { detail: 'Accès réservé à l’administrateur.' },
        { status: 403, statusText: 'Forbidden' },
      );

    await expect(promesse).rejects.toMatchObject({
      userMessage: 'Accès réservé à l’administrateur.',
      status: 403,
    });
  });

  it('ne divulgue jamais de détail technique', async () => {
    sessionComplete();

    const promesse = api().kpis();
    controller()
      .expectOne((candidat) => chemin(candidat.url) === '/rh/kpi')
      .flush(
        { traceback: 'Traceback (most recent call last): ...' },
        { status: 500, statusText: 'Error' },
      );

    await expect(promesse).rejects.toMatchObject({
      userMessage: 'Le service n’a pas pu traiter la demande. Réessayez dans un instant.',
      status: 500,
    });
  });

  it('ferme la session sans faire échouer la déconnexion locale', async () => {
    sessionComplete();

    const promesse = api().logout('refresh-1');
    controller()
      .expectOne((candidat) => chemin(candidat.url) === '/auth/logout')
      .flush(null, { status: 500, statusText: 'Error' });

    await expect(promesse).resolves.toBeUndefined();
  });

  it('renouvelle la session et rejoue le dépôt du CV après un refus d’accès', async () => {
    // Le dépôt du CV est le seul appel en formulairemultipart : il doit
    // suivre le même chemin que les autres, sinon il échoue en 401 au
    // bout de quelques minutes d'inactivité.
    sessionComplete();
    const fichier = new File(['contenu du cv'], 'CV.pdf', { type: 'application/pdf' });

    const promesse = api().uploadCv(fichier);

    const premiere = controller().expectOne((candidat) => chemin(candidat.url) === '/profil/cv');
    expect(premiere.request.body).toBeInstanceOf(FormData);
    premiere.flush({ detail: 'Session expirée.' }, { status: 401, statusText: 'Unauthorized' });

    await tick();

    const renouvellement = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/auth/refresh',
    );
    renouvellement.flush({
      access_token: 'access-2',
      refresh_token: 'refresh-2',
      token_type: 'bearer',
      expires_in: 900,
    });

    await tick();

    const rejeu = controller().expectOne((candidat) => chemin(candidat.url) === '/profil/cv');
    expect(rejeu.request.headers.get('Authorization')).toBe('Bearer access-2');
    // Le fichier est renvoyé tel quel : le serveur en fait foi.
    expect((rejeu.request.body as FormData).get('fichier')).toBeInstanceOf(File);
    rejeu.flush({ employee_id: 'emp-1' });

    await promesse;
    expect(jetons().accessToken()).toBe('access-2');
  });

  it('expose les routes du collecteur ActivityWatch', async () => {
    sessionComplete();

    const statut = api().collectorStatus();
    controller()
      .expectOne((candidat) => chemin(candidat.url) === '/collecte/collecteur')
      .flush({
        active: false,
        available: true,
        consent: true,
        started_at: null,
        stopped_at: null,
        last_attempt_at: null,
        last_sync_at: null,
        last_error: null,
        device_id: 'activitywatch-emp-1',
      });
    await expect(statut).resolves.toMatchObject({ available: true, active: false });

    const demarrage = api().startCollector();
    const requeteDemarrage = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/collecte/collecteur/demarrer',
    );
    expect(requeteDemarrage.request.method).toBe('POST');
    requeteDemarrage.flush({
      active: true,
      available: true,
      consent: true,
      started_at: '2026-12-22T10:00:00Z',
      stopped_at: null,
      last_attempt_at: null,
      last_sync_at: null,
      last_error: null,
      device_id: 'activitywatch-emp-1',
    });
    await expect(demarrage).resolves.toMatchObject({ active: true });

    const arret = api().stopCollector();
    const requeteArret = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/collecte/collecteur/arreter',
    );
    expect(requeteArret.request.method).toBe('POST');
    requeteArret.flush({
      active: false,
      available: true,
      consent: true,
      started_at: '2026-12-22T10:00:00Z',
      stopped_at: '2026-12-22T10:05:00Z',
      last_attempt_at: null,
      last_sync_at: null,
      last_error: null,
      device_id: 'activitywatch-emp-1',
    });
    await expect(arret).resolves.toMatchObject({ active: false });

    const synchronisation = api().syncCollector();
    const requeteSync = controller().expectOne(
      (candidat) => chemin(candidat.url) === '/collecte/collecteur/synchroniser',
    );
    expect(requeteSync.request.method).toBe('POST');
    requeteSync.flush({
      active: true,
      available: true,
      consent: true,
      started_at: '2026-12-22T10:00:00Z',
      stopped_at: null,
      last_attempt_at: '2026-12-22T10:06:00Z',
      last_sync_at: '2026-12-22T10:06:00Z',
      last_error: null,
      device_id: 'activitywatch-emp-1',
      received: 0,
      accepted: 0,
      duplicates: 0,
      rejected: 0,
      run_id: null,
      message: 'Aucun nouvel événement à ingérer.',
    });
    await expect(synchronisation).resolves.toMatchObject({
      message: 'Aucun nouvel événement à ingérer.',
    });
  });
});
