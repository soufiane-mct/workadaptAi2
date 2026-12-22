import { EvaluationMethod, Role, TrainingFormat } from '../models';

/**
 * Port d'accès à l'API WorkAdapt.
 *
 * Les DTO ci-dessous reprennent **exactement** les charges utiles échangées
 * avec le serveur (`snake_case`). La conversion vers les types de l'interface
 * (`camelCase`) est faite dans `server.mappers.ts`, jamais dans les écrans.
 *
 * L'interface ne connaît que ce port : en mode démonstration, aucun appel n'est
 * fait ; en mode serveur, chaque méthode correspond à une route de l'API.
 */

/* -------------------------------------------------------------------------- */
/* Authentification                                                            */
/* -------------------------------------------------------------------------- */

/**
 * Couple de jetons renvoyé par le serveur.
 *
 * En mode `cookie`, les jetons sont **vides** : la session vit dans un
 * cookie `httpOnly` que le navigateur ne peut pas lire. Le champ `mode`
 * indique au client comment la session doit être entretenue.
 */
export interface ServerTokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  /** Mode de session : `bearer` (jetons) ou `cookie` (cookie httpOnly). */
  mode?: 'bearer' | 'cookie';
}

/**
 * Réponse de connexion.
 *
 * Elle a **deux formes**, et le champ `mfa_required` les distingue :
 *
 * - sans second facteur, les jetons sont présents, comme toujours ;
 * - avec second facteur, **aucun jeton** n'est renvoyé : seul un défi est
 *   fourni. Il ne porte aucun secret, et la session n'existe pas encore.
 */
export interface ServerLoginResponse extends ServerTokenPair {
  /** Un second facteur est-il demandé ? */
  mfa_required: boolean;
  /** Défi de vérification, quand un second facteur est demandé. */
  challenge: string | null;
}

/** État du second facteur d'un compte, tel que l'interface le montre. */
export interface ServerMfaState {
  /** Le second facteur est-il actif ? */
  active: boolean;
  /** Le second facteur est-il exigé pour ce rôle ? */
  exigee: boolean;
  /** Dernière vérification réussie, au format ISO. */
  derniere_verification: string | null;
}

/**
 * Enrôlement du second facteur.
 *
 * Le secret est renvoyé **une seule fois** : il doit être flasché dans
 * l'application d'authentification, et le serveur ne le renvoie plus.
 */
export interface ServerMfaEnrollement {
  /** Secret TOTP, en base32, à saisir dans l'application. */
  secret: string;
  /** Adresse `otpauth://` complète, pour les applications qui l'acceptent. */
  uri: string;
  /** Le second facteur est-il déjà actif ? */
  active: boolean;
}

export interface ServerUser {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  employee_id: string | null;
  department: string | null;
  job_title: string | null;
  role_source: string;
  role_validated: boolean;
  /** Encadrant direct : au plus un, décidé par l'administrateur. */
  manager_id: string | null;
  /** Le compte est-il encore actif ? Un rôle refusé le désactive. */
  is_active: boolean;
  /** Motif du refus du rôle : absent si le rôle a été validé. */
  role_rejection_reason: string | null;
}

/** File des comptes en attente de validation : l'effectif est calculé par le serveur. */
export interface ServerPendingAccounts {
  total: number;
  accounts: ServerUser[];
}

/* -------------------------------------------------------------------------- */
/* Profil, compétences et écarts                                               */
/* -------------------------------------------------------------------------- */

export interface ServerProfile {
  employee_id: string;
  first_name: string;
  last_name: string;
  email: string;
  department: string | null;
  job_title: string | null;
  domain: string | null;
  tools: unknown[];
  goals: string | null;
  cv: Record<string, unknown> | null;
  past_trainings: unknown[];
  preferences: Record<string, unknown>;
  onboarding_completed_at: string | null;
}

export interface ServerConsent {
  employee_id: string;
  collect: boolean;
  share_with_supervisor: boolean;
  /** Transfert vers le fournisseur IA (Groq, hors UE) : distinct des autres. */
  ai_transfer: boolean;
}

/**
 * Provenance d'un contenu présenté au collaborateur.
 *
 * `origin` vaut `DETERMINISTE` pour un contenu écrit par les règles du
 * serveur, et `AGENT` pour un contenu réellement composé par un modèle.
 * Le modèle n'est nommé que dans ce second cas : un contenu statique n'est
 * jamais présenté comme une production de modèle.
 */
export interface ServerOrigineContenu {
  /** Nature du contenu : `PARCOURS`, `EPREUVE` ou `ECART`. */
  type: 'PARCOURS' | 'EPREUVE' | 'ECART';
  /** Identifiant du contenu. */
  reference: string;
  /** Titre affiché. */
  titre: string;
  /** Origine : règle du serveur, ou modèle. */
  origin: 'DETERMINISTE' | 'AGENT';
  /** Modèle réellement utilisé, quand le contenu vient d'un agent. */
  model: string | null;
  /** Version du contenu, quand elle existe. */
  version: number | null;
  /** Date de production du contenu. */
  generated_at: string | null;
  /** Libellé lisible, destiné à l'interface. */
  libelle: string;
}

/** Provenance de tout le parcours du collaborateur connecté. */
export interface ServerOrigins {
  employee_id: string;
  contenus: ServerOrigineContenu[];
  /** Répartition exacte des contenus par origine. */
  resume: {
    total: number;
    par_origine: Record<string, number>;
    produits_par_un_modele: number;
  };
}

/** Élément extrait d'un document par un agent, avec sa citation vérifiée. */export interface ServerAgentElement {
  intitule: string;
  organisation?: string | null;
  debut?: string | null;
  fin?: string | null;
  competence_code?: string | null;
  citation: string;
  ligne: number;
  statut_catalogue?: string | null;
  famille?: string | null;
}

