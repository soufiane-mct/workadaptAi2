import { computed, inject, Injectable, Signal } from '@angular/core';
import {
  AgentCvStatus,
  AgentExchange,
  AgentStatus,
  AgentsOverview,
  AppNotification,
  AuditEntry,
  CatalogueProposal,
  Certificate,
  CollectionEvent,
  CollectionRun,
  CollectorStatus,
  CollectorSyncReport,
  CvExtraction,
  DataSource,
  DrillQuestion,
  DrillVerdict,
  EVALUATION_METHOD_INFO,
  EVALUATION_METHOD_LABELS,
  EVALUATION_METHODS,
  EvaluationAnswers,
  EvaluationMethod,
  EvaluationRecord,
  EvaluationRelecture,
  EvaluationReport,
  FORMAT_LABELS,
  GAP_LIFECYCLE_LABELS,
  InterviewContextQuestion,
  InterviewRelance,
  InterviewSession,
  InterviewStep,
  Kpi,
  MarketRequirement,
  OnboardingProfile,
  PurgeReport,
  ReportExport,
  RhBoucle,
  RhCertifications,
  SKILL_SOURCE_LABELS,
  SkillEstimate,
  SkillGap,
  SkillHistoryEntry,
  SkillTrendSeries,
  StepEvidence,
  StepEvidenceItem,
  StepVerification,
  StepVerdict,
  TeamMember,
  TRAINING_FORMATS,
  TRAINING_REQUEST_STATUS_LABELS,
  TrainingFormat,
  TrainingFormatInfo,
  TrainingFollowUp,
  TrainingNeed,
  TrainingProgram,
  TrainingProgress,
  TrainingRequest,
  TutorConversation,
  VeilleEtat,
  WorkflowRun,
} from '../models';
import { AuthService } from '../auth/auth.service';
import { ServerDataService } from '../server/server-data.service';
import { ServerStepEvidence, ServerContentAgent, ServerVeilleMetierEtat } from '../server/server.contract';
import { AuditService } from './audit.service';
import { CertificationService } from './certification.service';
import { CollectionService } from './collection.service';
import { EvaluationService } from './evaluation.service';
import { GapService } from './gap.service';
import { NotificationService } from './notification.service';
import { ProfileService } from './profile.service';
import { StepVerificationService } from './step-verification.service';
import { TechWatchService } from './tech-watch.service';
import { TrainingService } from './training.service';
import { WorkflowStateService } from './workflow-state.service';
import { DemoStateStore } from './demo-state.store';
import {
  AGENT_EXCHANGES,
  AGENTS,
  KPIS,
  REPORT_EXPORTS,
  SKILL_TRENDS,
  INITIAL_TEAM,
  TRAINING_FORMAT_CATALOG,
  TRAINING_NEEDS,
  WORKFLOWS,
} from './mock-data';

/**
 * Résultat d'une action qui peut être immédiate ou attendre le serveur.
 *
 * En démonstration, l'action est instantanée ; en mode serveur, elle
 * retourne une promesse. Les écrans attendent dans les deux cas.
 */
export type MaybePromise<T> = T | Promise<T>;

/**
 * Profil neutre, affiché pendant que les données serveur se chargent.
 *
 * Il ne contient aucune donnée : ni nom, ni compétence, ni consentement
 * accordé. L'interface ne montre donc jamais d'information inventée.
 */
const PROFIL_VIDE: OnboardingProfile = {
  id: 'profil-pending',
  userId: '',
  employeeId: '',
  firstName: '',
  lastName: '',
  email: '',
  department: '',
  jobTitle: '',
  domain: 'OTHER',
  seniority: 'CONFIRMED',
  tools: [],
  projects: [],
  objectives: [],
  weeklyHours: 6,
  preferences: [],
  consent: { collect: false, shareWithSupervisor: false, aiTransfer: false, at: '' },
  pastTrainings: [],
  updatedAt: '',
};

/**
 * Façade d'agrégats pour les écrans.
 *
 * Elle ne contient aucune règle métier : chaque domaine garde la sienne.
 * Un composant qui déclenche une action passe par la façade, qui délègue
 * au service compétent.
 *
 * En mode serveur, la façade lit l'état détenu par `ServerDataService` et
 * délègue les mutations à l'API : les règles restent celles du serveur.
 */
@Injectable({ providedIn: 'root' })
export class DataService {
  readonly auth = inject(AuthService);
  readonly profileService = inject(ProfileService);
  readonly gapService = inject(GapService);
  readonly trainingService = inject(TrainingService);
  readonly evaluationService = inject(EvaluationService);
  readonly certificationService = inject(CertificationService);
  readonly collectionService = inject(CollectionService);
  readonly techWatchService = inject(TechWatchService);
  readonly notificationService = inject(NotificationService);
  readonly auditService = inject(AuditService);
  readonly workflow = inject(WorkflowStateService);
  readonly stepVerificationService = inject(StepVerificationService);
  private readonly demoState = inject(DemoStateStore);

  /** Données serveur : présentes seulement quand le mode serveur est actif. */
  private readonly server = inject(ServerDataService, { optional: true });

  /** Vrai quand l'application consomme l'API réelle. */
  readonly serverMode = this.auth.serverMode;

  /* ---------------------------------------------------------------- *
   * Référentiels
   * ---------------------------------------------------------------- */

  readonly formats = TRAINING_FORMATS;
  readonly formatCatalog: TrainingFormatInfo[] = TRAINING_FORMAT_CATALOG;
  readonly formatLabels = FORMAT_LABELS;
  readonly methods = EVALUATION_METHODS;
  readonly methodLabels = EVALUATION_METHOD_LABELS;
  readonly methodInfo = EVALUATION_METHOD_INFO;
  readonly requestStatusLabels = TRAINING_REQUEST_STATUS_LABELS;
  readonly gapStatusLabels = GAP_LIFECYCLE_LABELS;
  readonly skillSourceLabels = SKILL_SOURCE_LABELS;

  readonly kpis: Signal<Kpi[]> = computed(() =>
    this.server ? this.server.kpis() : KPIS,
  );
  /** Identités de l'annuaire, sans progression ni compétence. */
  readonly directoryTeam: TeamMember[] = INITIAL_TEAM;
  /** Annuaire administratif : identités et rôles, sans aucune donnée de compétence. */
  readonly accounts = computed(() =>
    this.server ? this.server.accounts() : this.auth.accounts(),
  );
  /** File des comptes en attente de validation : l'effectif vient du serveur. */
  readonly pendingAccounts = computed(() =>
    this.server ? this.server.pendingAccounts() : this.auth.pendingAccounts(),
  );
  /**
   * Veille technologique : catalogue versionné et propositions à revoir.
   *
   * En mode serveur, l'état vient du serveur. En mode démonstration, il
   * n'existe **aucune** veille : le produit ne fabrique pas de
   * propositions dans le navigateur, et l'écran le dit plutôt que de
   * montrer un jeu de données inventé.
   */
  readonly veille: Signal<VeilleEtat | undefined> = computed(() =>
    this.server ? this.server.veille() : undefined,
  );
  readonly needs: Signal<TrainingNeed[]> = computed(() =>
    this.server ? this.server.needs() : TRAINING_NEEDS,
  );
  readonly trends: Signal<SkillTrendSeries[]> = computed(() =>
    this.server ? this.server.trends() : SKILL_TRENDS,
  );
  readonly reports: Signal<ReportExport[]> = computed(() =>
    this.server ? this.server.exports() : REPORT_EXPORTS,
  );
  /**
   * Compteurs agrégés de la boucle, calculés par le serveur.
   *
   * L'écran RH lisait ces volumes dans l'espace du collaborateur connecté :
   * en mode serveur, il affichait « 0 écart, 0 parcours, 0 certificat ». Le
   * serveur est seul juge de ces volumes.
   */
  readonly boucle: Signal<RhBoucle | undefined> = computed(() =>
    this.server ? this.server.boucle() : undefined,
  );
  /**
   * Certificats délivrés, agrégés par le serveur.
   *
   * Les ressources humaines n'ont pas de certificats personnels : la vue
   * « Certifications agrégées » ne peut pas se calculer depuis l'espace du
   * compte connecté. En mode serveur, elle lit donc l'agrégat du serveur.
   */
  readonly certificationsAgregat: Signal<RhCertifications | undefined> = computed(() =>
    this.server ? this.server.certificationsAgregat() : undefined,
  );
  readonly agents: AgentStatus[] = AGENTS;
  readonly workflows: WorkflowRun[] = WORKFLOWS;
  readonly exchanges: AgentExchange[] = AGENT_EXCHANGES;
  /**
   * État **réel** des agents en mode serveur.
   *
   * `undefined` en mode démonstration : la page montre alors ses panneaux
   * statiques, explicitement étiquetés comme tels.
   */
  readonly agentsOverview: Signal<AgentsOverview | undefined> = computed(() =>
    this.server ? this.server.agentsOverview() : undefined,
  );

  /* ---------------------------------------------------------------- *
   * Utilisateur et profil
   * ---------------------------------------------------------------- */

