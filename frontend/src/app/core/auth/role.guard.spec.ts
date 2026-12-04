import { TestBed } from '@angular/core/testing';
import {
  ActivatedRouteSnapshot,
  Router,
  RouterStateSnapshot,
  UrlTree,
  provideRouter,
} from '@angular/router';
import { AuthService } from './auth.service';
import { authGuard } from './auth.guard';
import { pendingAccountGuard } from './pending-account.guard';
import { roleGuard, roleHomeGuard } from './role.guard';

const route = {} as ActivatedRouteSnapshot;
const state = { url: '/app/validations' } as RouterStateSnapshot;

describe('Gardes de route', () => {
  let auth: AuthService;
  let router: Router;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    auth = TestBed.inject(AuthService);
    router = TestBed.inject(Router);
  });

  afterEach(() => localStorage.clear());

  /**
   * Sérialise une redirection pour la comparer sans dépendre du type concret.
   *
   * Les gardes peuvent être asynchrones : en mode serveur, la session est
   * restaurée avant la décision.
   */
  async function redirectTo(result: unknown): Promise<string> {
    const attendu = await result;
    return attendu === true ? 'AUTORISÉ' : router.serializeUrl(attendu as UrlTree);
  }

  describe('authGuard', () => {
    it('laisse passer un utilisateur authentifié', async () => {
      auth.login('EMPLOYEE');

      const result = await TestBed.runInInjectionContext(() => authGuard(route, state));
      expect(result).toBe(true);
    });

    it('redirige vers la connexion en conservant l’URL demandée', async () => {
      const result = await TestBed.runInInjectionContext(() => authGuard(route, state));

      expect(await redirectTo(result)).toBe('/connexion?redirect=%2Fapp%2Fvalidations');
    });
  });

  describe('roleGuard', () => {
    it('redirige vers la connexion sans session', async () => {
      const result = TestBed.runInInjectionContext(() =>
        roleGuard(['MANAGER'])(route, state),
      );

      expect(await redirectTo(result)).toBe('/connexion');
    });

    it('refuse un rôle non autorisé via la page d’accès refusé', async () => {
      auth.login('EMPLOYEE');

      const result = TestBed.runInInjectionContext(() =>
        roleGuard(['MANAGER', 'ADMIN'])(route, state),
      );

      expect(await redirectTo(result)).toBe('/app/acces-refuse');
    });

    it('autorise un rôle présent dans la liste', () => {
      auth.login('MANAGER');

      const result = TestBed.runInInjectionContext(() =>
        roleGuard(['MANAGER', 'ADMIN'])(route, state),
      );

      expect(result).toBe(true);
    });
  });

  describe('roleHomeGuard', () => {
    it('laisse le collaborateur et l’encadrant sur leur tableau de bord', async () => {
      for (const role of ['EMPLOYEE', 'MANAGER'] as const) {
        auth.login(role);

        const result = TestBed.runInInjectionContext(() => roleHomeGuard(route, state));

        expect(result).toBe(true);
      }
    });

    it('conduit l’administrateur vers son espace système', async () => {
      auth.login('ADMIN');

      const result = TestBed.runInInjectionContext(() => roleHomeGuard(route, state));

      expect(await redirectTo(result)).toBe('/app/admin');
    });

    it('conduit les ressources humaines vers leur pilotage', async () => {
      auth.login('RH');

      const result = TestBed.runInInjectionContext(() => roleHomeGuard(route, state));

      expect(await redirectTo(result)).toBe('/app/rh');
    });

    it('renvoie vers la connexion sans session', async () => {
      const result = TestBed.runInInjectionContext(() => roleHomeGuard(route, state));

      expect(await redirectTo(result)).toBe('/connexion');
    });

    it('renvoie un compte en attente vers l’écran d’attente', async () => {
      auth.register({
        firstName: 'Nora',
        lastName: 'Martin',
        email: 'nora.martin@exemple.test',
        jobTitle: 'Analyste',
        department: 'Opérations',
        role: 'EMPLOYEE',
      });

      const result = TestBed.runInInjectionContext(() => roleHomeGuard(route, state));

      expect(await redirectTo(result)).toBe('/compte-en-attente');
    });
  });

  describe('compte en attente de validation', () => {
    function inscrireEnAttente(): string {
      return auth.register({
        firstName: 'Nora',
        lastName: 'Martin',
        email: 'nora.martin@exemple.test',
        jobTitle: 'Analyste',
        department: 'Opérations',
        role: 'EMPLOYEE',
      }).id;
    }

    it('renvoie un compte en attente vers l’écran d’attente', async () => {
      inscrireEnAttente();

      const result = await TestBed.runInInjectionContext(() => authGuard(route, state));

      expect(await redirectTo(result)).toBe('/compte-en-attente');
    });

    it('ferme les espaces métier à un compte en attente', async () => {
      inscrireEnAttente();

      const result = TestBed.runInInjectionContext(() => roleGuard(['EMPLOYEE'])(route, state));

      expect(await redirectTo(result)).toBe('/compte-en-attente');
    });

    it('laisse l’écran d’attente au compte concerné', async () => {
      inscrireEnAttente();

      const result = await TestBed.runInInjectionContext(() => pendingAccountGuard(route, state));

      expect(result).toBe(true);
    });

    it('renvoie un compte déjà validé vers son espace', async () => {
      const id = inscrireEnAttente();
      auth.validateAccount(id);

      const result = await TestBed.runInInjectionContext(() => pendingAccountGuard(route, state));

      expect(await redirectTo(result)).toBe('/app/tableau-de-bord');
    });
  });
});