/** Extraction produite par l'agent « lecture de document ». */
export interface ServerAgentExtraction {
  experiences: ServerAgentElement[];
  certifications: ServerAgentElement[];
  projects: ServerAgentElement[];
  tools: ServerAgentElement[];
}

/** État de l'agent « lecture de document », servi par le serveur. */
export interface ServerAgentCvStatus {
  statut: string;
  message: string;
  code_erreur?: string | null;
  job_id?: string | null;
  termine_le?: string | null;
  extraction?: ServerAgentExtraction | null;
}

/** État d'une relance d'entretien, servi par le serveur. */
export interface ServerInterviewRelance {
  theme: string;
  question?: string | null;
  source: string;
  libelle: string;
  statut: string;
  relance: number;
  max_relances: number;
  code_erreur?: string | null;
  message?: string | null;
}

/** Source utilisée par l'agent pour formuler une question d'entretien. */
export interface ServerInterviewAncrage {
  source: string;
  extrait: string;
}

/** État de la question contextuelle d'un thème d'entretien. */
export interface ServerInterviewQuestion {
  theme: string;
  question: string;
  source: string;
  libelle: string;
  statut: string;
  code_erreur?: string | null;
  message?: string | null;
  elements_attendus: string[];
  ancrages: ServerInterviewAncrage[];
}

/** Étape du questionnaire d'entretien, décidée par le serveur. */
export interface ServerInterviewStep {
  id: string;
  theme: string;
  prompt: string;
  hint: string;
  keywords: string[];
}

/** Entretien conservé par le serveur, avec son diagnostic recalculé. */
export interface ServerInterview {
  script: ServerInterviewStep[];
  session: Record<string, unknown> | null;
  diagnostic: Record<string, unknown> | null;
  event_id: string | null;
  declared_skills: string[];
}

export interface ServerSkill {
  code: string;
  label: string;
  category: string;
  /** `null` quand la compétence n'est pas évaluée. */
  level: number | null;
  target: number;
  confidence: number;
  trend: number;
  source: string;
  evaluated: boolean;
  last_assessed_at: string | null;
}

/** Fait observé, horodaté et sourcé, qui appuie un écart. */
export interface ServerObservedFact {
  id: string;
  at: string;
  source: string;
  label: string;
  verified: boolean;
  confidence: number;
}

export interface ServerGap {
  id: string;
  skill_code: string;
  skill_label: string;
  current_level: number;
  target_level: number;
  gap: number;
  basis: string;
  evaluated: boolean;
  priority: string;
  /** Date du dernier recalcul de la priorité, calculée par le serveur. */
  priority_updated_at: string;
  confidence: number;
  inference: string;
  /**
   * Origine de l'inférence : règle du serveur, ou rédaction par un agent.
   *
   * Décidée par le serveur : l'interface ne la devine pas.
   */
  inference_origin: string;
  /** Modèle **réellement** utilisé, quand l'inférence vient d'un agent. */
  inference_model?: string | null;
  /** Date de production de l'inférence. */
  inference_at?: string | null;
  /** Faits **cités** par l'inférence, avec leur portée. */
  inference_sources?: { id: string; portee: string }[];
  /**
   * Exigences du **marché** citées par l'inférence, avec leur portée et
   * leur source.
   */
  inference_market?: {
    id: string;
    portee: string;
    exigence?: string;
    source_url?: string;
    source_date?: string | null;
    importance?: string;
  }[];
  /** Divergence détectée par le serveur entre déclaration et observation. */
  inference_divergence?: { nature: string; texte: string } | null;
  /** Version du catalogue des outils utilisée par l'analyse. */
  catalogue_version?: string | null;
  sources: string[];
  recommended_formats: string[];
  observed_facts: ServerObservedFact[];
  status: string;
  detected_at: string;
}

/**
 * Signal de veille technologique, tel que le serveur le sert.
 *
 * La provenance est complète : la source, son adresse, la date de
 * **publication** et la date de **consultation**. La pertinence est
 * calculée par le serveur — l'interface ne fait que nommer la valeur
 * qu'il reçoit.
 */
export interface ServerTechSignal {
  id: string;
  employee_id: string;
  title: string;
  summary: string;
  source?: string | null;
  url?: string | null;
  relevance: number;
  relevance_label: string;
  skill_code: string;
  skill_label: string;
  nature: string;
  importance: string;
  explicite?: string;
  source_title?: string;
  source_date?: string | null;
  retrieved_at?: string | null;
  detected_at: string;
  status: string;
  suggested_formats?: string[];
  has_gap?: boolean;
  market_requirement_id?: string | null;
}

/** Compte rendu d'une purge volontaire des données de collecte. */export interface ServerPurgeReport {
  employee_id: string;
  total_supprime: number;
  evenements_supprimes: number;
  executions_supprimees: number;
  preuves_supprimees: number;
  ecarts_supprimes: number;
  estimations_supprimees: number;
  historique_supprime: number;
  notifications_supprimees: number;
  jetons_revoques: number;
  conservees: Record<string, number>;
}

export interface ServerSkillsOverview {
  employee_id: string;
  skills: ServerSkill[];
  gaps: ServerGap[];
}

/** Trace d'une évolution de niveau. */
export interface ServerSkillHistory {
  id: string;
  at: string;
  skill_code: string;
  skill_label: string;
  previous_level: number;
  new_level: number;
  cause: string;
  confidence: number;
}

/**
 * Source citée par une proposition de catalogue.
 *
 * Une source web porte une URL ; une source d'observation porte une
 * **référence pseudonyme** (`observation:…`), jamais l'identifiant de
 * l'événement ni le matricule du collaborateur.
 */
export interface ServerVeilleSource {
  url: string | null;
  reference: string | null;
  date: string;
  date_publication: string | null;
  titre: string;
  type: string;
}

