import { TestBed } from '@angular/core/testing';
import { ServerApi } from './server.contract';
import { ServerDataService } from './server-data.service';
import { ServerSessionService } from './server-session.service';

/**
 * État serveur de l'interface.
 *
 * Deux règles sont vérifiées ici : chaque rôle n'interroge que les surfaces
 * qui le concernent, et l'état affiché vient toujours du serveur.
 */
describe('État serveur', () => {
  let api: {
    notifications: ReturnType<typeof vi.fn>;
    profile: ReturnType<typeof vi.fn>;
    consent: ReturnType<typeof vi.fn>;
    skills: ReturnType<typeof vi.fn>;
    skillHistory: ReturnType<typeof vi.fn>;
    collectionEvents: ReturnType<typeof vi.fn>;
    collectionRuns: ReturnType<typeof vi.fn>;
    collectionSources: ReturnType<typeof vi.fn>;
    trainingRequests: ReturnType<typeof vi.fn>;
    certificates: ReturnType<typeof vi.fn>;
    pendingTrainingRequests: ReturnType<typeof vi.fn>;
    teamTrainingRequests: ReturnType<typeof vi.fn>;
    kpis: ReturnType<typeof vi.fn>;
    trainingNeeds: ReturnType<typeof vi.fn>;
    skillTrends: ReturnType<typeof vi.fn>;
    exports: ReturnType<typeof vi.fn>;
    auditEntries: ReturnType<typeof vi.fn>;
    adminAccounts: ReturnType<typeof vi.fn>;
    adminCollectionSources: ReturnType<typeof vi.fn>;
    pendingAccounts: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    localStorage.clear();
    api = {
      notifications: vi.fn().mockResolvedValue([]),
      profile: vi.fn().mockResolvedValue(profilDeBase()),
      consent: vi.fn().mockResolvedValue({
        employee_id: 'emp-1',
        collect: true,
        share_with_supervisor: false,
      }),
      skills: vi.fn().mockResolvedValue({ employee_id: 'emp-1', skills: [], gaps: [] }),
      skillHistory: vi.fn().mockResolvedValue([]),
      collectionEvents: vi.fn().mockResolvedValue([]),
      collectionRuns: vi.fn().mockResolvedValue([]),
      collectionSources: vi.fn().mockResolvedValue([]),
      trainingRequests: vi.fn().mockResolvedValue([]),
      certificates: vi.fn().mockResolvedValue([]),
      pendingTrainingRequests: vi.fn().mockResolvedValue([]),
      teamTrainingRequests: vi.fn().mockResolvedValue([]),
      kpis: vi.fn().mockResolvedValue([]),
      trainingNeeds: vi.fn().mockResolvedValue([]),
      skillTrends: vi.fn().mockResolvedValue([]),
      exports: vi.fn().mockResolvedValue([]),
      auditEntries: vi.fn().mockResolvedValue([]),
      adminAccounts: vi.fn().mockResolvedValue([]),
      adminCollectionSources: vi.fn().mockResolvedValue([]),
      pendingAccounts: vi.fn().mockResolvedValue({ total: 0, accounts: [] }),
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('EMPLOYEE') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
  });

  afterEach(() => localStorage.clear());

  function data(): ServerDataService {
    return TestBed.inject(ServerDataService);
  }

  it('n’interroge que les surfaces du collaborateur', async () => {
    await data().load();

    expect(api.profile).toHaveBeenCalled();
    expect(api.skills).toHaveBeenCalled();
    expect(api.trainingRequests).toHaveBeenCalled();
    // Le collaborateur ne consulte ni l'audit ni les agrégats RH.
    expect(api.auditEntries).not.toHaveBeenCalled();
    expect(api.kpis).not.toHaveBeenCalled();
  });

  it('n’interroge ni le journal d’audit ni l’espace personnel pour les ressources humaines', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('RH') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });

    await data().load();

    expect(api.kpis).toHaveBeenCalled();
    expect(api.trainingNeeds).toHaveBeenCalled();
    expect(api.skillTrends).toHaveBeenCalled();
    expect(api.exports).toHaveBeenCalled();
    expect(api.profile).not.toHaveBeenCalled();
    expect(api.auditEntries).not.toHaveBeenCalled();
  });

  it('n’interroge l’audit que pour l’administrateur', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('ADMIN') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });

    await data().load();

    expect(api.auditEntries).toHaveBeenCalled();
  });

  it('charge l’annuaire et la file des comptes pour l’administrateur', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('ADMIN') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.adminAccounts.mockResolvedValue([compteDeBase()]);
    api.pendingAccounts.mockResolvedValue({ total: 1, accounts: [compteDeBase()] });

    await data().load();

    expect(api.adminAccounts).toHaveBeenCalled();
    expect(api.pendingAccounts).toHaveBeenCalled();
    expect(data().pendingAccounts().total).toBe(1);
    expect(data().accounts()).toHaveLength(1);
  });

  it('charge les sources de collecte de la plateforme pour l’administrateur', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('ADMIN') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.adminCollectionSources.mockResolvedValue([
      {
        code: 'COLLECTOR',
        label: 'Collecteur poste',
        description: 'Activité du poste',
        status: 'CONNECTED',
        last_sync: '2026-12-04T10:00:00Z',
        records: 42,
        owners: 3,
      },
    ]);

    await data().load();

    expect(api.adminCollectionSources).toHaveBeenCalled();
    expect(data().dataSources()).toHaveLength(1);
    expect(data().dataSources()[0].status).toBe('CONNECTED');
    expect(data().dataSources()[0].records).toBe(42);
  });

  it('n’interroge pas les sources de plateforme pour le collaborateur', async () => {
    await data().load();

    // La vue plateforme est réservée à l'administrateur : le collaborateur
    // interroge ses propres sources, jamais l'infrastructure entière.
    expect(api.adminCollectionSources).not.toHaveBeenCalled();
  });

  it('recharge l’annuaire, la file et les sources à la demande', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('ADMIN') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.adminAccounts.mockResolvedValue([compteDeBase()]);
    api.pendingAccounts.mockResolvedValue({ total: 1, accounts: [compteDeBase()] });
    api.adminCollectionSources.mockResolvedValue([]);

    await data().refreshAdmin();

    expect(api.adminAccounts).toHaveBeenCalled();
    expect(api.pendingAccounts).toHaveBeenCalled();
    expect(api.adminCollectionSources).toHaveBeenCalled();
    expect(data().pendingAccounts().total).toBe(1);
  });

  it('n’interroge pas la file de validation du superviseur pour l’administrateur', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('ADMIN') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });

    await data().load();

    // La file de validation appartient au superviseur : l'administrateur ne
    // doit pas la demander, le serveur la lui refuserait.
    expect(api.pendingTrainingRequests).not.toHaveBeenCalled();
    expect(api.teamTrainingRequests).not.toHaveBeenCalled();
  });

  it('porte la file de validation du superviseur', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('MANAGER') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.pendingTrainingRequests.mockResolvedValue([demandeDeBase()]);
    api.teamTrainingRequests.mockResolvedValue([demandeDeBase()]);

    await data().load();

    expect(api.pendingTrainingRequests).toHaveBeenCalled();
    expect(api.teamTrainingRequests).toHaveBeenCalled();
    expect(data().validationQueue()).toHaveLength(1);
  });

  it('remonte l’erreur du service sans laisser d’état incohérent', async () => {
    api.profile.mockRejectedValue(new Error('Service indisponible.'));

    await data().load();

    expect(data().error()).not.toBe('');
    expect(data().loading()).toBe(false);
  });
});

