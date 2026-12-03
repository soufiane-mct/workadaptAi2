import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { vi } from 'vitest';
import { AuthService } from '../../core/auth/auth.service';
import { PendingAccount } from './pending-account';

/**
 * Écran d'attente de la validation administrative.
 *
 * Le compte existe et la session est ouverte, mais le rôle demandé reste
 * « en attente » : l'écran doit le dire sans laisser croire qu'un espace
 * métier est ouvert.
 */
describe('Écran de compte en attente', () => {
  let auth: AuthService;
  let router: Router;
  let fixture: ComponentFixture<PendingAccount>;
  let component: PendingAccount;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    auth = TestBed.inject(AuthService);
    router = TestBed.inject(Router);
    vi.spyOn(router, 'navigate').mockResolvedValue(true);

    fixture = TestBed.createComponent(PendingAccount);
    component = fixture.componentInstance;
  });

  afterEach(() => localStorage.clear());

  function inscrireEnAttente(role: 'EMPLOYEE' | 'RH' = 'RH'): string {
    return auth.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role,
    }).id;
  }

  it('annonce que le compte attend une validation', () => {
    inscrireEnAttente();
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('h1')?.textContent).toContain('attend une validation');
    expect(element.textContent).toContain('En attente');
  });

  it('rappelle le rôle demandé', () => {
    inscrireEnAttente('RH');
    fixture.detectChanges();

    expect(component.roleLabel()).toBe('Ressources humaines');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Ressources humaines');
  });

  it('n’annonce aucun accès métier', () => {
    inscrireEnAttente();
    fixture.detectChanges();

    const texte = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(texte).toContain('aucun espace de travail n’est accessible');
    expect(texte).not.toContain('Vos écarts');
  });

  it('permet de se déconnecter', async () => {
    inscrireEnAttente();

    await component.logout();

    expect(auth.isAuthenticated()).toBe(false);
    expect(router.navigate).toHaveBeenCalledWith(['/connexion']);
  });
});
