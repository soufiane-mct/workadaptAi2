import {
  AgentCvStatus,
  AgentElement,
  AgentExtraction,
  AgentJobState,
  AgentRunHealth,
  AgentTaskStatus,
  AgentTrigger,
  AgentsOverview,
  AppNotification,
  AuditEntry,
  CatalogueEtat,
  CatalogueProposal,
  Certificate,
  CertificateDossier,
  CollectionEvent,
  CollectionRun,
  CollectionSource,
  CollectorStatus,
  CollectorSyncReport,
  CvCatalogueTool,
  CvExtraction,
  CvMention,
  DataSource,
  Domain,
  DrillVerdict,
  EVALUATION_METHOD_LABELS,
  EvaluationDocument,
  EvaluationMethod,
  EvaluationOrigin,
  EvaluationRecord,
  EvaluationReport,
  EvaluationStatus,
  FORMAT_LABELS,
  GapBasis,
  GapLifecycle,
  GapPriority,
  InterviewCitation,
  InterviewDiagnosticResult,
  InterviewContextQuestion,
  InterviewRelance,
  InterviewSession,
  InferenceOrigin,
  Kpi,
  KpiUnit,
  MarketRequirement,
  OnboardingProfile,
  PastTraining,
  PendingAccounts,
  ProposalOrigin,
  ProposalStatus,
  PurgeReport,
  RechercheWebEtat,
  ReportExport,
  RhBoucle,
  RhCertifications,
  Role,
  RoleSource,
  SkillEstimate,
  SkillGap,
  SkillHistoryEntry,
  SkillSource,
  SkillTrendSeries,
  TeamMemberProfile,
  TeamMemberSkill,
  TechSignal,
  TrainingFormat,
  TrainingNeed,
  TrainingProgress,
  TrainingProgram,
  TrainingProgramOrigin,
  TrainingRequest,
  TrainingRequestStatus,
  TutorConversation,
  TutorTurn,
  UnitProgress,
  User,
  VeilleDepot,
  VeilleEtat,
  VeilleSource,
} from '../models';
import {
  ServerAgentCvStatus,
  ServerAgentsOverview,
  ServerAuditEntry,
  ServerCatalogueEtat,
  ServerCatalogueProposal,
  ServerCertificate,
  ServerCollectionEvent,
  ServerCollectionRun,
  ServerCollectorStatus,
  ServerCollectorSync,
  ServerConsent,
  ServerDataSource,
  ServerDrillVerdict,
  ServerEvaluation,
  ServerEvaluationRecord,
  ServerExport,
  ServerGap,
  ServerInterviewAncrage,
  ServerInterviewQuestion,
  ServerInterviewRelance,
  ServerKpi,
  ServerMarketRequirement,
  ServerNotification,
  ServerPendingAccounts,
  ServerPlatformDataSource,
  ServerProfile,
  ServerPurgeReport,
  ServerRechercheWebEtat,
  ServerRhBoucle,
  ServerRhCertifications,
  ServerSkill,
  ServerSkillHistory,
  ServerSkillTrend,
  ServerTeamEvaluation,
  ServerTeamMember,
  ServerTeamSkill,
  ServerTechSignal,
  ServerTrainingNeed,
  ServerTrainingProgress,
  ServerTrainingRequest,
  ServerTutorConversation,
  ServerUser,
  ServerVeilleDepot,
  ServerVeilleEtat,
  ServerVeilleSource,
} from './server.contract';

/**
 * Conversion des charges utiles du serveur vers les types de l'interface.
 *
 * Le serveur parle `snake_case`, l'interface parle `camelCase`. La conversion
 * est faite **ici**, une fois pour toutes : aucun écran ne connaît le format
 * du transport.
 */

/** Rôles connus : une valeur inattendue retombe sur le rôle le plus prudent. */
const ROLES: Role[] = ['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'];

/** Origines de rôle connues : une valeur inattendue retombe sur la plateforme. */
const SOURCES_ROLE: RoleSource[] = ['SELF', 'DEMO', 'ADMIN'];

const SOURCES: CollectionSource[] = [
  'CV',
  'INTERVIEW',
  'COLLECTOR',
  'CONNECTED_APP',
  'PAST_TRAINING',
  'TRAINING_COMPLETION',
  'TRAINING_STEP',
  'EVALUATION_RESULT',
  'TECH_WATCH',
];

const SKILL_SOURCES: SkillSource[] = [
  'OBSERVED',
  'DECLARED',
  'ASSESSED',
  'CERTIFIED',
  'EXPOSITION',
];

const GAP_STATUSES: GapLifecycle[] = [
  'NOUVEAU',
  'EN_ATTENTE',
  'RECONNU',
  'EN_FORMATION',
  'PARTIELLEMENT_RESOLU',
  'RESOLU',
  'TOUJOURS_OUVERT',
  'SUSPENDU',
];

const GAP_BASES: GapBasis[] = ['VERIFIED', 'EXPOSITION'];

/** Origines d'inférence connues : une valeur inattendue retombe sur le serveur. */
const INFERENCE_ORIGINS: InferenceOrigin[] = ['DETERMINISTE', 'AGENT'];

/** États de proposition connus : une valeur inattendue retombe sur « en attente ». */
const PROPOSAL_STATUSES: ProposalStatus[] = [
  'PENDING',
  'APPROVED',
  'REJECTED',
  'CHANGES_REQUESTED',
];

/** Origines de proposition connues : une valeur inattendue retombe sur le signal local. */
const PROPOSAL_ORIGINS: ProposalOrigin[] = ['SIGNAL_LOCAL', 'WEB'];

const PRIORITIES: GapPriority[] = ['HIGH', 'MEDIUM', 'LOW'];

const REQUEST_STATUSES: TrainingRequestStatus[] = [
  'PENDING',
  'APPROVED',
  'REJECTED',
  'CHANGES_REQUESTED',
  'IN_PROGRESS',
  'COMPLETED',
  'CANCELLED',
];

const FORMATS: TrainingFormat[] = [
  'MULTIMEDIA',
  'INTERACTIVE',
  'PRACTICAL',
  'PROJECT',
  'SIMULATION',
  'AI_TUTORED',
  'COLLABORATIVE',
];

const DOMAINS: Domain[] = [
  'DEV',
  'DATA_AI',
  'ECOMMERCE',
  'AUDIT_QUALITY',
  'MARKETING',
  'RH',
  'FINANCE',
  'DESIGN',
  'OTHER',
];

const UNITS: KpiUnit[] = ['PERCENT', 'POINTS', 'MINUTES', 'SECONDS'];

function oneOf<T>(value: unknown, values: T[], fallback: T): T {
  return values.includes(value as T) ? (value as T) : fallback;
}

/** Initiales d'un nom complet, pour l'affichage de l'avatar. */
export function initialsDe(nom: string): string {
  const morceaux = nom.trim().split(/\s+/).filter(Boolean);
  if (!morceaux.length) {
    return '?';
  }
  if (morceaux.length === 1) {
    return morceaux[0].slice(0, 2).toUpperCase();
  }
  return `${morceaux[0][0]}${morceaux[morceaux.length - 1][0]}`.toUpperCase();
}

