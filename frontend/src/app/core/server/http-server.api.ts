import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../../environments/environment';
import { ApiError } from '../api/api.contract';
import { EvaluationMethod, Role, TrainingFormat } from '../models';
import {
  ServerAgentCvStatus,
  ServerAgentsOverview,
  ServerApi,
  ServerAuditEntry,
  ServerCatalogueProposal,
  ServerCertificate,
  ServerTechSignal,
  ServerCertificateVerification,
  ServerCollectionEvent,
  ServerCollectionRun,
  ServerCollectorStatus,
  ServerCollectorSync,
  ServerConsent,
  ServerContentAgent,
  ServerCurriculumAgent,
  ServerDataSource,
  ServerDrillVerdict,
  ServerEvaluation,
  ServerEvaluationOrigin,
  ServerEvaluationRecord,
  ServerEvaluationRelecture,
  ServerExport,
  ServerExportContent,
  ServerFinalization,
  ServerGap,
  ServerInterview,
  ServerInterviewQuestion,
  ServerInterviewRelance,
  ServerKpi,
  ServerKpiCapture,
  ServerNotification,
  ServerNotificationSummary,
  ServerPendingAccounts,
  ServerPlatformDataSource,
  ServerProfile,
  ServerLoginResponse,
  ServerMarketRequirement,
  ServerMfaEnrollement,
  ServerMfaState,
  ServerOrigins,
  ServerProgram,
  ServerProgramOrigin,
  ServerPurgeReport,
  ServerRemediation,
  ServerRhBoucle,
  ServerRhCertifications,
  ServerSkillsOverview,
  ServerSkillHistory,
  ServerSkillTrend,
  ServerStepEvidence,
  ServerStepEvidenceIn,
  ServerTeamEvaluation,
  ServerTeamMember,
  ServerTeamSkill,
  ServerTokenPair,
  ServerTrainingNeed,
  ServerTrainingProgress,
  ServerTrainingRequest,
  ServerTutorConversation,
  ServerUser,
  ServerVeilleDepot,
  ServerVeilleEtat,
  ServerVeilleMetierEtat,
} from './server.contract';
import { ServerTokenStore } from './server-token.store';

/**
 * Adaptateur HTTP du serveur WorkAdapt.
 *
 * C'est le seul endroit qui connaît les URL, les verbes HTTP et la forme
 * brute des réponses. Le reste de l'interface parle le port `ServerApi` et
 * les types de `core/models.ts`.
 *
 * Deux garanties sont tenues ici :
 *
 * - une session expirée est **renouvelée automatiquement** : sur un refus
 *   `401`, l'adaptateur échange le jeton de rafraîchissement et rejoue la
 *   requête une seule fois ;
 * - aucune erreur technique n'atteint l'écran : tout est converti en
 *   `ApiError`, dont `userMessage` est la seule formulation affichable.
 */
@Injectable()
export class HttpServerApi extends ServerApi {
  private readonly baseUrl = environment.apiBaseUrl.replace(/\/+$/, '');
  private readonly http = inject(HttpClient);
  private readonly tokens = inject(ServerTokenStore);

  /** Rotation en cours : partagée par toutes les requêtes concurrentes. */
  private refreshing: Promise<boolean> | null = null;

  /* ------------------------------------------------------------------ *
   * Authentification
   * ------------------------------------------------------------------ */

  register(input: {
    email: string;
    password: string;
    first_name: string;
    last_name: string;
    role: Role;
    department?: string | null;
    job_title?: string | null;
  }): Promise<ServerTokenPair> {
    return this.post('/auth/register', input, false);
  }

  login(input: { email: string; password: string }): Promise<ServerLoginResponse> {
    return this.post('/auth/login', input, false);
  }

  /**
   * Vérifie le code de second facteur et ouvre enfin la session.
   *
   * L'appel est **public** : à ce moment-là, aucune session n'existe
   * encore — le défi n'est pas un jeton d'accès.
   */
  verifyMfa(input: { challenge: string; code: string }): Promise<ServerLoginResponse> {
    return this.post('/auth/mfa/verify', input, false);
  }

  mfaState(): Promise<ServerMfaState> {
    return this.get('/auth/mfa');
  }

