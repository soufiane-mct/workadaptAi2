import { Injectable, computed, inject, signal } from '@angular/core';
import { apiErrorMessage } from '../api/api.contract';
import {
  AgentCvStatus,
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
  DrillVerdict,
  EvaluationMethod,
  EvaluationOrigin,
  EvaluationRecord,
  EvaluationRelecture,
  EvaluationReport,
  InterviewContextQuestion,
  InterviewRelance,
  InterviewSession,
  InterviewStep,
  Kpi,
  MarketRequirement,
  OnboardingProfile,
  PendingAccounts,
  PurgeReport,
  ReportExport,
  RhBoucle,
  RhCertifications,
  SkillEstimate,
  SkillGap,
  SkillHistoryEntry,
  SkillTrendSeries,
  TeamMemberProfile,
  TeamMemberSkill,
  TechSignal,
  TrainingFormat,
  TrainingNeed,
  TrainingProgram,
  TrainingProgress,
  TrainingRequest,
  TutorConversation,
  User,
  VeilleEtat,
} from '../models';
import {
  ServerApi,
  ServerContentAgent,
  ServerCurriculumAgent,
  ServerStepEvidence,
  ServerVeilleMetierEtat,
} from './server.contract';
import {
  toAgentCvStatus,
  toAgentsOverview,
  toAuditEntry,
  toCatalogueProposal,
  toCertificate,
  toCollectionEvent,
  toCollectionRun,
  toCollectorStatus,
  toCollectorSyncReport,
  toDataSource,
  toDrillVerdict,
  toEvaluation,
  toGap,
  toHistoryEntry,
  toInterviewContextQuestion,
  toInterviewRelance,
  toInterviewSession,
  toKpi,
  toMemberSkill,
  toMarketRequirement,
  toNotification,
  toPendingAccounts,
  toPlatformDataSource,
  toProfile,
  toProgress,
  toProgram,
  toPurgeReport,
  toReport,
  toReportExport,
  toRhBoucle,
  toRhCertifications,
  toSkill,
  toSkillTrend,
  toTeamMember,
  toTeamReport,
  toTechSignal,
  toTrainingNeed,
  toTrainingRequest,
  toTutorConversation,
  toUser,
  toVeilleEtat,
} from './server.mappers';
import { ServerSessionService } from './server-session.service';

/**
 * Statuts d'une épreuve déjà corrigée par le serveur.
 *
 * Le rapport de correction n'existe qu'à partir de ces statuts : le
 * demander plus tôt serait un appel voué à l'échec.
 */
const STATUTS_CORRIGES: string[] = ['CORRIGEE', 'ECHEC'];

/**
 * État serveur de l'interface.
 *
 * Ce service **possède** les données quand l'application tourne en mode
 * serveur : il les charge, les tient à jour après chaque action et les
 * expose sous la forme des types de `core/models.ts`. La façade
 * `DataService` ne fait que lire ces signaux.
 *
 * Deux règles :
 *
 * - le serveur est l'autorité : le score, le seuil, la certification, le
 *   consentement et les périmètres sont décidés côté serveur, jamais
 *   recalculés ici ;
 * - les données sont filtrées par le rôle connecté : le collaborateur ne
 *   voit que son espace, l'encadrement voit les demandes à valider, les
 *   ressources humaines ne voient que des agrégats.
 */
@Injectable()
export class ServerDataService {
  private readonly api = inject(ServerApi);
  private readonly session = inject(ServerSessionService);

  private readonly _profile = signal<OnboardingProfile | undefined>(undefined);
  /** Questionnaire d'entretien, servi par le serveur. */
  private readonly _interviewScript = signal<InterviewStep[]>([]);
  /** Dernier entretien conservé par le serveur, avec son diagnostic. */
  private readonly _interview = signal<InterviewSession | undefined>(undefined);
  /** État de l'agent « lecture de document », servi par le serveur. */
  private readonly _agentCv = signal<AgentCvStatus | undefined>(undefined);
  /** État de la dernière relance d'entretien demandée ou relue. */
  private readonly _relance = signal<InterviewRelance | undefined>(undefined);
  /** État de la dernière question contextuelle d'entretien demandée ou relue. */
  private readonly _question = signal<InterviewContextQuestion | undefined>(undefined);
  private readonly _skills = signal<SkillEstimate[]>([]);
  private readonly _history = signal<SkillHistoryEntry[]>([]);
  private readonly _gaps = signal<SkillGap[]>([]);
  private readonly _collectionEvents = signal<CollectionEvent[]>([]);
  private readonly _collectionRuns = signal<CollectionRun[]>([]);
  private readonly _dataSources = signal<DataSource[]>([]);
  /** État du collecteur ActivityWatch du collaborateur connecté. */
  private readonly _collectorStatus = signal<CollectorStatus | undefined>(undefined);
  private readonly _requests = signal<TrainingRequest[]>([]);
  private readonly _validationQueue = signal<TrainingRequest[]>([]);
  private readonly _programs = signal<TrainingProgram[]>([]);
  private readonly _progresses = signal<TrainingProgress[]>([]);
  /** Preuves déposées par parcours, avec le verdict du serveur. */
  private readonly _stepEvidence = signal<Record<string, ServerStepEvidence[]>>({});
  private readonly _evaluations = signal<EvaluationRecord[]>([]);
  private readonly _reports = signal<EvaluationReport[]>([]);
  private readonly _certificates = signal<Certificate[]>([]);
  /** Signaux de veille technologique, projetés par le serveur. */
  private readonly _techSignals = signal<TechSignal[]>([]);
  /** Compétences suivies des membres de l'équipe, lues sur l'espace d'encadrement. */
  private readonly _teamSkills = signal<TeamMemberSkill[]>([]);
  /** Collaborateurs directs de l'encadrant, avec leur identité professionnelle. */
  private readonly _teamMembers = signal<TeamMemberProfile[]>([]);
  private readonly _notifications = signal<AppNotification[]>([]);
  private readonly _auditEntries = signal<AuditEntry[]>([]);
  private readonly _kpis = signal<Kpi[]>([]);
  private readonly _needs = signal<TrainingNeed[]>([]);
  private readonly _trends = signal<SkillTrendSeries[]>([]);
  private readonly _exports = signal<ReportExport[]>([]);
  /** Compteurs agrégés de la boucle, calculés par le serveur. */
  private readonly _boucle = signal<RhBoucle | undefined>(undefined);
  /** Certificats délivrés, agrégés par le serveur (vue RH). */
  private readonly _certificationsAgregat = signal<RhCertifications | undefined>(undefined);
  private readonly _accounts = signal<User[]>([]);
  private readonly _pendingAccounts = signal<PendingAccounts>({ total: 0, accounts: [] });
  /** État réel des agents, lu dans la file de travaux du serveur. */
  private readonly _agentsOverview = signal<AgentsOverview | undefined>(undefined);
  private readonly _loading = signal(false);
  private readonly _error = signal('');