/* -------------------------------------------------------------------------- */
/* Identité                                                                    */
/* -------------------------------------------------------------------------- */

export function toUser(dto: ServerUser): User {
  return {
    id: dto.id,
    name: dto.full_name,
    email: dto.email,
    role: oneOf(dto.role, ROLES, 'EMPLOYEE'),
    jobTitle: dto.job_title ?? '',
    department: dto.department ?? '',
    initials: initialsDe(dto.full_name),
    employeeId: dto.employee_id ?? undefined,
    roleValidated: dto.role_validated,
    roleSource: oneOf(dto.role_source, SOURCES_ROLE, 'DEMO'),
    isActive: dto.is_active,
    roleRejectionReason: dto.role_rejection_reason ?? undefined,
    managerId: dto.manager_id ?? undefined,
  };
}

/**
 * File des comptes en attente de validation.
 *
 * L'effectif vient du serveur : l'interface ne le recalcule pas.
 */
export function toPendingAccounts(dto: ServerPendingAccounts): PendingAccounts {
  return {
    total: dto.total,
    accounts: dto.accounts.map(toUser),
  };
}

/* -------------------------------------------------------------------------- */
/* Profil                                                                      */
/* -------------------------------------------------------------------------- */

/**
 * Analyse d'un CV conservée par le serveur.
 *
 * Le document fait foi : les compétences citées sont celles que le serveur a
 * relevées dans le texte, avec leurs lignes. Les expériences, certifications
 * et projets restent vides tant qu'aucun agent ne les exploite : l'interface
 * ne les invente pas.
 */
export function toCvExtraction(dto: Record<string, unknown>): CvExtraction {
  const competences = Array.isArray(dto['competences']) ? dto['competences'] : [];
  const mentions: CvMention[] = competences
    .filter((item): item is Record<string, unknown> => typeof item === 'object' && item !== null)
    .map((item) => ({
      terme: typeof item['terme'] === 'string' ? item['terme'] : '',
      code: typeof item['code'] === 'string' ? item['code'] : '',
      libelle: typeof item['libelle'] === 'string' ? item['libelle'] : '',
      lignes: Array.isArray(item['lignes'])
        ? item['lignes'].filter((ligne): ligne is number => typeof ligne === 'number')
        : [],
    }))
    .filter((mention) => mention.terme.length > 0);
  const textes = (champ: string): string[] =>
    Array.isArray(dto[champ])
      ? dto[champ].filter((item): item is string => typeof item === 'string')
      : [];
  const catalogue: CvCatalogueTool[] = (
    Array.isArray(dto['catalogue']) ? dto['catalogue'] : []
  )
    .filter((item): item is Record<string, unknown> => typeof item === 'object' && item !== null)
    .map((item) => ({
      terme: typeof item['terme'] === 'string' ? item['terme'] : '',
      libelle: typeof item['libelle'] === 'string' ? item['libelle'] : '',
      famille: typeof item['famille'] === 'string' ? item['famille'] : '',
      lignes: Array.isArray(item['lignes'])
        ? item['lignes'].filter((ligne): ligne is number => typeof ligne === 'number')
        : [],
    }))
    .filter((item) => item.terme.length > 0);
  return {
    fileName: typeof dto['fileName'] === 'string' ? dto['fileName'] : 'cv',
    uploadedAt: typeof dto['uploadedAt'] === 'string' ? dto['uploadedAt'] : '',
    skills: Array.isArray(dto['skills'])
      ? dto['skills'].filter((item): item is string => typeof item === 'string')
      : [],
    tools: Array.isArray(dto['tools'])
      ? dto['tools'].filter((item): item is string => typeof item === 'string')
      : [],
    experiences: textes('experiences'),
    certifications: textes('certifications'),
    projects: textes('projects'),
    nature: typeof dto['nature'] === 'string' ? dto['nature'] : undefined,
    size: typeof dto['size'] === 'number' ? dto['size'] : undefined,
    mentions,
    catalogue,
    text: typeof dto['text'] === 'string' ? dto['text'] : undefined,
    texteTronque: dto['texteTronque'] === true,
  };
}

/** États d'agent connus : une valeur inattendue retombe sur l'indisponibilité. */
const AGENT_STATUS: AgentTaskStatus[] = [
  'NON_DEMANDE',
  'EN_ATTENTE',
  'EN_COURS',
  'PRET',
  'INDISPONIBLE',
];

/** Élément d'extraction, tel que le serveur l'a validé. */
function toAgentElement(dto: unknown): AgentElement | undefined {
  if (typeof dto !== 'object' || dto === null) {
    return undefined;
  }
  const item = dto as Record<string, unknown>;
  const intitule = typeof item['intitule'] === 'string' ? item['intitule'] : '';
  const citation = typeof item['citation'] === 'string' ? item['citation'] : '';
  const ligne = typeof item['ligne'] === 'number' ? item['ligne'] : 0;
  if (!intitule || !citation || ligne < 1) {
    return undefined;
  }
  return {
    intitule,
    organisation: typeof item['organisation'] === 'string' ? item['organisation'] : null,
    debut: typeof item['debut'] === 'string' ? item['debut'] : null,
    fin: typeof item['fin'] === 'string' ? item['fin'] : null,
    competenceCode: typeof item['competence_code'] === 'string' ? item['competence_code'] : null,
    citation,
    ligne,
    statutCatalogue:
      typeof item['statut_catalogue'] === 'string' ? item['statut_catalogue'] : null,
    famille: typeof item['famille'] === 'string' ? item['famille'] : null,
  };
}

/** Liste d'éléments d'extraction, filtrée : un élément invalide est écarté. */
function toAgentElements(dto: unknown): AgentElement[] {
  if (!Array.isArray(dto)) {
    return [];
  }
  return dto
    .map((item) => toAgentElement(item))
    .filter((item): item is AgentElement => item !== undefined);
}

/**
 * Extraction produite par l'agent « lecture de document ».
 *
 * Le contenu vient du serveur : il a déjà passé le schéma strict et le
 * contrôle des citations. L'interface ne fait que le mettre en forme.
 */
export function toAgentExtraction(dto: unknown): AgentExtraction | undefined {
  if (typeof dto !== 'object' || dto === null) {
    return undefined;
  }
  const item = dto as Record<string, unknown>;
  return {
    experiences: toAgentElements(item['experiences']),
    certifications: toAgentElements(item['certifications']),
    projects: toAgentElements(item['projects']),
    tools: toAgentElements(item['tools']),
  };
}

/**
 * État de l'agent « lecture de document ».
 *
 * L'extraction n'est présente que si le serveur en a renvoyé une : le
 * navigateur n'en fabrique jamais.
 */
