import { TestBed } from '@angular/core/testing';
import { AuthService } from './auth.service';
import { DEMO_ACCOUNTS } from '../data/mock-data';
import { Role } from '../models';

const STORAGE_KEY = 'workadapt.session';
const ACCOUNTS_KEY = 'workadapt.accounts';
const GRANTS_KEY = 'workadapt.account-roles';

describe('AuthService', () => {
  let service: AuthService;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({});
    service = TestBed.inject(AuthService);
  });

  afterEach(() => localStorage.clear());

  it('démarre sans utilisateur quand le stockage est vide', () => {
    expect(service.isAuthenticated()).toBe(false);
    expect(service.user()).toBeNull();
    expect(service.role()).toBeNull();
  });

  it('connecte un compte de démonstration et persiste la session', () => {
    const user = service.login('MANAGER');

    expect(user.role).toBe('MANAGER');
    expect(service.isAuthenticated()).toBe(true);
    expect(service.role()).toBe('MANAGER');
    expect(localStorage.getItem(STORAGE_KEY)).toContain(user.id);
  });

  it('restaure la session au rechargement à partir de l’identifiant', () => {
    service.login('RH');

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.role()).toBe('RH');
  });

  it('ignore un identifiant inconnu présent dans le stockage', () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ id: 'compte-forge' }));

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.isAuthenticated()).toBe(false);
  });

  it('ignore un contenu de stockage invalide', () => {
    localStorage.setItem(STORAGE_KEY, '{pas-du-json');

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.isAuthenticated()).toBe(false);
  });

  it('déconnecte et nettoie le stockage', () => {
    service.login('EMPLOYEE');
    service.logout();

    expect(service.isAuthenticated()).toBe(false);
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('refuse une adresse professionnelle déjà utilisée', () => {
    service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    expect(() =>
      service.register({
        firstName: 'Autre',
        lastName: 'Collaboratrice',
        email: ' NORA.MARTIN@EXEMPLE.TEST ',
        jobTitle: 'Chargée de mission',
        department: 'Opérations',
        role: 'EMPLOYEE',
      }),
    ).toThrowError('Un compte utilise déjà cette adresse professionnelle.');
  });

  it('conserve et rouvre un compte créé sur le navigateur', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.registeredAccounts().map((account) => account.id)).toContain(registered.id);
    expect(restored.loginById(registered.id)?.employeeId).toBe(registered.employeeId);
  });

  it('conserve le rôle choisi à l’inscription', () => {
    for (const role of ['MANAGER', 'RH', 'ADMIN'] as Role[]) {
      const registered = service.register({
        firstName: 'Camille',
        lastName: role,
        email: `camille.${role.toLowerCase()}@exemple.test`,
        jobTitle: 'Responsable',
        department: 'Direction',
        role,
      });

      expect(registered.role).toBe(role);
      expect(service.role()).toBe(role);
      expect(registered.employeeId).toBe(`emp-${registered.id}`);
    }
  });

  it('laisse le compte inscrit en attente de validation', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    expect(registered.roleValidated).toBe(false);
    expect(registered.roleSource).toBe('SELF');
    expect(service.pending()).toBe(true);
    expect(service.pendingAccounts().total).toBe(1);
  });

  it('valide le rôle d’un compte inscrit', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    service.validateAccount(registered.id);

    expect(service.pending()).toBe(false);
    expect(service.pendingAccounts().total).toBe(0);
    expect(service.registeredAccounts()[0].roleValidated).toBe(true);
    expect(service.registeredAccounts()[0].roleSource).toBe('ADMIN');
  });

  it('conserve le motif d’un refus et refuse la réouverture du compte', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    service.refuseAccount(registered.id, 'Le service demandé n’existe pas dans cette équipe.');

    expect(service.registeredAccounts()[0].roleRejectionReason).toBe(
      'Le service demandé n’existe pas dans cette équipe.',
    );
    expect(() => service.loginById(registered.id)).toThrowError(
      'Le service demandé n’existe pas dans cette équipe.',
    );
  });

  it('conserve la validation d’un compte après rechargement', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });
    service.validateAccount(registered.id);

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.registeredAccounts()[0].roleValidated).toBe(true);
    expect(restored.pending()).toBe(false);
  });

  it('refuse un rôle d’inscription inconnu', () => {
    expect(() =>
      service.register({
        firstName: 'Nora',
        lastName: 'Martin',
        email: 'nora.martin@exemple.test',
        jobTitle: 'Analyste',
        department: 'Opérations',
        role: 'SUPER_ADMIN' as Role,
      }),
    ).toThrowError('Rôle inconnu : la création du compte est refusée.');
  });

  it('ignore un rôle modifié dans le stockage des comptes sans registre correspondant', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    const accounts = JSON.parse(localStorage.getItem(ACCOUNTS_KEY) ?? '[]') as unknown[];
    localStorage.setItem(
      ACCOUNTS_KEY,
      JSON.stringify(
        accounts.map((account) =>
          (account as { id: string }).id === registered.id
            ? { ...(account as object), role: 'ADMIN' }
            : account,
        ),
      ),
    );

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.registeredAccounts()).toEqual([]);
    expect(restored.isAuthenticated()).toBe(false);
  });

  it('ignore un rôle accordé modifié dans le registre', () => {
    const registered = service.register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.test',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'EMPLOYEE',
    });

    localStorage.setItem(
      GRANTS_KEY,
      JSON.stringify({ [registered.id]: { role: 'ADMIN', employeeId: registered.employeeId } }),
    );

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.registeredAccounts()).toEqual([]);
  });

  it('accepte un compte historique sans registre seulement comme employé', () => {
    const legacy = {
      id: 'usr-reg-legacy',
      name: 'Compte Historique',
      email: 'historique@exemple.test',
      role: 'EMPLOYEE',
      jobTitle: 'Analyste',
      department: 'Opérations',
      initials: 'CH',
      employeeId: 'emp-usr-reg-legacy',
    };
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify([legacy]));

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.registeredAccounts().map((account) => account.id)).toEqual([legacy.id]);
    expect(restored.loginById(legacy.id)?.role).toBe('EMPLOYEE');
  });

  it('rejette un compte local altéré pour usurper un rôle ou un espace collaborateur', () => {
    const forgedAccount = {
      id: 'usr-reg-forged',
      name: 'Compte Altéré',
      email: 'forge@exemple.test',
      role: 'ADMIN',
      jobTitle: 'Administrateur',
      department: 'Systèmes',
      initials: 'CA',
      employeeId: 'emp-0001',
    };
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify([forgedAccount]));
    localStorage.setItem(STORAGE_KEY, JSON.stringify(forgedAccount));

    TestBed.resetTestingModule();
    TestBed.configureTestingModule({});
    const restored = TestBed.inject(AuthService);

    expect(restored.registeredAccounts()).toEqual([]);
    expect(restored.isAuthenticated()).toBe(false);
    expect(restored.role()).toBeNull();
  });

  it('contrôle les rôles autorisés', () => {
    service.login('ADMIN');

    expect(service.hasRole('ADMIN')).toBe(true);
    expect(service.hasRole('ADMIN', 'RH')).toBe(true);
    expect(service.hasRole('EMPLOYEE')).toBe(false);
  });

  it('dispose d’un compte de démonstration pour chaque rôle', () => {
    const roles: Role[] = ['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'];

    for (const role of roles) {
      expect(DEMO_ACCOUNTS.some((account) => account.role === role)).toBe(true);
      expect(service.login(role).role).toBe(role);
    }
  });
});