/** Proposition d'outil à revoir, telle que le serveur la sert. */
export interface ServerCatalogueProposal {
  id: string;
  outil: string;
  libelle: string;
  famille: string;
  justification: string;
  sources: ServerVeilleSource[];
  competence_code: string | null;
  statut: string;
  origine: string;
  catalogue_version: string;
  version_appliquee: string | null;
  motif: string | null;
  created_at: string;
  decide_le: string | null;
}

/** Version du catalogue des outils, en vigueur. */
export interface ServerCatalogueEtat {
  version: string;
  empreinte: string;
  mis_a_jour_le: string;
  suivies: number;
  catalogue: number;
  erreur: string | null;
}
/** État de la recherche web et de son budget de requêtes. */
export interface ServerRechercheWebEtat {
  fournisseur: string | null;
  disponible: boolean;
  requetes_jour: number;
  requetes_mois: number;
  plafond_jour: number;
  plafond_mois: number;
}

/** Compétence réellement suivie, telle que le référentiel la publie. */
export interface ServerCompetenceSuivie {
  code: string;
  label: string;
  category: string;
}

/** État complet de la veille, pour l'espace d'administration. */
export interface ServerVeilleEtat {
  catalogue: ServerCatalogueEtat;
  propositions: Record<string, number>;
  recherche_web: ServerRechercheWebEtat;
  agent: Record<string, unknown>;
  propositions_liste: ServerCatalogueProposal[];
  competences: ServerCompetenceSuivie[];
}

/** Compte rendu du dépôt d'une veille. */
export interface ServerVeilleDepot {
  candidats: number;
  sources: number;
  requetes_web: number;
  lots: number;
  jobs: string[];
  bloque: string | null;
  message: string | null;
}

/**
 * Exigence professionnelle du marché, avec sa provenance complète.
 *
 * Les deux dates sont conservées — la date de **publication** de la source
 * et la date de **consultation** — parce qu'elles ne disent pas la même
 * chose. Une exigence sans source n'est jamais renvoyée : le serveur ne
 * l'écrit pas.
 */
export interface ServerMarketRequirement {
  id: string;
  skill_code: string;
  competence_label: string;
  exigence: string;
  nature: string;
  importance: string;
  explicite: string;
  source_url: string;
  source_title: string;
  source_date: string | null;
  retrieved_at: string | null;
  provider: string;
  model: string | null;
}

/** Un tour de conversation avec le tuteur, tel que le serveur le sert. */
export interface ServerTutorTurn {
  id: string;
  unit_id: string;
  role: string;
  contenu: string;
  indices: string[];
  exercice_supplementaire: {
    prompt: string;
    attendus: string[];
    indices: string[];
  } | null;
  /** Signal de compréhension : ce n'est **pas** un niveau. */
  comprehension: string | null;
  agent_run_id: string | null;
  at: string | null;
}

/** Conversation du tuteur sur une unité, et état de l'agent. */
export interface ServerTutorConversation {
  request_id: string;
  unit_id: string;
  tours: ServerTutorTurn[];
  unite: Record<string, unknown>;
  agent: Record<string, unknown>;
  message: string;
}

/**
 * État de l'agent « formateur » (contenu) pour une demande.
 *
 * Un travail en attente est dit « en attente » : il n'est jamais présenté
 * comme un contenu. Un contenu indisponible laisse le parcours
 * déterministe en place.
 */
export interface ServerContentAgent {
  statut: 'NON_DEMANDE' | 'EN_ATTENTE' | 'EN_COURS' | 'PRET' | 'INDISPONIBLE';
  message: string;
  code_erreur: string | null;
  job_id: string | null;
  termine_le: string | null;
  contenu: Record<string, unknown> | null;
}

/**
 * État de la veille métier : exigences établies, sources et agent.
 *
 * La veille métier porte sur le **marché**, pas sur les personnes : elle
 * n'énonce que ce que les sources établissent.
 */
export interface ServerVeilleMetierEtat {
  agent: Record<string, unknown>;
  marche: Record<string, unknown>;
  exigences: ServerMarketRequirement[];
  recherche_web: ServerRechercheWebEtat;
}

/* -------------------------------------------------------------------------- */
/* Collecte                                                                    */
/* -------------------------------------------------------------------------- */

export interface ServerCollectionEvent {
  id: string;
  at: string;
  source: string;
  type: string;
  label: string;
  detail: string;
  skill_codes: string[];
  observed: boolean;
  confidence: number;
  proof: string;
}

export interface ServerCollectionRun {
  id: string;
  kind: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  events_count: number;
  new_gaps: number;
  sources_used: string[];
  error: string | null;
}

export interface ServerDataSource {
  code: string;
  label: string;
  description: string | null;
  status: string;
  last_sync: string | null;
  records: number;
}

/** État du collecteur ActivityWatch du collaborateur connecté. */
export interface ServerCollectorStatus {
  active: boolean;
  available: boolean;
  consent: boolean;
  started_at: string | null;
  stopped_at: string | null;
  last_attempt_at: string | null;
  last_sync_at: string | null;
  last_error: string | null;
  device_id: string | null;
}

/** Compte rendu d'une synchronisation du collecteur ActivityWatch. */
export interface ServerCollectorSync extends ServerCollectorStatus {
  received: number;
  accepted: number;
  duplicates: number;
  rejected: number;
  run_id: string | null;
  message: string;
}

/**
 * Source de collecte à l'échelle de la plateforme.
 *
 * Vue technique d'administration : l'état agrégé de l'infrastructure de
 * collecte, sans l'activité nominative d'un collaborateur.
 */
export interface ServerPlatformDataSource extends ServerDataSource {
  /** Nombre de collaborateurs équipés de cette source. */
  owners: number;
}

/* -------------------------------------------------------------------------- */
/* Formation                                                                   */
/* -------------------------------------------------------------------------- */

