import { TestBed } from '@angular/core/testing';
import { ServerTokenStore } from './server-token.store';

const STORAGE_KEY = 'workadapt.server.tokens';

/**
 * Conservation des jetons serveur.
 *
 * Le jeton de rafraîchissement permet de rouvrir la session après un
 * rechargement ; il est donc conservé, mais remplacé à chaque rotation.
 */
describe('Conservation des jetons serveur', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [{ provide: ServerTokenStore, useClass: ServerTokenStore }],
    });
  });

  afterEach(() => localStorage.clear());

  function store(): ServerTokenStore {
    return TestBed.inject(ServerTokenStore);
  }

  it('conserve un couple de jetons et le relit', () => {
    store().save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    expect(store().accessToken()).toBe('access-1');
    expect(store().refreshToken()).toBe('refresh-1');
    expect(store().hasSession()).toBe(true);
  });

  it('relit les jetons conservés par une session précédente', () => {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ accessToken: 'access-2', refreshToken: 'refresh-2' }),
    );
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [{ provide: ServerTokenStore, useClass: ServerTokenStore }],
    });

    const relu = store();

    expect(relu.accessToken()).toBe('access-2');
    expect(relu.refreshToken()).toBe('refresh-2');
  });

  it('remplace les jetons lors d’une rotation', () => {
    const jetons = store();
    jetons.save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });
    jetons.setAccessToken('access-3');

    expect(jetons.accessToken()).toBe('access-3');
    expect(jetons.refreshToken()).toBe('refresh-1');
  });

  it('oublie tout à la fermeture', () => {
    const jetons = store();
    jetons.save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    jetons.clear();

    expect(jetons.accessToken()).toBeNull();
    expect(jetons.refreshToken()).toBeNull();
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('ignore un stockage illisible', () => {
    localStorage.setItem(STORAGE_KEY, 'pas-du-json');
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [{ provide: ServerTokenStore, useClass: ServerTokenStore }],
    });

    const relu = store();

    expect(relu.hasSession()).toBe(false);
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('ne détient aucun jeton quand la session repose sur un cookie', () => {
    store().save({
      access_token: '',
      refresh_token: '',
      token_type: 'bearer',
      expires_in: 900,
      mode: 'cookie',
    });

    expect(store().accessToken()).toBeNull();
    expect(store().refreshToken()).toBeNull();
    expect(store().isCookieSession()).toBe(true);
    expect(store().hasSession()).toBe(true);
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('efface les jetons conservés quand la session bascule en cookie', () => {
    const jetons = store();
    jetons.save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });

    jetons.save({
      access_token: '',
      refresh_token: '',
      token_type: 'bearer',
      expires_in: 900,
      mode: 'cookie',
    });

    expect(jetons.accessToken()).toBeNull();
    expect(jetons.refreshToken()).toBeNull();
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });
});
