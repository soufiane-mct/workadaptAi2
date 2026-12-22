/**
 * Contrats de données du frontend WorkAdapt AI — v2.
 *
 * Règle d'architecture : chaque domaine est étanche.
 *  - Formation  : programmes, unités, progression, conditions de fin.
 *  - Évaluation : 5 méthodes, aucun module, aucune étape de formation.
 *  - Certification : certificats, produits uniquement après réussite.
 *
 * Ces types reproduisent la forme des futurs objets renvoyés par l'API
 * Spring Boot (`/api/v1/...`). Tant que le backend n'existe pas, ils sont
 * alimentés par les services de `core/data`.
 */

/* ------------------------------------------------------------------ *
 * Identité et rôles
 * ------------------------------------------------------------------ */

export type Role = 'EMPLOYEE' | 'MANAGER' | 'RH' | 'ADMIN';

/**
 * Origine du rôle détenu par un compte.
 *
 * Le serveur est l'autorité : cette origine n'est jamais choisie dans le
 * navigateur. `SELF` désigne une inscription autonome en attente de
 * validation, `DEMO` un compte provisionné par la plateforme et `ADMIN` un
 * rôle validé par un administrateur.
 */
export type RoleSource = 'SELF' | 'DEMO' | 'ADMIN';

export const ROLE_LABELS: Record<Role, string> = {
  EMPLOYEE: 'Employé',
  MANAGER: 'Superviseur',
  RH: 'Ressources humaines',
  ADMIN: 'Administrateur',
};

/** Description courte de l'espace ouvert par chaque rôle. */
export const ROLE_DESCRIPTIONS: Record<Role, string> = {
  EMPLOYEE: 'Suivre ses écarts, sa formation et ses certificats.',
  MANAGER: 'Valider les parcours et suivre son équipe consentante.',
  RH: 'Piloter les besoins et les indicateurs agrégés.',
  ADMIN: 'Superviser la plateforme, les agents et l’audit.',
};

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  jobTitle: string;
  department: string;
  initials: string;
  /** Identifiant métier de l'employé : cible des notifications et des preuves. */
  employeeId?: string;
  /**
   * Rôle validé par un administrateur.
   *
   * Un compte inscrit attend une décision : il ne peut ouvrir aucun espace
   * métier tant que cette validation n'a pas eu lieu. Absent, le compte est
   * considéré comme validé (comptes de démonstration).
   */
  roleValidated?: boolean;
  /** Origine du rôle, décidée par le serveur. */
  roleSource?: RoleSource;
  /**
   * Compte actif ?
   *
   * Un rôle refusé désactive le compte : l'interface ne propose alors plus
   * de décision, mais affiche le motif du refus.
   */
  isActive?: boolean;
  /** Motif du refus du rôle : il est présenté à la personne à sa connexion. */
  roleRejectionReason?: string;
  /**
   * Encadrant direct : au plus un par collaborateur.
   *
   * L'affectation est décidée par le serveur (administrateur) : elle n'est
   * jamais déduite. Absent, le compte n'appartient à aucune équipe
   * d'encadrement et n'y apparaît pas.
   */
  managerId?: string;
}

/** File des comptes en attente de validation : elle est comptée par le serveur. */
export interface PendingAccounts {
  total: number;
  accounts: User[];
}

/* ------------------------------------------------------------------ *
 * Onboarding : domaine, poste, outils, objectifs, consentement
 * ------------------------------------------------------------------ */

export type Domain =
  | 'DEV'
  | 'DATA_AI'
  | 'ECOMMERCE'
  | 'AUDIT_QUALITY'
  | 'MARKETING'
  | 'RH'
  | 'FINANCE'
  | 'DESIGN'
  | 'OTHER';

export const DOMAIN_LABELS: Record<Domain, string> = {
  DEV: 'Développement logiciel',
  DATA_AI: 'Data / IA',
  ECOMMERCE: 'E-commerce',
  AUDIT_QUALITY: 'Audit / Qualité',
  MARKETING: 'Marketing',
  RH: 'Ressources humaines',
  FINANCE: 'Finance',
  DESIGN: 'Design / UX',
  OTHER: 'Autre',
};

export type Seniority = 'JUNIOR' | 'CONFIRMED' | 'SENIOR' | 'LEAD';

export const SENIORITY_LABELS: Record<Seniority, string> = {
  JUNIOR: 'Junior (0–2 ans)',
  CONFIRMED: 'Confirmé (2–5 ans)',
  SENIOR: 'Senior (5–10 ans)',
  LEAD: 'Lead / Expert (10 ans et +)',
};

export interface Consent {
  collect: boolean;
  shareWithSupervisor: boolean;
  /**
   * Transfert autorisé vers le fournisseur IA (Groq, hors Union européenne).
   *
   * C'est un consentement **distinct** des deux autres : la collecte peut
   * être parfaitement licite tandis que le transfert vers un tiers relève
   * d'un autre régime. Les confondre ferait dépendre un transfert externe
   * d'un clic destiné à autre chose.
   */
  aiTransfer: boolean;
  at: string;
}

/**
 * État d'un **travail** d'agent, tel que l'interface le voit.
 *
 * Ces états sont ceux du collaborateur, pas ceux de la file : un travail
 * « en attente » n'est pas un échec, et un travail « en cours » n'est pas
 * encore un résultat.
 */
export type AgentTaskStatus =
  | 'NON_DEMANDE'
  | 'EN_ATTENTE'
  | 'EN_COURS'
  | 'PRET'
  | 'INDISPONIBLE';

/**
 * Un élément extrait d'un document par un agent.
 *
 * La citation a été **retrouvée dans le document** par le serveur, et le
 * numéro de ligne a été recalculé par lui : la citation affichée est
 * vérifiable, ligne par ligne.
 */
export interface AgentElement {
  intitule: string;
  organisation?: string | null;
  debut?: string | null;
  fin?: string | null;
  competenceCode?: string | null;
  citation: string;
  ligne: number;
  /** Rattachement catalogue, calculé par le serveur. */
  statutCatalogue?: string | null;
  famille?: string | null;
}

/** Extraction produite par l'agent « lecture de document ». */
export interface AgentExtraction {
  experiences: AgentElement[];
  certifications: AgentElement[];
  projects: AgentElement[];
  tools: AgentElement[];
}

/**
 * État de l'agent « lecture de document ».
 *
 * `extraction` n'est renseigné que si l'agent a produit un contenu
 * **validé**. Tant que le travail est en attente, l'interface affiche le
 * statut : elle ne comble jamais le vide.
 */
export interface AgentCvStatus {
  statut: AgentTaskStatus;
  message: string;
  codeErreur?: string | null;
  jobId?: string | null;
  termineLe?: string | null;
  extraction?: AgentExtraction | null;
}

/**
 * État d'une relance d'entretien.
 *
 * `source` dit d'où vient la question : `agent` quand elle a été formulée
 * par le modèle, `deterministe` quand elle vient des règles du serveur.
 * `libelle` porte la même information, en clair : une question
 * déterministe n'est jamais présentée comme une analyse.
 */
export interface InterviewRelance {
  theme: string;
  question?: string | null;
  source: 'agent' | 'deterministe';
  libelle: string;
  statut: AgentTaskStatus;
  relance: number;
  maxRelances: number;
  codeErreur?: string | null;
  message?: string | null;
}

/**
 * Source utilisée par l'agent pour formuler une question d'entretien.
 *
 * `extrait` est le fragment verbatim que le serveur a retrouvé dans la
 * source : c'est ce contrôle qui garantit qu'aucune expérience n'est
 * inventée.
 */
export interface InterviewAncrage {
  source: string;
  extrait: string;
}

/**
 * État de la question contextuelle d'un thème d'entretien.
 *
 * Même contrat que la relance : `source` dit d'où vient la question,
 * `libelle` le dit en clair, et le repli déterministe du serveur est
 * toujours servi — jamais un silence.
 */
export interface InterviewContextQuestion {
  theme: string;
  question: string;
  source: 'agent' | 'deterministe';
  libelle: string;
  statut: AgentTaskStatus;
  codeErreur?: string | null;
  message?: string | null;
  elementsAttendus: string[];
  ancrages: InterviewAncrage[];
}

/** Une occurrence d'un outil connu, relevée dans le texte du CV. */
export interface CvMention {
  /** Terme cité dans le document, tel qu'il y figure. */
  terme: string;
  /** Compétence suivie correspondante. */
  code: string;
  /** Libellé de la compétence suivie. */
  libelle: string;
  /** Numéros de ligne où le terme apparaît. */
  lignes: number[];
}

/**
 * Une occurrence d'un outil connu **sans compétence suivie**.
 *
 * L'outil est cité et connu du produit, mais aucune compétence suivie ne
 * lui correspond : il attend une revue humaine. Il n'est jamais rattaché
 * à une compétence par approximation.
 */
export interface CvCatalogueTool {
  terme: string;
  libelle: string;
  famille: string;
  lignes: number[];
}

export interface CvExtraction {
  fileName: string;
  uploadedAt: string;
  experiences: string[];
  skills: string[];
  tools: string[];
  certifications: string[];
  projects: string[];
  /** Nature du document lu par le serveur : « pdf » ou « texte ». */
  nature?: string;
  /** Taille du document transmis, en octets. */
  size?: number;
  /** Mentions relevées dans le document, avec leurs lignes. */
  mentions?: CvMention[];
  /**
   * Outils cités et connus du produit, sans compétence suivie
   * correspondante : ils sont tracés, jamais rattachés par approximation.
   */
  catalogue?: CvCatalogueTool[];
  /** Texte extrait du document, tronqué par le serveur au-delà d'une limite. */
  text?: string;
  /** Vrai quand le texte conservé a été tronqué. */
  texteTronque?: boolean;
}