  readonly profile = this._profile.asReadonly();
  /** Questionnaire d'entretien : c'est le serveur qui décide des thèmes. */
  readonly interviewScript = this._interviewScript.asReadonly();
  /** Dernier entretien conservé, relu après un rechargement de page. */
  readonly interview = this._interview.asReadonly();
  /** État de l'agent de lecture : c'est le serveur qui le décide. */
  readonly agentCv = this._agentCv.asReadonly();
  /** État de la dernière relance d'entretien. */
  readonly relance = this._relance.asReadonly();
  /** État de la dernière question contextuelle d'entretien. */
  readonly question = this._question.asReadonly();
  readonly skills = this._skills.asReadonly();
  readonly skillHistory = this._history.asReadonly();
  readonly gaps = this._gaps.asReadonly();
  readonly collectionEvents = this._collectionEvents.asReadonly();
  readonly collectionRuns = this._collectionRuns.asReadonly();
  readonly dataSources = this._dataSources.asReadonly();
  readonly collectorStatus = this._collectorStatus.asReadonly();
  readonly requests = this._requests.asReadonly();
  /** File des demandes en attente de décision du superviseur. */
  readonly validationQueue = this._validationQueue.asReadonly();
  readonly programs = this._programs.asReadonly();
  readonly progresses = this._progresses.asReadonly();
  /** Preuves déposées par parcours, avec le verdict du serveur. */
  readonly stepEvidenceByRequest = this._stepEvidence.asReadonly();
  readonly evaluations = this._evaluations.asReadonly();
  readonly evaluationReports = this._reports.asReadonly();
  readonly certificates = this._certificates.asReadonly();
  /**
   * Signaux de veille technologique.
   *
   * Ils sont **projetés par le serveur** à partir des exigences de marché
   * réellement consultées : l'interface ne les fabrique pas, et ne
   * recompose ni leur pertinence ni leur provenance.
   */
  readonly techSignals = this._techSignals.asReadonly();
  /**
   * Compétences des membres de l'équipe.
   *
   * Elles sont lues sur l'espace d'encadrement : le serveur filtre le
   * périmètre (équipe réelle) et le consentement de partage. Sans elles, la
   * fiche d'équipe afficherait « Niveau non évalué » pour un collaborateur
   * pourtant certifié.
   */
  readonly teamSkills = this._teamSkills.asReadonly();
  /** Collaborateurs directs de l'encadrant. */
  readonly teamMembers = this._teamMembers.asReadonly();
  readonly notifications = this._notifications.asReadonly();
  readonly auditEntries = this._auditEntries.asReadonly();
  readonly kpis = this._kpis.asReadonly();
  readonly needs = this._needs.asReadonly();
  readonly trends = this._trends.asReadonly();
  readonly exports = this._exports.asReadonly();
  /** Compteurs agrégés de la boucle de développement. */
  readonly boucle = this._boucle.asReadonly();
  /**
   * Certificats délivrés, agrégés par le serveur.
   *
   * Les ressources humaines n'ont pas de certificats personnels : cette vue
   * ne peut pas être calculée depuis l'espace du compte connecté.
   */
  readonly certificationsAgregat = this._certificationsAgregat.asReadonly();
  /** Annuaire administratif des comptes : identités et rôles seulement. */
  readonly accounts = this._accounts.asReadonly();
  /** File des comptes en attente de validation, comptée par le serveur. */
  readonly pendingAccounts = this._pendingAccounts.asReadonly();
  /**
   * État **réel** des agents, lu dans la file de travaux du serveur.
   *
   * `undefined` tant que l'appel n'a pas abouti : l'interface ne peut pas
   * confondre « pas encore chargé » avec « aucun agent ».
   */
  readonly agentsOverview = this._agentsOverview.asReadonly();
  /**
   * Veille technologique : catalogue versionné, propositions et budget de
   * recherche web.
   */
  private readonly _veille = signal<VeilleEtat | undefined>(undefined);
  readonly veille = this._veille.asReadonly();
  readonly loading = this._loading.asReadonly();
  readonly error = this._error.asReadonly();

  /** Identifiant métier du collaborateur connecté, quand il en a un. */
  readonly employeeId = computed(() => this.session.user()?.employeeId ?? '');

  /* ------------------------------------------------------------------ *
   * Chargement
   * ------------------------------------------------------------------ */

  /**
   * Charge l'espace du rôle connecté.
   *
   * Chaque rôle n'appelle que les surfaces qui le concernent : le
   * collaborateur n'interroge pas l'audit, les ressources humaines
   * n'interrogent pas l'espace personnel, l'administrateur n'interroge pas
   * la file de validation, qui appartient au superviseur.
   */
  async load(): Promise<void> {
    this._loading.set(true);
    this._error.set('');
    try {
      // La session est restaurée de façon asynchrone : le rôle du compte
      // connecté n'est connu qu'ensuite. Sans cette attente, un simple
      // rechargement de page laisserait l'espace vide, alors que le serveur
      // conserve toutes les données.
      await this.session.ready();
      const role = this.session.role();
      await this.loadNotifications();
      if (role === 'EMPLOYEE') {
        await this.loadPersonal();
      }
      if (role === 'MANAGER') {
        await this.loadValidations();
      }
      if (role === 'ADMIN') {
        // Les surfaces de l'administrateur lui appartiennent : elles sont
        // chargées avant les agrégats, pour qu'un espace étranger ne puisse
        // les priver de leur contenu.
        await this.loadAudit();
        await this.loadAccounts();
        await this.loadPlatformSources();
      }
      if (role === 'RH' || role === 'ADMIN') {
        await this.loadPilotage();
        await this.loadAgentsOverview();
      }
    } catch (error) {
      this._error.set(apiErrorMessage(error));
    } finally {
      this._loading.set(false);
    }
  }