export function toAgentCvStatus(dto: ServerAgentCvStatus): AgentCvStatus {
  return {
    statut: oneOf(dto.statut, AGENT_STATUS, 'INDISPONIBLE'),
    message: dto.message ?? '',
    codeErreur: dto.code_erreur ?? null,
    jobId: dto.job_id ?? null,
    termineLe: dto.termine_le ?? null,
    extraction: dto.extraction ? toAgentExtraction(dto.extraction) : null,
  };
}

/**
 * État d'une relance d'entretien.
 *
 * La source est normalisée : une valeur inattendue retombe sur la source
 * déterministe, qui est la plus prudente — elle n'attribue rien au
 * modèle.
 */
export function toInterviewRelance(dto: ServerInterviewRelance): InterviewRelance {
  return {
    theme: dto.theme,
    question: dto.question ?? null,
    source: dto.source === 'agent' ? 'agent' : 'deterministe',
    libelle: dto.libelle ?? '',
    statut: oneOf(dto.statut, AGENT_STATUS, 'INDISPONIBLE'),
    relance: typeof dto.relance === 'number' ? dto.relance : 0,
    maxRelances: typeof dto.max_relances === 'number' ? dto.max_relances : 2,
    codeErreur: dto.code_erreur ?? null,
    message: dto.message ?? null,
  };
}

/**
 * Question contextuelle d'un thème d'entretien.
 *
 * La source est normalisée : une valeur inattendue retombe sur la source
 * déterministe, qui est la plus prudente — elle n'attribue rien au
 * modèle. Les ancrages ne sont repris que s'ils portent un extrait : une
 * ancre sans extrait n'est pas une source vérifiable.
 */
export function toInterviewContextQuestion(dto: ServerInterviewQuestion): InterviewContextQuestion {
  return {
    theme: dto.theme,
    question: dto.question ?? '',
    source: dto.source === 'agent' ? 'agent' : 'deterministe',
    libelle: dto.libelle ?? '',
    statut: oneOf(dto.statut, AGENT_STATUS, 'INDISPONIBLE'),
    codeErreur: dto.code_erreur ?? null,
    message: dto.message ?? null,
    elementsAttendus: Array.isArray(dto.elements_attendus)
      ? dto.elements_attendus.filter((item): item is string => typeof item === 'string')
      : [],
    ancrages: Array.isArray(dto.ancrages)
      ? dto.ancrages
          .filter(
            (item): item is ServerInterviewAncrage =>
              typeof item === 'object' && item !== null && typeof item.extrait === 'string',
          )
          .map((item) => ({ source: item.source ?? '', extrait: item.extrait ?? '' }))
      : [],
  };
}

/**
 * Entretien conservé par le serveur.
 *
 * Le diagnostic affiché est celui du serveur : le navigateur ne le recalcule
 * pas et ne l'invente pas.
 */
export function toInterviewSession(dto: Record<string, unknown>): InterviewSession | undefined {  if (!dto) {
    return undefined;
  }
  const answers = dossierTexte(dto['answers']);
  const statuses = dossierTexte(dto['statuses']);
  const citations: InterviewCitation[] = Array.isArray(dto['citations'])
    ? dto['citations']
        .filter((item): item is Record<string, unknown> => typeof item === 'object' && item !== null)
        .map((item) => ({
          terme: typeof item['terme'] === 'string' ? item['terme'] : '',
          code: typeof item['code'] === 'string' ? item['code'] : '',
          libelle: typeof item['libelle'] === 'string' ? item['libelle'] : '',
          themes: Array.isArray(item['themes'])
            ? item['themes'].filter((theme): theme is string => typeof theme === 'string')
            : [],
          lignes: Array.isArray(item['lignes'])
            ? item['lignes'].filter((ligne): ligne is number => typeof ligne === 'number')
            : [],
        }))
    : [];
  const diagnostic = dto['diagnostic'];
  return {
    id: typeof dto['id'] === 'string' ? dto['id'] : '',
    at: typeof dto['at'] === 'string' ? dto['at'] : '',
    answers,
    statuses,
    diagnostic:
      diagnostic && typeof diagnostic === 'object'
        ? (diagnostic as unknown as InterviewDiagnosticResult)
        : undefined,
    citations,
  };
}

/** Extrait un dossier de chaînes d'une charge utile serveur. */
function dossierTexte(source: unknown): Record<string, string> {
  if (!source || typeof source !== 'object') {
    return {};
  }
  const resultat: Record<string, string> = {};
  for (const [cle, valeur] of Object.entries(source as Record<string, unknown>)) {
    if (typeof valeur === 'string') {
      resultat[cle] = valeur;
    }
  }
  return resultat;
}

export function toProfile(dto: ServerProfile, consent: ServerConsent): OnboardingProfile {
  const preferences = dto.preferences ?? {};
  const formats = Array.isArray(preferences['formats'])
    ? (preferences['formats'] as string[]).filter((format): format is TrainingFormat =>
        FORMATS.includes(format as TrainingFormat),
      )
    : [];
  const pastTrainings = Array.isArray(dto.past_trainings)
    ? (dto.past_trainings as PastTraining[])
    : [];
  return {
    id: `profil-${dto.employee_id}`,
    userId: dto.employee_id,
    employeeId: dto.employee_id,
    firstName: dto.first_name,
    lastName: dto.last_name,
    email: dto.email,
    department: dto.department ?? '',
    jobTitle: dto.job_title ?? '',
    domain: oneOf(dto.domain, DOMAINS, 'OTHER'),
    seniority: oneOf(preferences['seniority'], ['JUNIOR', 'CONFIRMED', 'SENIOR', 'LEAD'], 'CONFIRMED'),
    tools: Array.isArray(dto.tools) ? (dto.tools as string[]) : [],
    projects: Array.isArray(preferences['projects']) ? (preferences['projects'] as string[]) : [],
    objectives: Array.isArray(preferences['objectives']) ? (preferences['objectives'] as string[]) : [],
    weeklyHours: typeof preferences['weeklyHours'] === 'number' ? preferences['weeklyHours'] : 6,
    preferences: formats,
    consent: {
      collect: consent.collect,
      shareWithSupervisor: consent.share_with_supervisor,
      aiTransfer: consent.ai_transfer === true,
      at: dto.onboarding_completed_at ?? new Date().toISOString(),
    },
    cv: dto.cv ? toCvExtraction(dto.cv) : undefined,
    pastTrainings,
    updatedAt: dto.onboarding_completed_at ?? new Date().toISOString(),
  };
}

/* -------------------------------------------------------------------------- */
/* Compétences et écarts                                                       */
/* -------------------------------------------------------------------------- */

export function toSkill(dto: ServerSkill, employeeId: string): SkillEstimate {
  return {
    employeeId,
    code: dto.code,
    label: dto.label,
    category: dto.category,
    level: dto.level,
    target: dto.target,
    confidence: dto.confidence,
    trend: dto.trend,
    source: oneOf(dto.source, SKILL_SOURCES, 'OBSERVED'),
    // Le serveur est l'autorité : c'est lui qui décide si un niveau est
    // vérifié. Une déclaration n'est jamais comptée comme évaluée.
    evaluated: dto.evaluated,
    evidence: [],
    lastAssessed: dto.last_assessed_at ?? undefined,
    updatedAt: dto.last_assessed_at ?? new Date().toISOString(),
  };
}

