import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, provideRouter } from '@angular/router';
import { AuthService } from '../../core/auth/auth.service';
import { User } from '../../core/models';
import { Login } from './login';

/**
 * Connexion : le défi de double authentification.
 *
 * Quand le serveur demande un second facteur, la session **n'est pas
 * ouverte** : l'écran passe à la demande du code, et ne navigue qu'après
 * l'acceptation du code par le serveur.
 */
describe('Connexion : second facteur', () => {
  let fixture: ComponentFixture<Login>;
  let component: Login;
  let router: Router;
  let destinations: string[];
  let loginWithPassword: ReturnType<typeof vi.fn>;
  let verifyMfaCode: ReturnType<typeof vi.fn>;

  const compte: User = {
    id: 'usr-1',
    name: 'Nora Martin',
    email: 'nora.martin@exemple.fr',
    role: 'ADMIN',
    initials: 'NM',
    jobTitle: 'Administratrice',
    department: 'Opérations',
  };

  beforeEach(() => {
    destinations = [];
    loginWithPassword = vi.fn();
    verifyMfaCode = vi.fn().mockResolvedValue(compte);

    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: new Map() } } },
        {
          provide: AuthService,
          useValue: {
            serverMode: true,
            registeredAccounts: () => [],
            login: vi.fn(),
            loginById: vi.fn(),
            loginWithPassword,
            verifyMfaCode,
            pending: () => false,
            role: () => 'ADMIN',
          },
        },
      ],
    });
    router = TestBed.inject(Router);
    vi.spyOn(router, 'navigateByUrl').mockImplementation((url) => {
      destinations.push(String(url));
      return Promise.resolve(true);
    });

    fixture = TestBed.createComponent(Login);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('demande un code quand le serveur exige un second facteur', async () => {
    loginWithPassword.mockResolvedValue({ kind: 'mfa', challenge: 'defi-1' });

    component.setEmail('nora.martin@exemple.fr');
    component.setPassword('motdepasse1');
    await component.submit(new Event('submit'));

    expect(component.mfaStep()).toBe(true);
    expect(component.challenge()).toBe('defi-1');
    // Aucune navigation : la session n'existe pas encore.
    expect(destinations).toEqual([]);
    expect(verifyMfaCode).not.toHaveBeenCalled();
  });

  it('refuse un code trop court', async () => {
    loginWithPassword.mockResolvedValue({ kind: 'mfa', challenge: 'defi-1' });
    component.setEmail('nora.martin@exemple.fr');
    component.setPassword('motdepasse1');
    await component.submit(new Event('submit'));

    component.setCode('12');
    await component.submit(new Event('submit'));

    expect(verifyMfaCode).not.toHaveBeenCalled();
    expect(component.error()).toContain('six chiffres');
  });

  it('ouvre la session après un code accepté', async () => {
    loginWithPassword.mockResolvedValue({ kind: 'mfa', challenge: 'defi-1' });
    component.setEmail('nora.martin@exemple.fr');
    component.setPassword('motdepasse1');
    await component.submit(new Event('submit'));

    component.setCode('123456');
    await component.submit(new Event('submit'));

    expect(verifyMfaCode).toHaveBeenCalledWith('defi-1', '123456');
    expect(destinations[0]).toBe('/app/admin');
    expect(component.mfaStep()).toBe(false);
  });

  it('ne conserve que les chiffres du code', async () => {
    component.setCode('12a 34-56');
    expect(component.code()).toBe('123456');
  });

  it('affiche l’erreur du serveur quand le code est refusé', async () => {
    loginWithPassword.mockResolvedValue({ kind: 'mfa', challenge: 'defi-1' });
    component.setEmail('nora.martin@exemple.fr');
    component.setPassword('motdepasse1');
    await component.submit(new Event('submit'));

    verifyMfaCode.mockRejectedValue(new Error('Code incorrect.'));
    component.setCode('123456');
    await component.submit(new Event('submit'));

    expect(component.error()).not.toBe('');
    expect(destinations).toEqual([]);
  });

  it('revient à la demande du mot de passe quand le code est abandonné', async () => {
    loginWithPassword.mockResolvedValue({ kind: 'mfa', challenge: 'defi-1' });
    component.setEmail('nora.martin@exemple.fr');
    component.setPassword('motdepasse1');
    await component.submit(new Event('submit'));

    component.cancelMfa();

    expect(component.mfaStep()).toBe(false);
    expect(component.challenge()).toBeNull();
    expect(component.code()).toBe('');
  });
});