  /** Espace personnel du collaborateur : profil, compétences, collecte, parcours. */
  async loadPersonal(): Promise<void> {
    const employeeId = this.employeeId();
    const [
      profil,
      consent,
      competences,
      historique,
      evenements,
      executions,
      sources,
      collecteur,
      demandes,
      certificats,
      entretien,
      signaux,
    ] = await Promise.all([
      this.api.profile(),
      this.api.consent(),
      this.api.skills(),
      this.api.skillHistory(),
      this.api.collectionEvents(),
      this.api.collectionRuns(),
      this.api.collectionSources(),
      this.api.collectorStatus(),
      this.api.trainingRequests(),
      this.api.certificates(),
      this.api.interview(),
      this.api.techSignals(),
    ]);

    this._profile.set(toProfile(profil, consent));
    this._skills.set(competences.skills.map((skill) => toSkill(skill, employeeId)));
    this._gaps.set(competences.gaps.map((gap) => toGap(gap, employeeId)));
    this._history.set(
      historique.map((entree) => toHistoryEntry(employeeId, entree)),
    );
    this._collectionEvents.set(
      evenements.map((evenement) => toCollectionEvent(evenement, employeeId)),
    );
    this._collectionRuns.set(
      executions.map((execution) => toCollectionRun(execution, employeeId)),
    );
    this._dataSources.set(sources.map((source) => toDataSource(source, employeeId)));
    this._collectorStatus.set(toCollectorStatus(collecteur));
    this._requests.set(demandes.map(toTrainingRequest));
    this._validationQueue.set(
      demandes.filter((demande) => demande.status === 'PENDING').map(toTrainingRequest),
    );
    this._certificates.set(
      certificats.map((certificat) => toCertificate(certificat, this.employeeName())),
    );
    this._techSignals.set(
      signaux.map((signal) => toTechSignal(signal, employeeId)),
    );
    this._interviewScript.set(
      entretien.script.map((etape) => ({
        id: etape.id,
        theme: etape.theme,
        prompt: etape.prompt,
        hint: etape.hint,
        keywords: [...etape.keywords],
      })),
    );
    this._interview.set(
      entretien.session ? toInterviewSession(entretien.session as Record<string, unknown>) : undefined,
    );

    // L'état de l'agent de lecture est relu avec le reste de l'espace
    // personnel : l'interface ne doit pas laisser croire à une lecture
    // absente quand le serveur en a déjà produit une.
    await this.refreshAgentCv();

    await this.loadTrainingDetails(demandes.map(toTrainingRequest));
  }

  /**
   * Curriculum, progression, épreuves et rapports de chaque parcours.
   *
   * Les épreuves et leurs rapports ne sont lus que pour le **collaborateur** :
   * ils appartiennent à son espace. L'encadrant obtient les résultats de son
   * équipe par `/evaluations/equipe`, qui joint la correction à l'épreuve.
   */
  private async loadTrainingDetails(demandes: TrainingRequest[]): Promise<void> {
    const programmes: TrainingProgram[] = [];
    const progressions: TrainingProgress[] = [];
    const evaluations: EvaluationRecord[] = [];
    const reports: EvaluationReport[] = [];
    const preuves: Record<string, ServerStepEvidence[]> = {};
    const role = this.session.role();

    for (const demande of demandes) {
      // La session peut avoir été fermée pendant le chargement (déconnexion
      // en cours de lecture) : inutile de poursuivre des appels qui
      // échoueraient tous.
      if (!this.session.isAuthenticated()) {
        return;
      }
      const programme = await this.tryOrUndefined(() =>
        this.api.trainingProgram(demande.id),
      );
      if (programme) {
        const parcours = toProgram(programme);
        // Le modèle ayant composé le curriculum vient du serveur : il n'est
        // jamais déduit du contenu, et il n'est demandé que lorsqu'un
        // agent a réellement produit le parcours.
        if (programme.origin === 'AGENT') {
          const origine = await this.tryOrUndefined(() =>
            this.api.trainingProgramOrigin(demande.id),
          );
          if (origine?.model) {
            parcours.generatorModel = origine.model;
          }
        }
        programmes.push(parcours);
      }
      const progression = await this.tryOrUndefined(() =>
        this.api.trainingProgress(demande.id),
      );
      if (progression) {
        progressions.push(
          toProgress(progression, programme?.id ?? demande.trainingId, demande.startedAt),
        );
      }
      if (role !== 'EMPLOYEE') {
        // L'épreuve d'un autre collaborateur n'est pas lisible depuis
        // l'espace encadrant : le serveur la refuse, et l'interface ne doit
        // pas multiplier des appels doomed to fail.
        continue;
      }
      // Les preuves d'étape appartiennent au collaborateur : l'historique
      // des verdicts affiché dans le parcours vient du serveur.
      preuves[demande.id] =
        (await this.tryOrUndefined(() => this.api.stepEvidence(demande.id))) ?? [];
      const epreuves = await this.tryOrUndefined(() =>
        this.api.evaluationsForRequest(demande.id),
      );
      for (const epreuve of epreuves ?? []) {
        evaluations.push(toEvaluation(epreuve, demande.trainingId, demande.employeeName));
        // Le rapport n'existe qu'une fois l'épreuve corrigée : le demander
        // avant serait un appel qui échoue par construction.
        if (STATUTS_CORRIGES.includes(epreuve.status)) {
          const rapport = await this.tryOrUndefined(() =>
            this.api.evaluationReport(epreuve.id),
          );
          if (rapport) {
            reports.push(toReport(rapport));
          }
        }
      }
    }

    this._programs.set(programmes);
    this._progresses.set(progressions);
    if (role === 'EMPLOYEE') {
      this._evaluations.set(evaluations);
      this._reports.set(reports);
      this._stepEvidence.set(preuves);
    }
  }

  /**
   * Demandes en attente de décision, pour le superviseur.
   *
   * Les résultats de l'équipe et ses certificats sont lus sur les endpoints
   * d'encadrement : le serveur filtre le périmètre (équipe réelle) et le
   * consentement de partage. Aucun endpoint collaborateur n'est appelé ici.
   */
  async loadValidations(): Promise<void> {
    const [equipe, validations, resultats, certificats, competences, membres] = await Promise.all([
      this.api.teamTrainingRequests(),
      this.api.pendingTrainingRequests(),
      this.api.teamEvaluations(),
      this.api.certificates(),
      this.api.teamSkills(),
      this.api.teamMembers(),
    ]);
    this._requests.set(equipe.map(toTrainingRequest));
    this._validationQueue.set(validations.map(toTrainingRequest));
    this._reports.set(resultats.map(toTeamReport));
    this._certificates.set(
      certificats.map((certificat) => toCertificate(certificat, this.employeeName())),
    );
    this._teamSkills.set(competences.map(toMemberSkill));
    this._teamMembers.set(membres.map(toTeamMember));
    await this.loadTrainingDetails(equipe.map(toTrainingRequest));
  }