export interface ServerTrainingRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  gap_id: string;
  skill_code: string;
  skill_label: string;
  subject: string;
  objective: string;
  domain: string;
  format: TrainingFormat;
  level_from: number;
  level_to: number;
  status: string;
  justification: string | null;
  estimated_hours: number;
  supervisor_note: string | null;
  modifications: unknown[];
  requested_at: string;
  decided_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  program_id: string | null;
  progress_percent: number;
  /** Unités réellement terminées. */
  units_done: number;
  /** Unités du parcours. */
  units_total: number;
  /** Temps de curriculum validé, en minutes. */
  minutes_spent: number;
  /** Score de la dernière épreuve corrigée, quand elle existe. */
  evaluation_score: number | null;
  /** Réussite de la dernière épreuve corrigée. */
  evaluation_passed: boolean | null;
}

export interface ServerProgram {
  id: string;
  request_id: string;
  format: TrainingFormat;
  title: string;
  pass_score: number;
  duration_minutes: number;
  content: Record<string, unknown>;
  completion: Record<string, unknown>;
  version: number;
  /**
   * Origine du parcours : les règles du serveur, ou une composition
   * proposée par un agent puis validée par le serveur. Cette valeur est
   * décidée par le serveur.
   */
  origin: 'DETERMINISTE' | 'AGENT';
  /** Exécution d'agent à l'origine du parcours, si elle existe. */
  generator_run_id: string | null;
}

/** Origine d'un parcours, et modèle qui l'a composé. */
export interface ServerProgramOrigin {
  origin: 'DETERMINISTE' | 'AGENT';
  version: number;
  generator_run_id: string | null;
  model: string | null;
  libelle: string;
}

/**
 * État de l'agent formateur pour une demande de formation.
 *
 * Un travail en attente est dit « en attente » : il n'est jamais présenté
 * comme un curriculum.
 */
export interface ServerCurriculumAgent {
  statut: 'NON_DEMANDE' | 'EN_ATTENTE' | 'EN_COURS' | 'PRET' | 'INDISPONIBLE';
  message: string;
  code_erreur: string | null;
  job_id: string | null;
  termine_le: string | null;
  plan: Record<string, unknown> | null;
}

export interface ServerTrainingProgress {
  request_id: string;
  employee_id: string;
  percent: number;
  current_unit_id: string | null;
  units: Record<string, unknown>[];
  notes: Record<string, unknown>;
  completed_at: string | null;
}

export interface ServerStepEvidence {
  id: string;
  request_id: string;
  unit_id: string;
  verified: boolean;
  verdict: string;
  score: number;
  confidence: number;
  checked: string[];
  gaps: string[];
  feedback: string;
  created_at: string;
}

export interface ServerStepEvidenceIn {
  unit_id: string;
  narrative?: string;
  duration_minutes?: number;
  kind?: string;
  steps?: { label: string; done?: boolean; detail?: string }[];
  criteria?: { label: string; done?: boolean; detail?: string }[];
  decisions?: { label: string; done?: boolean; detail?: string }[];
  commands?: string[];
  outputs?: string[];
}

/** Verdict de correction d'une question de drill, calculé par le serveur. */
export interface ServerDrillQuestionVerdict {
  id: string;
  correct: boolean;
  answered: boolean;
  gradable: boolean;
  picked: number[];
  correct_indexes: number[];
  explanation: string;
}

/**
 * Verdict de correction d'un deck de drills.
 *
 * Le barème du deck ne sort du serveur qu'ici, c'est-à-dire **après** la
 * soumission des réponses : c'est le retour de correction, pas une fuite.
 */
export interface ServerDrillVerdict {
  deck_id: string;
  score: number;
  threshold: number;
  passed: boolean;
  answered: number;
  total: number;
  results: ServerDrillQuestionVerdict[];
}

/* -------------------------------------------------------------------------- */
/* Évaluation et certification                                                 */
/* -------------------------------------------------------------------------- */

export interface ServerEvaluation {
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
  /** Origine de l'épreuve : règles du serveur, ou composition par un agent. */
  origin: 'DETERMINISTE' | 'AGENT';
}

/**
 * Origine d'une épreuve, et modèle qui l'a composée.
 *
 * Le libellé et le modèle viennent du **serveur** : l'interface ne
 * recompose jamais un nom de modèle, et ne peut pas annoncer un modèle
 * que la base n'a pas enregistré.
 */
export interface ServerEvaluationOrigin {
  origin: 'DETERMINISTE' | 'AGENT';
  version: number;
  model: string | null;
  label: string;
  generated_at: string | null;
  agent_status: string;
  agent_message: string;
}

export interface ServerEvaluationRecord {
  id: string;
  evaluation_id: string;
  request_id: string;
  score: number;
  passed: boolean;
  pass_score: number;
  decision: string;
  blocking_failures: string[];
  criterion_results: unknown[];
  report: Record<string, unknown>;
  corrected_at: string;
}

/**
 * Relecture qualitative des réponses libres, et son état.
 *
 * Le `status` dit ce qui s'est passé : `NON_DEMANDE`, `EN_ATTENTE`,
 * `EN_COURS`, `PRET` ou `INDISPONIBLE`. Le repli est **explicite** : rien
 * n'est présenté comme une lecture qui n'a pas eu lieu.
 */
export interface ServerEvaluationRelecture {
  status: string;
  message: string;
  code_erreur?: string | null;
  job_id?: string | null;
  termine_le?: string | null;
  items: {
    item: string;
    verdict: string;
    resume: string;
    points_forts: string[];
    points_a_ameliorer: string[];
    citations: { extrait: string }[];
  }[];
  origin?: string | null;
  model?: string | null;
  generated_at?: string | null;
}

/**
 * Résultat d'évaluation d'un membre de l'équipe.
 *
 * L'épreuve et sa correction sont livrées ensemble : l'encadrant lit le
 * résultat de son équipe sans passer par un endpoint collaborateur.
 */