  mfaEnroll(): Promise<ServerMfaEnrollement> {
    return this.post('/auth/mfa/enroll', {});
  }

  mfaActivate(input: { secret: string; code: string }): Promise<ServerMfaState> {
    return this.post('/auth/mfa/activate', input);
  }

  mfaDisable(input: { code: string }): Promise<ServerMfaState> {
    return this.post('/auth/mfa/disable', input);
  }

  /**
   * Échange le jeton de rafraîchissement contre un nouveau couple.
   *
   * En mode `cookie`, aucun jeton n'est transmis : le serveur lit le
   * cookie `httpOnly` et en pose un nouveau.
   */
  refresh(refreshToken: string): Promise<ServerTokenPair> {
    if (this.tokens.isCookieSession()) {
      return this.post('/auth/refresh', {}, false);
    }
    return this.post('/auth/refresh', { refresh_token: refreshToken }, false);
  }

  async logout(refreshToken: string): Promise<void> {
    try {
      if (this.tokens.isCookieSession()) {
        await this.post<void>('/auth/logout', {});
      } else {
        await this.post<void>('/auth/logout', { refresh_token: refreshToken });
      }
    } catch {
      // La session locale est fermée quoi qu'il arrive : l'utilisateur
      // ne doit pas rester bloqué sur une erreur réseau.
    }
  }

  me(): Promise<ServerUser> {
    return this.get('/auth/me');
  }

  /* ------------------------------------------------------------------ *
   * Administration des comptes
   * ------------------------------------------------------------------ */

  adminAccounts(): Promise<ServerUser[]> {
    return this.get('/admin/comptes');
  }

  adminCollectionSources(): Promise<ServerPlatformDataSource[]> {
    return this.get('/admin/sources');
  }

  pendingAccounts(): Promise<ServerPendingAccounts> {
    return this.get('/admin/comptes/en-attente');
  }

  validateRole(userId: string): Promise<ServerUser> {
    return this.post(`/admin/comptes/${userId}/valider-role`, {});
  }

  refuseRole(userId: string, reason: string): Promise<ServerUser> {
    return this.post(`/admin/comptes/${userId}/refuser-role`, { reason });
  }

  /**
   * Affecte (ou retire) l'encadrant direct d'un collaborateur.
   *
   * `managerId` à `null` retire l'affectation. Le serveur tranche : un
   * encadrant qui ne porte pas le rôle validé est refusé.
   */
  assignManager(userId: string, managerId: string | null): Promise<ServerUser> {
    return this.put(`/admin/comptes/${userId}/encadrant`, { manager_id: managerId });
  }

  /* ------------------------------------------------------------------ *
   * Veille technologique
   * ------------------------------------------------------------------ */

  adminVeille(): Promise<ServerVeilleEtat> {
    return this.get('/admin/veille');
  }

  adminVeillePropositions(statut?: string): Promise<ServerCatalogueProposal[]> {
    return this.get(
      statut ? `/admin/veille/propositions?statut=${encodeURIComponent(statut)}` : '/admin/veille/propositions',
    );
  }

  approveVeilleProposal(
    propositionId: string,
    input: { motif: string; competence_code?: string | null },
  ): Promise<ServerCatalogueProposal> {
    return this.post(`/admin/veille/propositions/${propositionId}/approuver`, {
      motif: input.motif,
      competence_code: input.competence_code ?? null,
    });
  }

  refuseVeilleProposal(
    propositionId: string,
    input: { motif: string },
  ): Promise<ServerCatalogueProposal> {
    return this.post(`/admin/veille/propositions/${propositionId}/refuser`, {
      motif: input.motif,
    });
  }

  requestVeilleProposalChanges(
    propositionId: string,
    input: { motif: string },
  ): Promise<ServerCatalogueProposal> {
    return this.post(`/admin/veille/propositions/${propositionId}/demander-modification`, {
      motif: input.motif,
    });
  }

  launchVeille(input: { requetes_web: string[] }): Promise<ServerVeilleDepot> {
    return this.post('/admin/veille/lancer', { requetes_web: input.requetes_web });
  }