export function toGap(dto: ServerGap, employeeId: string): SkillGap {
  const basis = oneOf(dto.basis, GAP_BASES, 'VERIFIED');
  return {
    employeeId,
    id: dto.id,
    skillCode: dto.skill_code,
    skillLabel: dto.skill_label,
    currentLevel: dto.current_level,
    targetLevel: dto.target_level,
    gap: dto.gap,
    basis,
    // Le serveur tranche : « évalué » signifie « niveau issu d'une épreuve ».
    // La base de l'écart ne le dit pas — un écart créé par une déclaration
    // est `VERIFIED` sans être évalué.
    evaluated: dto.evaluated,
    priority: oneOf(dto.priority, PRIORITIES, 'LOW'),
    confidence: dto.confidence,
    // Les faits observés viennent du serveur : l'interface ne les invente pas,
    // et les affiche à côté de l'inférence.
    observedFacts: (dto.observed_facts ?? []).map((fait) => ({
      id: fait.id,
      at: fait.at,
      source: oneOf(fait.source, SOURCES, 'COLLECTOR'),
      statement: fait.label,
      observed: true,
      confidence: fait.confidence,
      verified: fait.verified,
    })),
    inference: dto.inference,
    // L'origine de l'inférence vient du serveur : l'interface ne la devine
    // pas. Une valeur inattendue retombe sur « règle du serveur », qui est
    // la valeur prudente — mieux vaut afficher une règle du serveur que
    // présenter une règle comme une production d'agent.
    inferenceOrigin: oneOf(dto.inference_origin, INFERENCE_ORIGINS, 'DETERMINISTE'),
    inferenceModel: dto.inference_model ?? null,
    inferenceAt: dto.inference_at ?? null,
    inferenceSources: (dto.inference_sources ?? []).map((source) => ({
      id: source.id,
      portee: source.portee,
    })),
    // Les exigences du **marché** sont conservées à part des faits : un
    // fait vient du poste du collaborateur, une exigence vient du marché.
    inferenceMarket: (dto.inference_market ?? []).map((source) => ({
      id: source.id,
      portee: source.portee,
      exigence: source.exigence ?? '',
      sourceUrl: source.source_url ?? '',
      sourceDate: source.source_date ?? null,
      importance: source.importance ?? '',
    })),
    inferenceDivergence: dto.inference_divergence
      ? { nature: dto.inference_divergence.nature, texte: dto.inference_divergence.texte }
      : null,
    // La version du catalogue est celle du serveur : elle permet de relire
    // l'analyse dans le contexte de sa version du catalogue.
    catalogueVersion: dto.catalogue_version ?? null,
    sources: dto.sources.filter((source): source is SkillSource =>
      SKILL_SOURCES.includes(source as SkillSource),
    ),
    recommendedFormats: dto.recommended_formats.filter((format): format is TrainingFormat =>
      FORMATS.includes(format as TrainingFormat),
    ),
    status: oneOf(dto.status, GAP_STATUSES, 'NOUVEAU'),
    detectedAt: dto.detected_at,
    priorityUpdatedAt: dto.priority_updated_at,
  };
}

/* -------------------------------------------------------------------------- */
/* Collecte                                                                    */
/* -------------------------------------------------------------------------- */

/**
 * Compte rendu de purge : les champs du serveur sont nommés en français
 * technique, ceux du domaine sont camelCase.
 */
export function toPurgeReport(dto: ServerPurgeReport): PurgeReport {
  return {
    employeeId: dto.employee_id,
    totalSupprime: dto.total_supprime,
    evenementsSupprimes: dto.evenements_supprimes,
    executionsSupprimees: dto.executions_supprimees,
    preuvesSupprimees: dto.preuves_supprimees,
    ecartsSupprimes: dto.ecarts_supprimes,
    estimationsSupprimees: dto.estimations_supprimees,
    historiqueSupprime: dto.historique_supprime,
    notificationsSupprimees: dto.notifications_supprimees,
    jetonsRevoques: dto.jetons_revoques,
    conservees: dto.conservees ?? {},
  };
}

export function toCollectionEvent(dto: ServerCollectionEvent, employeeId: string): CollectionEvent {
  return {
    employeeId,
    id: dto.id,
    at: dto.at,
    source: oneOf(dto.source, SOURCES, 'COLLECTOR'),
    type: dto.type as CollectionEvent['type'],
    label: dto.label,
    detail: dto.detail,
    skillCodes: dto.skill_codes ?? [],
    observed: dto.observed,
    confidence: dto.confidence,
    proof: dto.proof,
  };
}

export function toCollectionRun(dto: ServerCollectionRun, employeeId: string): CollectionRun {
  return {
    employeeId,
    id: dto.id,
    kind: dto.kind === 'INITIAL' ? 'INITIAL' : 'DAILY',
    startedAt: dto.started_at,
    finishedAt: dto.finished_at ?? undefined,
    eventsCount: dto.events_count,
    newGaps: dto.new_gaps,
    status: oneOf(dto.status, ['SUCCESS', 'PARTIAL', 'FAILED'], 'FAILED'),
    error: dto.error ?? undefined,
    sourcesUsed: (dto.sources_used ?? []).filter((source): source is CollectionSource =>
      SOURCES.includes(source as CollectionSource),
    ),
  };
}

export function toDataSource(dto: ServerDataSource, employeeId: string): DataSource {
  return {
    employeeId,
    code: oneOf(dto.code, SOURCES, 'COLLECTOR'),
    label: dto.label,
    description: dto.description ?? '',
    status: oneOf(dto.status, ['CONNECTED', 'PARTIAL', 'NOT_CONNECTED'], 'NOT_CONNECTED'),
    lastSync: dto.last_sync ?? undefined,
    records: dto.records,
  };
}

/** État du collecteur ActivityWatch du collaborateur connecté. */
export function toCollectorStatus(dto: ServerCollectorStatus): CollectorStatus {
  return {
    active: dto.active,
    available: dto.available,
    consent: dto.consent,
    startedAt: dto.started_at ?? undefined,
    stoppedAt: dto.stopped_at ?? undefined,
    lastAttemptAt: dto.last_attempt_at ?? undefined,
    lastSyncAt: dto.last_sync_at ?? undefined,
    lastError: dto.last_error ?? undefined,
    deviceId: dto.device_id ?? undefined,
  };
}

/** Compte rendu d'une synchronisation du collecteur ActivityWatch. */
export function toCollectorSyncReport(dto: ServerCollectorSync): CollectorSyncReport {
  return {
    ...toCollectorStatus(dto),
    received: dto.received,
    accepted: dto.accepted,
    duplicates: dto.duplicates,
    rejected: dto.rejected,
    runId: dto.run_id ?? undefined,
    message: dto.message,
  };
}