  /** Relit le fil de collecte réel, alimenté par le collecteur local. */
  async refreshCollection(): Promise<void> {
    const employeeId = this.employeeId();
    const [evenements, executions, sources] = await Promise.all([
      this.api.collectionEvents(),
      this.api.collectionRuns(),
      this.api.collectionSources(),
    ]);
    this._collectionEvents.set(
      evenements.map((evenement) => toCollectionEvent(evenement, employeeId)),
    );
    this._collectionRuns.set(
      executions.map((execution) => toCollectionRun(execution, employeeId)),
    );
    this._dataSources.set(sources.map((source) => toDataSource(source, employeeId)));
  }

  /** Relit l'état réel du collecteur ActivityWatch. */
  async refreshCollector(): Promise<void> {
    const etat = await this.api.collectorStatus();
    this._collectorStatus.set(toCollectorStatus(etat));
  }

  /** Démarre la collecte ActivityWatch et relit le fil qu'elle alimente. */
  async startCollector(): Promise<CollectorStatus> {
    const etat = toCollectorStatus(await this.api.startCollector());
    this._collectorStatus.set(etat);
    await this.refreshCollection();
    return etat;
  }

  /** Arrête la collecte ActivityWatch côté serveur. */
  async stopCollector(): Promise<CollectorStatus> {
    const etat = toCollectorStatus(await this.api.stopCollector());
    this._collectorStatus.set(etat);
    return etat;
  }

  /**
   * Relève immédiatement ActivityWatch.
   *
   * En cas d'échec (API locale indisponible, collecteur arrêté), l'état
   * réel est relu puis l'erreur est propagée à l'interface.
   */
  async syncCollector(): Promise<CollectorSyncReport> {
    try {
      const dto = await this.api.syncCollector();
      this._collectorStatus.set(toCollectorStatus(dto));
      await this.refreshCollection();
      return toCollectorSyncReport(dto);
    } catch (error) {
      await this.refreshCollector().catch(() => undefined);
      throw error;
    }
  }

  /**
   * Relit les compétences et les écarts du collaborateur connecté.
   *
   * Après une purge, l'estimation d'exposition et l'écart d'exposition
   * disparaissent : l'interface doit refléter cet état, sans le deviner.
   */
  async refreshSkills(): Promise<void> {
    const employeeId = this.employeeId();
    const competences = await this.api.skills();
    this._skills.set(competences.skills.map((skill) => toSkill(skill, employeeId)));
    this._gaps.set(competences.gaps.map((gap) => toGap(gap, employeeId)));
  }

  /**
   * Purge volontaire des données de collecte.
   *
   * L'appel est destructif et irréversible pour les données brutes : il est
   * confirmé par l'utilisateur avant d'être effectué. Le fil de collecte est
   * ensuite relu, pour que l'interface reflète l'état réel du serveur.
   */
  async purgeCollection(): Promise<PurgeReport> {
    const rapport = await this.api.purgeCollection();
    await this.refreshCollection();
    await this.refreshCollector();
    await this.refreshSkills();
    return toPurgeReport(rapport);
  }

  /** Agrégats RH : KPI calculés, besoins, tendances, exports, boucle. */
  async loadPilotage(): Promise<void> {
    const [kpis, besoins, tendances, exports, boucle, certifications] = await Promise.all([
      this.api.kpis(),
      this.api.trainingNeeds(),
      this.api.skillTrends(),
      this.api.exports(),
      this.api.rhBoucle(),
      this.api.rhCertifications(),
    ]);
    this._kpis.set(kpis.map(toKpi));
    this._needs.set(besoins.map(toTrainingNeed));
    this._trends.set(tendances.map(toSkillTrend));
    this._exports.set(exports.map(toReportExport));
    this._boucle.set(toRhBoucle(boucle));
    this._certificationsAgregat.set(toRhCertifications(certifications));
  }

  /** Journal d'audit nominatif, réservé à l'administrateur. */
  async loadAudit(): Promise<void> {
    this._auditEntries.set((await this.api.auditEntries()).map(toAuditEntry));
  }

  /**
   * État **réel** des agents, lu dans la file de travaux.
   *
   * La réponse ne porte ni charge utile ni nom de collaborateur : c'est
   * une vue d'infrastructure, pas une vue métier.
   */
  async loadAgentsOverview(): Promise<void> {
    this._agentsOverview.set(toAgentsOverview(await this.api.agentsOverview()));
  }

  /**
   * Sources de collecte de la plateforme, pour l'espace administrateur.
   *
   * L'administrateur surveille l'infrastructure de collecte : l'API renvoie
   * un état agrégé par source, sans l'activité nominative d'un collaborateur.
   */
  async loadPlatformSources(): Promise<void> {
    const sources = await this.api.adminCollectionSources();
    this._dataSources.set(sources.map(toPlatformDataSource));
  }

  /**
   * Annuaire administratif et file des comptes en attente.
   *
   * Les deux viennent du serveur : l'effectif de la file n'est pas recalculé
   * dans le navigateur.
   */
  async loadAccounts(): Promise<void> {
    const [comptes, en_attente] = await Promise.all([
      this.api.adminAccounts(),
      this.api.pendingAccounts(),
    ]);
    this._accounts.set(comptes.map(toUser));
    this._pendingAccounts.set(toPendingAccounts(en_attente));
  }

  /**
   * Recharge l'espace d'administration : comptes, file d'attente et sources.
   *
   * C'est le geste « Actualiser » de l'administrateur : l'inscription qui
   * vient d'arriver devient visible sans recharger le navigateur.
   */
  async refreshAdmin(): Promise<void> {
    await Promise.all([
      this.loadAccounts(),
      this.loadPlatformSources(),
      this.loadAgentsOverview(),
    ]);
  }

  /**
   * Valide le rôle demandé d'un compte.
   *
   * Le serveur tranche : la file est relue après la décision, l'effectif
   * affiché reste celui du serveur.
   */
  async validateRole(userId: string): Promise<void> {
    await this.api.validateRole(userId);
    await this.loadAccounts();
  }

  /** Refuse le rôle demandé d'un compte : le motif est conservé par le serveur. */
  async refuseRole(userId: string, reason: string): Promise<void> {
    await this.api.refuseRole(userId, reason);
    await this.loadAccounts();
  }

  /**
   * Affecte (ou retire) l'encadrant direct d'un collaborateur.
   *
   * Le serveur est l'autorité : il refuse une affectation invalide et
   * l'annuaire est relu après la décision.
   */
  async assignManager(userId: string, managerId: string | null): Promise<void> {
    await this.api.assignManager(userId, managerId);
    await this.loadAccounts();
  }

  /* ------------------------------------------------------------------ *
   * Veille technologique
   * ------------------------------------------------------------------ */

  /**
   * Charge l'état de la veille : catalogue, propositions et budget.
   *
   * Tout vient du serveur : l'interface ne recalcule ni l'effectif des
   * propositions, ni la version du catalogue.
   */
  async loadVeille(): Promise<void> {
    this._veille.set(toVeilleEtat(await this.api.adminVeille()));
  }