  readonly user = this.auth.user;
  readonly profile = computed<OnboardingProfile>(() =>
    this.server ? (this.server.profile() ?? PROFIL_VIDE) : this.profileService.profile(),
  );
  readonly skills = computed(() =>
    this.server ? this.server.skills() : this.profileService.skills(),
  );
  readonly skillHistory = computed(() =>
    this.server ? this.server.skillHistory() : this.profileService.history(),
  );
  /**
   * Questionnaire d'entretien, servi par le serveur.
   *
   * Vide en mode démonstration : la page conserve alors son questionnaire
   * local, clairement identifié comme tel.
   */
  readonly interviewScript = computed<InterviewStep[]>(() =>
    this.server ? this.server.interviewScript() : [],
  );
  /** Dernier entretien conservé par le serveur, avec son diagnostic. */
  readonly interview = computed<InterviewSession | undefined>(() =>
    this.server ? this.server.interview() : undefined,
  );
  /**
   * État de l'agent « lecture de document ».
   *
   * Vide en mode démonstration : aucun agent n'y travaille, et l'interface
   * ne fabrique pas de lecture pour combler le vide.
   */
  readonly agentCv = computed<AgentCvStatus | undefined>(() =>
    this.server ? this.server.agentCv() : undefined,
  );
  /** État de la dernière relance d'entretien demandée ou relue. */
  readonly relance = computed<InterviewRelance | undefined>(() =>
    this.server ? this.server.relance() : undefined,
  );
  /** État de la dernière question contextuelle d'entretien demandée ou relue. */
  readonly question = computed<InterviewContextQuestion | undefined>(() =>
    this.server ? this.server.question() : undefined,
  );
  readonly fullName = computed(() => {
    const profile = this.profile();
    return profile ? `${profile.firstName} ${profile.lastName}`.trim() : '';
  });
  /**
   * Niveau moyen des compétences **évaluées**.
   *
   * Une compétence non évaluée n'a pas de niveau : elle n'entre donc ni dans
   * la moyenne, ni dans le calcul des écarts. L'average est `null` quand
   * aucune compétence n'est évaluée : l'interface affiche alors « non
   * évalué » plutôt qu'un 0 trompeur.
   */
  readonly averageLevel = computed<number | null>(() => {
    const niveaux = this.skills()
      .map((skill) => skill.level)
      .filter((level): level is number => level !== null);
    if (niveaux.length === 0) {
      return null;
    }
    return Math.round(niveaux.reduce((sum, level) => sum + level, 0) / niveaux.length);
  });
  readonly atRiskSkills = computed(() =>
    this.skills().filter(
      (skill) => skill.level !== null && skill.target - skill.level >= 20,
    ),
  );
  readonly totalGapPoints = computed(() =>
    this.skills().reduce(
      (sum, skill) => sum + (skill.level === null ? 0 : Math.max(0, skill.target - skill.level)),
      0,
    ),
  );
  readonly profileComplete = computed(() => {
    const profile = this.profile();
    return !!profile.domain && profile.tools.length > 0 && profile.consent.collect;
  });

  /* ---------------------------------------------------------------- *
   * Écarts
   * ---------------------------------------------------------------- */

  readonly gaps = computed(() =>
    this.server ? this.server.gaps() : this.gapService.gaps(),
  );
  readonly actionableGaps = computed(() =>
    this.server
      ? this.server
          .gaps()
          .filter((gap) => ['NOUVEAU', 'RECONNU', 'TOUJOURS_OUVERT'].includes(gap.status))
          .sort((a, b) => b.gap - a.gap)
      : this.gapService.actionable(),
  );
  readonly queuedGaps = computed(() =>
    this.server
      ? this.server.gaps().filter((gap) => gap.status === 'EN_ATTENTE')
      : this.gapService.queued(),
  );
  readonly gapsInTraining = computed(() =>
    this.server
      ? this.server.gaps().filter((gap) => gap.status === 'EN_FORMATION')
      : this.gapService.inTraining(),
  );
  readonly resolvedGaps = computed(() =>
    this.server
      ? this.server.gaps().filter((gap) => gap.status === 'RESOLU')
      : this.gapService.resolved(),
  );
  readonly newGapsCount = computed(() =>
    this.server
      ? this.server.gaps().filter((gap) => gap.status === 'NOUVEAU').length
      : this.gapService.newCount(),
  );

  /* ---------------------------------------------------------------- *
   * Formation
   * ---------------------------------------------------------------- */

  readonly requests = computed(() =>
    this.server ? this.server.requests() : this.trainingService.requests(),
  );
  readonly programs = computed(() =>
    this.server ? this.server.programs() : this.trainingService.programs(),
  );
  readonly progresses = computed(() =>
    this.server ? this.server.progresses() : this.trainingService.progresses(),
  );
  readonly pendingRequests = computed(() =>
    this.server
      ? this.server.requests().filter((request) => request.status === 'PENDING')
      : this.trainingService.pending(),
  );
  readonly trainingInProgress = computed(() =>
    this.server
      ? this.server.requests().filter((request) => request.status === 'IN_PROGRESS')
      : this.trainingService.inProgress(),
  );
  readonly completedTrainings = computed(() =>
    this.server
      ? this.server.requests().filter((request) => request.status === 'COMPLETED')
      : this.trainingService.completed(),
  );
  readonly activeTrainingRequestId = this.workflow.activeTrainingRequestId;
  readonly demoMode = this.workflow.demoMode;

  /* ---------------------------------------------------------------- *
   * Évaluation et certification
   * ---------------------------------------------------------------- */

  readonly evaluations = computed(() =>
    this.server ? this.server.evaluations() : this.evaluationService.records(),
  );
  readonly evaluationReports = computed(() =>
    this.server ? this.server.evaluationReports() : this.evaluationService.reports(),
  );
  readonly certificates = computed(() =>
    this.server ? this.server.certificates() : this.certificationService.certificates(),
  );
  readonly issuedCertificates = computed(() =>
    this.server
      ? [...this.server.certificates()].sort((a, b) => b.issuedAt.localeCompare(a.issuedAt))
      : this.certificationService.issued(),
  );

  /**
   * Périmètre de l'employé connecté.
   *
   * Les écrans personnels (« Mes formations », « Mes certificats ») ne
   * doivent jamais exposer le parcours d'un autre employé : les listes
   * sont filtrées par l'identifiant métier de l'utilisateur connecté.
   * Les vues superviseur/RH continuent d'utiliser les agrégats globaux.
   */
  readonly myRequests = computed(() => {
    const employeeId = this.profileService.employeeId();
    return this.requests().filter((request) => request.employeeId === employeeId);
  });
  readonly myPendingRequests = computed(() =>
    this.myRequests().filter((request) => request.status === 'PENDING'),
  );
  readonly myTrainingInProgress = computed(() =>
    this.myRequests().filter((request) => request.status === 'IN_PROGRESS'),
  );
  readonly myCompletedTrainings = computed(() =>
    this.myRequests().filter((request) => request.status === 'COMPLETED'),
  );
  readonly myCertificates = computed(() => {
    const employeeId = this.profileService.employeeId();
    return this.certificates().filter((certificate) => certificate.employeeId === employeeId);
  });
  readonly myIssuedCertificates = computed(() => {
    const employeeId = this.profileService.employeeId();
    return this.issuedCertificates().filter(
      (certificate) => certificate.employeeId === employeeId,
    );
  });

  /** Détails strictement limités à l'employé connecté. */
  myRequestById(requestId: string): TrainingRequest | undefined {
    const employeeId = this.profileService.employeeId();
    return this.requests().find(
      (request) => request.id === requestId && request.employeeId === employeeId,
    );
  }

  myProgramFor(requestId: string): TrainingProgram | undefined {
    return this.myRequestById(requestId) ? this.programFor(requestId) : undefined;
  }

  myProgressFor(requestId: string): TrainingProgress | undefined {
    return this.myRequestById(requestId) ? this.progressFor(requestId) : undefined;
  }

  /**
   * Un écart précis du collaborateur connecté. En mode serveur, l'écart vient
   * de la base et le collaborateur connecté n'en voit que les siens.
   */
  myGapById(gapId: string): SkillGap | undefined {
    if (this.server) {
      const employeeId = this.profileService.employeeId();
      return this.gaps().find((gap) => gap.id === gapId && gap.employeeId === employeeId);
    }
    return this.gapService.byId(gapId, this.profileService.employeeId());
  }

  myEvaluationById(evaluationId: string): EvaluationRecord | undefined {
    const employeeId = this.profileService.employeeId();
    return this.evaluations().find(
      (record) => record.id === evaluationId && record.employeeId === employeeId,
    );
  }

  myEvaluationFor(requestId: string): EvaluationRecord | undefined {
    const employeeId = this.profileService.employeeId();
    return this.evaluations()
      .filter((record) => record.requestId === requestId && record.employeeId === employeeId)
      // La dernière tentative est celle du rang le plus élevé ; à rang égal
      // (historique où toutes les tentatives portaient le même numéro), la
      // plus récente l'emporte pour ne jamais afficher une ancienne épreuve.
      .sort(
        (a, b) =>
          b.attempt - a.attempt ||
          String(b.generatedAt ?? '').localeCompare(String(a.generatedAt ?? '')),
      )[0];
  }

  myReportFor(evaluationId: string): EvaluationReport | undefined {
    return this.evaluationReports().find((report) => report.evaluationId === evaluationId);
  }

