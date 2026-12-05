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

  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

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
    vi.spyOn(window, 'confirm').mockReturnValue(true);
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

  it('exige une confirmation avant de refuser : un refus annulé ne désactive rien', async () => {
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const id = inscrire('nora.martin@exemple.test');
    const compte = component.accounts().find((account) => account.id === id)!;
    component.openRefusal(compte);
    component.refusalReason.set('Le service demandé n’existe pas dans cette équipe.');

    await component.refuse(compte);

    expect(confirmSpy).toHaveBeenCalledOnce();
    expect(component.message()).toContain('annulé');
    // Le compte reste en attente : rien n'a été refusé.
    expect(component.pending().total).toBe(1);
    expect(auth.registeredAccounts()[0].roleRejectionReason).toBeUndefined();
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
 * Le panneau d'approbation est le point d'entrée de la décision.
 *
 * Les actions doivent être là où l'administrateur regarde : le bandeau des
 * inscriptions en attente. Un compte refusé ne doit jamais ressembler à un
 * compte en attente, et ne doit plus proposer de décision.
 */
describe('Espace administrateur : panneau d’approbation', () => {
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

  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  function inscrire(email: string): void {
    auth.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email,
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });
    fixture.detectChanges();
  }

  it('présente les détails de chaque inscription en attente', () => {
    inscrire('nora.martin@exemple.test');

    const element = fixture.nativeElement as HTMLElement;
    const texte = element.textContent ?? '';

    expect(texte).toContain('inscription(s) attendent une validation');
    expect(texte).toContain('nora.martin@exemple.test');
    expect(texte).toContain('Analyste');
    expect(texte).toContain('Opérations');
    expect(texte).toContain('Rôle demandé');
    expect(texte).toContain('Statut');
  });

  it('propose les actions de décision dans le panneau', () => {
    inscrire('nora.martin@exemple.test');

    const element = fixture.nativeElement as HTMLElement;
    const boutons = Array.from(element.querySelectorAll('button')).map(
      (bouton) => bouton.textContent?.trim(),
    );

    expect(boutons).toContain('Valider');
    expect(boutons).toContain('Refuser');
  });

  it('valide un compte depuis le panneau et met la file à jour', async () => {
    inscrire('nora.martin@exemple.test');
    const compte = component.pending().accounts[0];

    await component.validate(compte);
    fixture.detectChanges();

    expect(component.pending().total).toBe(0);
    expect(component.message()).toContain('est validé');
    expect(auth.registeredAccounts()[0].roleValidated).toBe(true);
  });

  it('affiche un compte refusé comme refusé, avec son motif', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    inscrire('nora.martin@exemple.test');
    const compte = component.pending().accounts[0];
    component.openRefusal(compte);
    component.refusalReason.set('Le service demandé n’existe pas dans cette équipe.');
    fixture.detectChanges();

    return component.refuse(compte).then(() => {
      fixture.detectChanges();
      const refuse = component
        .accounts()
        .find((account) => account.email === 'nora.martin@exemple.test')!;
      const element = fixture.nativeElement as HTMLElement;
      expect(element.textContent).toContain('Refusé');
      expect(element.textContent).toContain('Le service demandé n’existe pas dans cette équipe.');
      expect(component.statusOf(refuse)).toBe('REFUSED');
    });
  });

  it('ne propose plus de décision sur un compte refusé', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    inscrire('nora.martin@exemple.test');
    const compte = component.pending().accounts[0];
    component.openRefusal(compte);
    component.refusalReason.set('Le service demandé n’existe pas dans cette équipe.');

    return component.refuse(compte).then(() => {
      fixture.detectChanges();
      // Le compte refusé est hors de la file : le panneau ne peut plus le
      // valider, et l'annuaire affiche son statut « Refusé ».
      expect(component.pending().total).toBe(0);
      const refuse = component
        .accounts()
        .find((account) => account.email === 'nora.martin@exemple.test')!;
      expect(component.statusOf(refuse)).toBe('REFUSED');
      expect(component.statusLabel('REFUSED')).toBe('Refusé');
    });
  });
});

/**
 * Limites techniques : la page doit décrire le mode réel.
 *
 * En démonstration, la persistance est celle du navigateur et les exports
 * sont simulés. En mode serveur, ce serait faux : la page ne doit pas
 * annoncer une persistance navigateur quand PostgreSQL fait foi.
 */
describe('Espace administrateur : limites techniques', () => {
  let fixture: ComponentFixture<AdminPage>;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    fixture = TestBed.createComponent(AdminPage);
    fixture.detectChanges();
  });

  afterEach(() => localStorage.clear());

  it('décrit la persistance du navigateur en mode démonstration', () => {
    const texte = (fixture.nativeElement as HTMLElement).textContent ?? '';

    expect(texte).toContain('Simulée dans le navigateur');
    expect(texte).toContain('CSV / PDF simulés');
    expect(texte).not.toContain('PostgreSQL, côté serveur');
  });
});

/**
 * Affectation de l'encadrant direct.
 *
 * Un collaborateur a au plus un encadrant direct, et ce rattachement est une
 * décision administrative : l'administrateur la prend, le serveur l'applique.
 */describe('Espace administrateur : encadrant direct', () => {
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
