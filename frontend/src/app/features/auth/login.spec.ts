import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, provideRouter } from '@angular/router';
import { AuthService } from '../../core/auth/auth.service';
import { Login } from './login';

/**
 * Connexion : la redirection suit le rôle connecté.
 *
 * L'administrateur doit rejoindre son espace système, les ressources
 * humaines leur pilotage, le collaborateur et l'encadrant leur tableau de
 * bord. Une destination demandée explicitement reste prioritaire : les
 * gardes de route décident alors si elle est ouverte au rôle.
 */
describe('Connexion : redirection par rôle', () => {
  let auth: AuthService;
  let router: Router;
  let fixture: ComponentFixture<Login>;
  let component: Login;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: new Map() } } },
      ],
    });
    auth = TestBed.inject(AuthService);
    router = TestBed.inject(Router);

    fixture = TestBed.createComponent(Login);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => localStorage.clear());

  /** Connexion de démonstration et destination effectivement demandée. */
  async function connecter(role: 'EMPLOYEE' | 'MANAGER' | 'RH' | 'ADMIN'): Promise<string> {
    const destinations: string[] = [];
    const spy = vi.spyOn(router, 'navigateByUrl').mockImplementation((url) => {
      destinations.push(String(url));
      return Promise.resolve(true);
    });

    component.select(role);
    await component.submit(new Event('submit'));

    spy.mockRestore();
    return destinations[0] ?? '';
  }

  it('envoie le collaborateur vers son tableau de bord', async () => {
    expect(await connecter('EMPLOYEE')).toBe('/app/tableau-de-bord');
  });

  it('envoie l’encadrant vers son tableau de bord', async () => {
    expect(await connecter('MANAGER')).toBe('/app/tableau-de-bord');
  });

  it('envoie les ressources humaines vers leur pilotage', async () => {
    expect(await connecter('RH')).toBe('/app/rh');
  });

  it('envoie l’administrateur vers son espace système', async () => {
    expect(await connecter('ADMIN')).toBe('/app/admin');
  });

  it('respecte une destination demandée explicitement', async () => {
    const destinations: string[] = [];
    const spy = vi.spyOn(router, 'navigateByUrl').mockImplementation((url) => {
      destinations.push(String(url));
      return Promise.resolve(true);
    });

    // La connexion demande explicitement une page : elle reste prioritaire.
    (component as unknown as { route: { snapshot: { queryParamMap: Map<string, string> } } }).route
      .snapshot.queryParamMap = new Map([['redirect', '/app/notifications']]);

    component.select('ADMIN');
    await component.submit(new Event('submit'));

    spy.mockRestore();
    expect(destinations[0]).toBe('/app/notifications');
  });

  it('envoie un compte en attente vers l’écran d’attente', async () => {
    const destinations: string[] = [];
    const spy = vi.spyOn(router, 'navigate').mockImplementation((commands: unknown) => {
      destinations.push(String(commands));
      return Promise.resolve(true);
    });

    auth.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    component.openRegisteredAccount(
      auth.registeredAccounts()[0].id,
    );

    spy.mockRestore();
    expect(destinations[0]).toContain('compte-en-attente');
  });
});