/**
 * Source de collecte à l'échelle de la plateforme.
 *
 * La vue d'administration décrit l'infrastructure, pas un collaborateur :
 * `employeeId` vaut « plateforme » et aucun nom n'est exposé.
 */
export function toPlatformDataSource(dto: ServerPlatformDataSource): DataSource {
  return {
    employeeId: 'plateforme',
    code: oneOf(dto.code, SOURCES, 'COLLECTOR'),
    label: dto.label,
    description: dto.description ?? '',
    status: oneOf(dto.status, ['CONNECTED', 'PARTIAL', 'NOT_CONNECTED'], 'NOT_CONNECTED'),
    lastSync: dto.last_sync ?? undefined,
    records: dto.records,
  };
}

/* -------------------------------------------------------------------------- */
/* Formation                                                                   */
/* -------------------------------------------------------------------------- */

export function toTrainingRequest(dto: ServerTrainingRequest): TrainingRequest {
  return {
    id: dto.id,
    employeeId: dto.employee_id,
    employeeName: dto.employee_name,
    gapId: dto.gap_id,
    skillCode: dto.skill_code,
    skillLabel: dto.skill_label,
    subject: dto.subject,
    objective: dto.objective,
    domain: oneOf(dto.domain, DOMAINS, 'OTHER'),
    format: oneOf(dto.format, FORMATS, 'PRACTICAL'),
    levelFrom: dto.level_from,
    levelTo: dto.level_to,
    status: oneOf(dto.status, REQUEST_STATUSES, 'PENDING'),
    requestedAt: dto.requested_at,
    decidedAt: dto.decided_at ?? undefined,
    supervisorNote: dto.supervisor_note ?? undefined,
    trainingId: dto.program_id ?? '',
    progressPercent: dto.progress_percent,
    startedAt: dto.started_at ?? undefined,
    completedAt: dto.completed_at ?? undefined,
    unitsDone: dto.units_done,
    unitsTotal: dto.units_total,
    minutesSpent: dto.minutes_spent,
    evaluationScore: dto.evaluation_score ?? undefined,
    evaluationPassed: dto.evaluation_passed ?? undefined,
  };
}

/**
 * Convertit le curriculum du serveur en parcours de l'interface.
 *
 * Le curriculum serveur conserve les clés `camelCase` du contrat frontend :
 * aucune conversion n'est nécessaire, seulement l'identifiant du parcours
 * et les **données d'origine** — l'origine elle-même et la version.
 *
 * L'origine est une donnée du parcours : elle est décidée par le serveur
 * et recopiée telle quelle. L'interface ne la déduit jamais.
 */
export function toProgram(dto: {
  id: string;
  request_id: string;
  content: Record<string, unknown>;
  version?: number;
  origin?: 'DETERMINISTE' | 'AGENT';
  generator_run_id?: string | null;
}): TrainingProgram {
  const origin = dto.origin ?? 'DETERMINISTE';
  return {
    ...(dto.content as unknown as TrainingProgram),
    id: dto.id,
    requestId: dto.request_id,
    origin,
    version: dto.version ?? 1,
    generatorRunId: dto.generator_run_id ?? undefined,
  };
}

/**
 * Convertit une exigence du marché, avec sa provenance complète.
 *
 * Les deux dates sont conservées : la date de **publication** de la source
 * et la date de **consultation** ne disent pas la même chose.
 */
export function toMarketRequirement(dto: ServerMarketRequirement): MarketRequirement {
  return {
    id: dto.id,
    skillCode: dto.skill_code,
    competenceLabel: dto.competence_label,
    exigence: dto.exigence,
    nature: dto.nature,
    importance: dto.importance,
    explicite: dto.explicite,
    sourceUrl: dto.source_url,
    sourceTitle: dto.source_title,
    sourceDate: dto.source_date ?? null,
    retrievedAt: dto.retrieved_at ?? null,
    provider: dto.provider,
    model: dto.model ?? null,
  };
}

/**
 * Convertit un tour de conversation.
 *
 * Le rôle vient du serveur : l'interface ne le devine pas à partir du
 * texte. Un rôle inconnu retombe sur « collaborateur », qui est la valeur
 * prudente — mieux vaut afficher un tour comme le sien que comme celui du
 * tuteur.
 */
function toTutorTurn(dto: ServerTutorConversation['tours'][number]): TutorTurn {
  return {
    id: dto.id,
    unitId: dto.unit_id,
    role: dto.role === 'TUTEUR' ? 'TUTEUR' : 'COLLABORATEUR',
    contenu: dto.contenu,
    indices: dto.indices ?? [],
    exerciceSupplementaire: dto.exercice_supplementaire
      ? {
          prompt: dto.exercice_supplementaire.prompt,
          attendus: dto.exercice_supplementaire.attendus ?? [],
          indices: dto.exercice_supplementaire.indices ?? [],
        }
      : null,
    // Le signal de compréhension est **ce que le tuteur a compris**, jamais
    // un niveau : l'interface ne le présente pas comme une évaluation.
    comprehension: dto.comprehension ?? null,
    agentRunId: dto.agent_run_id ?? null,
    at: dto.at ?? null,
  };
}

/**
 * Convertit une conversation de tutorat.
 *
 * L'ordre des tours vient du serveur : c'est lui qui conserve la
 * conversation, et l'interface ne la réordonne pas.
 */
export function toTutorConversation(dto: ServerTutorConversation): TutorConversation {
  return {
    requestId: dto.request_id,
    unitId: dto.unit_id,
    tours: (dto.tours ?? []).map(toTutorTurn),
    unite: dto.unite ?? {},
    agent: dto.agent ?? {},
    message: dto.message ?? '',
  };
}

/**
 * Origine d'un parcours, et modèle qui l'a composé.
 *
 * Le libellé vient du serveur : il est la seule source de vérité pour la
 * formulation affichée, et il nomme le modèle réellement utilisé.
 */
export function toProgramOrigin(dto: {
  origin: 'DETERMINISTE' | 'AGENT';
  version: number;
  generator_run_id: string | null;
  model: string | null;
  libelle: string;
}): TrainingProgramOrigin {
  return {
    origin: dto.origin,
    version: dto.version,
    generatorRunId: dto.generator_run_id,
    model: dto.model,
    libelle: dto.libelle,
  };
}

/**
 * Verdict de correction d'un deck de drills.
 *
 * La conversion porte sur le seul verdict : le programme lui-même ne porte
 * jamais de barème, le serveur ne l'envoie pas.
 */
export function toDrillVerdict(dto: ServerDrillVerdict): DrillVerdict {
  return {
    deckId: dto.deck_id,
    score: dto.score,
    threshold: dto.threshold,
    passed: dto.passed,
    answered: dto.answered,
    total: dto.total,
    results: (dto.results ?? []).map((resultat) => ({
      id: resultat.id,
      correct: resultat.correct,
      answered: resultat.answered,
      gradable: resultat.gradable,
      picked: resultat.picked ?? [],
      correctIndexes: resultat.correct_indexes ?? [],
      explanation: resultat.explanation ?? '',
    })),
  };
}