export interface ServerTeamEvaluation {
  id: string;
  request_id: string;
  employee_id: string;
  employee_name: string;
  method: EvaluationMethod;
  status: string;
  score: number | null;
  passed: boolean | null;
  pass_score: number;
  decision: string | null;
  report: Record<string, unknown>;
  corrected_at: string | null;
}

/**
 * Compétence suivie d'un membre de l'équipe.
 *
 * `level` vaut `null` quand la compétence n'est pas évaluée : l'encadrant
 * lit la même règle que le collaborateur, une déclaration n'est jamais
 * présentée comme une preuve.
 */
export interface ServerTeamSkill {
  employee_id: string;
  code: string;
  label: string;
  category: string;
  level: number | null;
  target: number;
  confidence: number;
  trend: number;
  source: string;
  evaluated: boolean;
  last_assessed_at: string | null;
}

/** Collaborateur direct d'un encadrant, avec son identité professionnelle. */
export interface ServerTeamMember {
  employee_id: string;
  full_name: string;
  department: string | null;
  job_title: string | null;
  status: string;
}

export interface ServerCertificate {
  id: string;
  serial: string;
  request_id: string;
  evaluation_id: string;
  employee_id: string;
  /** Nom du titulaire : fourni par le serveur, y compris pour un certificat d'équipe. */
  employee_name?: string;
  formation_title: string;
  skill_label: string;
  method: EvaluationMethod;
  format: string;
  score: number;
  level_before: number;
  level_after: number;
  criteria: unknown[];
  /** Dossier de certification rédigé après la délivrance, s'il existe. */
  dossier: Record<string, unknown>;
  issued_at: string;
  revoked_at?: string | null;
  revoked_reason?: string | null;
}

export interface ServerAgentRunState {
  name: string;
  version: number;
  purpose: string;
  model: string;
  trigger: string;
  citation_policy: string;
  status: string;
  pending: number;
  running: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  last_job_at: string | null;
  last_run_at: string | null;
  last_error: string | null;
  average_duration_ms: number | null;
  success_rate: number | null;
}

export interface ServerAgentJob {
  id: string;
  agent_name: string;
  status: string;
  created_at: string;
  started_at: string | null;
  attempts: number;
  duration_ms: number | null;
  error_code: string | null;
}

export interface ServerAgentsOverview {
  generated_at: string;
  llm_configured: boolean;
  real_data_allowed: boolean;
  agents: ServerAgentRunState[];
  jobs: ServerAgentJob[];
  totals: Record<string, number>;
}

/** Résultat de vérification d'un certificat par son numéro de série. */
export interface ServerCertificateVerification {
  /** `VALIDE`, `REVOQUE` ou `INCONNU`. */
  status: string;
  serial: string;
  skill_label: string | null;
  formation_title: string | null;
  issued_at: string | null;
  revoked_at: string | null;
}

export interface ServerRemediation {
  id: string;
  request_id: string;
  evaluation_id: string | null;
  employee_id: string;
  status: string;
  reason: string;
  created_at: string;
  closed_at: string | null;
}

export interface ServerFinalization {
  outcome: string;
  certificate_id: string | null;
  serial: string | null;
  remediation_id: string | null;
  report: Record<string, unknown>;
}

/* -------------------------------------------------------------------------- */
/* Notifications, audit et pilotage                                           */
/* -------------------------------------------------------------------------- */

export interface ServerNotification {
  id: string;
  employee_id: string | null;
  type: string;
  title: string;
  message: string;
  link: string | null;
  audience: string[];
  read_at: string | null;
  created_at: string;
}

export interface ServerNotificationSummary {
  unread: number;
  total: number;
}

export interface ServerAuditEntry {
  id: string;
  at: string;
  actor: string;
  action: string;
  target: string;
  detail: string;
  employee_id: string | null;
  ip: string | null;
}

export interface ServerKpi {
  code: string;
  label: string;
  definition: string;
  target: number;
  current: number;
  unit: string;
  direction: string;
}

/** Compteurs agrégés de la boucle de développement, calculés par le serveur. */
export interface ServerRhBoucle {
  ecarts_detectes: number;
  parcours_generes: number;
  parcours_approuves: number;
  formations_terminees: number;
  evaluations_corrigees: number;
  certificats_delivres: number;
}

/**
 * Certificats délivrés, agrégés par le serveur.
 *
 * Cette vue ne lit jamais l'espace personnel du compte connecté : les
 * ressources humaines n'ont pas de certificats, l'administrateur n'a pas de
 * parcours. Aucun nom, aucun identifiant, aucun numéro de certificat.
 */
export interface ServerRhCertifications {
  total: number;
  average_score: number;
  skills: {
    skill: string;
    count: number;
    average_score: number;
    methods: string[];
    formats: string[];
  }[];
  methods: { method: string; count: number; average_score: number; share: number }[];
  formats: { format: string; count: number; share: number }[];
  timeline: { month: string; count: number; average_score: number; share: number }[];
}

export interface ServerTrainingNeed {
  id: string;
  skill: string;
  department: string;
  employeesConcerned: number;
  averageGap: number;
  priority: string;
  recommendedFormats: string[];
  trend: number;
}

export interface ServerSkillTrend {
  skill: string;
  points: { month: string; level: number }[];
}

export interface ServerExport {
  id: string;
  type: string;
  title: string;
  format: string;
  scope: string;
  records: number;
  anonymised: boolean;
}

export interface ServerExportContent {
  type: string;
  title: string;
  format: string;
  scope: string;
  records: number;
  anonymised: boolean;
  generated_at: string;
  content: string;
}

export interface ServerKpiCapture {
  id: string;
  captured_at: string;
  payload: ServerKpi[];
}

/* -------------------------------------------------------------------------- */
/* Port                                                                        */
/* -------------------------------------------------------------------------- */