  /* ------------------------------------------------------------------ *
   * Veille métier — le marché réel, confronté aux compétences suivies
   * ------------------------------------------------------------------ */

  /**
   * État de la veille métier : exigences établies, sources et agent.
   *
   * Elle est distincte de la veille technologique : celle-ci observe les
   * postes, celle-là consulte les registres publics.
   */
  adminVeilleMetier(): Promise<ServerVeilleMetierEtat> {
    return this.get('/admin/veille-metier');
  }

  /* ------------------------------------------------------------------ *
   * Profil et compétences
   * ------------------------------------------------------------------ */

  profile(): Promise<ServerProfile> {
    return this.get('/profil');
  }

  updateProfile(patch: Record<string, unknown>): Promise<ServerProfile> {
    return this.patch('/profil', patch);
  }

  /**
   * Transmet le CV réel au serveur.
   *
   * Le fichier est envoyé tel quel : le serveur en extrait le texte et
   * conserve l'analyse. L'interface ne devine jamais le contenu d'un CV.
   *
   * L'envoi passe par le même chemin que les autres appels authentifiés :
   * un jeton d'accès expiré est renouvelé, puis la demande est rejouée.
   * Sans cela, le dépôt du CV échouerait en 401 au bout de quelques
   * minutes d'inactivité, alors que le reste de l'espace fonctionne.
   */
  uploadCv(file: File): Promise<ServerProfile> {
    const donnees = new FormData();
    donnees.append('fichier', file, file.name);
    return this.post<ServerProfile>('/profil/cv', donnees);
  }

  /**
   * Questionnaire d'entretien et dernier entretien conservé.
   *
   * Le questionnaire vient du serveur : il décide des thèmes et des
   * relances. L'interface ne l'invente pas.
   */
  interview(): Promise<ServerInterview> {
    return this.get('/profil/entretien');
  }

  /**
   * Transmet les réponses de l'entretien.
   *
   * Le serveur les conserve et **recalcule** le diagnostic : aucun score
   * calculé dans le navigateur n'est repris tel quel.
   */
  saveInterview(payload: {
    answers: Record<string, string>;
    statuses: Record<string, string>;
    relances?: Record<string, number>;
  }): Promise<ServerInterview> {
    return this.post('/profil/entretien', payload);
  }

  /**
   * État de l'agent « lecture de document ».
   *
   * L'extraction n'est renvoyée que si l'agent a produit un contenu
   * **validé** : l'interface ne comble jamais le vide par une analyse
   * déterministe présentée comme une lecture.
   */
  agentCv(): Promise<ServerAgentCvStatus> {
    return this.get('/profil/agents/cv');
  }

  /**
   * Demande une relance contextuelle sur un thème de l'entretien.
   *
   * Le serveur reste l'autorité : il compte les relances, refuse la
   * troisième, et décide si un travail part dans la file.
   */
  requestRelance(theme: string, reponse: string): Promise<ServerInterviewRelance> {
    return this.post('/profil/entretien/relance', { theme, reponse });
  }

  /** État courant d'une relance, sans rien déclencher. */
  relance(theme: string): Promise<ServerInterviewRelance> {
    return this.get(`/profil/entretien/relance?theme=${encodeURIComponent(theme)}`);
  }

  /**
   * Demande la question contextuelle d'un thème d'entretien.
   *
   * Le serveur choisit le chemin de transfert : s'il n'est pas autorisé,
   * il ne dépose aucun travail et sert la question du questionnaire, en
   * le disant.
   */
  requestInterviewContextQuestion(theme: string): Promise<ServerInterviewQuestion> {
    return this.post('/profil/entretien/question', { theme, reponse: '' });
  }

  /** État de la question contextuelle d'un thème, sans rien déclencher. */
  interviewContextQuestion(theme: string): Promise<ServerInterviewQuestion> {
    return this.get(`/profil/entretien/question?theme=${encodeURIComponent(theme)}`);
  }

  consent(): Promise<ServerConsent> {
    return this.get('/profil/consentements');
  }

  updateConsent(patch: {
    collect?: boolean;
    share_with_supervisor?: boolean;
    ai_transfer?: boolean;
    reason?: string;
  }): Promise<ServerConsent> {
    return this.put('/profil/consentements', patch);
  }