export interface PastTraining {
  id: string;
  title: string;
  provider: string;
  year: number;
  completed: boolean;
  certificate?: string;
}

export interface OnboardingProfile {
  id: string;
  userId: string;
  /** Identifiant métier de l'employé (notifications, preuves, certificats). */
  employeeId: string;
  firstName: string;
  lastName: string;
  email: string;
  department: string;
  jobTitle: string;
  domain: Domain;
  seniority: Seniority;
  tools: string[];
  projects: string[];
  objectives: string[];
  weeklyHours: number;
  preferences: TrainingFormat[];
  consent: Consent;
  cv?: CvExtraction;
  pastTrainings: PastTraining[];
  updatedAt: string;
}

/* ------------------------------------------------------------------ *
 * Compétences, preuves, historique
 * ------------------------------------------------------------------ */

/**
 * Origine du niveau affiché.
 *
 * `EXPOSITION` ne dit rien de la maîtrise : c'est le simple constat qu'un
 * outil a été observé sur le poste. Le niveau associé reste absent et
 * l'interface affiche « Niveau non évalué ».
 */
export type SkillSource = 'OBSERVED' | 'DECLARED' | 'ASSESSED' | 'CERTIFIED' | 'EXPOSITION';

export const SKILL_SOURCE_LABELS: Record<SkillSource, string> = {
  OBSERVED: 'Observé',
  DECLARED: 'Déclaré',
  ASSESSED: 'Évalué',
  CERTIFIED: 'Certifié',
  EXPOSITION: 'Exposition observée',
};

/**
 * Preuve horodatée. `observed` distingue le fait constaté de l'inférence IA
 * (CDC §6.6). Une observation ne prouve jamais à elle seule la maîtrise.
 * `verified` indique que le fait a été vérifié (formation, évaluation).
 */
export interface EvidenceRef {
  id: string;
  at: string;
  source: CollectionSource;
  statement: string;
  observed: boolean;
  confidence: number;
  verified?: boolean;
}

export type GapLifecycle =
  | 'NOUVEAU'
  | 'EN_ATTENTE'
  | 'RECONNU'
  | 'EN_FORMATION'
  | 'PARTIELLEMENT_RESOLU'
  | 'RESOLU'
  | 'TOUJOURS_OUVERT'
  | 'SUSPENDU';

export const GAP_LIFECYCLE_LABELS: Record<GapLifecycle, string> = {
  NOUVEAU: 'Nouvel écart',
  EN_ATTENTE: 'En attente',
  RECONNU: 'Pris en compte',
  EN_FORMATION: 'Formation en cours',
  PARTIELLEMENT_RESOLU: 'Partiellement résolu',
  RESOLU: 'Résolu',
  TOUJOURS_OUVERT: 'Toujours ouvert',
  SUSPENDU: 'Suspendu',
};

/**
 * Nature d'un écart.
 *
 * `VERIFIED` : l'écart repose sur une évaluation ou une formation, il
 * chiffre un déficit réel. `EXPOSITION` : seule une activité a été observée,
 * le déficit est nul et l'écart n'est jamais présenté comme vérifié.
 */
export type GapBasis = 'VERIFIED' | 'EXPOSITION';

export interface SkillEstimate {
  /** Employé propriétaire de cette estimation. */
  employeeId: string;
  code: string;
  label: string;
  category: string;
  /**
   * Niveau estimé, 0-100. `null` quand la compétence n'est pas évaluée :
   * l'interface affiche alors « Niveau non évalué », jamais 0.
   */
  level: number | null;
  /** Niveau attendu pour le poste, 0-100. */
  target: number;
  /** Degré de confiance de l'estimation, 0-1. */
  confidence: number;
  /** Évolution sur 30 jours, en points. */
  trend: number;
  source: SkillSource;
  /**
   * Vrai si le niveau repose sur une **évaluation** (épreuve passée ou
   * certification). Un niveau observé ou déclaré reste affiché, mais il
   * n'est jamais compté comme vérifié.
   */
  evaluated: boolean;
  evidence: EvidenceRef[];
  lastAssessed?: string;
  updatedAt: string;
}

export interface SkillHistoryEntry {
  /** Employé propriétaire de cette évolution. */
  employeeId: string;
  id: string;
  at: string;
  skillCode: string;
  skill: string;
  previousLevel: number;
  newLevel: number;
  cause: 'FORMATION' | 'EVALUATION' | 'ACTIVITE_OBSERVEE' | 'VEILLE';
  evidenceIds: string[];
  confidence: number;
}

export type GapPriority = 'HIGH' | 'MEDIUM' | 'LOW';

/**
 * Origine de l'inférence affichée sur un écart.
 *
 * `DETERMINISTE` est l'inférence produite par les **règles du serveur** :
 * son texte le dit explicitement, et le badge « Règle serveur » le
 * rappelle. `AGENT` est une inférence **rédigée** par l'agent
 * « analyste », à partir des faits fournis par le serveur, puis validée
 * par celui-ci.
 *
 * La valeur est décidée par le serveur : l'interface ne la devine pas.
 */
export type InferenceOrigin = 'DETERMINISTE' | 'AGENT';

/**
 * Un fait **cité** par l'inférence, avec la portée que l'agent lui a
 * donnée.
 *
 * Le fait est identifié par son identifiant de fil permanent : le
 * collaborateur peut le relire dans la liste des faits observés.
 */
export interface InferenceSource {
  /** Identifiant du fait, tel que le serveur l'a fourni. */
  id: string;
  /** Ce que ce fait appuie, dans l'inférence. */
  portee: string;
}

/**
 * Divergence détectée par le **serveur** entre ce que le collaborateur
 * déclare et ce que son poste montre.
 *
 * L'agent peut la redécliner dans son texte ; il ne peut ni la créer ni
 * la supprimer. Elle est donc toujours celle du serveur.
 */
export interface InferenceDivergence {
  /** Nature de la divergence, telle que le serveur l'a nommée. */
  nature: string;
  /** Formulation serveur de la divergence. */
  texte: string;
}

/**
 * Une exigence du **marché** citée par l'inférence, avec sa source.
 *
 * Elle est conservée **à part** des faits : un fait vient du poste du
 * collaborateur, une exigence vient du marché. Les confondre serait
 * mentir sur la provenance de l'analyse.
 */
export interface InferenceMarketSource {
  /** Identifiant de l'exigence, tel que le serveur l'a fourni. */
  id: string;
  /** Ce que cette exigence implique pour cet écart. */
  portee: string;
  /** L'exigence elle-même, reformulée par le serveur depuis sa source. */
  exigence: string;
  /** URL de la source qui l'établit. */
  sourceUrl: string;
  /** Date de publication de la source, quand elle est connue. */
  sourceDate?: string | null;
  /** Importance selon le marché. */
  importance: string;
}

/**
 * Exigence professionnelle du marché, avec sa provenance complète.
 *
 * Les deux dates sont conservées — la date de **publication** de la source
 * et la date de **consultation** — parce qu'elles ne disent pas la même
 * chose.
 */
export interface MarketRequirement {
  /** Identifiant stable de l'exigence : c'est lui que l'analyse cite. */
  id: string;
  /** Code de la compétence concernée. */
  skillCode: string;
  /** Libellé de la compétence. */
  competenceLabel: string;
  /** L'exigence elle-même. */
  exigence: string;
  /** Nature : technologie, cadre, outil, pratique, exigence. */
  nature: string;
  /** Importance : critique, importante, émergente. */
  importance: string;
  /** Pourquoi cette exigence compte. */
  explicite: string;
  /** URL de la source — elle est obligatoire. */
  sourceUrl: string;
  /** Titre de la source. */
  sourceTitle: string;
  /** Date de publication de la source, quand elle est connue. */
  sourceDate?: string | null;
  /** Date de consultation de la source. */
  retrievedAt?: string | null;
  /** Fournisseur ayant fourni la source. */
  provider: string;
  /** Modèle réellement utilisé pour formuler l'exigence. */
  model?: string | null;
}

export interface SkillGap {
  /** Employé propriétaire de l'écart. */
  employeeId: string;
  id: string;
  skillCode: string;
  skillLabel: string;
  currentLevel: number;
  targetLevel: number;
  gap: number;
  /** Nature de l'écart : vérifié, ou simple exposition observée. */
  basis: GapBasis;
  /** Vrai si l'écart repose sur une vérification (formation, évaluation). */
  evaluated: boolean;
  priority: GapPriority;
  /** Date du dernier recalcul de la priorité, calculée par le serveur. */
  priorityUpdatedAt?: string;
  confidence: number;
  /** Faits observés, horodatés et sourcés. */
  observedFacts: EvidenceRef[];
  /** Ce que l'IA en déduit, formulé comme une inférence. */
  inference: string;
  /**
   * Origine de l'inférence : règle du serveur, ou rédaction par un agent.
   *
   * L'interface affiche un badge différent selon cette valeur : une
   * inférence rédigée par un agent n'est jamais confondue avec une règle
   * du serveur.
   */
  inferenceOrigin: InferenceOrigin;
  /** Modèle **réellement** utilisé, quand l'inférence vient d'un agent. */
  inferenceModel?: string | null;
  /** Date de production de l'inférence. */
  inferenceAt?: string | null;
  /** Faits **cités** par l'inférence, avec leur portée. */
  inferenceSources?: InferenceSource[];
  /**
   * Exigences du **marché** citées par l'inférence, avec leur portée et
   * leur source.
   *
   * Absentes d'une analyse produite avant la veille métier : l'interface
   * ne comble jamais le vide.
   */
  inferenceMarket?: InferenceMarketSource[];
  /** Divergence détectée par le serveur, quand il y en a une. */
  inferenceDivergence?: InferenceDivergence | null;
  /**
   * Version du catalogue des outils utilisée par l'analyse.
   *
   * Le catalogue est versionné : cette version permet de relire
   * l'inférence dans le contexte de ce que le serveur savait à l'époque.
   */
  catalogueVersion?: string | null;
  sources: SkillSource[];
  recommendedFormats: TrainingFormat[];
  status: GapLifecycle;
  detectedAt: string;
  requestId?: string;
  resolvedAt?: string;
  /** Raison de la mise en attente pendant une autre formation. */
  queueNote?: string;
}