/**
 * Surface serveur exposée à l'interface.
 *
 * Chaque méthode correspond à une route de l'API. Les erreurs sont levées sous
 * forme de `ApiError` : l'interface ne voit jamais de code HTTP ni de message
 * technique.
 */
export abstract class ServerApi {
  /* Authentification */
  abstract register(input: {
    email: string;
    password: string;
    first_name: string;
    last_name: string;
    role: Role;
    department?: string | null;
    job_title?: string | null;
  }): Promise<ServerTokenPair>;

  abstract login(input: { email: string; password: string }): Promise<ServerLoginResponse>;

  /**
   * Vérifie le code de second facteur et ouvre enfin la session.
   *
   * Le défi est celui reçu à la connexion. Un code déjà utilisé est
   * refusé par le serveur : le rejeu n'est pas possible.
   */
  abstract verifyMfa(input: { challenge: string; code: string }): Promise<ServerLoginResponse>;

  /** État du second facteur du compte connecté. */
  abstract mfaState(): Promise<ServerMfaState>;

  /** Prépare l'enrôlement : renvoie le secret, une seule fois. */
  abstract mfaEnroll(): Promise<ServerMfaEnrollement>;

  /** Active le second facteur, après présentation d'un code correct. */
  abstract mfaActivate(input: { secret: string; code: string }): Promise<ServerMfaState>;

  /** Désactive le second facteur, après présentation d'un code correct. */
  abstract mfaDisable(input: { code: string }): Promise<ServerMfaState>;

  abstract refresh(refreshToken: string): Promise<ServerTokenPair>;

  abstract logout(refreshToken: string): Promise<void>;

  abstract me(): Promise<ServerUser>;

  /* Administration des comptes */
  /** Annuaire des comptes : réservé à l'administrateur validé. */
  abstract adminAccounts(): Promise<ServerUser[]>;

  /** Sources de collecte de la plateforme : état agrégé, sans activité nominative. */
  abstract adminCollectionSources(): Promise<ServerPlatformDataSource[]>;

  /** Comptes dont le rôle demande encore une décision. */
  abstract pendingAccounts(): Promise<ServerPendingAccounts>;

  /** Valide le rôle demandé d'un compte. */
  abstract validateRole(userId: string): Promise<ServerUser>;

  /** Refuse le rôle demandé d'un compte : le motif est conservé. */
  abstract refuseRole(userId: string, reason: string): Promise<ServerUser>;

  /**
   * Affecte (ou retire) l'encadrant direct d'un collaborateur.
   *
   * `managerId` à `null` retire l'affectation. La décision appartient au
   * serveur : au plus un encadrant direct par collaborateur.
   */
  abstract assignManager(userId: string, managerId: string | null): Promise<ServerUser>;

  /* Veille technologique */
  /**
   * État de la veille : catalogue versionné, propositions et budget de
   * recherche web.
   */
  abstract adminVeille(): Promise<ServerVeilleEtat>;

  /** Propositions de catalogue, filtrables par état. */
  abstract adminVeillePropositions(statut?: string): Promise<ServerCatalogueProposal[]>;

  /**
   * Approuve une proposition : c'est le seul chemin de publication.
   *
   * Le serveur refuse une compétence visée qui n'existe pas, et il
   * refuse d'approuver un outil déjà connu du catalogue.
   */
  abstract approveVeilleProposal(
    propositionId: string,
    input: { motif: string; competence_code?: string | null },
  ): Promise<ServerCatalogueProposal>;

  /** Refuse une proposition : le motif est conservé et sera affiché. */
  abstract refuseVeilleProposal(
    propositionId: string,
    input: { motif: string },
  ): Promise<ServerCatalogueProposal>;

  /** Demande une modification : la proposition revient au producteur. */
  abstract requestVeilleProposalChanges(
    propositionId: string,
    input: { motif: string },
  ): Promise<ServerCatalogueProposal>;

  /**
   * Dépose une veille.
   *
   * Le service HTTP ne contacte aucun fournisseur : c'est le worker qui
   * fait la recherche web, puis l'appel au modèle.
   */
  abstract launchVeille(input: { requetes_web: string[] }): Promise<ServerVeilleDepot>;

  /**
   * État de la **veille métier** : ce que le marché attend aujourd'hui,
   * avec les sources qui l'établissent.
   *
   * Elle est distincte de la veille technologique : celle-ci observe les
   * postes, celle-là consulte les registres publics.
   */
  abstract adminVeilleMetier(): Promise<ServerVeilleMetierEtat>;

  /* Profil et compétences */
  abstract profile(): Promise<ServerProfile>;

  abstract updateProfile(patch: Record<string, unknown>): Promise<ServerProfile>;

  /** Transmet le CV réel ; le serveur en extrait le texte et l'analyse. */
  abstract uploadCv(file: File): Promise<ServerProfile>;

  /** Questionnaire d'entretien et dernier entretien conservé. */
  abstract interview(): Promise<ServerInterview>;

  /**
   * Transmet les réponses ; le serveur les conserve et recalcule le diagnostic.
   *
   * `relances` est une **trace** : le décompte qui fait foi reste celui du
   * serveur, dans la trace des travaux.
   */
  abstract saveInterview(payload: {
    answers: Record<string, string>;
    statuses: Record<string, string>;
    relances?: Record<string, number>;
  }): Promise<ServerInterview>;

  /**
   * État de l'agent « lecture de document ».
   *
   * L'extraction n'est renvoyée que si l'agent a produit un contenu
   * **validé** : l'interface ne comble jamais le vide.
   */
  abstract agentCv(): Promise<ServerAgentCvStatus>;

  /**
   * Demande une relance contextuelle sur un thème de l'entretien.
   *
   * Le serveur reste l'autorité : il compte les relances, refuse la
   * troisième, et décide si un travail part dans la file.
   */
  abstract requestRelance(theme: string, reponse: string): Promise<ServerInterviewRelance>;