  skills(): Promise<ServerSkillsOverview> {
    return this.get('/profil/competences');
  }

  gaps(): Promise<ServerGap[]> {
    return this.get('/profil/ecarts');
  }

  /**
   * Exigences professionnelles du marché, pour un écart du collaborateur.
   *
   * Chaque exigence porte **sa source** : l'adresse, la date de
   * publication, la date de consultation, et le modèle qui l'a formulée.
   */
  gapMarketRequirements(gapId: string): Promise<ServerMarketRequirement[]> {
    return this.get(`/profil/ecarts/${gapId}/exigences-marche`);
  }

  skillHistory(): Promise<ServerSkillHistory[]> {
    return this.get('/profil/competences/historique');
  }

  origins(): Promise<ServerOrigins> {
    return this.get('/profil/origines');
  }

  /* ------------------------------------------------------------------ *
   * Collecte
   * ------------------------------------------------------------------ */

  collectionEvents(jours = 30): Promise<ServerCollectionEvent[]> {
    return this.get(`/collecte/evenements?jours=${jours}`);
  }

  collectionRuns(): Promise<ServerCollectionRun[]> {
    return this.get('/collecte/executions');
  }

  collectionSources(): Promise<ServerDataSource[]> {
    return this.get('/collecte/sources');
  }

  /** État du collecteur ActivityWatch du collaborateur connecté. */
  collectorStatus(): Promise<ServerCollectorStatus> {
    return this.get('/collecte/collecteur');
  }

  /** Démarre la collecte ActivityWatch côté serveur. */
  startCollector(): Promise<ServerCollectorStatus> {
    return this.post('/collecte/collecteur/demarrer', {});
  }

  /** Arrête la collecte ActivityWatch côté serveur. */
  stopCollector(): Promise<ServerCollectorStatus> {
    return this.post('/collecte/collecteur/arreter', {});
  }

  /** Relève immédiatement ActivityWatch et restitue le compte rendu. */
  syncCollector(): Promise<ServerCollectorSync> {
    return this.post('/collecte/collecteur/synchroniser', {});
  }

  /**
   * Purge volontaire des données de collecte du collaborateur connecté.
   *
   * L'opération est irréversible pour les données brutes : elle est
   * confirmée dans l'interface avant d'être appelée, et le serveur en rend
   * un compte rendu détaillé.
   */
  purgeCollection(): Promise<ServerPurgeReport> {
    return this.delete('/profil/collecte');
  }

  /* ------------------------------------------------------------------ *
   * Formation
   * ------------------------------------------------------------------ */

  trainingRequests(): Promise<ServerTrainingRequest[]> {
    return this.get('/formations/demandes');
  }

  pendingTrainingRequests(): Promise<ServerTrainingRequest[]> {
    return this.get('/formations/validations');
  }

  teamTrainingRequests(): Promise<ServerTrainingRequest[]> {
    return this.get('/formations/equipe');
  }

  trainingRequest(requestId: string): Promise<ServerTrainingRequest> {
    return this.get(`/formations/demandes/${requestId}`);
  }

  trainingProgram(requestId: string): Promise<ServerProgram> {
    return this.get(`/formations/demandes/${requestId}/programme`);
  }

  /**
   * Origine du parcours : règles du serveur, ou composition par un agent.
   *
   * Le modèle ayant composé le curriculum vient du serveur : le
   * navigateur ne l'invente jamais.
   */
  trainingProgramOrigin(requestId: string): Promise<ServerProgramOrigin> {
    return this.get(`/formations/demandes/${requestId}/programme/origine`);
  }