  myCertificateFor(requestId: string): Certificate | undefined {
    const employeeId = this.profileService.employeeId();
    return this.certificates().find(
      (certificate) => certificate.requestId === requestId && certificate.employeeId === employeeId,
    );
  }

  myCertificateById(id: string): Certificate | undefined {
    const employeeId = this.profileService.employeeId();
    return this.certificates().find(
      (certificate) => certificate.id === id && certificate.employeeId === employeeId,
    );
  }

  /**
   * Télécharge l'attestation PDF d'un certificat.
   *
   * En mode serveur, le document est produit par le serveur (PDF réel). En
   * démonstration, il n'existe pas : le service renvoie `undefined` et
   * l'interface le dit, au lieu de fabriquer un faux fichier.
   */
  async certificatePdf(certificateId: string): Promise<Blob | undefined> {
    if (this.server) {
      return this.server.certificatePdf(certificateId);
    }
    return undefined;
  }

  /**
   * Vérifie un certificat par son numéro de série.
   *
   * Le serveur distingue `VALIDE`, `REVOQUE` et `INCONNU`. En mode
   * démonstration, aucune vérification serveur n'existe.
   */
  async verifyCertificate(serial: string): Promise<
    | {
        status: string;
        serial: string;
        skillLabel: string | null;
        formationTitle: string | null;
        issuedAt: string | null;
        revokedAt: string | null;
      }
    | undefined
  > {
    if (this.server) {
      return this.server.verifyCertificate(serial);
    }
    return undefined;
  }

  /* ---------------------------------------------------------------- *
   * Collecte, veille, notifications, audit
   * ---------------------------------------------------------------- */

  readonly collectionEvents = computed(() =>
    this.server ? this.server.collectionEvents() : this.collectionService.events(),
  );
  readonly collectionRuns = computed(() =>
    this.server ? this.server.collectionRuns() : this.collectionService.runs(),
  );
  readonly dataSources = computed(() =>
    this.server ? this.server.dataSources() : this.collectionService.sources(),
  );
  /** État du collecteur ActivityWatch (mode serveur uniquement). */
  readonly collectorStatus = computed<CollectorStatus | undefined>(() =>
    this.server ? this.server.collectorStatus() : undefined,
  );
  readonly collectionRunning = this.workflow.collectionRunning;

  /**
   * Compteurs de la page Collecte.
   *
   * En mode serveur, ils sont calculés à partir des données réellement
   * conservées : le jeu de démonstration ne doit jamais annoncer un
   * compteur différent de celui que le serveur affiche.
   */
  readonly collectionLast24h = computed(() => {
    if (!this.server) {
      return this.collectionService.last24h();
    }
    const limite = Date.now() - 24 * 3600 * 1000;
    return this.collectionEvents().filter(
      (event) => new Date(event.at).getTime() >= limite,
    ).length;
  });

  readonly collectionConnectedSources = computed(() => {
    if (!this.server) {
      return this.collectionService.connectedSources();
    }
    return this.dataSources().filter((source) => source.status === 'CONNECTED').length;
  });

  /** Dernière exécution de collecte réellement enregistrée. */
  readonly collectionLastRun = computed(() => {
    if (!this.server) {
      return this.collectionService.lastRun();
    }
    return [...this.collectionRuns()].sort((a, b) =>
      b.startedAt.localeCompare(a.startedAt),
    )[0];
  });

  /** Vrai quand la dernière exécution réelle a échoué. */
  readonly collectionFailed = computed(() => {
    if (!this.server) {
      return this.collectionService.failed();
    }
    return this.collectionLastRun()?.status === 'FAILED';
  });

  /**
   * Signaux de veille technologique du collaborateur.
   *
   * En mode **serveur**, ce sont les signaux que le serveur a projetés à
   * partir des exigences de marché réellement consultées : ils portent
   * leur provenance complète. En mode **démonstration**, ce sont des
   * fixtures isolées, stockées localement — et rien d'autre.
   *
   * L'interface ne fabrique jamais de signal : elle ne fait que nommer
   * ce que le serveur a produit, ou ce que la vitrine de démonstration
   * contient.
   */
  readonly techSignals = computed(() =>
    this.server ? this.server.techSignals() : this.techWatchService.signals(),
  );
  readonly notifications = computed(() =>
    this.server ? this.server.notifications() : this.notificationService.notifications(),
  );
  readonly auditEntries = computed(() =>
    this.server ? this.server.auditEntries() : this.auditService.entries(),
  );

  readonly unreadNotifications = computed(() => {
    const role = this.auth.role();
    if (!role) {
      return 0;
    }
    if (this.server) {
      return this.server.notifications().filter((notification) => !notification.read).length;
    }
    return this.notificationService.unreadFor(
      role,
      this.profileService.employeeId(),
      this.demoTeamIds() ?? undefined,
    );
  });

  /* ---------------------------------------------------------------- *
   * Lectures utilitaires
   * ---------------------------------------------------------------- */

  programFor(requestId: string): TrainingProgram | undefined {
    return this.programs().find((program) => program.requestId === requestId);
  }

  /**
   * Titre lisible d'un parcours.
   *
   * Le curriculum est la source du titre ; en attendant son chargement, ou
   * s'il est absent, l'objet de la demande prend le relais. Un identifiant
   * technique ne doit jamais être présenté à l'utilisateur comme un titre.
   */
  parcoursTitle(requestId: string): string {
    const programme = this.programFor(requestId);
    if (programme?.title) {
      return programme.title;
    }
    return this.requestById(requestId)?.subject ?? 'Parcours';
  }

  progressFor(requestId: string): TrainingProgress | undefined {
    return this.progresses().find((progress) => progress.requestId === requestId);
  }

  requestById(requestId: string): TrainingRequest | undefined {
    return this.requests().find((request) => request.id === requestId);
  }

  /**
   * Un écart précis. En mode serveur, l'écart vient de la base : le détail
   * d'un écart réel n'a jamais à être cherché dans le jeu de démonstration.
   */
  gapById(gapId: string): SkillGap | undefined {
    if (this.server) {
      return this.gaps().find((gap) => gap.id === gapId);
    }
    return this.gapService.byId(gapId);
  }

  skillByCode(code: string): SkillEstimate | undefined {
    return this.skills().find((skill) => skill.code === code);
  }

  evaluationFor(requestId: string): EvaluationRecord | undefined {
    return this.evaluations()
      .filter((record) => record.requestId === requestId)
      .sort((a, b) => b.attempt - a.attempt)[0];
  }

  reportFor(evaluationId: string): EvaluationReport | undefined {
    return this.evaluationReports().find((report) => report.evaluationId === evaluationId);
  }

  certificateFor(requestId: string): Certificate | undefined {
    return this.certificates().find((certificate) => certificate.requestId === requestId);
  }

  certificateById(id: string): Certificate | undefined {
    return this.certificates().find((certificate) => certificate.id === id);
  }

  eventsForSkill(code: string): CollectionEvent[] {
    return this.collectionEvents().filter((event) => event.skillCodes.includes(code));
  }

  historyFor(code: string): SkillHistoryEntry[] {
    return this.skillHistory().filter((entry) => entry.skillCode === code);
  }

  notificationsForCurrentRole(): AppNotification[] {
    const role = this.auth.role();
    if (this.server) {
      return this.server.notifications();
    }
    return role
      ? this.notificationService.forRole(
          role,
          this.profileService.employeeId(),
          this.demoTeamIds() ?? undefined,
        )
      : [];
  }

  sourcesByStatus(status: DataSource['status']): DataSource[] {
    return this.dataSources().filter((source) => source.status === status);
  }

  runs(limit = 10): CollectionRun[] {
    return this.collectionRuns().slice(0, limit);
  }

  auditFor(target: string): AuditEntry[] {
    if (this.server) {
      return this.server.auditEntries().filter((entry) => entry.target === target);
    }
    return this.auditService.forTarget(target);
  }

  /**
   * Collaborateurs directs de l'encadrant connecté (démonstration hors ligne).
   *
   * Le cloisonnement est une règle du **serveur** : en mode serveur, l'API
   * filtre déjà, et l'interface ne retranche rien. Ici, la démonstration le
   * reflète à partir des données de démonstration. `null` signifie « aucun
   * encadrant connecté » : aucune restriction n'est alors appliquée.
   */
  private readonly demoTeamIds = computed<Set<string> | null>(() => {
    const user = this.auth.user();
    if (!user || user.role !== 'MANAGER') {
      return null;
    }
    return new Set(
      this.directoryTeam
        .filter((member) => member.managerId === user.id)
        .map((member) => member.id),
    );
  });

  /**
   * Politique de consentement : partage au superviseur.
   *
   * Le retrait du consentement prend effet immédiatement (CDC §12) : les
   * projections nominatives vers le superviseur (suivi, résultats,
   * certificats) sont suspendues pour l'employé concerné. Le workflow de
   * validation du curriculum reste inchangé : le superviseur doit pouvoir
   * statuer sur la demande qu'il reçoit.
   */
  private readonly supervisorBlocked = computed(() => {
    if (this.server) {
      // Le serveur applique lui-même la règle de partage : ce qu'il
      // renvoie est déjà conforme, rien ne doit être retranché ici.
      return new Set<string>();
    }
    const employeeIds = new Set<string>([
      ...Object.keys(this.profileService.profiles()),
      ...this.requests().map((request) => request.employeeId),
    ]);
    const equipe = this.demoTeamIds();
    return new Set(
      Array.from(employeeIds).filter(
        (employeeId) =>
          !this.profileService.consentFor(employeeId) ||
          (equipe !== null && !equipe.has(employeeId)),
      ),
    );
  });