  /** État courant d'une relance, sans rien déclencher. */
  abstract relance(theme: string): Promise<ServerInterviewRelance>;

  /**
   * Demande la question contextuelle d'un thème d'entretien.
   *
   * Le serveur choisit le chemin de transfert : s'il n'est pas autorisé,
   * il ne dépose aucun travail et sert la question du questionnaire, en
   * le disant.
   */
  abstract requestInterviewContextQuestion(theme: string): Promise<ServerInterviewQuestion>;

  /** État de la question contextuelle d'un thème, sans rien déclencher. */
  abstract interviewContextQuestion(theme: string): Promise<ServerInterviewQuestion>;

  abstract consent(): Promise<ServerConsent>;

  abstract updateConsent(patch: {
    collect?: boolean;
    share_with_supervisor?: boolean;
    ai_transfer?: boolean;
    reason?: string;
  }): Promise<ServerConsent>;

  abstract skills(): Promise<ServerSkillsOverview>;

  abstract gaps(): Promise<ServerGap[]>;

  abstract skillHistory(): Promise<ServerSkillHistory[]>;

  /**
   * Provenance de tout le parcours du collaborateur connecté.
   *
   * Elle dit, pour chaque contenu, s'il a été écrit par les **règles du
   * serveur** ou composé par un **modèle** — et, dans ce cas, lequel, à
   * quelle date et dans quelle version.
   */
  /**
   * Exigences professionnelles du marché, pour un écart du collaborateur.
   *
   * Chaque exigence porte **sa source** : l'adresse, la date de
   * publication, la date de consultation, et le modèle qui l'a formulée.
   */
  abstract gapMarketRequirements(gapId: string): Promise<ServerMarketRequirement[]>;

  abstract origins(): Promise<ServerOrigins>;

  /* Collecte */
  abstract collectionEvents(jours?: number): Promise<ServerCollectionEvent[]>;

  abstract collectionRuns(): Promise<ServerCollectionRun[]>;

  abstract collectionSources(): Promise<ServerDataSource[]>;

  /** État du collecteur ActivityWatch du collaborateur connecté. */
  abstract collectorStatus(): Promise<ServerCollectorStatus>;

  /** Démarre la collecte ActivityWatch côté serveur. */
  abstract startCollector(): Promise<ServerCollectorStatus>;

  /** Arrête la collecte ActivityWatch côté serveur. */
  abstract stopCollector(): Promise<ServerCollectorStatus>;

  /** Relève immédiatement ActivityWatch et restitue le compte rendu. */
  abstract syncCollector(): Promise<ServerCollectorSync>;

  /** Purge volontaire des données de collecte du collaborateur connecté. */
  abstract purgeCollection(): Promise<ServerPurgeReport>;

  /* Formation */
  abstract trainingRequests(): Promise<ServerTrainingRequest[]>;

  abstract pendingTrainingRequests(): Promise<ServerTrainingRequest[]>;

  /** Toutes les demandes de l'équipe, pour le superviseur. */
  abstract teamTrainingRequests(): Promise<ServerTrainingRequest[]>;

  abstract trainingRequest(requestId: string): Promise<ServerTrainingRequest>;

  abstract trainingProgram(requestId: string): Promise<ServerProgram>;

  /** Origine du parcours : règles du serveur, ou composition par un agent. */
  abstract trainingProgramOrigin(requestId: string): Promise<ServerProgramOrigin>;

  /**
   * Demande à l'agent formateur de recomposer le curriculum.
   *
   * L'appel au modèle se fait dans le worker : le service HTTP ne fait
   * qu'échanger la demande et renvoyer un statut.
   */
  abstract regenerateTrainingProgram(requestId: string): Promise<ServerCurriculumAgent>;

  /**
   * État du contenu pédagogique rédigé par l'agent pour un parcours.
   *
   * Un contenu en préparation est dit « en préparation » : il n'est
   * jamais présenté comme rédigé.
   */
  abstract trainingAiContent(requestId: string): Promise<ServerContentAgent>;

  /**
   * Demande à l'agent formateur d'écrire le contenu du parcours.
   *
   * L'appel au modèle se fait dans le worker : cette méthode ne fait
   * qu'échanger la demande et renvoyer l'état du travail déposé.
   */
  abstract requestTrainingAiContent(requestId: string): Promise<ServerContentAgent>;

  /**
   * Conversation du tuteur sur une unité.
   *
   * Elle est **conservée côté serveur** : elle survit à un rechargement de
   * page, et le collaborateur la retrouve exactement là où il l'avait
   * laissée.
   */
  abstract tutorConversation(requestId: string, unitId: string): Promise<ServerTutorConversation>;

  /**
   * Envoie un message au tuteur.
   *
   * Le message est conservé immédiatement, avant l'appel au modèle : la
   * conversation ne perd jamais un tour, même si la réponse échoue.
   */
  abstract sendTutorMessage(
    requestId: string,
    unitId: string,
    message: string,
  ): Promise<ServerTutorConversation>;

  abstract trainingProgress(requestId: string): Promise<ServerTrainingProgress>;

  abstract createTrainingRequest(input: {
    gap_id: string;
    format: TrainingFormat;
    justification?: string;
  }): Promise<ServerTrainingRequest>;

  abstract decideTrainingRequest(
    requestId: string,
    input: {
      decision: 'APPROVE' | 'REJECT' | 'CHANGES';
      note?: string;
      removed_unit_ids?: string[];
      adjusted_hours?: number | null;
    },
  ): Promise<ServerTrainingRequest>;

  abstract startTraining(requestId: string): Promise<ServerTrainingProgress>;

  abstract submitStepEvidence(
    requestId: string,
    evidence: ServerStepEvidenceIn,
  ): Promise<ServerStepEvidence>;

  /** Preuves déposées sur un parcours, avec le verdict du serveur. */
  abstract stepEvidence(requestId: string): Promise<ServerStepEvidence[]>;