  /**
   * Demande une recomposition du curriculum par l'agent formateur.
   *
   * L'appel au modèle se fait dans le worker : cette route ne fait
   * qu'échanger la demande et renvoyer un statut.
   */
  regenerateTrainingProgram(requestId: string): Promise<ServerCurriculumAgent> {
    return this.post(`/formations/demandes/${requestId}/programme/regenerer`, {});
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
  trainingAiContent(requestId: string): Promise<ServerContentAgent> {
    return this.get(`/formations/demandes/${requestId}/contenu-ia`);
  }

  /**
   * Demande à l'agent formateur d'écrire le contenu du parcours.
   *
   * L'appel au modèle se fait dans le worker : cette route ne fait
   * qu'échanger la demande et renvoyer l'état du travail déposé.
   */
  requestTrainingAiContent(requestId: string): Promise<ServerContentAgent> {
    return this.post(`/formations/demandes/${requestId}/contenu-ia`, {});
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
  tutorConversation(requestId: string, unitId: string): Promise<ServerTutorConversation> {
    return this.get(`/formations/demandes/${requestId}/tuteur/${encodeURIComponent(unitId)}`);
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
  ): Promise<ServerTutorConversation> {
    return this.post(
      `/formations/demandes/${requestId}/tuteur/${encodeURIComponent(unitId)}`,
      { message },
    );
  }

  trainingProgress(requestId: string): Promise<ServerTrainingProgress> {
    return this.get(`/formations/demandes/${requestId}/progression`);
  }

  createTrainingRequest(input: {
    gap_id: string;
    format: TrainingFormat;
    justification?: string;
  }): Promise<ServerTrainingRequest> {
    return this.post('/formations/demandes', input);
  }

  decideTrainingRequest(
    requestId: string,
    input: {
      decision: 'APPROVE' | 'REJECT' | 'CHANGES';
      note?: string;
      removed_unit_ids?: string[];
      adjusted_hours?: number | null;
    },
  ): Promise<ServerTrainingRequest> {
    return this.post(`/formations/demandes/${requestId}/decision`, input);
  }

  startTraining(requestId: string): Promise<ServerTrainingProgress> {
    return this.post(`/formations/demandes/${requestId}/demarrer`, {});
  }

  submitStepEvidence(
    requestId: string,
    evidence: ServerStepEvidenceIn,
  ): Promise<ServerStepEvidence> {
    return this.post(`/formations/demandes/${requestId}/preuves`, evidence);
  }

  stepEvidence(requestId: string): Promise<ServerStepEvidence[]> {
    return this.get(`/formations/demandes/${requestId}/preuves`);
  }

  /**
   * Corrige les réponses d'un deck de drills.
   *
   * Le navigateur n'envoie que les index choisis : le barème reste côté
   * serveur, qui renvoie le verdict et la maîtrise atteinte.
   */
  submitDrillAnswers(
    requestId: string,
    deckId: string,
    answers: Record<string, number[]>,
  ): Promise<ServerDrillVerdict> {
    return this.post(`/formations/demandes/${requestId}/drills/${deckId}/reponses`, { answers });
  }

  saveUnitNotes(
    requestId: string,
    unitId: string,
    notes: string,
  ): Promise<ServerTrainingProgress> {
    return this.put(`/formations/demandes/${requestId}/unites/${unitId}/notes`, { notes });
  }

  completeTrainingUnit(
    requestId: string,
    unitId: string,
  ): Promise<ServerTrainingProgress> {
    return this.post(`/formations/demandes/${requestId}/unites/${unitId}/terminer`, {});
  }

  submitCapstone(requestId: string, proof: string): Promise<ServerTrainingProgress> {
    return this.post(`/formations/demandes/${requestId}/preuve-fin`, { proof });
  }

  closeTraining(requestId: string): Promise<ServerTrainingRequest> {
    return this.post(`/formations/demandes/${requestId}/cloturer`, {});
  }

  /* ------------------------------------------------------------------ *
   * Évaluation et certification
   * ------------------------------------------------------------------ */

  evaluationsForRequest(requestId: string): Promise<ServerEvaluation[]> {
    return this.get(`/evaluations/demandes/${requestId}/epreuves`);
  }

  openEvaluation(requestId: string, method: EvaluationMethod): Promise<ServerEvaluation> {
    return this.post(`/evaluations/demandes/${requestId}/epreuves`, { method });
  }

  evaluation(evaluationId: string): Promise<ServerEvaluation> {
    return this.get(`/evaluations/epreuves/${evaluationId}`);
  }

  startEvaluation(evaluationId: string): Promise<ServerEvaluation> {
    return this.post(`/evaluations/epreuves/${evaluationId}/demarrer`, {});
  }

  saveEvaluationDraft(
    evaluationId: string,
    answers: Record<string, unknown>,
  ): Promise<ServerEvaluation> {
    return this.post(`/evaluations/epreuves/${evaluationId}/brouillon`, { answers });
  }

  submitEvaluation(
    evaluationId: string,
    answers: Record<string, unknown>,
  ): Promise<ServerEvaluationRecord> {
    return this.post(`/evaluations/epreuves/${evaluationId}/remettre`, { answers });
  }

  evaluationReport(evaluationId: string): Promise<ServerEvaluationRecord> {
    return this.get(`/evaluations/epreuves/${evaluationId}/rapport`);
  }

  evaluationOrigin(evaluationId: string): Promise<ServerEvaluationOrigin> {
    return this.get(`/evaluations/epreuves/${evaluationId}/origine`);
  }

  /**
   * Relecture qualitative des réponses libres, et son état.
   *
   * Le serveur est seul juge de cette information : l'interface ne la
   * recompose pas.
   */
  evaluationRelecture(evaluationId: string): Promise<ServerEvaluationRelecture> {
    return this.get(`/evaluations/epreuves/${evaluationId}/relecture`);
  }

  finalizeEvaluation(evaluationId: string): Promise<ServerFinalization> {
    return this.post(`/evaluations/epreuves/${evaluationId}/finaliser`, {});
  }

  /**
   * Signaux de veille technologique du collaborateur connecté.
   *
   * Le serveur est seul juge de la pertinence et de la provenance :
   * l'interface ne recompose ni l'une ni l'autre.
   */
  techSignals(): Promise<ServerTechSignal[]> {
    return this.get('/profil/signaux');
  }

  /** Transforme un signal en écart actionnable, sourcé et daté. */
  promoteTechSignal(signalId: string): Promise<ServerGap> {
    return this.post(`/profil/signaux/${signalId}/promouvoir`, {});
  }

  /** Écarte un signal : il ne produira ni écart, ni formation. */
  dismissTechSignal(signalId: string): Promise<ServerTechSignal> {
    return this.post(`/profil/signaux/${signalId}/ecarter`, {});
  }

  certificates(): Promise<ServerCertificate[]> {
    return this.get('/evaluations/certificats');
  }

  agentsOverview(): Promise<ServerAgentsOverview> {
    return this.get('/admin/agents/etat');
  }

  certificatePdf(certificateId: string): Promise<Blob> {
    return this.getBlob(`/evaluations/certificats/${certificateId}/pdf`);
  }

  verifyCertificate(serial: string): Promise<ServerCertificateVerification> {
    return this.post('/evaluations/certificats/verifier', { serial });
  }

  teamEvaluations(): Promise<ServerTeamEvaluation[]> {
    return this.get('/evaluations/equipe');
  }

  teamSkills(): Promise<ServerTeamSkill[]> {
    return this.get('/equipe/competences');
  }

  teamMembers(): Promise<ServerTeamMember[]> {
    return this.get('/equipe/membres');
  }

  remediations(): Promise<ServerRemediation[]> {
    return this.get('/evaluations/remediations');
  }

  /* ------------------------------------------------------------------ *
   * Notifications
   * ------------------------------------------------------------------ */

  notifications(): Promise<ServerNotification[]> {
    return this.get('/notifications');
  }

  unreadNotifications(): Promise<ServerNotificationSummary> {
    return this.get('/notifications/non-lues');
  }

  markNotificationRead(notificationId: string): Promise<ServerNotification> {
    return this.post(`/notifications/${notificationId}/lue`, {});
  }

  markAllNotificationsRead(): Promise<ServerNotificationSummary> {
    return this.post('/notifications/tout-lire', {});
  }

  /* ------------------------------------------------------------------ *
   * Audit et pilotage
   * ------------------------------------------------------------------ */

  auditEntries(maximum = 100): Promise<ServerAuditEntry[]> {
    return this.get(`/audit?maximum=${maximum}`);
  }

  kpis(): Promise<ServerKpi[]> {
    return this.get('/rh/kpi');
  }

  trainingNeeds(): Promise<ServerTrainingNeed[]> {
    return this.get('/rh/besoins');
  }

  rhBoucle(): Promise<ServerRhBoucle> {
    return this.get('/rh/boucle');
  }

  rhCertifications(): Promise<ServerRhCertifications> {
    return this.get('/rh/certifications');
  }

  skillTrends(mois = 6): Promise<ServerSkillTrend[]> {
    return this.get(`/rh/tendances?mois=${mois}`);
  }

  exports(): Promise<ServerExport[]> {
    return this.get('/rh/exports');
  }

  generateExport(type: string): Promise<ServerExportContent> {
    return this.post(`/rh/exports?type=${encodeURIComponent(type)}`, {});
  }

  kpiCaptures(): Promise<ServerKpiCapture[]> {
    return this.get('/rh/kpi/captures');
  }

  captureKpis(): Promise<ServerKpiCapture> {
    return this.post('/rh/kpi/captures', {});
  }

  /* ------------------------------------------------------------------ *
   * Transport
   * ------------------------------------------------------------------ */

  private get<T>(path: string): Promise<T> {
    return this.request<T>('GET', path, undefined, true);
  }

  /**
   * Télécharge un contenu binaire authentifié (PDF de certificat).
   *
   * Le corps est lu en `Blob` : un document ne se décode pas en JSON. Le
   * jeton d'accès est transmis comme pour toute requête protégée, et les
   * cookies de session suivent.
   */
  private async getBlob(path: string): Promise<Blob> {
    if (this.needsRenewalBeforeSending()) {
      const renewed = await this.renew();
      if (!renewed) {
        throw new ApiError('Votre session a expiré. Reconnectez-vous pour continuer.', 401);
      }
    }
    const url = `${this.baseUrl}${path}`;
    const token = this.tokens.accessToken();
    const headers =
      token ? { Authorization: `Bearer ${token}` } : undefined;
    try {
      return await firstValueFrom(
        this.http.get(url, {
          headers,
          withCredentials: true,
          responseType: 'blob',
        }),
      );
    } catch (error) {
      throw this.toApiError(error, true);
    }
  }

  private post<T>(path: string, body: unknown, authenticated = true): Promise<T> {
    return this.request<T>('POST', path, body, authenticated);
  }

  private put<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>('PUT', path, body, true);
  }

  private patch<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>('PATCH', path, body, true);
  }