  /**
   * Décide d'une proposition de catalogue.
   *
   * L'approbation est le **seul** chemin de publication : c'est le
   * serveur qui produit la nouvelle version du catalogue, et l'interface
   * relit son état après la décision.
   */
  async decideVeilleProposal(
    propositionId: string,
    decision: 'APPROVE' | 'REJECT' | 'CHANGES',
    input: { motif: string; competence_code?: string | null },
  ): Promise<CatalogueProposal> {
    let proposition: CatalogueProposal;
    if (decision === 'APPROVE') {
      proposition = toCatalogueProposal(
        await this.api.approveVeilleProposal(propositionId, input),
      );
    } else if (decision === 'REJECT') {
      proposition = toCatalogueProposal(
        await this.api.refuseVeilleProposal(propositionId, { motif: input.motif }),
      );
    } else {
      proposition = toCatalogueProposal(
        await this.api.requestVeilleProposalChanges(propositionId, {
          motif: input.motif,
        }),
      );
    }
    await this.loadVeille();
    return proposition;
  }

  /**
   * Dépose une veille.
   *
   * Le service HTTP ne contacte aucun fournisseur : c'est le worker qui
   * fait la recherche web, puis l'appel au modèle.
   */
  async launchVeille(requetesWeb: string[]): Promise<void> {
    await this.api.launchVeille({ requetes_web: requetesWeb });
    await this.loadVeille();
  }

  /* ------------------------------------------------------------------ *
   * Veille métier — le marché réel, confronté aux compétences suivies
   * ------------------------------------------------------------------ */

  /**
   * Charge l'état de la veille métier.
   *
   * Elle porte sur le **marché** : chaque exigence affichée vient d'une
   * source réellement consultée, et l'interface ne la recompose pas.
   */
  async loadVeilleMetier(): Promise<ServerVeilleMetierEtat> {
    return this.api.adminVeilleMetier();
  }

  /**
   * Exigences professionnelles du marché, pour un écart du collaborateur.
   *
   * Chaque exigence porte **sa source** : l'adresse, la date de
   * publication, la date de consultation, et le modèle qui l'a formulée.
   */
  async gapMarketRequirements(gapId: string): Promise<MarketRequirement[]> {
    return (await this.api.gapMarketRequirements(gapId)).map(toMarketRequirement);
  }

  /** Notifications visibles par le rôle connecté. */
  async loadNotifications(): Promise<void> {
    this._notifications.set((await this.api.notifications()).map(toNotification));
  }

  /* ------------------------------------------------------------------ *
   * Formation
   * ------------------------------------------------------------------ */

  /** Ouvre un parcours sur un écart et le soumet au superviseur. */
  async createTrainingRequest(gapId: string, format: TrainingFormat): Promise<TrainingRequest> {
    const demande = toTrainingRequest(
      await this.api.createTrainingRequest({ gap_id: gapId, format }),
    );
    this._requests.update((demandes) => [demande, ...demandes]);
    await this.refreshGaps();
    await this.loadTrainingDetails([demande]);
    return demande;
  }

  /** Décision du superviseur : approbation, rejet ou modification réelle. */
  async decideTrainingRequest(
    requestId: string,
    input: {
      decision: 'APPROVE' | 'REJECT' | 'CHANGES';
      note?: string;
      removed_unit_ids?: string[];
      adjusted_hours?: number | null;
    },
  ): Promise<TrainingRequest> {
    const demande = toTrainingRequest(
      await this.api.decideTrainingRequest(requestId, input),
    );
    this.replaceRequest(demande);
    await this.loadTrainingDetails([demande]);
    await this.refreshGaps();
    return demande;
  }

  /**
   * Demande à l'agent formateur de recomposer le curriculum.
   *
   * L'appel au modèle se fait dans le worker : cette méthode ne fait
   * qu'échanger la demande et renvoyer le statut du travail déposé.
   */
  async regenerateTrainingProgram(requestId: string): Promise<ServerCurriculumAgent> {
    return this.api.regenerateTrainingProgram(requestId);
  }

  /* ------------------------------------------------------------------ *
   * Contenu pédagogique rédigé par un agent
   * ------------------------------------------------------------------ */

  /**
   * État du contenu pédagogique rédigé pour un parcours.
   *
   * Un contenu en préparation est dit « en préparation » : il n'est
   * jamais présenté comme rédigé.
   */
  async trainingAiContent(requestId: string): Promise<ServerContentAgent> {
    return this.api.trainingAiContent(requestId);
  }

  /**
   * Demande à l'agent formateur d'écrire le contenu du parcours.
   *
   * L'appel au modèle se fait dans le worker : le parcours déterministe
   * reste appliqué tant que l'agent n'a rien produit.
   */
  async requestTrainingAiContent(requestId: string): Promise<ServerContentAgent> {
    return this.api.requestTrainingAiContent(requestId);
  }

  /* ------------------------------------------------------------------ *
   * Tuteur conversationnel
   * ------------------------------------------------------------------ */

  /**
   * Conversation du tuteur sur une unité.
   *
   * Elle est **conservée côté serveur** : elle survit à un rechargement de
   * page, et le collaborateur la retrouve exactement là où il l'avait
   * laissée.
   */
  async tutorConversation(requestId: string, unitId: string): Promise<TutorConversation> {
    return toTutorConversation(await this.api.tutorConversation(requestId, unitId));
  }

  /**
   * Envoie un message au tuteur.
   *
   * Le message est conservé immédiatement, avant l'appel au modèle : la
   * conversation ne perd jamais un tour, même si la réponse échoue.
   */
  async sendTutorMessage(
    requestId: string,
    unitId: string,
    message: string,
  ): Promise<TutorConversation> {
    return toTutorConversation(await this.api.sendTutorMessage(requestId, unitId, message));
  }

  /** Démarre un parcours approuvé. */
  async startTraining(requestId: string): Promise<void> {
    const progression = await this.api.startTraining(requestId);
    this.replaceProgress(progression);
    await this.refreshRequest(requestId);
  }

  /** Enregistre la preuve d'une unité et reçoit le verdict du serveur. */
  async submitStepEvidence(
    requestId: string,
    evidence: {
      unit_id: string;
      narrative?: string;
      duration_minutes?: number;
      kind?: string;
      steps?: { label: string; done?: boolean; detail?: string }[];
      criteria?: { label: string; done?: boolean; detail?: string }[];
      decisions?: { label: string; done?: boolean; detail?: string }[];
      commands?: string[];
      outputs?: string[];
    },
  ): Promise<ServerStepEvidence> {
    return this.api.submitStepEvidence(requestId, evidence);
  }