export function toProgress(
  dto: ServerTrainingProgress,
  programId: string,
  startedAt?: string,
): TrainingProgress {
  const units = (dto.units ?? []).map((unit) => {
    const item = unit as Record<string, unknown>;
    return {
      unitId: String(item['unitId'] ?? ''),
      status: oneOf(item['status'], ['LOCKED', 'AVAILABLE', 'IN_PROGRESS', 'DONE'], 'LOCKED'),
      minutesSpent: Number(item['minutesSpent'] ?? 0),
      completedAt: item['completedAt'] ? String(item['completedAt']) : undefined,
      checkpointPassed:
        typeof item['checkpointPassed'] === 'boolean' ? item['checkpointPassed'] : undefined,
      notes: item['notes'] ? String(item['notes']) : undefined,
    } satisfies UnitProgress;
  });
  const notes = dto.notes ?? {};
  const minutes = units.reduce((total, unit) => total + unit.minutesSpent, 0);
  return {
    requestId: dto.request_id,
    programId,
    units,
    startedAt,
    lastActivityAt: startedAt,
    completedAt: dto.completed_at ?? undefined,
    capstoneSubmitted: notes['capstoneSubmitted'] === true,
    capstoneValidated: notes['capstoneValidated'] === true,
    capstoneProof: notes['capstoneProof'] ? String(notes['capstoneProof']) : undefined,
    minutesSpent: minutes,
    masterGatePassed: units.length > 0 && units.every((unit) => unit.status === 'DONE'),
  };
}

/* -------------------------------------------------------------------------- */
/* Évaluation et certification                                                 */
/* -------------------------------------------------------------------------- */

export function toEvaluation(
  dto: ServerEvaluation,
  trainingId: string,
  employeeName: string,
): EvaluationRecord {
  return {
    id: dto.id,
    requestId: dto.request_id,
    trainingId,
    employeeId: dto.employee_id,
    employeeName,
    method: dto.method,
    status: oneOf(
      dto.status,
      ['EN_FILE', 'GENERATION', 'PRETE', 'EN_COURS', 'SOUMISE', 'CORRECTION', 'CORRIGEE', 'ECHEC'],
      'PRETE',
    ) as EvaluationStatus,
    document: dto.document as unknown as EvaluationDocument,
    answers: dto.answers as EvaluationRecord['answers'],
    corrections: [],
    score: 0,
    decision: 'REVUE_HUMAINE',
    attempt: dto.attempt,
    generatedAt: dto.opened_at ?? new Date().toISOString(),
    submittedAt: dto.submitted_at ?? undefined,
    correctedAt: dto.submitted_at ?? undefined,
    origin: oneOf(dto.origin, ['DETERMINISTE', 'AGENT'], 'DETERMINISTE') as EvaluationOrigin,
  };
}

export function toReport(dto: ServerEvaluationRecord): EvaluationReport {
  const rapport = dto.report ?? {};
  return {
    id: String(rapport['id'] ?? dto.id),
    evaluationId: String(rapport['evaluationId'] ?? dto.evaluation_id),
    requestId: String(rapport['requestId'] ?? dto.request_id),
    method: dto.report['method'] as EvaluationReport['method'],
    score: dto.score,
    passScore: dto.pass_score,
    decision: dto.decision as EvaluationReport['decision'],
    criteria: (rapport['criteria'] ?? []) as EvaluationReport['criteria'],
    strengths: (rapport['strengths'] ?? []) as string[],
    gaps: (rapport['gaps'] ?? []) as string[],
    blocking: (rapport['blocking'] ?? dto.blocking_failures ?? []) as string[],
    feedback: (rapport['feedback'] ?? []) as EvaluationReport['feedback'],
    levelBefore: Number(rapport['levelBefore'] ?? 0),
    levelAfter: Number(rapport['levelAfter'] ?? 0),
    recommendations: (rapport['recommendations'] ?? []) as EvaluationReport['recommendations'],
    corriges: (rapport['corriges'] ?? []) as EvaluationReport['corriges'],
    at: String(rapport['at'] ?? dto.corrected_at),
    attempt: Number(rapport['attempt'] ?? 1),
  };
}

/**
 * Résultat d'évaluation d'un membre de l'équipe.
 *
 * L'identité du collaborateur est jointe au rapport : l'encadrant lit le
 * résultat de **son** équipe, et le nom affiché vient du serveur.
 */
export function toTeamReport(dto: ServerTeamEvaluation): EvaluationReport {
  const rapport = toReport({
    id: dto.id,
    evaluation_id: dto.id,
    request_id: dto.request_id,
    score: dto.score ?? 0,
    passed: dto.passed ?? false,
    pass_score: dto.pass_score,
    decision: dto.decision ?? 'ECHOUE',
    blocking_failures: [],
    criterion_results: [],
    report: dto.report ?? {},
    corrected_at: dto.corrected_at ?? new Date().toISOString(),
  });
  return {
    ...rapport,
    employeeId: dto.employee_id,
    employeeName: dto.employee_name,
  };
}

/**
 * Compétence d'un membre de l'équipe.
 *
 * Le niveau est celui du serveur : `null` signifie « non évalué ». Le
 * mapping ne complète jamais une valeur absente — l'interface affiche
 * l'absence, elle ne l'invente pas.
 */
export function toMemberSkill(dto: ServerTeamSkill): TeamMemberSkill {
  return {
    employeeId: dto.employee_id,
    code: dto.code,
    label: dto.label,
    level: dto.level,
    target: dto.target,
    confidence: dto.confidence,
    source: oneOf(dto.source, SKILL_SOURCES, 'OBSERVED'),
  };
}

/** Compteurs agrégés de la boucle : volumes réels, jamais de noms. */
export function toRhBoucle(dto: ServerRhBoucle): RhBoucle {
  return {
    ecartsDetectes: dto.ecarts_detectes,
    parcoursGeneres: dto.parcours_generes,
    parcoursApprouves: dto.parcours_approuves,
    formationsTerminees: dto.formations_terminees,
    evaluationsCorrigees: dto.evaluations_corrigees,
    certificatsDelivres: dto.certificats_delivres,
  };
}

/**
 * Certificats délivrés, agrégés par le serveur.
 *
 * Les codes de méthode et de format sont traduits ici, en un seul endroit :
 * les écrans ne manipulent jamais un code technique.
 */
