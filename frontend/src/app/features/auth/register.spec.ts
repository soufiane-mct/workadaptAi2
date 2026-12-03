import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { vi } from 'vitest';
import { AuthService } from '../../core/auth/auth.service';
import { Role } from '../../core/models';
import { Register } from './register';

/**
 * Page d'inscription dédiée.
 *
 * L'identité et le rôle sont saisis avant l'onboarding. Aucun compte ne doit
 * être créé tant que le formulaire est incomplet, et le rôle choisi doit être
 * celui réellement enregistré — en attente de validation.
 */
describe('Page d’inscription', () => {
  let auth: AuthService;
  let router: Router;
  let fixture: ComponentFixture<Register>;
  let component: Register;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    auth = TestBed.inject(AuthService);
    router = TestBed.inject(Router);
    vi.spyOn(router, 'navigate').mockResolvedValue(true);

    fixture = TestBed.createComponent(Register);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => localStorage.clear());

  function fillValidForm(role: Role): void {
    component.firstName.set('Nora');
    component.lastName.set('Martin');
    component.email.set('nora.martin@exemple.test');
    component.jobTitle.set('Analyste');
    component.department.set('Opérations');
    component.select(role);
    component.accepted.set(true);
  }

  it('propose les quatre rôles et affiche leur description', () => {
    expect(component.roles).toEqual(['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN']);

    const element = fixture.nativeElement as HTMLElement;
    const options = Array.from(element.querySelectorAll('.role'));
    expect(options).toHaveLength(4);
    for (const role of component.roles) {
      expect(options.some((option) => option.textContent?.includes(component.labels[role]))).toBe(
        true,
      );
    }
  });

  it('ne demande aucun mot de passe en mode démonstration', () => {
    const element = fixture.nativeElement as HTMLElement;

    expect(element.querySelector('input[type="password"]')).toBeNull();
    expect(element.querySelector('.demo-note')?.textContent).toContain(
      'Aucun mot de passe n’est demandé',
    );
  });

  it('change le rôle sélectionné', () => {
    component.select('RH');

    expect(component.selectedRole()).toBe('RH');
  });

  it('refuse un formulaire incomplet sans créer de compte', () => {
    component.submit(new Event('submit'));

    expect(component.errors().firstName).toBeDefined();
    expect(component.errors().lastName).toBeDefined();
    expect(component.errors().email).toBeDefined();
    expect(component.errors().jobTitle).toBeDefined();
    expect(component.errors().accept).toBeDefined();
    expect(auth.registeredAccounts()).toEqual([]);
    expect(auth.isAuthenticated()).toBe(false);
    expect(router.navigate).not.toHaveBeenCalled();
  });

  it('valide le format de l’adresse professionnelle', () => {
    fillValidForm('EMPLOYEE');
    component.email.set('adresse-invalide');
    component.submit(new Event('submit'));

    expect(component.errors().email).toContain('adresse professionnelle valide');
    expect(auth.registeredAccounts()).toEqual([]);
  });

  for (const role of ['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'] as Role[]) {
    it(`crée un compte ${role} en attente de validation`, () => {
      fillValidForm(role);
      component.submit(new Event('submit'));

      expect(component.serverError()).toBe('');
      expect(auth.user()?.role).toBe(role);
      expect(auth.registeredAccounts().map((account) => account.role)).toEqual([role]);
      // Le rôle demandé attend une validation : aucun espace métier n'est ouvert.
      expect(auth.pending()).toBe(true);
      expect(router.navigate).toHaveBeenCalledWith(['/compte-en-attente']);
    });
  }

  it('signale une adresse déjà utilisée sans remplacer la session', () => {
    fillValidForm('EMPLOYEE');
    component.submit(new Event('submit'));
    const firstAccountId = auth.user()?.id;

    fixture = TestBed.createComponent(Register);
    component = fixture.componentInstance;
    fixture.detectChanges();
    fillValidForm('EMPLOYEE');
    component.submit(new Event('submit'));

    expect(component.serverError()).toBe(
      'Un compte utilise déjà cette adresse professionnelle.',
    );
    expect(auth.user()?.id).toBe(firstAccountId);
  });
});