  /**
   * Preuves déposées sur un parcours, avec le verdict du serveur.
   *
   * Les preuves sont lues sur l'endpoint du parcours : l'historique des
   * verdicts affichés au collaborateur vient donc de la base, jamais du jeu
   * de démonstration.
   */
  async stepEvidence(requestId: string): Promise<ServerStepEvidence[]> {
    return this.api.stepEvidence(requestId);
  }

  /**
   * Corrige les réponses d'un deck de drills.
   *
   * La correction, la maîtrise atteinte et le seuil sont appliqués par le
   * serveur : l'interface ne les recalcule jamais.
   */
  async submitDrillAnswers(
    requestId: string,
    deckId: string,
    answers: Record<string, number[]>,
  ): Promise<DrillVerdict> {
    return toDrillVerdict(await this.api.submitDrillAnswers(requestId, deckId, answers));
  }

  /** Enregistre les notes libres du collaborateur sur une unité. */
  async saveUnitNotes(requestId: string, unitId: string, notes: string): Promise<void> {
    const progression = await this.api.saveUnitNotes(requestId, unitId, notes);
    this.replaceProgress(progression);
  }

  /** Termine une unité ; le temps crédité est calculé par le serveur. */
  async completeTrainingUnit(requestId: string, unitId: string): Promise<void> {
    const progression = await this.api.completeTrainingUnit(requestId, unitId);
    this.replaceProgress(progression);
    await this.refreshRequest(requestId);
  }

  /** Dépose la preuve de fin du parcours. */
  async submitCapstone(requestId: string, proof: string): Promise<void> {
    const progression = await this.api.submitCapstone(requestId, proof);
    this.replaceProgress(progression);
    await this.refreshRequest(requestId);
  }

  /** Clôture du parcours. */
  async closeTraining(requestId: string): Promise<void> {
    const demande = toTrainingRequest(await this.api.closeTraining(requestId));
    this.replaceRequest(demande);
    await this.refreshGaps();
  }

  /* ------------------------------------------------------------------ *
   * Évaluation et certification
   * ------------------------------------------------------------------ */

  /** Ouvre une épreuve : la méthode est choisie après la formation. */
  async openEvaluation(requestId: string, method: EvaluationMethod): Promise<EvaluationRecord> {
    const demande = this.requestById(requestId);
    const epreuve = await this.api.openEvaluation(requestId, method);
    const record = toEvaluation(epreuve, demande?.trainingId ?? '', demande?.employeeName ?? '');
    this._evaluations.update((records) => [...records, record]);
    return record;
  }

  /** Démarre la passation de l'épreuve du parcours. */
  async startEvaluation(requestId: string): Promise<void> {
    const epreuve = this.latestEvaluation(requestId);
    if (!epreuve) {
      throw new Error('Aucune épreuve ouverte pour cette formation.');
    }
    const demarree = await this.api.startEvaluation(epreuve.id);
    this.replaceEvaluation(demarree, epreuve);
  }

  /** Conserve le brouillon de réponses pendant la passation. */
  async saveEvaluationDraft(
    evaluationId: string,
    answers: Record<string, unknown>,
  ): Promise<void> {
    const epreuve = await this.api.saveEvaluationDraft(evaluationId, answers);
    const existante = this.evaluations().find((record) => record.id === epreuve.id);
    if (existante) {
      this.replaceEvaluation(epreuve, existante);
    }
  }

  /** Remet l'épreuve : le serveur corrige et rend le rapport. */
  async submitEvaluation(
    requestId: string,
    answers: Record<string, unknown>,
  ): Promise<EvaluationReport | undefined> {
    const epreuve = this.latestEvaluation(requestId);
    if (!epreuve) {
      return undefined;
    }
    const record = await this.api.submitEvaluation(epreuve.id, answers);
    const rapport = toReport(record);
    this._reports.update((rapports) => [rapport, ...rapports.filter((item) => item.id !== rapport.id)]);
    await this.refreshRequests();
    await this.refreshGaps();
    return rapport;
  }

  /** Clôture du cycle : certificat après réussite, remédiation après échec. */
  async finalizeEvaluation(evaluationId: string): Promise<{ outcome: string }> {
    const issue = await this.api.finalizeEvaluation(evaluationId);
    await this.refreshCertificates();
    await this.refreshGaps();
    await this.refreshRequests();
    return { outcome: issue.outcome };
  }

  /** Certificats du collaborateur connecté. */
  async refreshCertificates(): Promise<void> {
    const certificats = await this.api.certificates();
    this._certificates.set(
      certificats.map((certificat) => toCertificate(certificat, this.employeeName())),
    );
  }

  /** Télécharge l'attestation PDF d'un certificat autorisé. */
  async certificatePdf(certificateId: string): Promise<Blob> {
    return this.api.certificatePdf(certificateId);
  }

  /**
   * Vérifie un certificat par son numéro de série.
   *
   * La réponse est minimale : statut, formation, compétence et dates.
   * Aucun nom de titulaire n'est renvoyé par le serveur.
   */
  async verifyCertificate(serial: string): Promise<{
    status: string;
    serial: string;
    skillLabel: string | null;
    formationTitle: string | null;
    issuedAt: string | null;
    revokedAt: string | null;
  }> {
    const verification = await this.api.verifyCertificate(serial);
    return {
      status: verification.status,
      serial: verification.serial,
      skillLabel: verification.skill_label,
      formationTitle: verification.formation_title,
      issuedAt: verification.issued_at,
      revokedAt: verification.revoked_at,
    };
  }

  /**
   * Origine d'une épreuve, et modèle qui l'a composée.
   *
   * L'information vient du **serveur** : l'interface ne recompose jamais
   * un nom de modèle. En mode démonstration, la route n'existe pas : le
   * résultat est alors « non demandé », ce qui est exact.
   */
  async evaluationOrigin(
    evaluationId: string,
  ): Promise<{
    origin: 'DETERMINISTE' | 'AGENT';
    model: string | null;
    label: string;
    agentStatus: string;
    agentMessage: string;
  }> {
    const origine = await this.api.evaluationOrigin(evaluationId);
    return {
      origin: origine.origin,
      model: origine.model,
      label: origine.label,
      agentStatus: origine.agent_status,
      agentMessage: origine.agent_message,
    };
  }