  /**
   * Équipe superviseur dérivée du workflow réel.
   *
   * Les mêmes demandes, progrès, résultats et certificats alimentent le
   * tableau de bord, le suivi et la fiche d'équipe. Un collaborateur sans
   * partage explicite avec son superviseur n'y apparaît pas.
   */
  readonly supervisorTeam = computed<TeamMember[]>(() => {
    const blocked = this.supervisorBlocked();
    const employeeIds = new Set<string>([
      ...this.requests().map((request) => request.employeeId),
      ...this.certificates().map((certificate) => certificate.employeeId),
      ...this.evaluationReports()
        .map((report) => this.employeeOfReport(report))
        .filter(Boolean),
      // En mode serveur, l'encadrant connaît aussi les collaborateurs qui
      // partagent leurs compétences sans avoir encore de parcours.
      ...(this.server ? this.server.teamMembers().map((membre) => membre.employeeId) : []),
    ]);

    return Array.from(employeeIds)
      .filter((employeeId) => !blocked.has(employeeId))
      .map((employeeId) => {
        // En mode serveur, l'identité professionnelle vient de l'espace
        // d'encadrement : ni compétences, ni adresse e-mail ne sont devinées.
        const membre = this.server
          ? this.server.teamMembers().find((item) => item.employeeId === employeeId)
          : undefined;
        const profile = this.server ? undefined : this.profileService.profileFor(employeeId);
        const requests = this.requests()
          .filter((request) => request.employeeId === employeeId)
          .sort((a, b) => b.requestedAt.localeCompare(a.requestedAt));
        const activeRequest = requests.find((request) => request.status === 'IN_PROGRESS');
        const progress = activeRequest ? this.progressFor(activeRequest.id) : undefined;
        // En mode serveur, les compétences d'un autre collaborateur sont lues
        // sur l'espace d'encadrement : le serveur filtre l'équipe et le
        // consentement de partage.
        const skills = this.server
          ? this.server
              .teamSkills()
              .filter((skill) => skill.employeeId === employeeId)
              .map((skill) => ({
                code: skill.code,
                label: skill.label,
                level: skill.level,
                target: skill.target,
                confidence: skill.confidence,
                source: skill.source,
              }))
          : this.profileService.skillsFor(employeeId);
        const certificates = this.certificates().filter(
          (certificate) => certificate.employeeId === employeeId,
        );
        const reports = this.evaluationReports()
          .filter((report) => this.employeeOfReport(report) === employeeId)
          .sort((a, b) => b.at.localeCompare(a.at));
        const lastReport = reports[0];
        // Même règle que la moyenne personnelle : une compétence sans niveau
        // (non évaluée) n'entre pas dans la moyenne. Un collaborateur sans
        // aucun niveau n'est pas compté comme un 0.
        const niveaux = skills
          .map((skill) => skill.level)
          .filter((level): level is number => level !== null);
        const averageLevel =
          niveaux.length === 0
            ? null
            : Math.round(niveaux.reduce((sum, level) => sum + level, 0) / niveaux.length);

        return {
          id: employeeId,
          name:
            membre?.name ||
            (profile ? `${profile.firstName} ${profile.lastName}`.trim() : '') ||
            requests[0]?.employeeName ||
            certificates[0]?.employeeName ||
            reports[0]?.employeeName ||
            'Collaborateur',
          email: profile?.email ?? '',
          role: 'EMPLOYEE' as const,
          jobTitle: membre?.jobTitle ?? profile?.jobTitle ?? '',
          department: membre?.department ?? profile?.department ?? '',
          status: membre?.status ?? ('ACTIVE' as const),
          skillsTracked: skills.length,
          averageLevel,
          certifications: certificates.length,
          activeFormation: activeRequest
            ? (this.programFor(activeRequest.id)?.title ?? activeRequest.subject)
            : undefined,
          formationProgress: activeRequest?.progressPercent ?? 0,
          lastEvaluation: lastReport
            ? {
                method: lastReport.method,
                score: lastReport.score,
                decision: lastReport.decision,
                at: lastReport.at,
              }
            : undefined,
          skills: skills.map((skill) => ({
            code: skill.code,
            label: skill.label,
            level: skill.level,
            target: skill.target,
            confidence: skill.confidence,
            source: skill.source,
          })),
          lastActivityAt:
            progress?.lastActivityAt ?? requests[0]?.requestedAt ?? certificates[0]?.issuedAt,
        } satisfies TeamMember;
      })
      .sort((a, b) => a.name.localeCompare(b.name, 'fr'));
  });

  /** Parcours en cours visibles par le superviseur (consentement respecté). */
  readonly supervisorInProgress = computed(() => {
    const blocked = this.supervisorBlocked();
    return this.trainingInProgress().filter((request) => !blocked.has(request.employeeId));
  });

  /**
   * Collaborateur concerné par un résultat.
   *
   * Les résultats d'équipe portent leur collaborateur ; les résultats
   * personnels sont rattachés à la demande qui les a produits.
   */
  private employeeOfReport(report: EvaluationReport): string {
    return report.employeeId ?? this.requestById(report.requestId)?.employeeId ?? '';
  }

  /** Rapports d'évaluation visibles par le superviseur (consentement respecté). */
  readonly supervisorReports = computed(() => {
    const blocked = this.supervisorBlocked();
    return this.evaluationReports().filter(
      (report) => !blocked.has(this.employeeOfReport(report)),
    );
  });

  /** Certificats visibles par le superviseur (consentement respecté). */
  readonly supervisorCertificates = computed(() => {
    const blocked = this.supervisorBlocked();
    return this.certificates().filter((certificate) => !blocked.has(certificate.employeeId));
  });

  /**
   * Suivi agrégé des formations, sans donnée nominative côté RH.
   *
   * Les compteurs viennent du **serveur** quand il est présent : l'encadrant
   * ne consulte pas l'espace personnel d'un collaborateur, il lit le suivi
   * que l'API calcule pour son équipe. Sans cela, un parcours terminé
   * s'afficherait « 0 % », « 0 / 0 » et « 0 h ».
   */
  readonly followUps = computed<TrainingFollowUp[]>(() => {
    const blocked = this.supervisorBlocked();
    return this.requests()
      .filter((request) => !blocked.has(request.employeeId))
      .map((request) => {
      const program = this.programFor(request.id);
      const progress = this.progressFor(request.id);
      const done =
        request.unitsDone ?? progress?.units.filter((unit) => unit.status === 'DONE').length ?? 0;
      const total = request.unitsTotal ?? progress?.units.length ?? 0;
      const minutes = request.minutesSpent ?? progress?.minutesSpent ?? 0;
      const report = request.evaluationId ? this.reportFor(request.evaluationId) : undefined;
      const score = request.evaluationScore ?? report?.score;
      const echec = report ? report.decision === 'ECHOUE' : request.evaluationPassed === false;
      return {
        id: request.id,
        employee: request.employeeName,
        employeeId: request.employeeId,
        formationTitle: program?.title ?? request.skillLabel,
        format: request.format,
        status:
          request.status === 'PENDING'
            ? 'PENDING_APPROVAL'
            : request.status === 'IN_PROGRESS'
              ? 'IN_PROGRESS'
              : request.status === 'COMPLETED'
                ? echec
                  ? 'FAILED'
                  : 'COMPLETED'
                : 'NOT_STARTED',
        progress: request.progressPercent,
        unitsDone: done,
        unitsTotal: total,
        minutesSpent: minutes,
        lastEvaluation: score,
        updatedAt: progress?.lastActivityAt ?? request.requestedAt,
      } satisfies TrainingFollowUp;
      });
  });

  /* ---------------------------------------------------------------- *
   * Actions — chaque domaine reste maître de sa règle
   *
   * En mode serveur, l'action est exécutée par l'API : la décision, le
   * score et le statut qui en découlent sont ceux du serveur. La façade
   * se contente d'attendre et de rafraîchir l'état.
   * ---------------------------------------------------------------- */

  generateTrainingForGap(
    gapId: string,
    format?: TrainingFormat,
  ): MaybePromise<TrainingRequest | undefined> {
    if (this.server) {
      const gap = this.server.gaps().find((item) => item.id === gapId);
      if (!gap) {
        return undefined;
      }
      return this.server.createTrainingRequest(
        gap.id,
        format ?? gap.recommendedFormats[0] ?? 'PRACTICAL',
      );
    }
    const employeeId = this.profileService.employeeId();
    const gap = this.gapService.byId(gapId, employeeId);
    if (!gap || !employeeId) {
      return undefined;
    }
    return this.trainingService.generateForGap({ gap, format });
  }

  approveTraining(requestId: string, note: string): MaybePromise<void> {
    if (this.server) {
      return this.server
        .decideTrainingRequest(requestId, { decision: 'APPROVE', note })
        .then(() => undefined);
    }
    this.trainingService.approve(requestId, note);
  }