  private delete<T>(path: string): Promise<T> {
    return this.request<T>('DELETE', path, undefined, true);
  }

  /**
   * Exécute une requête, avec renewed-once sur refus d'accès.
   *
   * `authenticated` distingue les appels publics (connexion, inscription,
   * rafraîchissement) : leur échec ne doit pas déclencher de rotation.
   */
  private async request<T>(
    method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
    path: string,
    body: unknown,
    authenticated: boolean,
    renewed = false,
  ): Promise<T> {
    if (authenticated && this.needsRenewalBeforeSending()) {
      // Aucun jeton d'accès disponible : la session a été fermée ou doit être
      // renouvelée. Interrompre ici évite un aller-retour inutile et un
      // message d'erreur technique dans la console.
      const renewedNow = await this.renew();
      if (!renewedNow) {
        throw new ApiError(
          'Votre session a expiré. Reconnectez-vous pour continuer.',
          401,
        );
      }
    }
    try {
      return await firstValueFrom(this.send<T>(method, path, body, authenticated));
    } catch (error) {
      if (authenticated && !renewed && this.isUnauthorized(error)) {
        const ok = await this.renew();
        if (ok) {
          return this.request<T>(method, path, body, authenticated, true);
        }
      }
      throw this.toApiError(error, authenticated);
    }
  }