function sessionDeBase(role: 'EMPLOYEE' | 'MANAGER' | 'RH' | 'ADMIN'): ServerSessionService {
  return {
    user: () => ({
      id: 'usr-1',
      name: 'Nora Martin',
      email: 'nora.martin@exemple.fr',
      role,
      jobTitle: 'Analyste',
      department: 'Opérations',
      initials: 'NM',
      employeeId: 'emp-1',
    }),
    role: () => role,
    isAuthenticated: () => true,
  } as unknown as ServerSessionService;
}

function profilDeBase() {
  return {
    employee_id: 'emp-1',
    first_name: 'Nora',
    last_name: 'Martin',
    email: 'nora.martin@exemple.fr',
    department: 'Opérations',
    job_title: 'Analyste',
    domain: 'DEV',
    tools: [],
    goals: null,
    cv: null,
    past_trainings: [],
    preferences: {},
    onboarding_completed_at: null,
  };
}

function demandeDeBase() {
  return {
    id: 'req-1',
    employee_id: 'emp-1',
    employee_name: 'Nora Martin',
    gap_id: 'gap-1',
    skill_code: 'TS',
    skill_label: 'TypeScript',
    subject: 'TypeScript',
    objective: 'Écrire un code typé',
    domain: 'DEV',
    format: 'PRACTICAL',
    level_from: 45,
    level_to: 80,
    status: 'PENDING',
    justification: null,
    estimated_hours: 15,
    supervisor_note: null,
    modifications: [],
    requested_at: '2026-11-03T10:00:00Z',
    decided_at: null,
    started_at: null,
    completed_at: null,
    program_id: null,
    progress_percent: 0,
  };
}

/** Compte de l'annuaire administratif, tel que le serveur le renvoie. */
function compteDeBase() {
  return {
    id: 'usr-2',
    email: 'yanis.benali@exemple.fr',
    full_name: 'Yanis Benali',
    role: 'EMPLOYEE',
    employee_id: 'emp-2',
    department: 'Opérations',
    job_title: 'Analyste',
    role_source: 'SELF',
    role_validated: false,
  };
}