  rejectTraining(requestId: string, reason: string): MaybePromise<void> {
    if (this.server) {
      return this.server
        .decideTrainingRequest(requestId, { decision: 'REJECT', note: reason })
        .then(() => undefined);
    }
    this.trainingService.reject(requestId, reason);
  }

  modifyTraining(input: {
    requestId: string;
    note: string;
    removedUnitIds: string[];
    adjustedHours?: number;
  }): MaybePromise<void> {
    if (this.server) {
      return this.server
        .decideTrainingRequest(input.requestId, {
          decision: 'CHANGES',
          note: input.note,
          removed_unit_ids: input.removedUnitIds,
          adjusted_hours: input.adjustedHours ?? null,
        })
        .then(() => undefined);
    }
    this.trainingService.requestChanges(input);
  }

  /**
   * Demande une recomposition du curriculum par l'agent formateur.
   *
   * L'appel au modèle se fait **côté serveur**, dans le worker : le
   * navigateur ne joint aucun modèle, et n'appelle aucun fournisseur.
   * La méthode renvoie un état lisible : un travail en attente n'est
   * jamais présenté comme un curriculum.
   */
  regenerateTrainingProgram(requestId: string): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .regenerateTrainingProgram(requestId)
        .then((etat) => ({ ok: etat.statut !== 'INDISPONIBLE', message: etat.message }))
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error
              ? error.message
              : 'La recomposition du curriculum n’a pas pu être demandée.',
        }));
    }
    return {
      ok: false,
      message:
        'La recomposition par un agent n’est disponible qu’en mode serveur : le parcours écrit par les règles du serveur reste appliqué.',
    };
  }

  /* ------------------------------------------------------------------ *
   * Contenu pédagogique rédigé par un agent
   * ------------------------------------------------------------------ */

  /**
   * Demande à l'agent formateur d'écrire le **contenu** du parcours.
   *
   * L'appel au modèle se fait côté serveur, dans le worker. Le parcours
   * déterministe reste appliqué tant que l'agent n'a rien produit : une
   * demande ne retire jamais le filet de sécurité.
   */
  requestTrainingAiContent(requestId: string): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .requestTrainingAiContent(requestId)
        .then((etat) => ({ ok: etat.statut !== 'INDISPONIBLE', message: etat.message }))
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error
              ? error.message
              : 'La rédaction du contenu n’a pas pu être demandée.',
        }));
    }
    return {
      ok: false,
      message:
        'La rédaction du contenu par un agent n’est disponible qu’en mode serveur : le parcours écrit par les règles du serveur reste appliqué.',
    };
  }

  /**
   * État du contenu pédagogique rédigé pour un parcours.
   *
   * Un contenu en préparation est dit « en préparation » : il n'est
   * jamais présenté comme rédigé.
   */
  trainingAiContent(requestId: string): MaybePromise<ServerContentAgent | undefined> {
    return this.server?.trainingAiContent(requestId);
  }

  /* ------------------------------------------------------------------ *
   * Tuteur conversationnel
   * ------------------------------------------------------------------ */

  /**
   * Conversation du tuteur sur une unité.
   *
   * Elle est **conservée côté serveur** : elle survit à un rechargement de
   * page. En mode démonstration, elle est absente : l'interface ne
   * simule alors **aucun** tuteur, elle affiche simplement qu'il n'y a
   * pas de service.
   */
  tutorConversation(requestId: string, unitId: string): MaybePromise<TutorConversation | undefined> {
    return this.server?.tutorConversation(requestId, unitId);
  }

  /**
   * Envoie un message au tuteur.
   *
   * Le message est conservé immédiatement, avant l'appel au modèle : la
   * conversation ne perd jamais un tour, même si la réponse échoue.
   */
  sendTutorMessage(
    requestId: string,
    unitId: string,
    message: string,
  ): MaybePromise<TutorConversation | undefined> {
    return this.server?.sendTutorMessage(requestId, unitId, message);
  }

  /* ------------------------------------------------------------------ *
   * Exigences professionnelles du marché
   * ------------------------------------------------------------------ */

  /**
   * Charge l'état de la veille métier.
   *
   * Elle porte sur le **marché** : chaque exigence affichée vient d'une
   * source réellement consultée, et l'interface ne la recompose pas.
   */
  loadVeilleMetier(): MaybePromise<ServerVeilleMetierEtat | undefined> {
    return this.server?.loadVeilleMetier();
  }

  /**
   * Exigences professionnelles du marché, pour un écart du collaborateur.
   *
   * Chaque exigence porte **sa source** : l'adresse, la date de
   * publication, la date de consultation, et le modèle qui l'a formulée.
   */
  gapMarketRequirements(gapId: string): MaybePromise<MarketRequirement[]> {
    return this.server?.gapMarketRequirements(gapId) ?? [];
  }

  startTraining(requestId: string): MaybePromise<void> {
    if (this.server) {
      return this.server.startTraining(requestId);
    }
    if (this.myRequestById(requestId)) {
      this.trainingService.start(requestId);
    }
  }

  completeTrainingUnit(
    requestId: string,
    unitId: string,
    minutes?: number,
  ): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .completeTrainingUnit(requestId, unitId)
        .then(() => ({ ok: true, message: 'Unité terminée et temps crédité.' }))
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error
              ? error.message
              : 'L’unité n’a pas pu être terminée.',
        }));
    }
    if (!this.myRequestById(requestId)) {
      return { ok: false, message: 'Parcours introuvable dans votre espace.' };
    }
    return this.trainingService.completeUnit(requestId, unitId, { minutes });
  }

  /**
   * Corrige les réponses d'un deck de drills.
   *
   * En mode serveur, la correction est faite par le serveur : le navigateur
   * n'envoie que les index choisis et reçoit le verdict. En mode
   * démonstration, la correction est locale et déterministe : elle porte sur
   * le jeu de données embarqué, pas sur une inference.
   */
  submitDrillAnswers(
    requestId: string,
    deckId: string,
    answers: Record<string, number[]>,
  ): MaybePromise<DrillVerdict> {
    if (this.server) {
      return this.server.submitDrillAnswers(requestId, deckId, answers);
    }
    return this.localDrillVerdict(requestId, deckId, answers);
  }

  /**
   * Correction déterministe locale, réservée au mode démonstration.
   *
   * Elle applique exactement les règles du serveur : une question libre
   * sort du calcul de maîtrise, une question à choix multiples n'est juste
   * que si les index attendus sont exactement ceux retenus.
   */
  private localDrillVerdict(
    requestId: string,
    deckId: string,
    answers: Record<string, number[]>,
  ): DrillVerdict {
    const program = this.programFor(requestId) as unknown as
      | {
          drillSets?: {
            id: string;
            masteryThreshold?: number;
            drills?: DrillQuestion[];
          }[];
        }
      | undefined;
    const deck = program?.drillSets?.find((item) => item.id === deckId);
    if (!deck) {
      throw new Error('Deck de drills introuvable dans votre espace.');
    }
    const results = (deck.drills ?? []).map((question) => {
      const attendus = [...(question.correctIndexes ?? [])].sort((a, b) => a - b);
      const retenus = [...(answers[question.id] ?? [])].sort((a, b) => a - b);
      const gradable = attendus.length > 0;
      const correct =
        gradable &&
        retenus.length === attendus.length &&
        retenus.every((value) => attendus.includes(value));
      return {
        id: question.id,
        correct,
        answered: retenus.length > 0,
        gradable,
        picked: retenus,
        correctIndexes: attendus,
        explanation: question.explanation ?? '',
      };
    });
    const gradables = results.filter((resultat) => resultat.gradable);
    const justes = gradables.filter((resultat) => resultat.correct).length;
    const repondues = gradables.filter((resultat) => resultat.answered).length;
    const score = gradables.length === 0 ? 0 : Math.round((justes / gradables.length) * 100);
    const threshold = deck.masteryThreshold ?? 80;
    return {
      deckId,
      score,
      threshold,
      passed: gradables.length > 0 && repondues === gradables.length && score >= threshold,
      answered: repondues,
      total: gradables.length,
      results,
    };
  }

  /** Transmet la preuve d'une étape à l'agent d'analyse et renvoie son verdict. */
  verifyTrainingStep(input: {
    requestId: string;
    unitId: string;
    unitTitle: string;
    format: TrainingFormat;
    notions: string[];
    evidence: StepEvidence;
    employeeId?: string;
  }): MaybePromise<StepVerification> {
    const request = this.myRequestById(input.requestId);
    if (!request) {
      throw new Error('Parcours introuvable dans votre espace.');
    }
    if (this.server) {
      return this.server
        .submitStepEvidence(input.requestId, this.evidencePayload(input))
        .then((preuve) => this.serverStepVerdict(input.requestId, input.unitId, input.format, preuve));
    }
    return this.stepVerificationService.verify({ ...input, employeeId: request.employeeId });
  }

  /** Charge utile d'une preuve d'étape, dans la forme attendue par l'API. */
  private evidencePayload(input: {
    unitId: string;
    evidence: StepEvidence;
  }): {
    unit_id: string;
    narrative: string;
    duration_minutes: number;
    kind: string;
    steps: { label: string; done?: boolean; detail?: string }[];
    criteria: { label: string; done?: boolean; detail?: string }[];
    decisions: { label: string; done?: boolean; detail?: string }[];
    commands: string[];
    outputs: string[];
  } {
    const evidence = input.evidence;
    const items = (list: StepEvidenceItem[] | undefined) =>
      (list ?? []).map((item) => ({
        label: item.label,
        done: item.done,
        detail: item.detail,
      }));
    return {
      unit_id: input.unitId,
      narrative: evidence.narrative ?? '',
      duration_minutes: evidence.durationMinutes ?? 0,
      kind: evidence.kind === 'COMMANDES' ? 'COMMANDES' : 'CRITERIA',
      steps: items(evidence.steps),
      criteria: items(evidence.criteria),
      decisions: items(evidence.decisions),
      commands: evidence.commands ?? [],
      outputs: evidence.outputs ?? [],
    };
  }

  /** Verdict du serveur pour une preuve d'étape déposée. */
  private serverStepVerdict(
    requestId: string,
    unitId: string,
    format: TrainingFormat,
    preuve: ServerStepEvidence,
  ): StepVerification {
    const verdict: StepVerdict =
      preuve.verdict === 'VALIDE'
        ? 'VALIDE'
        : preuve.verdict === 'INCOMPLET'
          ? 'INCOMPLET'
          : 'REJETE';
    return {
      id: preuve.id,
      employeeId: this.profileService.employeeId(),
      requestId,
      unitId,
      unitTitle: '',
      format,
      at: preuve.created_at,
      verdict,
      score: preuve.score,
      confidence: preuve.confidence,
      checked: preuve.checked ?? [],
      gaps: preuve.gaps ?? [],
      feedback: preuve.feedback,
      reviewed: [],
      agent: 'Serveur',
    };
  }

  /**
   * Verdicts des preuves d'étape d'un parcours.
   *
   * En mode serveur, l'historique des verdicts vient de la base : le
   * collaborateur relit exactement ce que l'agent a réellement écrit sur
   * ses preuves.
   */
  stepVerifications(requestId: string): StepVerification[] {
    if (!this.server) {
      const employeeId = this.profileService.employeeId();
      return this.stepVerificationService.forRequestFor(requestId, employeeId);
    }
    const format = this.requestById(requestId)?.format ?? ('PRACTICAL' as TrainingFormat);
    return (this.server.stepEvidenceByRequest()[requestId] ?? [])
      .map((preuve) => this.serverStepVerdict(requestId, preuve.unit_id, format, preuve))
      .sort((a, b) => b.at.localeCompare(a.at));
  }

  lastStepVerification(requestId: string, unitId: string): StepVerification | undefined {
    return this.stepVerifications(requestId).find((item) => item.unitId === unitId);
  }

  /**
   * Enregistre les notes libres du collaborateur sur une unité.
   *
   * En mode serveur, les notes sont conservées par la progression : elles
   * relisent à la prochaine ouverture du parcours.
   */
  saveTrainingNotes(requestId: string, unitId: string, notes: string): MaybePromise<void> {
    if (this.server) {
      return this.server
        .saveUnitNotes(requestId, unitId, notes)
        .then(() => undefined)
        .catch(() => undefined);
    }
    if (this.myRequestById(requestId)) {
      this.trainingService.saveNotes(requestId, unitId, notes);
    }
    return undefined;
  }

  submitCapstone(requestId: string, proof: string): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .submitCapstone(requestId, proof)
        .then(() => ({ ok: true, message: 'Preuve de fin déposée.' }))
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error ? error.message : 'La preuve de fin a été refusée.',
        }));
    }
    if (!this.myRequestById(requestId)) {
      return { ok: false, message: 'Parcours introuvable dans votre espace.' };
    }
    return this.trainingService.submitCapstone(requestId, proof);
  }

  completeTraining(requestId: string): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .closeTraining(requestId)
        .then(() => ({ ok: true, message: 'Parcours clôturé.' }))
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error ? error.message : 'Le parcours n’a pas pu être clôturé.',
        }));
    }
    if (!this.myRequestById(requestId)) {
      return { ok: false, message: 'Parcours introuvable dans votre espace.' };
    }
    return this.trainingService.complete(requestId);
  }

  completionState(requestId: string): { ready: boolean; missing: string[]; missingUnits: string[] } {
    if (this.server) {
      const progress = this.progressFor(requestId);
      const program = this.programFor(requestId);
      const units = program ? this.programUnits(program) : [];
      const missingUnits = units
        .filter((unit) => {
          const done = progress?.units.find((item) => item.unitId === unit.id)?.status === 'DONE';
          return !done;
        })
        .map((unit) => unit.id);
      const capstoneDone = progress?.capstoneSubmitted === true;
      const ready = missingUnits.length === 0 && capstoneDone;
      return {
        ready,
        missing: ready
          ? []
          : [
              ...(missingUnits.length > 0 ? ['Unités à terminer'] : []),
              ...(capstoneDone ? [] : ['Preuve de fin à déposer']),
            ],
        missingUnits,
      };
    }
    if (!this.myRequestById(requestId)) {
      return { ready: false, missing: ['Parcours introuvable'], missingUnits: [] };
    }
    return this.trainingService.completionState(requestId);
  }

  /** Unités du parcours, quel que soit le format. */
  private programUnits(program: TrainingProgram): { id: string }[] {
    const unites = program as unknown as {
      episodes?: { id: string }[];
      modules?: { id: string }[];
      labs?: { id: string }[];
      missions?: { id: string }[];
      scenarios?: { id: string }[];
      sessions?: { id: string }[];
      workshops?: { id: string }[];
      units?: { id: string }[];
    };
    return (
      unites.episodes ??
      unites.modules ??
      unites.labs ??
      unites.missions ??
      unites.scenarios ??
      unites.sessions ??
      unites.workshops ??
      unites.units ??
      []
    );
  }

  /**
   * Une évaluation ne s'ouvre qu'après la fin réelle de la formation.
   *
   * En mode serveur, la règle est celle du serveur : la demande doit être
   * terminée et aucun certificat ne doit avoir été délivré. Les libellés
   * restent identiques à ceux de la démonstration, pour que l'utilisateur
   * ne voie pas de différence entre les deux modes.
   */
  canEvaluate(requestId: string): { allowed: boolean; reason: string } {
    if (!this.server) {
      return this.evaluationService.canEvaluate(requestId);
    }
    const request = this.myRequestById(requestId);
    if (!request) {
      return { allowed: false, reason: 'Demande de formation introuvable.' };
    }
    if (request.status !== 'COMPLETED') {
      return {
        allowed: false,
        reason: 'L’évaluation est accessible uniquement après la fin complète de la formation.',
      };
    }
    if (this.myCertificateFor(requestId)) {
      return {
        allowed: false,
        reason:
          'Un certificat a déjà été délivré pour cette formation : aucune nouvelle évaluation n’est nécessaire.',
      };
    }
    return { allowed: true, reason: '' };
  }

  openEvaluation(
    requestId: string,
    method: EvaluationMethod,
  ): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .openEvaluation(requestId, method)
        .then(() => ({ ok: true, message: 'Épreuve ouverte.' }))
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error ? error.message : 'L’épreuve n’a pas pu être ouverte.',
        }));
    }
    if (!this.myRequestById(requestId)) {
      return { ok: false, message: 'Formation introuvable dans votre espace.' };
    }
    return this.evaluationService.open(requestId, method);
  }

  /** Nombre de tentatives d'évaluation déjà faites sur cette formation. */
  evaluationAttempts(requestId: string): number {
    if (this.server) {
      return this.evaluations().filter((record) => record.requestId === requestId).length;
    }
    return this.myRequestById(requestId)
      ? this.evaluationService.attempts(requestId)
      : 0;
  }

  startEvaluation(requestId: string): MaybePromise<void> {
    if (this.server) {
      return this.server.startEvaluation(requestId);
    }
    if (this.myRequestById(requestId)) {
      this.evaluationService.start(requestId);
    }
  }

  saveEvaluationAnswers(requestId: string, answers: EvaluationAnswers): MaybePromise<void> {
    if (this.server) {
      return Promise.resolve();
    }
    if (this.myRequestById(requestId)) {
      this.evaluationService.saveAnswers(requestId, answers);
    }
  }

  /** Brouillon de réponses en cours de passation (conservé à la navigation). */
  evaluationDraft(evaluationId: string): EvaluationAnswers {
    if (this.server) {
      const evaluation = this.evaluations().find((record) => record.id === evaluationId);
      return (evaluation?.answers ?? {}) as EvaluationAnswers;
    }
    const evaluation = this.myEvaluationById(evaluationId);
    return evaluation ? this.evaluationService.draft(evaluationId) : {};
  }

  saveEvaluationDraft(
    evaluationId: string,
    answers: EvaluationAnswers,
  ): MaybePromise<void> {
    if (this.server) {
      return this.server.saveEvaluationDraft(evaluationId, answers as Record<string, unknown>);
    }
    if (this.myEvaluationById(evaluationId)) {
      this.evaluationService.saveDraft(evaluationId, answers);
    }
  }

  submitEvaluation(
    requestId: string,
    answers: EvaluationAnswers,
  ): MaybePromise<EvaluationReport | undefined> {
    if (this.server) {
      return this.server.submitEvaluation(requestId, answers as Record<string, unknown>);
    }
    if (!this.myRequestById(requestId)) {
      return undefined;
    }
    return this.evaluationService.submit(requestId, answers);
  }

  finalizeEvaluation(evaluationId: string): MaybePromise<{ outcome: string }> {
    if (this.server) {
      return this.server.finalizeEvaluation(evaluationId);
    }
    if (!this.myEvaluationById(evaluationId)) {
      return { outcome: 'UNKNOWN' as const };
    }
    return this.certificationService.finalize(evaluationId);
  }

  /**
   * Origine d'une épreuve, et modèle qui l'a composée.
   *
   * L'information vient du **serveur**. En mode démonstration, la route
   * n'existe pas : le service le dit franchement, plutôt que de fabriquer
   * une origine.
   */
  evaluationOrigin(
    evaluationId: string,
  ): MaybePromise<{
    origin: 'DETERMINISTE' | 'AGENT';
    model: string | null;
    label: string;
    agentStatus: string;
    agentMessage: string;
  }> {
    if (this.server) {
      return this.server.evaluationOrigin(evaluationId);
    }
    return Promise.resolve({
      origin: 'DETERMINISTE' as const,
      model: null,
      label: 'Épreuve construite par les règles du serveur',
      agentStatus: 'NON_DEMANDE',
      agentMessage: 'Cette information n’est disponible qu’en mode serveur.',
    });
  }

  /**
   * Relecture qualitative des réponses libres, et son état.
   *
   * L'information vient du **serveur**. En mode démonstration, la route
   * n'existe pas : le service le dit franchement, plutôt que de fabriquer
   * une appreciation.
   */
  evaluationRelecture(evaluationId: string): MaybePromise<EvaluationRelecture> {
    if (this.server) {
      return this.server.evaluationRelecture(evaluationId);
    }
    return Promise.resolve({
      status: 'NON_DEMANDE',
      message: 'La relecture de vos réponses n’est disponible qu’en mode serveur.',
      codeErreur: null,
      items: [],
      origin: null,
      model: null,
      generatedAt: null,
    });
  }

  /**
   * Relit l'épreuve dont la composition est en cours.
   *
   * L'épreuve passe par le statut `GENERATION` quand elle est confiée à
   * un agent : l'interface relit alors le serveur, elle ne devine pas
   * l'issue.
   */
  refreshEvaluation(evaluationId: string): MaybePromise<void> {
    if (this.server) {
      return this.server.refreshEvaluation(evaluationId);
    }
  }

  /**
   * Lance une collecte quotidienne.
   *
   * En mode serveur, la collecte est alimentée par le collecteur local :
   * l'interface ne déclenche pas d'exécution, elle relit le fil réel.
   */
  runDailyCollection(options: { simulateFailure?: boolean } = {}): MaybePromise<CollectionRun> {
    const server = this.server;
    if (server) {
      return server
        .refreshCollection()
        .then(() => server.collectionRuns()[0])
        .then(
          (run) =>
            run ?? {
              employeeId: this.profileService.employeeId(),
              id: 'collecte-aucune',
              kind: 'DAILY',
              startedAt: new Date().toISOString(),
              eventsCount: 0,
              newGaps: 0,
              status: 'PARTIAL',
              sourcesUsed: [],
            },
        );
    }
    return this.collectionService.runDailyCollection(options);
  }

  retryCollection(): MaybePromise<CollectionRun> {
    if (this.server) {
      return this.runDailyCollection();
    }
    return this.collectionService.retryLastFailure();
  }

  /**
   * Purge volontaire des données de collecte.
   *
   * L'opération est irréversible pour les données brutes : elle n'est
   * proposée qu'en mode serveur, où la collecte est réelle, et après une
   * confirmation explicite de l'utilisateur. Le serveur en rend un compte
   * rendu détaillé : ce qui a disparu et ce qui a été conservé.
   */
  purgeCollection(): MaybePromise<PurgeReport | null> {
    if (!this.server) {
      return null;
    }
    return this.server.purgeCollection();
  }

  /** Relit le fil de collecte (mode serveur uniquement). */
  refreshCollection(): MaybePromise<void> {
    if (!this.server) {
      return undefined;
    }
    return this.server.refreshCollection();
  }

  /** Relit l'état du collecteur ActivityWatch (mode serveur uniquement). */
  refreshCollector(): MaybePromise<CollectorStatus | undefined> {
    const server = this.server;
    if (!server) {
      return undefined;
    }
    return server.refreshCollector().then(() => server.collectorStatus());
  }

  /** Démarre la collecte ActivityWatch (mode serveur uniquement). */
  startCollector(): MaybePromise<CollectorStatus | undefined> {
    if (!this.server) {
      return undefined;
    }
    return this.server.startCollector();
  }

  /** Arrête la collecte ActivityWatch (mode serveur uniquement). */
  stopCollector(): MaybePromise<CollectorStatus | undefined> {
    if (!this.server) {
      return undefined;
    }
    return this.server.stopCollector();
  }

  /** Relève immédiatement ActivityWatch (mode serveur uniquement). */
  syncCollector(): MaybePromise<CollectorSyncReport | undefined> {
    if (!this.server) {
      return undefined;
    }
    return this.server.syncCollector();
  }

  /**
   * Transforme un signal de veille en écart actionnable.
   *
   * En mode **serveur**, c'est le serveur qui produit l'écart : il porte
   * la source réellement consultée, ses deux dates, et le niveau que le
   * collaborateur porte déjà dans son profil. L'interface ne fabrique
   * aucun écart — elle relaît le verdict, y compris le refus.
   *
   * En mode **démonstration**, l'écart est produit par les règles
   * locales de la vitrine : c'est une simulation assumée, isolée du mode
   * serveur.
   */
  promoteSignal(signalId: string): MaybePromise<{ ok: boolean; message: string }> {
    if (this.server) {
      return this.server
        .promoteTechSignal(signalId)
        .then((ecart) =>
          ecart
            ? {
                ok: true,
                message: `Écart créé sur ${ecart.skillLabel}. Il reste à l’évaluer : un signal ne prouve pas la maîtrise.`,
              }
            : {
                ok: false,
                message: 'Le signal n’a pas pu être transformé en écart.',
              },
        )
        .catch((error: unknown) => ({
          ok: false,
          message:
            error instanceof Error
              ? error.message
              : 'Le signal n’a pas pu être transformé en écart.',
        }));
    }
    return this.techWatchService.promote(signalId);
  }

  /**
   * Écarte un signal : il ne produira ni écart, ni formation.
   *
   * L'observation est **conservée** côté serveur : seul son état change.
   */
  dismissSignal(signalId: string): MaybePromise<void> {
    if (this.server) {
      return this.server.dismissTechSignal(signalId).then(() => undefined);
    }
    this.techWatchService.dismiss(signalId);
    return undefined;
  }

  markNotificationRead(id: string): MaybePromise<void> {
    if (this.server) {
      return this.server.markNotificationRead(id);
    }
    this.notificationService.markRead(id);
  }

  markAllNotificationsRead(): MaybePromise<void> {
    if (this.server) {
      return this.server.markAllNotificationsRead();
    }
    const role = this.auth.role();
    if (role) {
      this.notificationService.markAllRead(
        role,
        this.profileService.employeeId(),
        this.demoTeamIds() ?? undefined,
      );
    }
  }

  saveProfile(profile: OnboardingProfile): MaybePromise<void> {
    if (this.server) {
      return this.server.updateProfile(this.profilePayload(profile));
    }
    this.profileService.saveProfile(profile);
  }

  /**
   * Transmet le CV réel au serveur.
   *
   * Le serveur est l'autorité : il extrait le texte du document, relève les
   * termes cités et conserve l'analyse dans le profil. En mode
   * démonstration, le fichier n'est pas conservé — l'interface le signale.
   */
  uploadCv(file: File): MaybePromise<CvExtraction | undefined> {
    if (this.server) {
      return this.server.uploadCv(file);
    }
    return Promise.resolve(undefined);
  }

  /**
   * Transmet les réponses de l'entretien au serveur.
   *
   * Le serveur les conserve et recalcule le diagnostic : l'interface ne
   * conserve que ce qu'il renvoie. En mode démonstration, aucune réponse
   * n'est conservée et l'interface le signale.
   */
  saveInterview(payload: {
    answers: Record<string, string>;
    statuses: Record<string, string>;
    relances?: Record<string, number>;
  }): MaybePromise<InterviewSession | undefined> {
    if (this.server) {
      return this.server.saveInterview(payload);
    }
    return Promise.resolve(undefined);
  }

  /**
   * Demande une relance contextuelle au serveur.
   *
   * Le serveur reste l'autorité : il compte les relances, refuse la
   * troisième, et décide si un travail part dans la file. En mode
   * démonstration, aucune relance serveur n'existe : l'interface garde la
   * question déterministe du questionnaire local.
   */
  requestRelance(theme: string, reponse: string): MaybePromise<InterviewRelance | undefined> {
    if (this.server) {
      return this.server.requestRelance(theme, reponse);
    }
    return Promise.resolve(undefined);
  }

  /** État courant d'une relance, sans rien déclencher. */
  refreshRelance(theme: string): MaybePromise<InterviewRelance | undefined> {
    if (this.server) {
      return this.server.refreshRelance(theme);
    }
    return Promise.resolve(undefined);
  }

  /**
   * Demande au serveur la question contextuelle d'un thème.
   *
   * Le serveur choisit le chemin de transfert : s'il n'est pas autorisé,
   * il ne dépose aucun travail et sert la question du questionnaire, en
   * le disant. En mode démonstration, la question locale reste affichée.
   */
  requestInterviewContextQuestion(theme: string): MaybePromise<InterviewContextQuestion | undefined> {
    if (this.server) {
      return this.server.requestInterviewContextQuestion(theme);
    }
    return Promise.resolve(undefined);
  }

  /** État de la question contextuelle d'un thème, sans rien déclencher. */
  refreshInterviewContextQuestion(theme: string): MaybePromise<InterviewContextQuestion | undefined> {
    if (this.server) {
      return this.server.refreshInterviewContextQuestion(theme);
    }
    return Promise.resolve(undefined);
  }

  updateProfile(patch: Partial<OnboardingProfile>): MaybePromise<void> {
    if (this.server) {
      return this.server.updateProfile(this.profilePayload(patch));
    }
    this.profileService.updateProfile(patch);
  }

  /**
   * Modifie un consentement.
   *
   * Les trois consentements sont distincts : l'un autorise la collecte,
   * l'autre le partage avec le superviseur, le troisième le transfert vers
   * le fournisseur IA (Groq, hors Union européenne). En mode serveur, la
   * demande part sur la route dédiée et chaque modification est journalisée.
   */
  setConsent(patch: {
    collect?: boolean;
    shareWithSupervisor?: boolean;
    aiTransfer?: boolean;
  }): MaybePromise<void> {
    if (this.server) {
      return this.server.updateConsent({
        ...(patch.collect === undefined ? {} : { collect: patch.collect }),
        ...(patch.shareWithSupervisor === undefined
          ? {}
          : { share_with_supervisor: patch.shareWithSupervisor }),
        ...(patch.aiTransfer === undefined ? {} : { ai_transfer: patch.aiTransfer }),
      });
    }
    const current = this.profile().consent;
    this.profileService.updateProfile({
      consent: {
        ...current,
        ...patch,
        at: new Date().toISOString(),
      },
    });
  }

  /** Charge utile du profil, dans la forme attendue par l'API. */
  private profilePayload(profile: Partial<OnboardingProfile>): Record<string, unknown> {
    const payload: Record<string, unknown> = {};
    if (profile.firstName !== undefined) {
      payload['first_name'] = profile.firstName;
    }
    if (profile.lastName !== undefined) {
      payload['last_name'] = profile.lastName;
    }
    if (profile.email !== undefined) {
      payload['email'] = profile.email;
    }
    if (profile.department !== undefined) {
      payload['department'] = profile.department;
    }
    if (profile.jobTitle !== undefined) {
      payload['job_title'] = profile.jobTitle;
    }
    if (profile.domain !== undefined) {
      payload['domain'] = profile.domain;
    }
    if (profile.tools !== undefined) {
      payload['tools'] = profile.tools;
    }
    if (profile.objectives !== undefined) {
      payload['goals'] = profile.objectives.join('\n');
    }
    return payload;
  }

  /**
   * Charge l'espace du rôle connecté depuis le serveur.
   *
   * Chaque rôle n'interroge que les surfaces qui le concernent : le
   * collaborateur n'interroge pas l'audit, les ressources humaines
   * n'interrogent pas l'espace personnel.
   */
  async loadServerData(): Promise<void> {
    await this.server?.load();
  }

  /**
   * Recharge l'espace d'administration : comptes, file d'attente et sources.
   *
   * C'est le geste « Actualiser » : l'inscription qui vient d'arriver
   * devient visible sans recharger le navigateur.
   */
  async refreshAdmin(): Promise<void> {
    await this.server?.refreshAdmin();
  }

  /**
   * Valide le rôle demandé d'un compte.
   *
   * En mode serveur, la décision appartient à l'API ; en démonstration, elle
   * est prise sur le compte local. Dans les deux cas, la file d'attente est
   * relue après la décision.
   */
  async validateAccount(accountId: string): Promise<void> {
    if (this.server) {
      await this.server.validateRole(accountId);
      return;
    }
    this.auth.validateAccount(accountId);
  }

  /** Refuse le rôle demandé d'un compte : le motif est conservé. */
  async refuseAccount(accountId: string, reason: string): Promise<void> {
    if (this.server) {
      await this.server.refuseRole(accountId, reason);
      return;
    }
    this.auth.refuseAccount(accountId, reason);
  }

  /**
   * Affecte (ou retire) l'encadrant direct d'un collaborateur.
   *
   * En mode serveur, la décision appartient à l'API : elle refuse une
   * affectation invalide et l'annuaire est relu. En démonstration, elle est
   * prise sur ce navigateur, comme les autres décisions d'administration.
   *
   * `managerId` à `null` retire l'affectation : le collaborateur
   * n'appartient alors à aucune équipe d'encadrement.
   */
  async assignManager(accountId: string, managerId: string | null): Promise<void> {
    if (this.server) {
      await this.server.assignManager(accountId, managerId);
      return;
    }
    this.auth.assignManager(accountId, managerId);
  }

  /**
   * Charge l'état de la veille technologique.
   *
   * En mode serveur, l'état vient du serveur : catalogue versionné,
   * propositions et budget de recherche. En mode démonstration, il
   * n'existe **aucune** veille : le produit ne fabrique pas de
   * propositions dans le navigateur.
   */
  async loadVeille(): Promise<void> {
    await this.server?.loadVeille();
  }

  /**
   * Décide d'une proposition de catalogue.
   *
   * L'approbation est le **seul** chemin de publication : c'est le
   * serveur qui produit la nouvelle version du catalogue, et l'interface
   * relit son état après la décision. En mode démonstration, l'action
   * n'est pas possible : la veille n'y existe pas.
   */
  async decideVeilleProposal(
    propositionId: string,
    decision: 'APPROVE' | 'REJECT' | 'CHANGES',
    input: { motif: string; competence_code?: string | null },
  ): Promise<CatalogueProposal | undefined> {
    return this.server?.decideVeilleProposal(propositionId, decision, input);
  }

  /**
   * Dépose une veille.
   *
   * Le service HTTP ne contacte aucun fournisseur : c'est le worker qui
   * fait la recherche web, puis l'appel au modèle. En mode démonstration,
   * rien n'est déposé : l'interface ne simule ni fournisseur, ni agent.
   */
  async launchVeille(requetesWeb: string[]): Promise<boolean> {
    if (!this.server) {
      return false;
    }
    await this.server.launchVeille(requetesWeb);
    return true;
  }

  /**
   * Vrai pendant le chargement des données serveur.
   *
   * Tant que le chargement n'est pas terminé, les écrans ne doivent pas
   * conclure qu'une donnée est absente : elle est simplement en chemin.
   */
  readonly loading = computed(() => this.server?.loading() ?? false);

  /**
   * Produit un export RH anonymisé.
   *
   * En mode serveur, le fichier est réellement généré par l'API, qui
   * renvoie aussi le nombre de lignes qu'elle a produites. En
   * démonstration, aucun fichier n'existe : la méthode renvoie `undefined`.
   */
  async generateExport(
    type: string,
  ): Promise<{ records: number; content: string } | undefined> {
    if (this.server) {
      return this.server.generateExport(type);
    }
    return undefined;
  }

  setDemoMode(value: boolean): void {
    this.workflow.setDemoMode(value);
  }

  /**
   * Rétablit l'ensemble des données de démonstration. La session et les
   * comptes créés sur ce navigateur sont conservés.
   */
  resetDemo(): void {
    if (this.server) {
      // En mode serveur, les données appartiennent au serveur : rien n'est
      // réinitialisé depuis le navigateur.
      return;
    }
    this.profileService.reset();
    this.gapService.reset();
    this.collectionService.reset();
    this.techWatchService.reset();
    this.trainingService.reset();
    this.evaluationService.reset();
    this.certificationService.reset();
    this.notificationService.reset();
    this.stepVerificationService.reset();
    this.workflow.reset();
    this.auditService.reset();
    this.demoState.clear();
  }

  /** Efface uniquement l'espace du collaborateur connecté. */
  resetEmployeeWorkspace(employeeId = this.profileService.employeeId()): void {
    if (this.server) {
      return;
    }
    if (!employeeId) {
      return;
    }
    this.profileService.clearEmployee(employeeId);
    this.gapService.clearEmployee(employeeId);
    this.collectionService.clearEmployee(employeeId);
    this.techWatchService.clearEmployee(employeeId);
    this.trainingService.clearEmployee(employeeId);
    this.evaluationService.clearEmployee(employeeId);
    this.certificationService.clearEmployee(employeeId);
    this.notificationService.clearEmployee(employeeId);
    this.stepVerificationService.clearEmployee(employeeId);
    this.workflow.clearEmployee(employeeId);
  }

  /** Utilisé par les graphiques de pilotage. */
  readonly kpiByCode = computed<Record<string, Kpi>>(() =>
    Object.fromEntries(this.kpis().map((kpi) => [kpi.code, kpi])),
  );
}
