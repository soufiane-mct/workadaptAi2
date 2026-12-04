import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { AuthService } from '../../core/auth/auth.service';
import { AdminPage } from './admin';

/**
 * Espace administrateur : approbation des inscriptions.
 *
 * L'administrateur voit la file des comptes en attente, valide un rôle ou
 * refuse une inscription avec un motif. Le serveur reste l'autorité : la
 * page ne calcule ni l'effectif, ni le statut d'un compte.
 */
describe('Espace administrateur : approbation des inscriptions', () => {
  let auth: AuthService;
  let fixture: ComponentFixture<AdminPage>;
  let component: AdminPage;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    auth = TestBed.inject(AuthService);

    fixture = TestBed.createComponent(AdminPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => localStorage.clear());

  function inscrire(email: string): string {
    return auth.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email,
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    }).id;
  }

  it('affiche l’effectif de la file d’attente', () => {
    inscrire('nora.martin@exemple.test');

    expect(component.pending().total).toBe(1);
    expect(component.pending().accounts[0].email).toBe('nora.martin@exemple.test');
  });

  it('valide le rôle demandé d’un compte', async () => {
    const id = inscrire('nora.martin@exemple.test');

    await component.validate(component.accounts().find((account) => account.id === id)!);

    expect(component.pending().total).toBe(0);
    expect(component.message()).toContain('est validé');
    expect(auth.registeredAccounts()[0].roleValidated).toBe(true);
  });

  it('refuse un rôle sans motif exploitable', async () => {
    const id = inscrire('nora.martin@exemple.test');
    component.openRefusal(component.accounts().find((account) => account.id === id)!);
    component.refusalReason.set('non');

    await component.refuse(component.accounts().find((account) => account.id === id)!);

    expect(component.error()).toContain('au moins 5 caractères');
    expect(auth.registeredAccounts()[0].roleRejectionReason).toBeUndefined();
  });

  it('refuse un rôle avec son motif', async () => {
    const id = inscrire('nora.martin@exemple.test');
    component.openRefusal(component.accounts().find((account) => account.id === id)!);
    component.refusalReason.set('Le service demandé n’existe pas dans cette équipe.');

    await component.refuse(component.accounts().find((account) => account.id === id)!);

    expect(auth.registeredAccounts()[0].roleRejectionReason).toBe(
      'Le service demandé n’existe pas dans cette équipe.',
    );
    expect(component.message()).toContain('a été refusé');
    expect(component.refusalFor()).toBeNull();
  });

  it('affiche le statut de chaque compte', () => {
    const id = inscrire('nora.martin@exemple.test');
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('En attente');
    expect(element.textContent).toContain('Validé');

    auth.validateAccount(id);
    fixture.detectChanges();

    expect(element.textContent).toContain('Validé');
  });
});

/**
 * Affectation de l'encadrant direct.
 *
 * Un collaborateur a au plus un encadrant direct, et ce rattachement est une
 * décision administrative : l'administrateur la prend, le serveur l'applique.
 */
describe('Espace administrateur : encadrant direct', () => {
  let fixture: ComponentFixture<AdminPage>;
  let component: AdminPage;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });

    fixture = TestBed.createComponent(AdminPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => localStorage.clear());

  function collaborateur(id = 'usr-0001') {
    return component.accounts().find((account) => account.id === id)!;
  }

  it('propose les comptes encadrants validés', () => {
    const encadrants = component.managers();

    expect(encadrants.map((manager) => manager.id)).toEqual(['usr-0002', 'usr-0005']);
  });

  it('rattache le collaborateur à l’encadrant choisi', async () => {
    const compte = collaborateur();
    component.chooseManager(compte, 'usr-0005');

    await component.assignManager(compte);

    expect(collaborateur().managerId).toBe('usr-0005');
    expect(component.message()).toContain('Bruno Lacombe');
  });

  it('retire l’encadrant : le collaborateur n’appartient plus à aucune équipe', async () => {
    const compte = collaborateur();
    expect(compte.managerId).toBe('usr-0002');

    await component.removeManager(compte);

    expect(collaborateur().managerId).toBeUndefined();
    expect(component.message()).toContain('n’a plus d’encadrant direct');
  });
});
