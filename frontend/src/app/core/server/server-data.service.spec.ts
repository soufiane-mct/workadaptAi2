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
    collectorStatus: ReturnType<typeof vi.fn>;
    startCollector: ReturnType<typeof vi.fn>;
    stopCollector: ReturnType<typeof vi.fn>;
    syncCollector: ReturnType<typeof vi.fn>;
    trainingRequests: ReturnType<typeof vi.fn>;
    certificates: ReturnType<typeof vi.fn>;
    pendingTrainingRequests: ReturnType<typeof vi.fn>;
    teamTrainingRequests: ReturnType<typeof vi.fn>;
    teamEvaluations: ReturnType<typeof vi.fn>;
    teamSkills: ReturnType<typeof vi.fn>;
    teamMembers: ReturnType<typeof vi.fn>;
    evaluationsForRequest: ReturnType<typeof vi.fn>;
    evaluationReport: ReturnType<typeof vi.fn>;
    trainingProgram: ReturnType<typeof vi.fn>;
    trainingProgress: ReturnType<typeof vi.fn>;
    kpis: ReturnType<typeof vi.fn>;
    trainingNeeds: ReturnType<typeof vi.fn>;
    rhBoucle: ReturnType<typeof vi.fn>;
    rhCertifications: ReturnType<typeof vi.fn>;
    skillTrends: ReturnType<typeof vi.fn>;
    exports: ReturnType<typeof vi.fn>;
    auditEntries: ReturnType<typeof vi.fn>;
    adminAccounts: ReturnType<typeof vi.fn>;
    adminCollectionSources: ReturnType<typeof vi.fn>;
    agentsOverview: ReturnType<typeof vi.fn>;
    pendingAccounts: ReturnType<typeof vi.fn>;
    gaps: ReturnType<typeof vi.fn>;
    interview: ReturnType<typeof vi.fn>;
    saveInterview: ReturnType<typeof vi.fn>;
    techSignals: ReturnType<typeof vi.fn>;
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
      collectorStatus: vi.fn().mockResolvedValue({
        active: false,
        available: true,
        consent: true,
        started_at: null,
        stopped_at: null,
        last_attempt_at: null,
        last_sync_at: null,
        last_error: null,
        device_id: 'activitywatch-emp-1',
      }),
      startCollector: vi.fn().mockResolvedValue({
        active: true,
        available: true,
        consent: true,
        started_at: '2026-12-22T10:00:00Z',
        stopped_at: null,
        last_attempt_at: '2026-12-22T10:00:01Z',
        last_sync_at: '2026-12-22T10:00:01Z',
        last_error: null,
        device_id: 'activitywatch-emp-1',
      }),
      stopCollector: vi.fn().mockResolvedValue({
        active: false,
        available: true,
        consent: true,
        started_at: '2026-12-22T10:00:00Z',
        stopped_at: '2026-12-22T10:05:00Z',
        last_attempt_at: '2026-12-22T10:00:01Z',
        last_sync_at: '2026-12-22T10:00:01Z',
        last_error: null,
        device_id: 'activitywatch-emp-1',
      }),
      syncCollector: vi.fn().mockResolvedValue({
        active: true,
        available: true,
        consent: true,
        started_at: '2026-12-22T10:00:00Z',
        stopped_at: null,
        last_attempt_at: '2026-12-22T10:06:00Z',
        last_sync_at: '2026-12-22T10:06:00Z',
        last_error: null,
        device_id: 'activitywatch-emp-1',
        received: 2,
        accepted: 1,
        duplicates: 1,
        rejected: 0,
        run_id: 'run-1',
        message: '1 événement(s) ingéré(s), 1 doublon(s).',
      }),
      trainingRequests: vi.fn().mockResolvedValue([]),
      certificates: vi.fn().mockResolvedValue([]),
      pendingTrainingRequests: vi.fn().mockResolvedValue([]),
      teamTrainingRequests: vi.fn().mockResolvedValue([]),
      teamEvaluations: vi.fn().mockResolvedValue([]),
      teamSkills: vi.fn().mockResolvedValue([]),
      teamMembers: vi.fn().mockResolvedValue([]),
      evaluationsForRequest: vi.fn().mockResolvedValue([]),
      evaluationReport: vi.fn().mockResolvedValue(null),
      trainingProgram: vi.fn().mockResolvedValue(null),
      trainingProgress: vi.fn().mockResolvedValue(null),
      kpis: vi.fn().mockResolvedValue([]),
      trainingNeeds: vi.fn().mockResolvedValue([]),
      rhBoucle: vi.fn().mockResolvedValue({
        ecarts_detectes: 3,
        parcours_generes: 2,
        parcours_approuves: 1,
        formations_terminees: 1,
        evaluations_corrigees: 1,
        certificats_delivres: 1,
      }),
      rhCertifications: vi.fn().mockResolvedValue({
        total: 2,
        average_score: 91.5,
        skills: [
          {
            skill: 'Angular',
            count: 2,
            average_score: 91.5,
            methods: ['KNOWLEDGE_TEST'],
            formats: ['INTERACTIVE'],
          },
        ],
        methods: [{ method: 'KNOWLEDGE_TEST', count: 2, average_score: 91.5, share: 100 }],
        formats: [{ format: 'INTERACTIVE', count: 2, share: 100 }],
        timeline: [{ month: '2026-12', count: 2, average_score: 91.5, share: 100 }],
      }),
      skillTrends: vi.fn().mockResolvedValue([]),
      exports: vi.fn().mockResolvedValue([]),
      auditEntries: vi.fn().mockResolvedValue([]),
      adminAccounts: vi.fn().mockResolvedValue([]),
      adminCollectionSources: vi.fn().mockResolvedValue([]),
      agentsOverview: vi.fn().mockResolvedValue({
        generated_at: '2026-12-13T10:00:00Z',
        llm_configured: false,
        real_data_allowed: false,
        agents: [],
        jobs: [],
        totals: { jobs: 0, pending: 0, running: 0, succeeded: 0, failed: 0, cancelled: 0 },
      }),
      pendingAccounts: vi.fn().mockResolvedValue({ total: 0, accounts: [] }),
      gaps: vi.fn().mockResolvedValue([]),
      techSignals: vi.fn().mockResolvedValue([]),
      interview: vi.fn().mockResolvedValue({
        script: [
          {
            id: 'daily',
            theme: 'Pratiques quotidiennes',
            prompt: 'Question servie par le serveur.',
            hint: 'Indication.',
            keywords: ['docker'],
          },
        ],
        session: null,
        diagnostic: null,
        event_id: null,
        declared_skills: [],
      }),
      saveInterview: vi.fn().mockResolvedValue({
        script: [],
        session: {
          id: 'session-1',
          at: '2026-12-09T08:00:00.000Z',
          answers: { daily: 'une réponse' },
          statuses: { daily: 'VALIDE' },
          diagnostic: {
            id: 'diag-1',
            at: '2026-12-09T08:00:00.000Z',
            quizScore: 61,
            scenarioScore: 42,
            globalScore: 54,
            strengths: [],
            watchpoints: [],
            actions: [],
          },
          citations: [],
        },
        diagnostic: null,
        event_id: 'evt-1',
        declared_skills: ['docker'],
      }),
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

  it('attend la session avant de charger l’espace du rôle', async () => {
    // Au rechargement de page, le rôle n'est pas encore connu : la session
    // est restaurée de façon asynchrone. L'espace personnel ne doit pas
    // rester vide pour autant.
    let role: string | null = null;
    const session = {
      user: () => null,
      role: () => role,
      isAuthenticated: () => role !== null,
      ready: async () => {
        role = 'EMPLOYEE';
        return null;
      },
    } as unknown as ServerSessionService;
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: session },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });

    await data().load();

    expect(api.profile).toHaveBeenCalled();
    expect(api.collectionSources).toHaveBeenCalled();
  });

  it('conserve l’analyse du CV renvoyée par le serveur', async () => {    // Le fichier transmis fait foi : le profil porte l'analyse du serveur,
    // et les écarts sont relus, car la citation d'un CV peut en créer.
    (api as unknown as { uploadCv: ReturnType<typeof vi.fn> }).uploadCv = vi
      .fn()
      .mockResolvedValue({
        ...profilDeBase(),
        cv: {
          fileName: 'CV ANALYSE.pdf',
          uploadedAt: '2026-12-09T08:00:00.000Z',
          nature: 'pdf',
          size: 42137,
          skills: ['Docker'],
          tools: ['docker'],
          competences: [
            { terme: 'docker', code: 'docker', libelle: 'Docker', lignes: [4, 9] },
          ],
          text: 'Curriculum vitae…',
          texteTronque: false,
          experiences: [],
          certifications: [],
          projects: [],
        },
      });
    (api as unknown as { gaps: ReturnType<typeof vi.fn> }).gaps = vi
      .fn()
      .mockResolvedValue([]);

    await data().load();
    const analyse = await data().uploadCv(new File(['contenu'], 'CV ANALYSE.pdf'));

    expect(analyse?.fileName).toBe('CV ANALYSE.pdf');
    expect(analyse?.skills).toEqual(['Docker']);
    expect(analyse?.mentions?.[0].lignes).toEqual([4, 9]);
    expect(data().profile()?.cv?.fileName).toBe('CV ANALYSE.pdf');
    // Les écarts sont relus : une citation dans le CV peut en créer.
    expect((api as unknown as { gaps: ReturnType<typeof vi.fn> }).gaps).toHaveBeenCalled();
  });

  it('conserve l’entretien du serveur et son diagnostic', async () => {
    // Le questionnaire est servi par le serveur, et les réponses ne sont
    // conservées que par lui : l'interface ne fabrique aucun diagnostic.
    await data().load();
    expect(data().interviewScript().length).toBe(1);
    expect(data().interviewScript()[0].prompt).toBe('Question servie par le serveur.');

    const session = await data().saveInterview({
      answers: { daily: 'une réponse' },
      statuses: { daily: 'VALIDE' },
    });

    expect(api.saveInterview).toHaveBeenCalledTimes(1);
    expect(session?.answers['daily']).toBe('une réponse');
    expect(session?.diagnostic?.globalScore).toBe(54);
    expect(data().interview()?.diagnostic?.globalScore).toBe(54);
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
    // L'état réel des agents est rechargé avec le reste de l'infrastructure.
    expect(api.agentsOverview).toHaveBeenCalled();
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

  it('lit les résultats de l’équipe sur l’endpoint d’encadrement', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('MANAGER') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.teamEvaluations.mockResolvedValue([resultatDEquipeDeBase()]);

    await data().load();

    expect(api.teamEvaluations).toHaveBeenCalled();
    expect(data().evaluationReports()).toHaveLength(1);
    expect(data().evaluationReports()[0].score).toBe(82);
    expect(data().evaluationReports()[0].employeeName).toBe('Nora Martin');
  });

  it('n’appelle aucun endpoint collaborateur depuis l’espace encadrant', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('MANAGER') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.teamTrainingRequests.mockResolvedValue([demandeDeBase()]);

    await data().load();

    // Les épreuves et les rapports appartiennent à l’espace collaborateur :
    // le serveur les refuse à l’encadrant, l’interface ne les sollicite pas.
    expect(api.evaluationsForRequest).not.toHaveBeenCalled();
    expect(api.evaluationReport).not.toHaveBeenCalled();
  });

  it('lit les certificats de l’équipe pour l’encadrant', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('MANAGER') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.certificates.mockResolvedValue([
      {
        id: 'cert-1',
        serial: 'WA-2026-1',
        request_id: 'req-1',
        evaluation_id: 'eval-1',
        employee_id: 'emp-2',
        employee_name: 'Yanis Benali',
        formation_title: 'TypeScript',
        skill_label: 'TypeScript',
        method: 'KNOWLEDGE_TEST',
        format: 'PRACTICAL',
        score: 90,
        level_before: 30,
        level_after: 80,
        criteria: [],
        issued_at: '2026-11-20T10:00:00Z',
      },
    ]);

    await data().load();

    expect(api.certificates).toHaveBeenCalled();
    expect(data().certificates()).toHaveLength(1);
    expect(data().certificates()[0].employeeName).toBe('Yanis Benali');
  });

  it('remonte l’erreur du service sans laisser d’état incohérent', async () => {
    api.profile.mockRejectedValue(new Error('Service indisponible.'));

    await data().load();

    expect(data().error()).not.toBe('');
    expect(data().loading()).toBe(false);
  });

  it('lit les compétences et les membres de l’équipe sur les endpoints d’encadrement', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('MANAGER') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });
    api.teamSkills.mockResolvedValue([
      {
        employee_id: 'emp-2',
        code: 'angular',
        label: 'Angular',
        category: 'Interfaces',
        level: 70,
        target: 80,
        confidence: 0.95,
        trend: 1,
        source: 'CERTIFIED',
        evaluated: true,
        last_assessed_at: '2026-12-01T10:00:00Z',
      },
    ]);
    api.teamMembers.mockResolvedValue([
      {
        employee_id: 'emp-2',
        full_name: 'Yanis Benali',
        department: 'Ingénierie',
        job_title: 'Développeur front',
        status: 'ACTIVE',
      },
    ]);

    await data().load();

    expect(api.teamSkills).toHaveBeenCalled();
    expect(api.teamMembers).toHaveBeenCalled();
    expect(data().teamSkills()).toHaveLength(1);
    expect(data().teamSkills()[0].level).toBe(70);
    expect(data().teamMembers()[0].name).toBe('Yanis Benali');
    expect(data().teamMembers()[0].jobTitle).toBe('Développeur front');
  });

  it('lit les compteurs agrégés de la boucle pour les ressources humaines', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('RH') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });

    await data().load();

    expect(api.rhBoucle).toHaveBeenCalled();
    expect(data().boucle()?.certificatsDelivres).toBe(1);
  });

  it('lit les certificats agrégés pour les ressources humaines', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerSessionService, useValue: sessionDeBase('RH') },
        { provide: ServerDataService, useClass: ServerDataService },
      ],
    });

    await data().load();

    expect(api.rhCertifications).toHaveBeenCalled();
    expect(data().certificationsAgregat()?.total).toBe(2);
    // Les codes techniques sont traduits en libellés lisibles.
    expect(data().certificationsAgregat()?.skills[0].methods).toEqual(['Test de connaissances']);
    expect(data().certificationsAgregat()?.methods[0].method).toBe('Test de connaissances');
  });

  it('charge l\'état du collecteur ActivityWatch avec l\'espace personnel', async () => {
    await data().load();

    expect(api.collectorStatus).toHaveBeenCalled();
    const etat = data().collectorStatus();
    expect(etat?.active).toBe(false);
    expect(etat?.available).toBe(true);
    expect(etat?.consent).toBe(true);
    expect(etat?.deviceId).toBe('activitywatch-emp-1');
  });

  it('démarre, arrête et synchronise le collecteur avec l\'état du serveur', async () => {
    await data().load();

    const demarre = await data().startCollector();
    expect(api.startCollector).toHaveBeenCalled();
    expect(demarre?.active).toBe(true);
    expect(data().collectorStatus()?.active).toBe(true);
    expect(data().collectorStatus()?.startedAt).toBe('2026-12-22T10:00:00Z');

    const rapport = await data().syncCollector();
    expect(api.syncCollector).toHaveBeenCalled();
    expect(rapport?.accepted).toBe(1);
    expect(rapport?.duplicates).toBe(1);
    expect(rapport?.runId).toBe('run-1');
    expect(data().collectorStatus()?.lastSyncAt).toBe('2026-12-22T10:06:00Z');

    const arrete = await data().stopCollector();
    expect(api.stopCollector).toHaveBeenCalled();
    expect(arrete?.active).toBe(false);
    expect(data().collectorStatus()?.stoppedAt).toBe('2026-12-22T10:05:00Z');
  });

  it('relit l\'état réel du collecteur quand la synchronisation échoue', async () => {
    await data().load();
    api.syncCollector.mockRejectedValue(new Error('ActivityWatch indisponible'));
    api.collectorStatus.mockResolvedValue({
      active: true,
      available: false,
      consent: true,
      started_at: '2026-12-22T10:00:00Z',
      stopped_at: null,
      last_attempt_at: '2026-12-22T10:07:00Z',
      last_sync_at: '2026-12-22T10:00:01Z',
      last_error: 'ActivityWatch indisponible : connexion refusée',
      device_id: 'activitywatch-emp-1',
    });

    await expect(data().syncCollector()).rejects.toThrow('ActivityWatch indisponible');

    expect(api.collectorStatus).toHaveBeenCalledTimes(2);
    expect(data().collectorStatus()?.available).toBe(false);
    expect(data().collectorStatus()?.lastError).toContain('ActivityWatch');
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
    ready: () => Promise.resolve(null),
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

/** Résultat d'évaluation d'un membre de l'équipe, tel que le serveur le renvoie. */
function resultatDEquipeDeBase() {
  return {
    id: 'eval-1',
    request_id: 'req-1',
    employee_id: 'emp-2',
    employee_name: 'Nora Martin',
    method: 'KNOWLEDGE_TEST',
    status: 'CORRIGEE',
    score: 82,
    passed: true,
    pass_score: 75,
    decision: 'REUSSI',
    report: {
      id: 'rep-1',
      evaluationId: 'eval-1',
      requestId: 'req-1',
      method: 'KNOWLEDGE_TEST',
      score: 82,
      passScore: 75,
      decision: 'REUSSI',
      criteria: [],
      strengths: [],
      gaps: [],
      blocking: [],
      feedback: [],
      levelBefore: 45,
      levelAfter: 82,
      recommendations: [],
      at: '2026-11-20T10:00:00Z',
      attempt: 1,
    },
    corrected_at: '2026-11-20T10:00:00Z',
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