/* ------------------------------------------------------------------ *
 * Collecte : fil permanent
 * ------------------------------------------------------------------ */

export type CollectionSource =
  | 'CV'
  | 'INTERVIEW'
  | 'COLLECTOR'
  | 'CONNECTED_APP'
  | 'PAST_TRAINING'
  | 'TRAINING_COMPLETION'
  | 'TRAINING_STEP'
  | 'EVALUATION_RESULT'
  | 'TECH_WATCH';

export const COLLECTION_SOURCE_LABELS: Record<CollectionSource, string> = {
  CV: 'CV',
  INTERVIEW: 'Entretien',
  COLLECTOR: 'Collecteur local',
  CONNECTED_APP: 'Application connectée',
  PAST_TRAINING: 'Formation antérieure',
  TRAINING_COMPLETION: 'Formation terminée',
  TRAINING_STEP: 'Vérification d’étape',
  EVALUATION_RESULT: 'Résultat d’évaluation',
  TECH_WATCH: 'Veille technologique',
};

export type CollectionEventType =
  | 'APP_USAGE'
  | 'PROJECT_ACTIVITY'
  | 'CERTIFICATION'
  | 'TRAINING_DONE'
  | 'STEP_VERIFICATION'
  | 'ASSESSMENT_DONE'
  | 'TECH_SIGNAL'
  | 'PROFILE_UPDATE';

export interface CollectionEvent {
  /** Employé concerné par l'événement. */
  employeeId: string;
  id: string;
  at: string;
  source: CollectionSource;
  type: CollectionEventType;
  label: string;
  detail: string;
  skillCodes: string[];
  observed: boolean;
  confidence: number;
  proof: string;
}

export type CollectionRunStatus = 'SUCCESS' | 'PARTIAL' | 'FAILED';

export interface CollectionRun {
  /** Employé concerné par l'exécution. */
  employeeId: string;
  id: string;
  kind: 'INITIAL' | 'DAILY';
  startedAt: string;
  finishedAt?: string;
  eventsCount: number;
  newGaps: number;
  status: CollectionRunStatus;
  error?: string;
  sourcesUsed: CollectionSource[];
}

export interface DataSource {
  /** Employé concerné par la source. */
  employeeId: string;
  code: CollectionSource;
  label: string;
  description: string;
  status: 'CONNECTED' | 'PARTIAL' | 'NOT_CONNECTED';
  lastSync?: string;
  records?: number;
}

/**
 * État du collecteur ActivityWatch du collaborateur connecté.
 *
 * Le serveur interroge l'API locale du poste : le navigateur ne parle jamais
 * à ActivityWatch et ne reçoit aucun jeton de synchronisation.
 */
export interface CollectorStatus {
  active: boolean;
  available: boolean;
  consent: boolean;
  startedAt?: string;
  stoppedAt?: string;
  lastAttemptAt?: string;
  lastSyncAt?: string;
  lastError?: string;
  deviceId?: string;
}

/** Compte rendu d'une synchronisation manuelle du collecteur. */
export interface CollectorSyncReport extends CollectorStatus {
  received: number;
  accepted: number;
  duplicates: number;
  rejected: number;
  runId?: string;
  message: string;
}

/* ------------------------------------------------------------------ *
 * Sept formats de formation (CDC §5.X)
 * ------------------------------------------------------------------ */

export type TrainingFormat =
  | 'MULTIMEDIA'
  | 'INTERACTIVE'
  | 'PRACTICAL'
  | 'PROJECT'
  | 'SIMULATION'
  | 'AI_TUTORED'
  | 'COLLABORATIVE';

export const TRAINING_FORMATS: TrainingFormat[] = [
  'MULTIMEDIA',
  'INTERACTIVE',
  'PRACTICAL',
  'PROJECT',
  'SIMULATION',
  'AI_TUTORED',
  'COLLABORATIVE',
];

export const FORMAT_LABELS: Record<TrainingFormat, string> = {
  MULTIMEDIA: 'Multimédia',
  INTERACTIVE: 'Interactive',
  PRACTICAL: 'Pratique',
  PROJECT: 'Projet',
  SIMULATION: 'Simulation',
  AI_TUTORED: 'Tuteur IA',
  COLLABORATIVE: 'Collaboratif',
};

export type FormatAccent = 'blue' | 'violet' | 'teal' | 'amber' | 'green' | 'rose' | 'slate';

export interface TrainingFormatInfo {
  code: TrainingFormat;
  label: string;
  tagline: string;
  unitLabel: string;
  presentation: string;
  howItWorks: string[];
  aiRole: string[];
  example: string;
  proof: string;
  icon: string;
  accent: FormatAccent;
  /** Durée cible en heures pour un écart standard. */
  typicalHours: string;
  recommendedFor: string[];
}

/* ------------------------------------------------------------------ *
 * Programmes de formation — 7 structures distinctes
 * ------------------------------------------------------------------ */

export type ProgramStatus =
  | 'GENERATING'
  | 'READY'
  | 'APPROVED'
  | 'IN_PROGRESS'
  | 'COMPLETED'
  | 'FAILED';

export interface StudySession {
  id: string;
  day: string;
  label: string;
  focus: string;
  minutes: number;
}

export interface CompletionCriteria {
  minMinutes: number;
  requiredUnits: number;
  requireAllCheckpoints: boolean;
  requireCapstone: boolean;
  /** Seuil de réussite de l'évaluation finale (défini par formation). */
  passScore: number;
  evidenceLabel: string;
}

export interface ComplementaryActivity {
  id: string;
  format: TrainingFormat;
  title: string;
  rationale: string;
  minutes: number;
}

/**
 * Origine d'un parcours : les règles du serveur, ou une composition
 * proposée par un agent puis validée par le serveur.
 *
 * Cette valeur vient de la **donnée** : elle n'est jamais déduite par
 * l'interface, et elle est décidée par le serveur.
 */
export type ProgramOrigin = 'DETERMINISTE' | 'AGENT';

/**
 * Contenu pédagogique rédigé par un agent pour une unité.
 *
 * Ce contenu est **ajouté** au parcours déterministe : il ne le remplace
 * pas. Les durées, les seuils de maîtrise, les critères de validation et
 * le volume restent ceux du serveur — un agent n'a aucun droit sur eux.
 *
 * Un champ absent est un champ qui **ne concernait pas** le format
 * demandé : il n'est pas un champ vide, et l'interface ne comble jamais le
 * vide.
 */
export interface UnitIaContent {
  /** Ce que le collaborateur va faire dans cette unité, formulé pour lui. */
  resume?: string;
  /** Notions clés, reformulées. */
  notions?: string[];
  /** Consignes ou étapes, à l'impératif. */
  consignes?: string[];
  /** Exemples concrets, tirés du métier. */
  exemples?: string[];
  /** Questions à poser au collaborateur. */
  questions?: string[];
  /** Indices progressifs. */
  indices?: string[];
  /** Critères de réussite attendus. */
  criteres?: string[];
  /** Signaux observables dans une situation. */
  signaux?: string[];
  /** Relances socratiques. */
  prompts?: string[];
  /** Explications graduées, de la plus simple à la plus exigeante. */
  niveauxExplication?: string[];
  /** Énoncé de l'exercice. */
  exercice?: string;
  /** Ce qui est attendu dans la réponse à l'exercice. */
  attentesExercice?: string[];
  /** Objectif collectif de l'itération. */
  objectifEquipe?: string;
  /** Contribution individuelle attendue. */
  tacheIndividuelle?: string;
  /** Livrable à produire. */
  livrable?: string;
}

/**
 * Métadonnées du contenu rédigé par un agent.
 *
 * Elles disent **qui** a écrit le contenu, **quand**, et avec **quel
 * modèle** : l'interface ne les déduit jamais du texte affiché.
 */
export interface ProgramAiContent {
  /** Modèle réellement utilisé. */
  model: string | null;
  /** Exécution d'agent à l'origine du contenu. */
  runId: string | null;
  /** Date de production du contenu. */
  at: string;
  /** Origine du contenu : toujours un agent. */
  origin: 'AGENT';
}