  /**
   * Relecture qualitative des réponses libres, et son état.
   *
   * L'information vient du **serveur** : l'interface ne recompose jamais
   * une appréciation, et ne présente jamais une relecture absente comme
   * une analyse.
   */
  async evaluationRelecture(evaluationId: string): Promise<EvaluationRelecture> {
    const relecture = await this.api.evaluationRelecture(evaluationId);
    return {
      status: relecture.status,
      message: relecture.message,
      codeErreur: relecture.code_erreur ?? null,
      items: (relecture.items ?? []).map((item) => ({
        item: item.item,
        verdict: (item.verdict ?? 'PARTIEL') as 'SOLIDE' | 'PARTIEL' | 'INSUFFISANT',
        resume: item.resume,
        pointsForts: item.points_forts ?? [],
        pointsAameliorer: item.points_a_ameliorer ?? [],
        citations: (item.citations ?? []).map((citation) => ({
          extrait: citation.extrait,
        })),
      })),
      origin: (relecture.origin ?? null) as EvaluationOrigin | null,
      model: relecture.model ?? null,
      generatedAt: relecture.generated_at ?? null,
    };
  }

  /**
   * Relit l'épreuve dont la composition est en cours.
   *
   * Une épreuve confiée à un agent passe par le statut `GENERATION` : le
   * worker la rend `PRETE` quand la composition est validée, ou quand
   * l'agent n'a rien produit. L'interface **relit** l'épreuve et ne
   * devine jamais l'issue.
   */
  async refreshEvaluation(evaluationId: string): Promise<void> {
    const existante = this.evaluations().find((record) => record.id === evaluationId);
    const epreuve = await this.api.evaluation(evaluationId);
    const record = toEvaluation(
      epreuve,
      existante?.trainingId ?? '',
      existante?.employeeName ?? this.employeeName(),
    );
    this._evaluations.update((records) => {
      const existe = records.some((item) => item.id === record.id);
      return existe
        ? records.map((item) => (item.id === record.id ? record : item))
        : [...records, record];
    });
  }

  /* ------------------------------------------------------------------ *
   * Profil et consentements
   * ------------------------------------------------------------------ */

  /** Met à jour le profil professionnel du collaborateur. */
  async updateProfile(patch: Record<string, unknown>): Promise<void> {
    const profil = await this.api.updateProfile(patch);
    const consent = this.profile()?.consent;
    this._profile.set(
      toProfile(
        profil,
        consent
          ? {
              employee_id: this.employeeId(),
              collect: consent.collect,
              share_with_supervisor: consent.shareWithSupervisor,
              ai_transfer: consent.aiTransfer,
            }
          : {
              employee_id: this.employeeId(),
              collect: true,
              share_with_supervisor: true,
              ai_transfer: false,
            },
      ),
    );
  }

  /**
   * Transmet le CV réel et conserve l'analyse du serveur.
   *
   * Le fichier est envoyé tel quel : le serveur en extrait le texte, relève
   * les termes cités et conserve le résultat dans le profil. L'interface ne
   * devine jamais le contenu d'un CV.
   *
   * L'agent de lecture est câblé en asynchrone : le serveur dépose un
   * travail et l'interface lit son statut. Elle n'attend pas un modèle.
   */
  async uploadCv(file: File): Promise<CvExtraction | undefined> {
    const profil = await this.api.uploadCv(file);
    const consent = this.profile()?.consent;
    this._profile.set(
      toProfile(
        profil,
        consent
          ? {
              employee_id: this.employeeId(),
              collect: consent.collect,
              share_with_supervisor: consent.shareWithSupervisor,
              ai_transfer: consent.aiTransfer,
            }
          : {
              employee_id: this.employeeId(),
              collect: true,
              share_with_supervisor: true,
              ai_transfer: false,
            },
      ),
    );
    await this.refreshGaps();
    await this.refreshAgentCv();
    return this.profile()?.cv;
  }

  /**
   * Transmet les réponses de l'entretien et conserve le diagnostic du serveur.
   *
   * Le serveur recalcule le diagnostic : l'interface ne conserve que ce qu'il
   * renvoie. Les compétences citées dans les réponses peuvent créer un écart :
   * les écarts sont donc relus.
   */
  async saveInterview(payload: {
    answers: Record<string, string>;
    statuses: Record<string, string>;
    relances?: Record<string, number>;
  }): Promise<InterviewSession | undefined> {
    const reponse = await this.api.saveInterview(payload);
    this._interview.set(
      reponse.session ? toInterviewSession(reponse.session as Record<string, unknown>) : undefined,
    );
    await this.refreshGaps();
    return this._interview();
  }

  /**
   * État de l'agent « lecture de document ».
   *
   * L'appel peut échouer (mode démonstration, indisponibilité) : l'interface
   * conserve alors l'état précédent, plutôt que d'afficher un vide qui
   * ferait croire à une lecture sans résultat.
   */
  async refreshAgentCv(): Promise<void> {
    const etat = await this.tryOrUndefined(() => this.api.agentCv());
    if (etat) {
      this._agentCv.set(toAgentCvStatus(etat));
    }
  }

  /**
   * Signaux de veille technologique, relus sur le serveur.
   *
   * Le serveur **projette** les exigences de marché réelles sur les
   * compétences du collaborateur : l'interface ne fabrique aucun signal,
   * et ne recalcule pas la pertinence.
   */
  async refreshTechSignals(): Promise<TechSignal[]> {
    const signaux = await this.tryOrUndefined(() => this.api.techSignals());
    if (!signaux) {
      return this._techSignals();
    }
    const employeeId = this.employeeId();
    const convertis = signaux.map((signal) => toTechSignal(signal, employeeId));
    this._techSignals.set(convertis);
    return convertis;
  }

  /**
   * Transforme un signal en écart actionnable.
   *
   * Le serveur produit l'écart : il porte la source réellement consultée,
   * et le niveau que le collaborateur porte déjà dans son profil. L'interface
   * ne fabrique aucun écart — elle relaît le verdict du serveur.
   */
  async promoteTechSignal(signalId: string): Promise<SkillGap | undefined> {
    const ecart = await this.tryOrUndefined(() => this.api.promoteTechSignal(signalId));
    if (!ecart) {
      return undefined;
    }
    await this.refreshGaps();
    await this.refreshTechSignals();
    return this._gaps().find((item) => item.id === ecart.id);
  }

  /** Écarte un signal : il ne produira ni écart, ni formation. */
  async dismissTechSignal(signalId: string): Promise<TechSignal | undefined> {
    const signal = await this.tryOrUndefined(() => this.api.dismissTechSignal(signalId));
    if (!signal) {
      return undefined;
    }
    this._techSignals.update((signaux) =>
      signaux.filter((item) => item.id !== signal.id),
    );
    return toTechSignal(signal, this.employeeId());
  }