  /**
   * Corrige les réponses d'un deck de drills.
   *
   * Le navigateur n'envoie que les index choisis : la correction, le score et
   * le seuil sont appliqués par le serveur.
   */
  abstract submitDrillAnswers(
    requestId: string,
    deckId: string,
    answers: Record<string, number[]>,
  ): Promise<ServerDrillVerdict>;

  /** Enregistre les notes libres du collaborateur sur une unité. */
  abstract saveUnitNotes(
    requestId: string,
    unitId: string,
    notes: string,
  ): Promise<ServerTrainingProgress>;

  abstract completeTrainingUnit(
    requestId: string,
    unitId: string,
  ): Promise<ServerTrainingProgress>;

  abstract submitCapstone(requestId: string, proof: string): Promise<ServerTrainingProgress>;

  abstract closeTraining(requestId: string): Promise<ServerTrainingRequest>;

  /* Évaluation et certification */
  abstract evaluationsForRequest(requestId: string): Promise<ServerEvaluation[]>;

  abstract openEvaluation(requestId: string, method: EvaluationMethod): Promise<ServerEvaluation>;

  abstract evaluation(evaluationId: string): Promise<ServerEvaluation>;

  abstract startEvaluation(evaluationId: string): Promise<ServerEvaluation>;

  abstract saveEvaluationDraft(
    evaluationId: string,
    answers: Record<string, unknown>,
  ): Promise<ServerEvaluation>;

  abstract submitEvaluation(
    evaluationId: string,
    answers: Record<string, unknown>,
  ): Promise<ServerEvaluationRecord>;

  abstract evaluationReport(evaluationId: string): Promise<ServerEvaluationRecord>;

  /**
   * Origine d'une épreuve et modèle qui l'a composée.
   *
   * Le serveur est seul juge de cette information : l'interface ne la
   * recompose pas.
   */
  abstract evaluationOrigin(evaluationId: string): Promise<ServerEvaluationOrigin>;

  /**
   * Relecture qualitative des réponses libres, et son état.
   *
   * Le serveur est seul juge de cette information : l'interface ne la
   * recompose pas, et ne présente jamais une appreciation absente comme
   * une analyse.
   */
  abstract evaluationRelecture(evaluationId: string): Promise<ServerEvaluationRelecture>;

  abstract finalizeEvaluation(evaluationId: string): Promise<ServerFinalization>;

  /**
   * Signaux de veille technologique du collaborateur connecté.
   *
   * Chaque signal porte sa provenance complète : la source, son adresse,
   * la date de publication et la date de consultation. La pertinence est
   * **décrite par le serveur** : l'interface ne la recalcule pas.
   */
  abstract techSignals(): Promise<ServerTechSignal[]>;

  /**
   * Transforme un signal en écart actionnable.
   *
   * Le serveur produit l'écart : il porte la source réellement consultée,
   * et le niveau que le collaborateur porte déjà dans son profil.
   */
  abstract promoteTechSignal(signalId: string): Promise<ServerGap>;

  /** Écarte un signal : il ne produira ni écart, ni formation. */
  abstract dismissTechSignal(signalId: string): Promise<ServerTechSignal>;

  abstract certificates(): Promise<ServerCertificate[]>;

  /**
   * État **réel** des agents, lu dans la file de travaux du serveur.
   *
   * Réservé aux rôles d'administration. Aucune charge utile, aucun nom de
   * collaborateur : des compteurs, des horodatages et des codes d'erreur.
   */
  abstract agentsOverview(): Promise<ServerAgentsOverview>;

  /** Télécharge l'attestation PDF d'un certificat autorisé. */
  abstract certificatePdf(certificateId: string): Promise<Blob>;

  /** Vérifie un certificat par son numéro de série. */
  abstract verifyCertificate(serial: string): Promise<ServerCertificateVerification>;

  /**
   * Résultats d'évaluation de l'équipe de l'encadrant.
   *
   * Le serveur filtre : périmètre de l'encadrant et consentement de partage.
   */
  abstract teamEvaluations(): Promise<ServerTeamEvaluation[]>;

  /**
   * Compétences suivies des membres de l'équipe.
   *
   * Le serveur filtre : périmètre de l'encadrant et consentement de partage.
   */
  abstract teamSkills(): Promise<ServerTeamSkill[]>;

  /**
   * Collaborateurs directs de l'encadrant.
   *
   * Le serveur filtre : périmètre de l'encadrant.
   */
  abstract teamMembers(): Promise<ServerTeamMember[]>;

  abstract remediations(): Promise<ServerRemediation[]>;

  /* Notifications */
  abstract notifications(): Promise<ServerNotification[]>;

  abstract unreadNotifications(): Promise<ServerNotificationSummary>;

  abstract markNotificationRead(notificationId: string): Promise<ServerNotification>;

  abstract markAllNotificationsRead(): Promise<ServerNotificationSummary>;

  /* Audit et pilotage */
  abstract auditEntries(maximum?: number): Promise<ServerAuditEntry[]>;

  abstract kpis(): Promise<ServerKpi[]>;

  abstract trainingNeeds(): Promise<ServerTrainingNeed[]>;

  /** Compteurs agrégés de la boucle : volumes réels, jamais de noms. */
  abstract rhBoucle(): Promise<ServerRhBoucle>;

  /** Certificats délivrés, agrégés par le serveur, sans donnée nominative. */
  abstract rhCertifications(): Promise<ServerRhCertifications>;

  abstract skillTrends(mois?: number): Promise<ServerSkillTrend[]>;

  abstract exports(): Promise<ServerExport[]>;

  abstract generateExport(type: string): Promise<ServerExportContent>;

  abstract kpiCaptures(): Promise<ServerKpiCapture[]>;

  abstract captureKpis(): Promise<ServerKpiCapture>;
}