export function toRhCertifications(dto: ServerRhCertifications): RhCertifications {
  return {
    total: dto.total,
    averageScore: dto.average_score,
    skills: dto.skills.map((item) => ({
      skill: item.skill,
      count: item.count,
      averageScore: item.average_score,
      methods: item.methods.map(
        (method) => EVALUATION_METHOD_LABELS[method as EvaluationMethod] ?? method,
      ),
      formats: item.formats.map((format) => FORMAT_LABELS[format as TrainingFormat] ?? format),
    })),
    methods: dto.methods.map((item) => ({
      method: EVALUATION_METHOD_LABELS[item.method as EvaluationMethod] ?? item.method,
      count: item.count,
      averageScore: item.average_score,
      share: item.share,
    })),
    formats: dto.formats.map((item) => ({
      format: FORMAT_LABELS[item.format as TrainingFormat] ?? item.format,
      count: item.count,
      share: item.share,
    })),
    timeline: dto.timeline.map((item) => ({
      month: item.month,
      count: item.count,
      averageScore: item.average_score,
      share: item.share,
    })),
  };
}

/** Collaborateur direct d'un encadrant : l'identité vient du serveur. */
export function toTeamMember(dto: ServerTeamMember): TeamMemberProfile {
  return {
    employeeId: dto.employee_id,
    name: dto.full_name,
    jobTitle: dto.job_title ?? '',
    department: dto.department ?? '',
    status: oneOf(dto.status, ['ACTIVE', 'INVITED', 'DISABLED'], 'ACTIVE'),
  };
}

export function toCertificate(dto: ServerCertificate, employeeName: string): Certificate {
  return {
    id: dto.id,
    requestId: dto.request_id,
    trainingId: dto.request_id,
    evaluationId: dto.evaluation_id,
    employeeId: dto.employee_id,
    // Le serveur nomme le titulaire du certificat : c'est lui qui connaît le
    // collaborateur concerné, y compris pour un certificat d'équipe.
    employeeName: dto.employee_name || employeeName,
    formationTitle: dto.formation_title,
    skillLabel: dto.skill_label,
    method: dto.method,
    score: dto.score,
    levelBefore: dto.level_before,
    levelAfter: dto.level_after,
    criteriaValidated: (dto.criteria ?? []).map((critere) => String(critere)),
    issuedAt: dto.issued_at,
    format: oneOf(dto.format, FORMATS, 'PRACTICAL'),
    serial: dto.serial,
    revokedAt: dto.revoked_at ?? null,
    revokedReason: dto.revoked_reason ?? null,
    dossier: toCertificateDossier(dto.dossier),
  };
}

/**
 * Signal de veille technologique, tel que le serveur le sert.
 *
 * La conversion ne fabrique rien : la pertinence et son libellé viennent
 * du serveur, la provenance aussi. L'interface ne recalcule pas la
 * première, et n'invente pas la seconde.
 */
export function toTechSignal(dto: ServerTechSignal, employeeId: string): TechSignal {
  return {
    id: dto.id,
    employeeId: dto.employee_id || employeeId,
    title: dto.title,
    summary: dto.summary,
    source: dto.source ?? null,
    url: dto.url ?? null,
    relevance: dto.relevance,
    relevanceLabel: oneOf(dto.relevance_label, ['HAUTE', 'MOYENNE', 'FAIBLE'], 'FAIBLE'),
    skillCode: dto.skill_code,
    skillLabel: dto.skill_label,
    nature: oneOf(
      dto.nature,
      ['TECHNOLOGIE', 'CADRE', 'OUTIL', 'PRATIQUE', 'EXIGENCE'],
      'EXIGENCE',
    ),
    importance: oneOf(dto.importance, ['CRITIQUE', 'IMPORTANTE', 'EMERGENTE'], 'IMPORTANTE'),
    explicite: dto.explicite ?? '',
    sourceTitle: dto.source_title ?? '',
    sourceDate: dto.source_date ?? null,
    retrievedAt: dto.retrieved_at ?? null,
    detectedAt: dto.detected_at,
    status: oneOf(dto.status, ['NOUVEAU', 'ECARTE', 'PROMU'], 'NOUVEAU'),
    suggestedFormats: (dto.suggested_formats ?? []).map((format) => String(format)),
    hasGap: dto.has_gap === true,
  };
}

/**
 * État réel des agents, tel que la file le décrit.
 *
 * La conversion ne fabrique rien : un compteur absent reste `0` côté
 * serveur, et un champ nullable reste `null`. L'interface n'invente ni
 * taux de succès, ni date de dernière exécution.
 */
export function toAgentsOverview(dto: ServerAgentsOverview): AgentsOverview {
  return {
    generatedAt: dto.generated_at,
    llmConfigured: dto.llm_configured,
    realDataAllowed: dto.real_data_allowed,
    agents: (dto.agents ?? []).map((agent) => ({
      name: agent.name,
      version: agent.version,
      purpose: agent.purpose,
      model: agent.model,
      trigger: oneOf<AgentTrigger>(
        agent.trigger,
        ['QUOTIDIEN', 'ADMIN', 'A_LA_DEMANDE'],
        'A_LA_DEMANDE',
      ),
      citationPolicy: agent.citation_policy,
      status: oneOf<AgentRunHealth>(
        agent.status,
        ['RUNNING', 'PENDING', 'ERROR', 'IDLE'],
        'IDLE',
      ),
      pending: agent.pending,
      running: agent.running,
      succeeded: agent.succeeded,
      failed: agent.failed,
      cancelled: agent.cancelled,
      lastJobAt: agent.last_job_at,
      lastRunAt: agent.last_run_at,
      lastError: agent.last_error,
      averageDurationMs: agent.average_duration_ms,
      successRate: agent.success_rate,
    })),
    jobs: (dto.jobs ?? []).map<AgentJobState>((job) => ({
      id: job.id,
      agentName: job.agent_name,
      status: job.status,
      createdAt: job.created_at,
      startedAt: job.started_at,
      attempts: job.attempts,
      durationMs: job.duration_ms,
      errorCode: job.error_code,
    })),
    totals: { ...(dto.totals ?? {}) },
  };
}

/**
 * Dossier de certification rédigé par l'agent.
 *
 * Le dossier est **vide** tant qu'il n'a pas été rédigé : le certificat
 * reste alors valable, et l'interface le dit. Un dossier présent mais
 * incomplet est traité comme absent : mieux vaut une information
 * absente qu'une information à moitié lue.
 */
function toCertificateDossier(dossier: Record<string, unknown> | undefined): CertificateDossier | undefined {
  if (!dossier) {
    return undefined;
  }
  const resume = String(dossier['resume'] ?? '');
  const perimetre = String(dossier['perimetre'] ?? '');
  const niveau = String(dossier['niveau'] ?? '');
  if (!resume || !perimetre || !niveau) {
    return undefined;
  }
  const preuves = Array.isArray(dossier['preuves'])
    ? dossier['preuves']
        .filter((preuve): preuve is Record<string, unknown> => typeof preuve === 'object' && preuve !== null)
        .map((preuve) => ({
          preuve: String(preuve['preuve'] ?? ''),
          portee: String(preuve['portee'] ?? ''),
        }))
    : [];
  const limites = Array.isArray(dossier['limites'])
    ? dossier['limites'].map((limite) => String(limite))
    : [];
  return {
    resume,
    perimetre,
    niveau,
    preuves,
    limites,
    origin: oneOf(dossier['origin'], ['DETERMINISTE', 'AGENT'], 'DETERMINISTE') as EvaluationOrigin,
    modele: dossier['modele'] ? String(dossier['modele']) : null,
    genereLe: dossier['genereLe'] ? String(dossier['genereLe']) : undefined,
  };
}