  private send<T>(
    method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
    path: string,
    body: unknown,
    authenticated: boolean,
  ) {
    const url = `${this.baseUrl}${path}`;
    const token = this.tokens.accessToken();
    const headers =
      authenticated && token ? { Authorization: `Bearer ${token}` } : undefined;
    // Les cookies de session sont toujours envoyés : en mode `cookie`,
    // c'est le seul moyen d'authentifier la requête.
    const options = { headers, withCredentials: true };
    switch (method) {
      case 'GET':
        return this.http.get<T>(url, options);
      case 'POST':
        return this.http.post<T>(url, body ?? {}, options);
      case 'PUT':
        return this.http.put<T>(url, body ?? {}, options);
      case 'PATCH':
        return this.http.patch<T>(url, body ?? {}, options);
      case 'DELETE':
        return this.http.delete<T>(url, options);
    }
  }

  /**
   * Faut-il renouveler la session avant d'envoyer la requête ?
   *
   * En mode `bearer`, c'est simple : sans jeton d'accès, la requête serait
   * refusée. En mode `cookie`, le navigateur possède peut-être encore un
   * cookie valide — et un rechargement de page l'a peut-être conservé. La
   * requête part donc, et c'est son refus éventuel qui déclenchera le
   * renouvellement.
   */
  private needsRenewalBeforeSending(): boolean {
    if (this.tokens.isCookieSession()) {
      return false;
    }
    return !this.tokens.accessToken();
  }