  /**
   * Demande une relance contextuelle au serveur.
   *
   * Le serveur reste l'autorité : il compte les relances, refuse la
   * troisième, et décide si un travail part dans la file.
   */
  async requestRelance(theme: string, reponse: string): Promise<InterviewRelance | undefined> {
    const etat = await this.tryOrUndefined(() => this.api.requestRelance(theme, reponse));
    if (!etat) {
      return undefined;
    }
    const relance = toInterviewRelance(etat);
    this._relance.set(relance);
    return relance;
  }

  /** État courant d'une relance, sans rien déclencher. */
  async refreshRelance(theme: string): Promise<InterviewRelance | undefined> {
    const etat = await this.tryOrUndefined(() => this.api.relance(theme));
    if (!etat) {
      return undefined;
    }
    const relance = toInterviewRelance(etat);
    this._relance.set(relance);
    return relance;
  }

  /**
   * Demande au serveur la question contextuelle d'un thème.
   *
   * Le serveur choisit le chemin de transfert : s'il n'est pas autorisé,
   * il ne dépose aucun travail et sert la question du questionnaire, en
   * le disant.
   */
  async requestInterviewContextQuestion(theme: string): Promise<InterviewContextQuestion | undefined> {
    const etat = await this.tryOrUndefined(() => this.api.requestInterviewContextQuestion(theme));
    if (!etat) {
      return undefined;
    }
    const question = toInterviewContextQuestion(etat);
    this._question.set(question);
    return question;
  }

  /** État de la question contextuelle d'un thème, sans rien déclencher. */
  async refreshInterviewContextQuestion(theme: string): Promise<InterviewContextQuestion | undefined> {
    const etat = await this.tryOrUndefined(() => this.api.interviewContextQuestion(theme));
    if (!etat) {
      return undefined;
    }
    const question = toInterviewContextQuestion(etat);
    this._question.set(question);
    return question;
  }

  /** Suspend ou rétablit un consentement ; la trace est conservée côté serveur. */
  async updateConsent(patch: {
    collect?: boolean;
    share_with_supervisor?: boolean;
    ai_transfer?: boolean;
    reason?: string;
  }): Promise<void> {
    const consent = await this.api.updateConsent(patch);
    const profil = this.profile();
    if (profil) {
      this._profile.set({
        ...profil,
        consent: {
          collect: consent.collect,
          shareWithSupervisor: consent.share_with_supervisor,
          aiTransfer: consent.ai_transfer === true,
          at: profil.consent.at,
        },
      });
    }
  }

  /* ------------------------------------------------------------------ *
   * Notifications, audit et pilotage
   * ------------------------------------------------------------------ */

  async markNotificationRead(notificationId: string): Promise<void> {
    const notification = toNotification(await this.api.markNotificationRead(notificationId));
    this._notifications.update((items) =>
      items.map((item) => (item.id === notification.id ? notification : item)),
    );
  }

  async markAllNotificationsRead(): Promise<void> {
    await this.api.markAllNotificationsRead();
    this._notifications.update((items) => items.map((item) => ({ ...item, read: true })));
  }

  /**
   * Génère un export RH anonymisé et renvoie son contenu.
   *
   * Le nombre de lignes est celui **du serveur** : l'interface ne
   * l'estime pas, elle lit ce que l'API a réellement produit.
   */
  async generateExport(type: string): Promise<{ records: number; content: string }> {
    const contenu = await this.api.generateExport(type);
    return { records: contenu.records, content: contenu.content };
  }

  /** Fige une photo horodatée des 13 KPI. */
  async captureKpis(): Promise<void> {
    await this.api.captureKpis();
    await this.loadPilotage();
  }

  /* ------------------------------------------------------------------ *
   * Aides
   * ------------------------------------------------------------------ */

  /** Demande de formation connue du service. */
  requestById(requestId: string): TrainingRequest | undefined {
    return this.requests().find((demande) => demande.id === requestId);
  }

  /** Dernière épreuve ouverte sur un parcours. */
  private latestEvaluation(requestId: string): EvaluationRecord | undefined {
    return this.evaluations()
      .filter((record) => record.requestId === requestId)
      .sort((a, b) => b.attempt - a.attempt)[0];
  }

  private employeeName(): string {
    const user = this.session.user();
    return user?.name ?? '';
  }

  private replaceRequest(demande: TrainingRequest): void {
    this._requests.update((demandes) => {
      const existe = demandes.some((item) => item.id === demande.id);
      return existe
        ? demandes.map((item) => (item.id === demande.id ? demande : item))
        : [demande, ...demandes];
    });
  }

  private replaceProgress(progression: {
    request_id: string;
    employee_id: string;
    percent: number;
    current_unit_id: string | null;
    units: Record<string, unknown>[];
    notes: Record<string, unknown>;
    completed_at: string | null;
  }): void {
    const demande = this.requestById(progression.request_id);
    const programme = this.programs().find(
      (item) => item.requestId === progression.request_id,
    );
    const mapped = toProgress(
      progression,
      programme?.id ?? demande?.trainingId ?? '',
      demande?.startedAt,
    );
    this._progresses.update((progressions) => {
      const existe = progressions.some((item) => item.requestId === progression.request_id);
      return existe
        ? progressions.map((item) => (item.requestId === progression.request_id ? mapped : item))
        : [...progressions, mapped];
    });
  }

  private replaceEvaluation(
    epreuve: {
      id: string;
      request_id: string;
      employee_id: string;
      method: EvaluationMethod;
      status: string;
      document: Record<string, unknown>;
      answers: Record<string, unknown>;
      duration_minutes: number;
      attempt: number;
      draft_saved_at: string | null;
      opened_at: string | null;
      submitted_at: string | null;
      origin: 'DETERMINISTE' | 'AGENT';
    },
    existante: EvaluationRecord,
  ): void {
    const record = toEvaluation(epreuve, existante.trainingId, existante.employeeName);
    this._evaluations.update((records) =>
      records.map((item) => (item.id === record.id ? record : item)),
    );
  }

  private async refreshRequest(requestId: string): Promise<void> {
    const demande = toTrainingRequest(await this.api.trainingRequest(requestId));
    this.replaceRequest(demande);
  }

  private async refreshRequests(): Promise<void> {
    const demandes = await this.api.trainingRequests();
    this._requests.set(demandes.map(toTrainingRequest));
  }

  private async refreshGaps(): Promise<void> {
    const employeeId = this.employeeId();
    const ecarts = await this.api.gaps();
    this._gaps.set(ecarts.map((ecart) => toGap(ecart, employeeId)));
  }

  /** Exécute un appel dont l'absence de résultat n'est pas une erreur. */
  private async tryOrUndefined<T>(action: () => Promise<T>): Promise<T | undefined> {
    try {
      return await action();
    } catch {
      return undefined;
    }
  }
}