/* -------------------------------------------------------------------------- */
/* Notifications, audit et pilotage                                           */
/* -------------------------------------------------------------------------- */

export function toNotification(dto: ServerNotification): AppNotification {
  return {
    id: dto.id,
    type: dto.type as AppNotification['type'],
    title: dto.title,
    message: dto.message,
    at: dto.created_at,
    read: dto.read_at !== null,
    link: dto.link ?? undefined,
    audience: dto.audience.filter((role): role is Role => ROLES.includes(role as Role)),
    employeeId: dto.employee_id ?? undefined,
  };
}

export function toAuditEntry(dto: ServerAuditEntry): AuditEntry {
  return {
    id: dto.id,
    at: dto.at,
    actor: dto.actor,
    action: dto.action,
    target: dto.target,
    detail: dto.detail,
    ip: dto.ip ?? '',
  };
}

export function toKpi(dto: ServerKpi): Kpi {
  return {
    code: dto.code,
    label: dto.label,
    definition: dto.definition,
    target: dto.target,
    current: dto.current,
    unit: oneOf(dto.unit, UNITS, 'PERCENT'),
    direction: dto.direction === 'DOWN' ? 'DOWN' : 'UP',
  };
}

export function toTrainingNeed(dto: ServerTrainingNeed): TrainingNeed {
  return {
    id: dto.id,
    skill: dto.skill,
    department: dto.department,
    employeesConcerned: dto.employeesConcerned,
    averageGap: dto.averageGap,
    priority: oneOf(dto.priority, PRIORITIES, 'LOW'),
    recommendedFormats: (dto.recommendedFormats ?? []).filter(
      (format): format is TrainingFormat => FORMATS.includes(format as TrainingFormat),
    ),
    trend: dto.trend,
  };
}

export function toSkillTrend(dto: ServerSkillTrend): SkillTrendSeries {
  return {
    skill: dto.skill,
    points: (dto.points ?? []).map((point) => ({ month: point.month, level: point.level })),
  };
}

export function toReportExport(dto: ServerExport): ReportExport {
  return {
    id: dto.id,
    title: dto.title,
    period: dto.scope,
    scope: dto.scope,
    format: dto.format === 'PDF' ? 'PDF' : 'CSV',
    generatedAt: new Date().toISOString(),
    records: dto.records,
    type: dto.type,
  };
}

/* -------------------------------------------------------------------------- */
/* Veille technologique                                                        */
/* -------------------------------------------------------------------------- */

/**
 * Source citée par une proposition.
 *
 * Une source web porte une URL ; une observation porte sa **référence
 * pseudonyme**. Les deux cas sont distingués ici : l'interface ne
 * transformera jamais une observation en lien web, ni l'inverse.
 */
export function toVeilleSource(dto: ServerVeilleSource): VeilleSource {
  return {
    url: dto.url ?? null,
    reference: dto.reference ?? null,
    date: dto.date,
    datePublication: dto.date_publication ?? null,
    titre: dto.titre,
    type: dto.type === 'WEB' ? 'WEB' : 'OBSERVATION',
  };
}

/** Proposition de catalogue, telle que le serveur la sert. */
export function toCatalogueProposal(dto: ServerCatalogueProposal): CatalogueProposal {
  return {
    id: dto.id,
    outil: dto.outil,
    libelle: dto.libelle,
    famille: dto.famille,
    justification: dto.justification,
    sources: (dto.sources ?? []).map(toVeilleSource),
    competenceCode: dto.competence_code ?? null,
    statut: oneOf(dto.statut, PROPOSAL_STATUSES, 'PENDING'),
    origine: oneOf(dto.origine, PROPOSAL_ORIGINS, 'SIGNAL_LOCAL'),
    catalogueVersion: dto.catalogue_version,
    versionAppliquee: dto.version_appliquee ?? null,
    motif: dto.motif ?? null,
    createdAt: dto.created_at,
    decideLe: dto.decide_le ?? null,
  };
}

/** Version du catalogue en vigueur. */
export function toCatalogueEtat(dto: ServerCatalogueEtat): CatalogueEtat {
  return {
    version: dto.version,
    empreinte: dto.empreinte,
    misAJourLe: dto.mis_a_jour_le,
    suivies: dto.suivies,
    catalogue: dto.catalogue,
    erreur: dto.erreur ?? null,
  };
}

/** État de la recherche web et de son budget. */
export function toRechercheWebEtat(dto: ServerRechercheWebEtat): RechercheWebEtat {
  return {
    fournisseur:
      dto.fournisseur === 'BRAVE' ||
      dto.fournisseur === 'TAVILY' ||
      dto.fournisseur === 'REGISTRES'
        ? dto.fournisseur
        : null,
    disponible: dto.disponible,
    requetesJour: dto.requetes_jour,
    requetesMois: dto.requetes_mois,
    plafondJour: dto.plafond_jour,
    plafondMois: dto.plafond_mois,
  };
}

/** État complet de la veille. */
export function toVeilleEtat(dto: ServerVeilleEtat): VeilleEtat {
  return {
    catalogue: toCatalogueEtat(dto.catalogue),
    propositions: dto.propositions ?? {},
    rechercheWeb: toRechercheWebEtat(dto.recherche_web),
    agent: dto.agent ?? {},
    propositionsListe: (dto.propositions_liste ?? []).map(toCatalogueProposal),
    // Les compétences viennent du serveur : le navigateur ne devine pas
    // un code, et n'invente pas une compétence à proposer.
    competences: (dto.competences ?? []).map((competence) => ({
      code: competence.code,
      label: competence.label,
      category: competence.category,
    })),
  };
}

/** Compte rendu du dépôt d'une veille. */
export function toVeilleDepot(dto: ServerVeilleDepot): VeilleDepot {
  return {
    candidats: dto.candidats,
    sources: dto.sources,
    requetesWeb: dto.requetes_web,
    lots: dto.lots,
    jobs: dto.jobs ?? [],
    bloque: dto.bloque ?? null,
    message: dto.message ?? null,
  };
}

/** Historique de niveau : le serveur l'expose dans le rapport de compétences. */
export function toHistoryEntry(
  employeeId: string,
  entry: ServerSkillHistory,
): SkillHistoryEntry {
  return {
    employeeId,
    id: entry.id,
    at: entry.at,
    skillCode: entry.skill_code,
    skill: entry.skill_label,
    previousLevel: entry.previous_level,
    newLevel: entry.new_level,
    cause: oneOf(
      entry.cause,
      ['FORMATION', 'EVALUATION', 'ACTIVITE_OBSERVEE', 'VEILLE'],
      'ACTIVITE_OBSERVEE',
    ),
    evidenceIds: [],
    confidence: entry.confidence,
  };
}