  /**
   * Échange le jeton de rafraîchissement contre un nouveau couple.
   *
   * L'ancien jeton est révoqué par le serveur au moment de l'échange :
   * une seule rotation à la fois est partagée par les requêtes concurrentes.
   *
   * En mode `cookie`, il n'y a rien à fournir : le serveur lit le cookie
   * `httpOnly` et en pose un nouveau.
   */
  private renew(): Promise<boolean> {
    if (this.refreshing) {
      return this.refreshing;
    }
    const cookieSession = this.tokens.isCookieSession();
    const refreshToken = this.tokens.refreshToken();
    if (!cookieSession && !refreshToken) {
      return Promise.resolve(false);
    }
    this.refreshing = this.refresh(refreshToken ?? '')
      .then((pair) => {
        this.tokens.save(pair);
        return true;
      })
      .catch(() => {
        this.tokens.clear();
        return false;
      })
      .finally(() => {
        this.refreshing = null;
      });
    return this.refreshing;
  }

  private isUnauthorized(error: unknown): boolean {
    return error instanceof HttpErrorResponse && error.status === 401;
  }

  /**
   * Convertit une erreur HTTP en message affichable.
   *
   * Le serveur renvoie des messages en français dans `detail` : ils sont
   * repris tels quels. Les cas techniques (réseau coupé, réponse illisible)
   * reçoivent une formulation neutre.
   *
   * Un refus d'accès ne dit pas la même chose selon le moment : à la
   * connexion, il signale des identifiants erronés ; sur une route
   * authentifiée, il signale une session close.
   */
  private toApiError(error: unknown, authenticated: boolean): ApiError {
    if (error instanceof ApiError) {
      return error;
    }
    if (error instanceof HttpErrorResponse) {
      const detail = this.detailOf(error.error);
      return new ApiError(this.messageFor(error.status, detail, authenticated), error.status, {
        cause: error,
      });
    }
    return new ApiError(
      'La communication avec le service a échoué. Réessayez dans un instant.',
      0,
      { cause: error },
    );
  }

  private detailOf(body: unknown): string {
    if (typeof body === 'string' && body.trim()) {
      return body.trim();
    }
    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail?: unknown }).detail;
      if (typeof detail === 'string') {
        return detail.trim();
      }
    }
    return '';
  }

  private messageFor(status: number, detail: string, authenticated = true): string {
    switch (status) {
      case 0:
        return 'Le service est injoignable. Vérifiez votre connexion puis réessayez.';
      case 401:
        if (!authenticated) {
          // Connexion ou inscription : le serveur a dit ce qui cloche.
          return detail || 'Connexion impossible : vérifiez votre adresse et votre mot de passe.';
        }
        return 'Votre session a expiré. Reconnectez-vous pour continuer.';
      case 403:
        return detail || 'Accès refusé pour votre rôle.';
      case 404:
        return detail || 'Cette ressource n’existe plus.';
      case 409:
        return detail || 'Cette action n’est pas possible dans l’état actuel.';
      case 422:
        return detail || 'Les informations fournies sont incomplètes ou invalides.';
      default:
        return detail || 'Le service n’a pas pu traiter la demande. Réessayez dans un instant.';
    }
  }
}