interface ProgramBase {
  id: string;
  requestId: string;
  skillCode: string;
  skillLabel: string;
  title: string;
  summary: string;
  domain: Domain;
  subject: string;
  levelFrom: number;
  levelTo: number;
  estimatedHours: number;
  estimatedDays: number;
  objectives: string[];
  studyPlan: StudySession[];
  completion: CompletionCriteria;
  complementary: ComplementaryActivity[];
  recommendedEvaluation: EvaluationMethod[];
  status: ProgramStatus;
  generatedAt: string;
  /**
   * Origine du parcours. Un parcours écrit par les règles du serveur ne
   * porte pas de badge : l'interface ne montre l'agent que lorsqu'il a
   * réellement produit quelque chose.
   */
  origin: ProgramOrigin;
  /** Version du parcours : elle est incrémentée à chaque modification. */
  version: number;
  /** Exécution d'agent à l'origine du parcours, si elle existe. */
  generatorRunId?: string;
  /** Modèle **réellement** utilisé par l'agent, si le parcours est composé. */
  generatorModel?: string;
  /**
   * Contenu rédigé par l'agent pour les unités du parcours.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  iaContent?: ProgramAiContent;
}

/**
 * Origine d'un parcours, lue par l'interface.
 *
 * Elle porte le modèle qui a composé le parcours : c'est cette donnée
 * qui permet d'afficher « généré par le modèle X », sans le recomposer
 * côté navigateur.
 */
export interface TrainingProgramOrigin {
  origin: ProgramOrigin;
  version: number;
  generatorRunId: string | null;
  model: string | null;
  /** Libellé lisible, destiné à l'interface. */
  libelle: string;
}

/**
 * État de l'agent formateur pour une demande de formation.
 *
 * Un travail en attente est dit « en attente » : il n'est jamais présenté
 * comme un curriculum.
 */
export interface CurriculumAgentState {
  statut: 'NON_DEMANDE' | 'EN_ATTENTE' | 'EN_COURS' | 'PRET' | 'INDISPONIBLE';
  message: string;
  codeErreur: string | null;
  jobId: string | null;
  termineLe: string | null;
}

/** Un épisode multimédias : vidéo + article + podcast + notes + restitution. */
export interface MultimediaEpisode {
  id: string;
  order: number;
  title: string;
  objective: string;
  video: { title: string; durationMinutes: number; chapters: string[] };
  article: { title: string; sections: string[] };
  podcast: { title: string; durationMinutes: number; summary: string };
  keyPoints: string[];
  notesPrompt: string;
  restitutionQuestion: string;
  estimatedMinutes: number;
  /**
   * Raison de présence de l'unité, proposée par l'agent formateur et
   * validée par le serveur. Absente d'un parcours écrit par les règles
   * du serveur : l'interface ne fabrique jamais de justification.
   */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

export interface MultimediaProgram extends ProgramBase {
  format: 'MULTIMEDIA';
  episodes: MultimediaEpisode[];
  synthesisDossier: { title: string; sections: string[]; conceptMap: string[] };
}

/** Un deck de drills : notions, cartes, questions, seuil de maîtrise. */
export interface DrillSet {
  id: string;
  order: number;
  title: string;
  notion: string;
  cards: { front: string; back: string }[];
  drills: DrillQuestion[];
  masteryThreshold: number;
  spacedReview: string[];
  estimatedMinutes: number;
  /** Raison de présence de l'unité (agent formateur, validée par le serveur). */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

export interface InteractiveProgram extends ProgramBase {
  format: 'INTERACTIVE';
  drillSets: DrillSet[];
  finalChallenge: { title: string; rules: string[]; questions: DrillQuestion[] };
}

/** Un lab pratique : consignes, environnement, étapes, critères, validation. */
export interface Lab {
  id: string;
  order: number;
  title: string;
  brief: string;
  environment: string;
  steps: string[];
  hints: string[];
  commands: string[];
  successCriteria: string[];
  validationMode: 'AUTO' | 'CRITERIA' | 'HUMAN';
  estimatedMinutes: number;
  /** Raison de présence de l'unité (agent formateur, validée par le serveur). */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

export interface PracticalProgram extends ProgramBase {
  format: 'PRACTICAL';
  labs: Lab[];
  finalTask: { title: string; brief: string; criteria: string[]; deliverable: string };
}

/** Un jalon de projet : livrable, critères, revue. */
export interface Milestone {
  id: string;
  order: number;
  title: string;
  brief: string;
  deliverable: string;
  tasks: string[];
  criteria: string[];
  estimatedMinutes: number;
  /** Raison de présence de l'unité (agent formateur, validée par le serveur). */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

export interface ProjectProgram extends ProgramBase {
  format: 'PROJECT';
  milestones: Milestone[];
  finalReview: { rubric: string[]; acceptance: string[] };
}

/** Un scénario de simulation : situation, signaux, décisions, conséquences. */
export interface SimulationDecision {
  id: string;
  prompt: string;
  options: { label: string; outcome: string; score: number; feedback: string }[];
}

export interface SimulationScenario {
  id: string;
  order: number;
  title: string;
  situation: string;
  signals: string[];
  consoleLines: string[];
  decisions: SimulationDecision[];
  debriefQuestions: string[];
  estimatedMinutes: number;
  /** Raison de présence de l'unité (agent formateur, validée par le serveur). */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

export interface SimulationProgram extends ProgramBase {
  format: 'SIMULATION';
  scenarios: SimulationScenario[];
  incidentReport: { title: string; sections: string[] };
}

/** Une session de tuteur IA : ouverture, relances socratiques, teach-back. */
export interface TutorSession {
  id: string;
  order: number;
  topic: string;
  objective: string;
  opening: string;
  socraticPrompts: string[];
  explanationLevels: string[];
  exercise: { prompt: string; expected: string[]; hints: string[] };
  teachBack: { prompt: string; keywords: string[] };
  estimatedMinutes: number;
  /** Raison de présence de l'unité (agent formateur, validée par le serveur). */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

/** Un tour de conversation avec le tuteur. */
export interface TutorTurn {
  id: string;
  unitId: string;
  role: 'COLLABORATEUR' | 'TUTEUR';
  contenu: string;
  indices: string[];
  /** Exercice supplémentaire proposé par le tuteur. */
  exerciceSupplementaire: { prompt: string; attendus: string[]; indices: string[] } | null;
  /**
   * Signal de compréhension : ce que le tuteur a compris de la réponse.
   *
   * Ce n'est **pas** un niveau : la maîtrise se prouve par une
   * évaluation, et l'évaluation appartient au serveur.
   */
  comprehension: string | null;
  agentRunId: string | null;
  at: string | null;
}

/** Conversation du tuteur sur une unité, et état de l'agent. */
export interface TutorConversation {
  requestId: string;
  unitId: string;
  /** Tours de la conversation, du plus ancien au plus récent. */
  tours: TutorTurn[];
  /** Contexte de l'unité : objectif et notions. */
  unite: Record<string, unknown>;
  /** État de l'agent tuteur. */
  agent: Record<string, unknown>;
  /** Message lisible, destiné à l'interface. */
  message: string;
}

export interface AiTutoredProgram extends ProgramBase {
  format: 'AI_TUTORED';
  tutorSessions: TutorSession[];
  masteryDialogue: { prompt: string; criteria: string[] };
}

/** Un sprint d'équipe : objectif commun, rôles, contribution, revue par les pairs. */
export interface TeamSprint {
  id: string;
  order: number;
  title: string;
  teamGoal: string;
  roles: { name: string; mission: string; assignee: string }[];
  individualTask: string;
  deliverable: string;
  peerReviewCriteria: string[];
  syncCheckpoints: string[];
  estimatedMinutes: number;
  /** Raison de présence de l'unité (agent formateur, validée par le serveur). */
  reason?: string;
  /**
   * Contenu pédagogique rédigé par un agent pour cette unité.
   *
   * Absent d'un parcours écrit par les règles du serveur : l'interface ne
   * montre un contenu d'agent que lorsqu'il existe réellement.
   */
  ia?: UnitIaContent;
}

export interface CollaborativeProgram extends ProgramBase {
  format: 'COLLABORATIVE';
  sprints: TeamSprint[];
  teamDeliverable: { title: string; acceptance: string[]; contributionProof: string };
}

export type TrainingProgram =
  | MultimediaProgram
  | InteractiveProgram
  | PracticalProgram
  | ProjectProgram
  | SimulationProgram
  | AiTutoredProgram
  | CollaborativeProgram;

/** Progression réelle, commune en stockage mais rendue différemment par format. */
export interface UnitProgress {
  unitId: string;
  status: 'LOCKED' | 'AVAILABLE' | 'IN_PROGRESS' | 'DONE';
  minutesSpent: number;
  completedAt?: string;
  /** Résultat du checkpoint formatif, quand le format en comporte un. */
  checkpointPassed?: boolean;
  notes?: string;
}

export interface TrainingProgress {
  requestId: string;
  programId: string;
  units: UnitProgress[];
  startedAt?: string;
  lastActivityAt?: string;
  completedAt?: string;
  capstoneSubmitted: boolean;
  capstoneValidated: boolean;
  /** Preuve déposée pour le livrable de fin (texte ou référence de fichier). */
  capstoneProof?: string;
  minutesSpent: number;
  masterGatePassed: boolean;
}

/* ------------------------------------------------------------------ *
 * Vérification IA des preuves d'étape
 *
 * Chaque étape de formation produit une preuve (commandes réellement
 * exécutées, critères observés, décisions, restitution écrite). Ces
 * données sont transmises à l'agent d'analyse des preuves, qui statue :
 * une case cochée seule ne valide jamais une étape.
 * ------------------------------------------------------------------ */

/** Verdict de l'agent sur une preuve d'étape. */
export type StepVerdict = 'VALIDE' | 'INCOMPLET' | 'REJETE';

/** Un élément vérifiable : ce qui est fait, et la trace qui le prouve. */
export interface StepEvidenceItem {
  label: string;
  done: boolean;
  /** Observation, sortie de commande ou justification associée. */
  detail?: string;
}

/** Preuve transmise à l'agent pour une unité de formation. */
export interface StepEvidence {
  unitId: string;
  format: TrainingFormat;
  kind: 'COMMANDES' | 'CRITERES' | 'TEXTE' | 'SCENARIO' | 'REVUE' | 'QUIZ';
  /** Commandes réellement exécutées par l'employé. */
  commands?: string[];
  /** Sorties observées pour chaque commande exécutée. */
  outputs?: string[];
  /** Critères de réussite et leur observation. */
  criteria?: StepEvidenceItem[];
  /** Étapes imposées et leur état. */
  steps?: StepEvidenceItem[];
  /** Restitution écrite, teach-back, compte rendu ou livrable. */
  narrative?: string;
  /** Décisions prises (simulation, cas), avec la conséquence observée. */
  decisions?: StepEvidenceItem[];
  /** Temps réellement passé sur l'unité, en minutes. */
  durationMinutes: number;
  /** Durée attendue par le curriculum, en minutes. */
  expectedMinutes: number;
}

/** Résultat de l'analyse d'une preuve d'étape. */
export interface StepVerification {
  id: string;
  /** Employé propriétaire de la preuve analysée. */
  employeeId: string;
  requestId: string;
  unitId: string;
  unitTitle: string;
  format: TrainingFormat;
  at: string;
  verdict: StepVerdict;
  /** Note de la preuve, sur 100. */
  score: number;
  /** Confiance de l'agent dans son verdict, sur 1. */
  confidence: number;
  /** Ce que l'agent a réellement contrôlé. */
  checked: string[];
  /** Ce qui manque ou ne tient pas. */
  gaps: string[];
  /** Consigne actionnable pour l'employé. */
  feedback: string;
  /** Résumé exact des données transmises à l'agent (traçabilité). */
  reviewed: string[];
  agent: string;
}

/* ------------------------------------------------------------------ *
 * Demandes de formation et validation superviseur
 * ------------------------------------------------------------------ */

export type TrainingRequestStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'REJECTED'
  | 'CHANGES_REQUESTED'
  | 'IN_PROGRESS'
  | 'COMPLETED'
  | 'CANCELLED';

export const TRAINING_REQUEST_STATUS_LABELS: Record<TrainingRequestStatus, string> = {
  PENDING: 'En attente de validation',
  APPROVED: 'Approuvée',
  REJECTED: 'Rejetée',
  CHANGES_REQUESTED: 'Modification demandée',
  IN_PROGRESS: 'En cours',
  COMPLETED: 'Terminée',
  CANCELLED: 'Annulée',
};

export interface SupervisorModification {
  at: string;
  note: string;
  removedUnits: string[];
  adjustedHours?: number;
}

export interface TrainingRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  gapId: string;
  skillCode: string;
  skillLabel: string;
  subject: string;
  objective: string;
  domain: Domain;
  format: TrainingFormat;
  levelFrom: number;
  levelTo: number;
  status: TrainingRequestStatus;
  requestedAt: string;
  decidedAt?: string;
  supervisorNote?: string;
  modification?: SupervisorModification;
  trainingId: string;
  progressPercent: number;
  startedAt?: string;
  completedAt?: string;
  evaluationId?: string;
  certificateId?: string;
  origin?: 'GAP' | 'REMEDIATION';
  remediationOf?: string;
  /**
   * Suivi réel du parcours, calculé par le serveur.
   *
   * Ces compteurs viennent de la progression **enregistrée** : sans eux, un
   * encadrant lit « 0 % », « 0 / 0 » et « 0 h » pour un parcours terminé.
   */
  unitsDone?: number;
  unitsTotal?: number;
  minutesSpent?: number;
  /** Score de la dernière épreuve corrigée, quand elle existe. */
  evaluationScore?: number;
  /** Réussite de la dernière épreuve corrigée. */
  evaluationPassed?: boolean;
}

/* ------------------------------------------------------------------ *
 * Cinq méthodes d'évaluation — aucun contenu de formation
 * ------------------------------------------------------------------ */

export type EvaluationMethod =
  | 'KNOWLEDGE_TEST'
  | 'TECHNICAL_CHALLENGE'
  | 'CASE_ANALYSIS'
  | 'PROFESSIONAL_DOSSIER'
  | 'DEFENSE_INTERVIEW';

export const EVALUATION_METHODS: EvaluationMethod[] = [
  'KNOWLEDGE_TEST',
  'TECHNICAL_CHALLENGE',
  'CASE_ANALYSIS',
  'PROFESSIONAL_DOSSIER',
  'DEFENSE_INTERVIEW',
];

export const EVALUATION_METHOD_LABELS: Record<EvaluationMethod, string> = {
  KNOWLEDGE_TEST: 'Test de connaissances',
  TECHNICAL_CHALLENGE: 'Épreuve technique',
  CASE_ANALYSIS: 'Analyse de cas',
  PROFESSIONAL_DOSSIER: 'Dossier professionnel',
  DEFENSE_INTERVIEW: 'Soutenance professionnelle',
};

export const EVALUATION_METHOD_INFO: Record<
  EvaluationMethod,
  { instrument: string; duration: string; proof: string; icon: string; accent: FormatAccent }
> = {
  KNOWLEDGE_TEST: {
    instrument: 'Examen écrit de maîtrise : QCM à réponses multiples, vrai/faux justifié, questions techniques et mises en situation.',
    duration: '45 à 60 minutes, chronométré',
    proof: 'Score par section et analyse des erreurs',
    icon: 'quiz',
    accent: 'blue',
  },
  TECHNICAL_CHALLENGE: {
    instrument: '2 à 4 tâches techniques réelles à réaliser dans un environnement simulé, avec critères vérifiables.',
    duration: '90 à 180 minutes',
    proof: 'Tâches exécutées et vérifiées critère par critère',
    icon: 'terminal',
    accent: 'teal',
  },
  CASE_ANALYSIS: {
    instrument: 'Dossier professionnel réaliste : diagnostic, décisions et justification écrite.',
    duration: '60 à 90 minutes, documents autorisés',
    proof: 'Raisonnement évalué par grille',
    icon: 'cases',
    accent: 'amber',
  },
  PROFESSIONAL_DOSSIER: {
    instrument: 'Production d’un livrable complet sur plusieurs jours, puis entretien court de vérification.',
    duration: '2 à 5 jours + 5 à 10 minutes',
    proof: 'Livrable conforme à une rubrique',
    icon: 'folder_open',
    accent: 'violet',
  },
  DEFENSE_INTERVIEW: {
    instrument: 'Entretien adaptatif : questions de fond, relances, contre-exemples, cas situationnels.',
    duration: '20 à 30 minutes',
    proof: 'Grille d’entretien et transcription',
    icon: 'record_voice_over',
    accent: 'rose',
  },
};

export type ExamQuestionType =
  | 'QCM'
  | 'MULTI'
  | 'TRUE_FALSE'
  | 'TECHNICAL'
  | 'SCENARIO'
  | 'OPEN';

export interface ExamQuestion {
  id: string;
  type: ExamQuestionType;
  prompt: string;
  options: string[];
  /** Index unique pour QCM / TRUE_FALSE ; indices multiples pour MULTI. */
  correctIndexes: number[];
  explanation: string;
  points: number;
  /**
   * Règle éliminatoire explicite. `false` signifie que la question ne peut
   * pas invalider l'épreuve à elle seule ; la correction ne doit jamais le
   * déduire de sa position dans la section.
   */
  critical: boolean;
}

export interface ExamSection {
  id: string;
  title: string;
  objective: string;
  questions: ExamQuestion[];
}

/**
 * Question de drill.
 *
 * Le barème (`correctIndexes`, `explanation`) ne sort du serveur qu'**après**
 * la soumission des réponses, dans le verdict de correction. Il est donc
 * absent du programme servi au navigateur, et présent seulement en mode
 * démonstration, où le jeu de données est local par construction.
 */
export type DrillQuestion = Omit<ExamQuestion, 'correctIndexes' | 'explanation'> &
  Partial<Pick<ExamQuestion, 'correctIndexes' | 'explanation'>>;

/** Verdict de correction d'une question de drill, calculé par le serveur. */
export interface DrillQuestionVerdict {
  id: string;
  correct: boolean;
  answered: boolean;
  /** Une question libre n'a pas de barème : elle sort du calcul de maîtrise. */
  gradable: boolean;
  picked: number[];
  correctIndexes: number[];
  explanation: string;
}

/** Verdict de correction d'un deck de drills. */
export interface DrillVerdict {
  deckId: string;
  score: number;
  threshold: number;
  passed: boolean;
  answered: number;
  total: number;
  results: DrillQuestionVerdict[];
}

export interface KnowledgeTestDocument {
  method: 'KNOWLEDGE_TEST';
  title: string;
  instructions: string[];
  durationMinutes: number;
  sections: ExamSection[];
}

export interface ChallengeTask {
  id: string;
  title: string;
  brief: string;
  environment: string;
  deliverable: string;
  steps: string[];
  successCriteria: string[];
  points: number;
  hint: string;
  /**
   * Index des critères éliminatoires de la tâche.
   *
   * Ces index sont une donnée explicite du document. Le correcteur ne doit
   * jamais déduire le caractère bloquant de la position d'une réponse ou
   * d'un autre critère.
   */
  blockingCriteria?: number[];
}

export interface TechnicalChallengeDocument {
  method: 'TECHNICAL_CHALLENGE';
  title: string;
  instructions: string[];
  durationMinutes: number;
  tasks: ChallengeTask[];
}

export interface CaseFile {
  context: string;
  role: string;
  symptoms: string[];
  data: { label: string; value: string }[];
  constraints: string[];
}

export interface AnalysisQuestion {
  id: string;
  prompt: string;
  guidance: string;
  expectedThemes: string[];
  points: number;
}

export interface CaseAnalysisDocument {
  method: 'CASE_ANALYSIS';
  title: string;
  instructions: string[];
  durationMinutes: number;
  caseFile: CaseFile;
  questions: AnalysisQuestion[];
}

export interface DossierRequirement {
  id: string;
  label: string;
  description: string;
  weight: number;
  mandatory: boolean;
}

export interface ProfessionalDossierDocument {
  method: 'PROFESSIONAL_DOSSIER';
  title: string;
  instructions: string[];
  submissionDays: number;
  brief: string;
  requirements: DossierRequirement[];
  defenseQuestions: { id: string; prompt: string; expectedThemes: string[] }[];
}

export type DefenseQuestionKind = 'FOND' | 'RELANCE' | 'CONTRE_EXEMPLE' | 'SITUATION';

export const DEFENSE_QUESTION_KIND_LABELS: Record<DefenseQuestionKind, string> = {
  FOND: 'Question de fond',
  RELANCE: 'Relance',
  CONTRE_EXEMPLE: 'Contre-exemple',
  SITUATION: 'Mise en situation',
};

export interface InterviewQuestion {
  id: string;
  prompt: string;
  kind: DefenseQuestionKind;
  /** La question invalide l'épreuve si sa maîtrise n'est pas démontrée. */
  blocking?: boolean;
  expectedThemes: string[];
  redFlags: string[];
  points: number;
}

export interface DefenseInterviewDocument {
  method: 'DEFENSE_INTERVIEW';
  title: string;
  instructions: string[];
  durationMinutes: number;
  opening: string;
  questions: InterviewQuestion[];
}

export type EvaluationDocument =
  | KnowledgeTestDocument
  | TechnicalChallengeDocument
  | CaseAnalysisDocument
  | ProfessionalDossierDocument
  | DefenseInterviewDocument;

export type EvaluationStatus =
  | 'EN_FILE'
  | 'GENERATION'
  | 'PRETE'
  | 'EN_COURS'
  | 'SOUMISE'
  | 'CORRECTION'
  | 'CORRIGEE'
  | 'ECHEC';

export const EVALUATION_STATUS_LABELS: Record<EvaluationStatus, string> = {
  EN_FILE: 'En file',
  GENERATION: 'Génération en cours',
  PRETE: 'Prête',
  EN_COURS: 'En cours',
  SOUMISE: 'Soumise',
  CORRECTION: 'Correction en cours',
  CORRIGEE: 'Corrigée',
  ECHEC: 'Échec technique',
};

export type AnswerValue = string | number | number[];

export type EvaluationAnswers = Record<string, AnswerValue>;

export interface CriterionResult {
  id: string;
  label: string;
  weight: number;
  earned: number;
  max: number;
  comment: string;
  evidence?: string;
}

export type EvaluationDecision = 'REUSSI' | 'ECHOUE' | 'REVUE_HUMAINE';

/**
 * Origine d'une épreuve.
 *
 * `DETERMINISTE` : l'épreuve a été construite par les règles du serveur —
 * c'est le filet de sécurité, toujours présent.
 * `AGENT` : les mises en situation et les corrigés des questions ouvertes
 * ont été composés par un agent, puis validés par le serveur. Le **barème**
 * et la correction restent, dans les deux cas, ceux du serveur.
 *
 * La valeur est décidée par le serveur : elle n'est jamais devinée par
 * l'interface, et elle n'est jamais recopiée depuis la sortie du modèle.
 */
export type EvaluationOrigin = 'DETERMINISTE' | 'AGENT';

/**
 * Corrigé d'une question ouverte, publié **après** la correction.
 *
 * C'est un retour pédagogique : il se lit une fois l'épreuve corrigée.
 * Avant cela, il ne quitterait pas le serveur — il rendrait l'épreuve sans
 * valeur. Il ne contient aucun élément de barème.
 */
export interface EvaluationCorrige {
  id: string;
  label: string;
  reponseAttendue: string;
  justification: string;
}

/**
 * Dossier de certification rédigé par l'agent, **après** la délivrance.
 *
 * Le dossier **décrit** ce qui est attesté. Il ne délivre rien : le
 * numéro de série, l'horodatage et l'audit restent produits par le
 * serveur.
 */
export interface CertificateDossier {
  resume: string;
  perimetre: string;
  niveau: string;
  preuves: { preuve: string; portee: string }[];
  limites: string[];
  /** Origine du dossier : règles du serveur ou rédaction par un agent. */
  origin?: EvaluationOrigin;
  /** Modèle **réellement** utilisé, si le dossier en vient d'un agent. */
  modele?: string | null;
  /** Horodatage de rédaction. */
  genereLe?: string;
}

/**
 * Appréciation qualitative d'une réponse libre.
 *
 * C'est une **lecture**, pas une note : le verdict ne modifie ni le score,
 * ni le seuil, ni la décision, qui restent ceux du serveur. Les citations
 * sont des extraits **verbatim** de la réponse du collaborateur — le
 * serveur les a revérifiées avant de les servir.
 */
export interface EvaluationRelectureItem {
  /** Identifiant de la question relue. */
  item: string;
  /** Appréciation qualitative : `SOLIDE`, `PARTIEL` ou `INSUFFISANT`. */
  verdict: 'SOLIDE' | 'PARTIEL' | 'INSUFFISANT';
  /** Ce que la réponse démontre effectivement. */
  resume: string;
  /** Ce qui est acquis dans cette réponse. */
  pointsForts: string[];
  /** Ce qui reste à préciser ou à justifier. */
  pointsAameliorer: string[];
  /** Extraits verbatim de la réponse, revérifiés par le serveur. */
  citations: { extrait: string }[];
}

/**
 * Relecture qualitative des réponses libres, et son état.
 *
 * L'interface sait **ce qu'elle affiche** : une relecture produite par un
 * agent, ou un repli explicite. Elle ne recompose jamais l'appréciation, et
 * ne présente jamais une appreciation comme une note.
 */
export interface EvaluationRelecture {
  status: string;
  message: string;
  codeErreur?: string | null;
  items: EvaluationRelectureItem[];
  /** Origine de la relecture : règles du serveur, ou lecture par un agent. */
  origin?: EvaluationOrigin | null;
  /** Modèle **réellement** utilisé, si la relecture en vient d'un agent. */
  model?: string | null;
  generatedAt?: string | null;
}

export interface EvaluationRecord {
  id: string;
  requestId: string;
  trainingId: string;
  employeeId: string;
  employeeName: string;
  method: EvaluationMethod;
  status: EvaluationStatus;
  document: EvaluationDocument;
  answers: EvaluationAnswers;
  corrections: CriterionResult[];
  score: number;
  decision: EvaluationDecision;
  attempt: number;
  generatedAt: string;
  submittedAt?: string;
  correctedAt?: string;
  /** Origine de l'épreuve : règles du serveur, ou composition par un agent. */
  origin: EvaluationOrigin;
}

export interface NextRecommendation {
  title: string;
  skillCode: string;
  skillLabel: string;
  reason: string;
  formats: TrainingFormat[];
  estimatedHours: number;
  levelFrom: number;
  levelTo: number;
}

export interface EvaluationReport {
  id: string;
  evaluationId: string;
  requestId: string;
  method: EvaluationMethod;
  score: number;
  passScore: number;
  decision: EvaluationDecision;
  criteria: CriterionResult[];
  strengths: string[];
  gaps: string[];
  /**
   * Règles éliminatoires violées : elles invalident l'épreuve quel que
   * soit le score. Vide si aucune règle bloquante n'a été enfreinte.
   */
  blocking?: string[];
  feedback: { notion: string; detail: string; advice: string }[];
  levelBefore: number;
  levelAfter: number;
  recommendations: NextRecommendation[];
  /**
   * Corrigés des questions ouvertes.
   *
   * Ils ne sont publiés qu'**après** la correction : c'est un retour
   * pédagogique, pas une aide à la triche. Absents d'une épreuve servie
   * par les règles du serveur, ils n'existent que si un agent a composé
   * les questions ouvertes.
   */
  corriges?: EvaluationCorrige[];
  at: string;
  attempt: number;
  /**
   * Collaborateur concerné.
   *
   * Présent pour les résultats d'équipe : l'encadrant lit le résultat de
   * ses collaborateurs. Absent pour les résultats personnels, où le lecteur
   * est déjà la personne évaluée.
   */
  employeeId?: string;
  employeeName?: string;
}

/* ------------------------------------------------------------------ *
 * Certification — domaine séparé
 * ------------------------------------------------------------------ */

export interface Certificate {
  id: string;
  requestId: string;
  trainingId: string;
  evaluationId: string;
  employeeId: string;
  employeeName: string;
  formationTitle: string;
  skillLabel: string;
  method: EvaluationMethod;
  score: number;
  levelBefore: number;
  levelAfter: number;
  criteriaValidated: string[];
  issuedAt: string;
  format: TrainingFormat;
  /**
   * Numéro de série imprimé sur l'attestation : c'est la clé de vérification.
   *
   * Il vient du serveur, jamais inventé par l'interface.
   */
  serial?: string;
  /** Date de révocation : `null` ou absent signifie « valide ». */
  revokedAt?: string | null;
  /** Motif de révocation, sans donnée personnelle. */
  revokedReason?: string | null;
  /**
   * Dossier de certification rédigé par l'agent, après la délivrance.
   *
   * Vide tant que le dossier n'a pas été rédigé : le certificat reste
   * alors valable, et l'interface le dit.
   */
  dossier?: CertificateDossier;
}

/* ------------------------------------------------------------------ *
 * Notifications
 * ------------------------------------------------------------------ */

export type AppNotificationType =
  | 'GAP_DETECTED'
  | 'GAP_QUEUED'
  | 'TRAINING_SUBMITTED'
  | 'TRAINING_APPROVED'
  | 'TRAINING_REJECTED'
  | 'CHANGES_REQUESTED'
  | 'TRAINING_STARTED'
  | 'TRAINING_MILESTONE'
  | 'TRAINING_STEP_REJECTED'
  | 'TRAINING_COMPLETED'
  | 'EVALUATION_READY'
  | 'EVALUATION_PASSED'
  | 'EVALUATION_FAILED'
  | 'CERTIFICATE_ISSUED'
  | 'REMEDIATION_CREATED'
  | 'COLLECTION_FAILED'
  | 'PROFILE_UPDATED';

export interface AppNotification {
  id: string;
  type: AppNotificationType;
  title: string;
  message: string;
  at: string;
  read: boolean;
  link?: string;
  audience: Role[];
  employeeId?: string;
}

/* ------------------------------------------------------------------ *
 * Veille technologique (agent dédié, CDC §9.3)
 * ------------------------------------------------------------------ */

/**
 * Signal de veille technologique.
 *
 * Un signal est la **projection** d'une exigence de marché réellement
 * consultée sur les compétences que le collaborateur suit. Il porte donc
 * sa provenance complète : la source, son adresse, la date de
 * **publication** et la date de **consultation**.
 *
 * Un signal ne dit **jamais** que le collaborateur maîtrise ou ignore la
 * technologie : il dit que le marché l'exige aujourd'hui. Le niveau reste
 * mesuré par l'évaluation.
 */
export interface TechSignal {
  /** Identifiant du signal. */
  id: string;
  /** Collaborateur destinataire du signal. */
  employeeId: string;
  /** Ce que le marché exige aujourd'hui, formulé par la veille. */
  title: string;
  /** Pourquoi cette exigence compte. */
  summary: string;
  /** Source consultée : titre du document, ou fournisseur du registre. */
  source: string | null;
  /** Adresse de la source — elle est obligatoire côté veille. */
  url: string | null;
  /** Pertinence calculée par le serveur, entre 0 et 1. */
  relevance: number;
  /** Libellé de la pertinence, selon les seuils du serveur. */
  relevanceLabel: 'HAUTE' | 'MOYENNE' | 'FAIBLE';
  /** Code de la compétence concernée. */
  skillCode: string;
  /** Libellé de la compétence concernée. */
  skillLabel: string;
  /** Nature de l'exigence : technologie, cadre, outil, pratique, exigence. */
  nature: 'TECHNOLOGIE' | 'CADRE' | 'OUTIL' | 'PRATIQUE' | 'EXIGENCE';
  /** Importance selon le marché : critique, importante, émergente. */
  importance: 'CRITIQUE' | 'IMPORTANTE' | 'EMERGENTE';
  /** Pourquoi cette exigence compte, telle que la veille l'a formulée. */
  explicite: string;
  /** Titre de la source. */
  sourceTitle: string;
  /** Date de **publication** de la source. */
  sourceDate: string | null;
  /** Date de **consultation** de la source. */
  retrievedAt: string | null;
  /** Date à laquelle le signal a été constaté. */
  detectedAt: string;
  /** État du signal : nouveau, écarté, promu en écart. */
  status: 'NOUVEAU' | 'ECARTE' | 'PROMU';
  /** Formats de formation recommandés par le serveur. */
  suggestedFormats: string[];
  /** Vrai si un écart existe déjà sur la compétence concernée. */
  hasGap: boolean;
}

/* ------------------------------------------------------------------ *
 * Profil, entretien, équipe, pilotage
 * ------------------------------------------------------------------ */

export interface InterviewMessage {
  id: string;
  author: 'AI' | 'USER';
  text: string;
  at: string;
}

/**
 * Étape du questionnaire d'entretien.
 *
 * Le questionnaire est servi par le serveur : il décide des thèmes, des
 * consignes et des mots-clés qui servent à relancer.
 */
export interface InterviewStep {
  id: string;
  theme: string;
  prompt: string;
  hint: string;
  keywords: string[];
}

/** Compétence citée dans une réponse d'entretien, avec sa source vérifiable. */
export interface InterviewCitation {
  terme: string;
  code: string;
  libelle: string;
  /** Thèmes de l'entretien où l'outil a été cité. */
  themes: string[];
  /** Lignes de la réponse où l terme apparaît. */
  lignes: number[];
}

/** Entretien conservé par le serveur et relu après un rechargement. */
export interface InterviewSession {
  id: string;
  at: string;
  answers: Record<string, string>;
  statuses: Record<string, string>;
  diagnostic?: InterviewDiagnosticResult;
  citations: InterviewCitation[];
}

export interface InterviewAction {
  title: string;
  description: string;
  link: string;
  action: string;
  tone: 'primary' | 'success' | 'warning';
}

export interface InterviewDiagnosticResult {
  id: string;
  at: string;
  quizScore: number;
  scenarioScore: number;
  globalScore: number;
  strengths: string[];
  watchpoints: string[];
  actions: InterviewAction[];
}

export interface MemberSkill {
  code: string;
  label: string;
  /** `null` quand la compétence n'est pas évaluée. */
  level: number | null;
  target: number;
  confidence: number;
  source: SkillSource;
}

/**
 * Compétence d'un membre de l'équipe.
 *
 * Elle porte son collaborateur : l'encadrant lit les compétences de son
 * équipe, et chaque niveau reste rattaché à son propriétaire.
 */
export interface TeamMemberSkill extends MemberSkill {
  employeeId: string;
}

/**
 * Collaborateur direct d'un encadrant.
 *
 * L'identité professionnelle vient du serveur : l'interface ne la devine
 * jamais à partir d'un résultat.
 */
export interface TeamMemberProfile {
  employeeId: string;
  name: string;
  jobTitle: string;
  department: string;
  status: 'ACTIVE' | 'INVITED' | 'DISABLED';
}

/**
 * Compteurs agrégés de la boucle de développement.
 *
 * Ils décrivent des volumes, jamais des personnes : c'est la lecture RH de
 * la boucle écart → parcours → évaluation → certificat.
 */
export interface RhBoucle {
  ecartsDetectes: number;
  parcoursGeneres: number;
  parcoursApprouves: number;
  formationsTerminees: number;
  evaluationsCorrigees: number;
  certificatsDelivres: number;
}

/**
 * Certificats délivrés, regroupés par compétence.
 *
 * `methods` et `formats` portent des **libellés** lisibles : la
 * qualification vient du serveur, l'interface ne traduit pas un code
 * technique.
 */
export interface RhCertificationSkill {
  skill: string;
  count: number;
  averageScore: number;
  methods: string[];
  formats: string[];
}

/** Certificats délivrés par méthode d'évaluation. */
export interface RhCertificationMethod {
  method: string;
  count: number;
  averageScore: number;
  share: number;
}

/** Certificats délivrés par format de formation. */
export interface RhCertificationFormat {
  format: string;
  count: number;
  share: number;
}

/** Certificats délivrés par mois. */
export interface RhCertificationMonth {
  month: string;
  count: number;
  averageScore: number;
  share: number;
}

/**
 * Vue agrégée des certificats, sans aucune donnée nominative.
 *
 * Les ressources humaines n'ont pas de certificats personnels : cette vue
 * est donc calculée par le serveur sur l'ensemble des délivrances.
 */
export interface RhCertifications {
  total: number;
  averageScore: number;
  skills: RhCertificationSkill[];
  methods: RhCertificationMethod[];
  formats: RhCertificationFormat[];
  timeline: RhCertificationMonth[];
}

/**
 * Compte rendu d'une purge volontaire des données de collecte.
 *
 * `conservees` énumère ce que la purge a laissé en place : consentements,
 * audit, niveaux vérifiés, historique de formation et certificats.
 */
export interface PurgeReport {
  employeeId: string;
  totalSupprime: number;
  evenementsSupprimes: number;
  executionsSupprimees: number;
  preuvesSupprimees: number;
  ecartsSupprimes: number;
  estimationsSupprimees: number;
  historiqueSupprime: number;
  notificationsSupprimees: number;
  jetonsRevoques: number;
  conservees: Record<string, number>;
}

export interface TeamMember {
  id: string;
  name: string;
  email: string;
  role: Role;
  jobTitle: string;
  department: string;
  status: 'ACTIVE' | 'INVITED' | 'DISABLED';
  skillsTracked: number;
  /** `null` quand aucun niveau évalué n'est disponible pour ce collaborateur. */
  averageLevel: number | null;
  certifications: number;
  /**
   * Encadrant direct de ce collaborateur : au plus un.
   *
   * Absent, le collaborateur n'appartient à aucune équipe d'encadrement :
   * il n'apparaît chez aucun superviseur.
   */
  managerId?: string;
  activeFormation?: string;
  formationProgress: number;
  lastEvaluation?: { method: EvaluationMethod; score: number; decision: EvaluationDecision; at: string };
  skills?: MemberSkill[];
  lastActivityAt?: string;
}

export type TrainingFollowUpStatus =
  | 'PENDING_APPROVAL'
  | 'NOT_STARTED'
  | 'IN_PROGRESS'
  | 'COMPLETED'
  | 'FAILED';

export interface TrainingFollowUp {
  id: string;
  employee: string;
  employeeId: string;
  formationTitle: string;
  format: TrainingFormat;
  status: TrainingFollowUpStatus;
  progress: number;
  unitsDone: number;
  unitsTotal: number;
  minutesSpent: number;
  lastEvaluation?: number;
  updatedAt: string;
}

export interface TrainingNeed {
  id: string;
  skill: string;
  department: string;
  employeesConcerned: number;
  averageGap: number;
  priority: 'HIGH' | 'MEDIUM' | 'LOW';
  recommendedFormats: TrainingFormat[];
  trend: number;
}

export interface SkillTrendPoint {
  month: string;
  level: number;
}

export interface SkillTrendSeries {
  skill: string;
  points: SkillTrendPoint[];
}

export interface ReportExport {
  id: string;
  title: string;
  period: string;
  scope: string;
  format: 'CSV' | 'PDF';
  generatedAt: string;
  records: number;
  /**
   * Nature de l'export : `KPI`, `NEEDS`, `CERTIFICATIONS`, `AUDIT`.
   *
   * Présent pour les exports proposés par le serveur : c'est ce type qui
   * permet de retrouver le volume réel d'un export, sans l'estimer.
   */
  type?: string;
}

/* ------------------------------------------------------------------ *
 * Veille technologique : catalogue versionné et revue humaine
 * ------------------------------------------------------------------ */

/**
 * État d'une proposition d'outil à revoir.
 *
 * Les valeurs sont décidées par le **serveur** : l'interface ne les
 * devine pas. `PENDING` est le seul état qui autorise une publication —
 * c'est l'administrateur qui décide, jamais l'agent.
 */
export type ProposalStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CHANGES_REQUESTED';

/**
 * Origine d'une proposition.
 *
 * - `SIGNAL_LOCAL` : un outil **réellement observé** sur un poste, absent
 *   du catalogue ;
 * - `WEB` : une recherche web, avec ses URL et ses dates.
 */
export type ProposalOrigin = 'SIGNAL_LOCAL' | 'WEB';

export const PROPOSAL_STATUS_LABELS: Record<ProposalStatus, string> = {
  PENDING: 'En attente',
  APPROVED: 'Publiée',
  REJECTED: 'Refusée',
  CHANGES_REQUESTED: 'À modifier',
};

export const PROPOSAL_ORIGIN_LABELS: Record<ProposalOrigin, string> = {
  SIGNAL_LOCAL: 'Signal local',
  WEB: 'Recherche web',
};

/**
 * Source citée par une proposition.
 *
 * Une source web porte une **URL** ; une source d'observation porte une
 * **référence pseudonyme** (`observation:…`), jamais l'identifiant de
 * l'événement ni le matricule du collaborateur.
 */
export interface VeilleSource {
  /** URL de la source, pour une source web. */
  url: string | null;
  /** Référence pseudonyme de la source, pour une observation locale. */
  reference: string | null;
  /** Date de la source : publication si elle est connue, consultation sinon. */
  date: string;
  /** Date de publication, quand elle est connue. */
  datePublication: string | null;
  /** Titre de la source. */
  titre: string;
  /** Nature de la source : `WEB` ou `OBSERVATION`. */
  type: 'WEB' | 'OBSERVATION';
}

/**
 * Proposition d'outil à revoir, en attente ou décidée.
 *
 * Une proposition ne modifie **aucun** niveau de compétence : elle ne
 * demande qu'une entrée au catalogue, et c'est l'approbation humaine
 * qui la publie.
 */
export interface CatalogueProposal {
  id: string;
  /** Nom normalisé de l'outil proposé. */
  outil: string;
  /** Libellé lisible proposé. */
  libelle: string;
  /** Famille de l'outil. */
  famille: string;
  /** Justification rédigée par l'agent. */
  justification: string;
  /** Sources citées, datées. */
  sources: VeilleSource[];
  /** Compétence suivie visée, si l'administrateur en a choisi une. */
  competenceCode: string | null;
  statut: ProposalStatus;
  origine: ProposalOrigin;
  /** Version du catalogue en vigueur quand la proposition a été faite. */
  catalogueVersion: string;
  /** Version du catalogue produite par l'approbation, si elle a été approuvée. */
  versionAppliquee: string | null;
  /** Motif de la décision : obligatoire pour un refus. */
  motif: string | null;
  createdAt: string;
  decideLe: string | null;
}

/** Version du catalogue des outils, en vigueur. */
export interface CatalogueEtat {
  version: string;
  /** Empreinte SHA-256 du contenu canonique du catalogue. */
  empreinte: string;
  misAJourLe: string;
  /** Nombre d'outils rattachés à une compétence suivie. */
  suivies: number;
  /** Nombre d'outils connus du produit, sans compétence suivie. */
  catalogue: number;
  /** Message d'incident, si une version n'a pas pu être lue. */
  erreur: string | null;
}

/** État de la recherche web et de son budget de requêtes. */
export interface RechercheWebEtat {
  /** Fournisseur qui serait utilisé : `BRAVE`, `TAVILY`, `REGISTRES`, ou aucun. */
  fournisseur: 'BRAVE' | 'TAVILY' | 'REGISTRES' | null;
  /** Vrai si une recherche web peut réellement être émise. */
  disponible: boolean;
  requetesJour: number;
  requetesMois: number;
  plafondJour: number;
  plafondMois: number;
}

/**
 * Compétence **réellement suivie**, que l'administrateur peut viser.
 *
 * Le référentiel des compétences est global : c'est une référence du
 * produit. La liste vient du serveur — le navigateur n'invente pas de
 * code de compétence.
 */
export interface CompetenceSuivie {
  code: string;
  label: string;
  category: string;
}

/** État complet de la veille, pour l'espace d'administration. */
export interface VeilleEtat {
  catalogue: CatalogueEtat;
  /** Effectif des propositions, par état. */
  propositions: Record<string, number>;
  rechercheWeb: RechercheWebEtat;
  /** État de l'agent de veille : statut, message, code d'erreur. */
  agent: Record<string, unknown>;
  /** Propositions connues du serveur, de la plus récente à la plus ancienne. */
  propositionsListe: CatalogueProposal[];
  /** Compétences suivies réellement présentes au référentiel. */
  competences: CompetenceSuivie[];
}

/**
 * Compte rendu du dépôt d'une veille.
 *
 * Le service HTTP ne contacte aucun fournisseur : il dépose un travail,
 * et c'est le worker qui fait la recherche puis l'appel au modèle. Le
 * `bloque` dit alors **pourquoi** rien n'a été déposé.
 */
export interface VeilleDepot {
  /** Nombre d'outils observés, absents du catalogue. */
  candidats: number;
  /** Nombre de sources locales transmises. */
  sources: number;
  /** Nombre de requêtes web demandées. */
  requetesWeb: number;
  /** Nombre de lots déposés dans la file. */
  lots: number;
  /** Identifiants des travaux déposés. */
  jobs: string[];
  /** Code stable du blocage, quand la veille n'a pas pu être engagée. */
  bloque: string | null;
  /** Message lisible du dépôt. */
  message: string | null;
}

/* ------------------------------------------------------------------ *
 * KPI (CDC §3.3) et audit
 * ------------------------------------------------------------------ */

export type KpiUnit = 'PERCENT' | 'POINTS' | 'MINUTES' | 'SECONDS';

export interface Kpi {
  code: string;
  label: string;
  definition: string;
  target: number;
  current: number;
  unit: KpiUnit;
  direction: 'UP' | 'DOWN';
}

export interface AuditEntry {
  id: string;
  at: string;
  actor: string;
  action: string;
  target: string;
  detail: string;
  ip: string;
}

/* ------------------------------------------------------------------ *
 * Agents (CDC §8.2) et orchestrateur
 * ------------------------------------------------------------------ */

export type AgentHealth = 'RUNNING' | 'IDLE' | 'WAITING_APPROVAL' | 'ERROR';

export interface AgentStatus {
  code: string;
  name: string;
  mission: string;
  health: AgentHealth;
  lastRun: string;
  durationMs: number;
  successRate: number;
}

export type WorkflowStatus = 'RUNNING' | 'COMPLETED' | 'WAITING_APPROVAL' | 'FAILED';
export type StepState = 'DONE' | 'RUNNING' | 'PENDING' | 'FAILED';

export interface WorkflowStep {
  name: string;
  agent: string;
  state: StepState;
  at?: string;
  durationMs?: number;
}

export interface WorkflowRun {
  id: string;
  employee: string;
  label: string;
  startedAt: string;
  status: WorkflowStatus;
  currentStep: string;
  steps: WorkflowStep[];
}

export interface AgentExchange {
  id: string;
  at: string;
  from: string;
  to: string;
  topic: string;
  status: 'DELIVERED' | 'PENDING' | 'FAILED';
}

/* ------------------------------------------------------------------ *
 * État opérationnel réel des agents (file de travaux du serveur)
 * ------------------------------------------------------------------ */

/** État d'un agent, dérivé des jobs réellement présents en base. */
export type AgentRunHealth = 'RUNNING' | 'PENDING' | 'ERROR' | 'IDLE';

/** Déclencheur réel d'un agent. */
export type AgentTrigger = 'QUOTIDIEN' | 'ADMIN' | 'A_LA_DEMANDE';

/**
 * Un agent exécutable, tel que la file le décrit.
 *
 * Aucun de ces chiffres n'est simulé : ils viennent de `agent_jobs` et
 * `agent_runs`. Un agent sans travail apparaît `IDLE`, compteurs à zéro.
 */
export interface AgentRunState {
  name: string;
  version: number;
  purpose: string;
  model: string;
  trigger: AgentTrigger;
  citationPolicy: string;
  status: AgentRunHealth;
  pending: number;
  running: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  lastJobAt: string | null;
  lastRunAt: string | null;
  lastError: string | null;
  averageDurationMs: number | null;
  successRate: number | null;
}

/** Un job réel, sans charge utile ni donnée personnelle. */
export interface AgentJobState {
  id: string;
  agentName: string;
  status: string;
  createdAt: string;
  startedAt: string | null;
  attempts: number;
  durationMs: number | null;
  errorCode: string | null;
}

/** Vue d'ensemble opérationnelle, réservée aux rôles d'administration. */
export interface AgentsOverview {
  generatedAt: string;
  llmConfigured: boolean;
  realDataAllowed: boolean;
  agents: AgentRunState[];
  jobs: AgentJobState[];
  totals: Record<string, number>;
}
