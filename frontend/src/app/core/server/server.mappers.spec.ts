import {
  ServerCertificate,
  ServerCollectionEvent,
  ServerEvaluationRecord,
  ServerGap,
  ServerKpi,
  ServerNotification,
  ServerProfile,
  ServerSkill,
  ServerSkillHistory,
  ServerTrainingRequest,
  ServerUser,
} from './server.contract';
import {
  initialsDe,
  toCertificate,
  toCollectionEvent,
  toGap,
  toHistoryEntry,
  toKpi,
  toNotification,
  toPendingAccounts,
  toProfile,
  toReport,
  toSkill,
  toTrainingRequest,
  toUser,
} from './server.mappers';

/**
 * Conversion des charges utiles du serveur.
 *
 * Le serveur parle `snake_case`, l'interface parle `camelCase`. Ces tests
 * verrouillent la conversion : une valeur perdue ou mal nommée se
 * traduirait par un écran vide ou une donnée inventée.
 */
describe('Conversion des charges utiles serveur', () => {
  it('convertit le compte et son rôle', () => {
    const dto: ServerUser = {
      id: 'usr-1',
      email: 'nora.martin@exemple.fr',
      full_name: 'Nora Martin',
      role: 'MANAGER',
      employee_id: 'emp-1',
      department: 'Opérations',
      job_title: 'Responsable de mission',
      role_source: 'SELF_REGISTRATION',
      role_validated: false,
      manager_id: null,
      is_active: true,
      role_rejection_reason: null,
    };

    const user = toUser(dto);

    expect(user.name).toBe('Nora Martin');
    expect(user.initials).toBe('NM');
    expect(user.role).toBe('MANAGER');
    expect(user.employeeId).toBe('emp-1');
    expect(user.department).toBe('Opérations');
  });

  it('porte l’encadrant direct décidé par le serveur', () => {
    const dto = { ...compteDeBase(), manager_id: 'usr-encadrant' };

    expect(toUser(dto).managerId).toBe('usr-encadrant');
    // Sans encadrant affecté, le compte n'appartient à aucune équipe.
    expect(toUser({ ...dto, manager_id: null }).managerId).toBeUndefined();
  });

  it('retombe sur le rôle le plus prudent si le serveur en envoie un inconnu', () => {
    const dto = { ...compteDeBase(), role: 'INCONNU' as never };
    expect(toUser(dto).role).toBe('EMPLOYEE');
  });

  it('conserve l’état de validation et l’origine du rôle', () => {
    const en_attente = toUser({ ...compteDeBase(), role_source: 'SELF', role_validated: false });
    const valide = toUser({ ...compteDeBase(), role_source: 'ADMIN', role_validated: true });

    expect(en_attente.roleValidated).toBe(false);
    expect(en_attente.roleSource).toBe('SELF');
    expect(valide.roleValidated).toBe(true);
    expect(valide.roleSource).toBe('ADMIN');
  });

  it('conserve l’état d’activation et le motif du refus', () => {
    const en_attente = toUser({ ...compteDeBase(), role_validated: false });
    const refuse = toUser({
      ...compteDeBase(),
      role_validated: false,
      is_active: false,
      role_rejection_reason: 'Le service demandé n’existe pas dans cette équipe.',
    });
    const valide = toUser({ ...compteDeBase(), role_validated: true, role_source: 'ADMIN' });

    expect(en_attente.isActive).toBe(true);
    expect(en_attente.roleRejectionReason).toBeUndefined();
    expect(refuse.isActive).toBe(false);
    expect(refuse.roleRejectionReason).toBe(
      'Le service demandé n’existe pas dans cette équipe.',
    );
    expect(valide.isActive).toBe(true);
    expect(valide.roleRejectionReason).toBeUndefined();
  });

  it('retombe sur la plateforme si le serveur en envoie une origine inconnue', () => {
    const dto = { ...compteDeBase(), role_source: 'INCONNU' as never };
    expect(toUser(dto).roleSource).toBe('DEMO');
  });

  it('conserve l’effectif de la file d’attente établi par le serveur', () => {
    const file = toPendingAccounts({ total: 2, accounts: [compteDeBase(), compteDeBase()] });

    expect(file.total).toBe(2);
    expect(file.accounts).toHaveLength(2);
    expect(file.accounts[0].roleValidated).toBe(false);
  });

  it('conserve les trois consentements distincts', () => {
    const dto: ServerProfile = profilDeBase();
    const profil = toProfile(dto, {
      employee_id: 'emp-1',
      collect: true,
      share_with_supervisor: false,
      ai_transfer: true,
    });

    expect(profil.consent.collect).toBe(true);
    expect(profil.consent.shareWithSupervisor).toBe(false);
    // Le transfert vers le fournisseur IA est un consentement à part
    // entière : il ne se déduit ni de la collecte ni du partage.
    expect(profil.consent.aiTransfer).toBe(true);
    expect(profil.firstName).toBe('Nora');
    expect(profil.tools).toEqual(['TypeScript']);
  });

  it('convertit une compétence et un écart sans en perdre les champs', () => {
    const skill: ServerSkill = {
      code: 'TS',
      label: 'TypeScript',
      category: 'DEV',
      level: 62,
      target: 85,
      confidence: 0.8,
      trend: 4,
      source: 'OBSERVED',
      evaluated: true,
      last_assessed_at: '2026-11-03T10:00:00Z',
    };
    expect(toSkill(skill, 'emp-1').level).toBe(62);
    expect(toSkill(skill, 'emp-1').source).toBe('OBSERVED');

    const gap: ServerGap = {
      id: 'gap-1',
      skill_code: 'TS',
      skill_label: 'TypeScript',
      current_level: 62,
      target_level: 85,
      gap: 23,
      basis: 'VERIFIED',
      evaluated: true,
      priority: 'HIGH',
      priority_updated_at: '2026-11-03T10:00:00Z',
      confidence: 0.8,
      inference: 'Écart déduit d’une observation.',
      inference_origin: 'DETERMINISTE',
      sources: ['OBSERVED'],
      recommended_formats: ['PRACTICAL', 'FORMAT_INCONNU'],
      observed_facts: [],
      status: 'NOUVEAU',
      detected_at: '2026-11-03T10:00:00Z',
    };
    const converti = toGap(gap, 'emp-1');

    expect(converti.gap).toBe(23);
    expect(converti.priority).toBe('HIGH');
    // La date du recalcul de priorité vient du serveur : elle n'est pas
    // recalculée dans le navigateur.
    expect(converti.priorityUpdatedAt).toBe('2026-11-03T10:00:00Z');
    // Un format inconnu ne doit jamais atteindre l'écran.
    expect(converti.recommendedFormats).toEqual(['PRACTICAL']);
  });

  it('présente une compétence non évaluée sans niveau ni déficit', () => {
    const skill: ServerSkill = {
      code: 'DOCKER',
      label: 'Docker',
      category: 'Infrastructure',
      level: null,
      target: 80,
      confidence: 0,
      trend: 0,
      source: 'EXPOSITION',
      evaluated: false,
      last_assessed_at: null,
    };
    const converti = toSkill(skill, 'emp-1');

    expect(converti.level).toBeNull();
    expect(converti.source).toBe('EXPOSITION');

    const gap: ServerGap = {
      id: 'gap-2',
      skill_code: 'DOCKER',
      skill_label: 'Docker',
      current_level: 0,
      target_level: 80,
      gap: 0,
      basis: 'EXPOSITION',
      evaluated: false,
      priority: 'LOW',
      priority_updated_at: '2026-11-03T10:00:00Z',
      confidence: 0,
      inference: 'Activité observée : le niveau n’est pas évalué.',
      inference_origin: 'DETERMINISTE',
      sources: ['COLLECTOR'],
      recommended_formats: [],
      observed_facts: [],
      status: 'NOUVEAU',
      detected_at: '2026-11-03T10:00:00Z',
    };
    const ecart = toGap(gap, 'emp-1');

    expect(ecart.basis).toBe('EXPOSITION');
    expect(ecart.evaluated).toBe(false);
    expect(ecart.gap).toBe(0);
  });

  it('ne déduit jamais « évalué » de la base de l’écart', () => {
    // Un écart créé par une déclaration est `VERIFIED` — ce n'est pas une
    // simple exposition — mais son niveau n'a jamais été vérifié par une
    // épreuve. Le serveur tranche, le navigateur ne redérive rien.
    const gap: ServerGap = {
      id: 'gap-4',
      skill_code: 'DOCKER',
      skill_label: 'Docker',
      current_level: 30,
      target_level: 80,
      gap: 50,
      basis: 'VERIFIED',
      evaluated: false,
      priority: 'HIGH',
      priority_updated_at: '2026-11-03T10:00:00Z',
      confidence: 0.5,
      inference: 'Analyse déterministe (aucune inférence automatique) : compétence déclarée.',
      inference_origin: 'DETERMINISTE',
      sources: ['DECLARED'],
      recommended_formats: [],
      observed_facts: [],
      status: 'NOUVEAU',
      detected_at: '2026-11-03T10:00:00Z',
    };

    const ecart = toGap(gap, 'emp-1');

    expect(ecart.basis).toBe('VERIFIED');
    expect(ecart.evaluated).toBe(false);
  });

  it('expose les faits observés venus du serveur, sans les recalculer', () => {
    const gap: ServerGap = {
      id: 'gap-3',
      skill_code: 'ANGULAR',
      skill_label: 'Angular',
      current_level: 0,
      target_level: 70,
      gap: 0,
      basis: 'EXPOSITION',
      evaluated: false,
      priority: 'LOW',
      priority_updated_at: '2026-11-03T23:05:02Z',
      confidence: 0,
      inference: '1 activité(s) observée(s) sur Angular : le niveau reste « non évalué ».',
      inference_origin: 'DETERMINISTE',
      sources: ['COLLECTOR'],
      recommended_formats: [],
      observed_facts: [
        {
          id: 'fait-1',
          at: '2026-11-03T23:05:02Z',
          source: 'COLLECTOR',
          label: 'Exposition observée — Angular',
          verified: false,
          confidence: 0,
        },
        {
          id: 'fait-2',
          at: '2026-11-04T09:12:00Z',
          source: 'SOURCE_INCONNUE',
          label: 'Preuve vérifiée',
          verified: true,
          confidence: 0.95,
        },
      ],
      status: 'NOUVEAU',
      detected_at: '2026-11-03T23:05:02Z',
    };

    const ecart = toGap(gap, 'emp-1');

    // Les faits viennent du serveur : l'interface ne les invente pas.
    expect(ecart.observedFacts).toHaveLength(2);
    expect(ecart.observedFacts[0].statement).toBe('Exposition observée — Angular');
    expect(ecart.observedFacts[0].observed).toBe(true);
    expect(ecart.observedFacts[0].verified).toBe(false);
    // Une source inconnue retombe sur la plus prudente, jamais sur une invention.
    expect(ecart.observedFacts[1].source).toBe('COLLECTOR');
    expect(ecart.observedFacts[1].verified).toBe(true);
  });

  it('expose l’origine de l’inférence, le modèle et les faits cités', () => {
    const gap: ServerGap = {
      id: 'gap-5',
      skill_code: 'DOCKER',
      skill_label: 'Docker',
      current_level: 30,
      target_level: 80,
      gap: 50,
      basis: 'VERIFIED',
      evaluated: false,
      priority: 'HIGH',
      priority_updated_at: '2026-12-12T08:00:00Z',
      confidence: 0.5,
      inference: 'Une inférence rédigée par l’agent analyste.',
      inference_origin: 'AGENT',
      inference_model: 'openai/gpt-oss-20b',
      inference_at: '2026-12-12T08:00:00Z',
      inference_sources: [{ id: 'fait-1', portee: 'Ce fait appuie l’inférence.' }],
      inference_divergence: {
        nature: 'declaration_sans_observation',
        texte: 'La compétence est déclarée, mais aucune activité ne correspond.',
      },
      sources: ['DECLARED'],
      recommended_formats: [],
      observed_facts: [],
      status: 'NOUVEAU',
      detected_at: '2026-12-12T08:00:00Z',
    };

    const ecart = toGap(gap, 'emp-1');

    // L'origine vient du serveur : le navigateur ne la devine pas.
    expect(ecart.inferenceOrigin).toBe('AGENT');
    expect(ecart.inferenceModel).toBe('openai/gpt-oss-20b');
    expect(ecart.inferenceAt).toBe('2026-12-12T08:00:00Z');
    expect(ecart.inferenceSources?.[0].id).toBe('fait-1');
    expect(ecart.inferenceDivergence?.nature).toBe('declaration_sans_observation');
  });

  it('retombe sur la règle du serveur quand l’origine est inconnue', () => {
    const gap: ServerGap = {
      id: 'gap-6',
      skill_code: 'DOCKER',
      skill_label: 'Docker',
      current_level: 30,
      target_level: 80,
      gap: 50,
      basis: 'VERIFIED',
      evaluated: false,
      priority: 'HIGH',
      priority_updated_at: '2026-12-12T08:00:00Z',
      confidence: 0.5,
      inference: 'Une inférence affichée.',
      inference_origin: 'ORIGINE_INCONNUE',
      sources: ['DECLARED'],
      recommended_formats: [],
      observed_facts: [],
      status: 'NOUVEAU',
      detected_at: '2026-12-12T08:00:00Z',
    };

    const ecart = toGap(gap, 'emp-1');

    // Mieux vaut afficher une règle du serveur que présenter une règle
    // comme une production d'agent.
    expect(ecart.inferenceOrigin).toBe('DETERMINISTE');
    expect(ecart.inferenceSources).toEqual([]);
    expect(ecart.inferenceDivergence).toBeNull();
  });

  it('convertit une demande de formation avec les champs exposés par l’interface', () => {
    const dto: ServerTrainingRequest = demandeDeBase();
    const demande = toTrainingRequest(dto);

    expect(demande.employeeName).toBe('Nora Martin');
    expect(demande.subject).toBe('TypeScript');
    expect(demande.levelFrom).toBe(45);
    expect(demande.levelTo).toBe(80);
    expect(demande.format).toBe('PRACTICAL');
    expect(demande.status).toBe('PENDING');
  });

  it('convertit le rapport d’évaluation avec le seuil du serveur', () => {
    const dto: ServerEvaluationRecord = {
      id: 'rec-1',
      evaluation_id: 'ev-1',
      request_id: 'req-1',
      score: 84,
      passed: true,
      pass_score: 75,
      decision: 'REUSSITE',
      blocking_failures: [],
      criterion_results: [],
      report: {
        id: 'rap-1',
        evaluationId: 'ev-1',
        requestId: 'req-1',
        method: 'KNOWLEDGE_TEST',
        criteria: [],
        strengths: [],
        gaps: [],
        feedback: [],
        levelBefore: 62,
        levelAfter: 70,
        recommendations: [],
        at: '2026-11-03T10:00:00Z',
        attempt: 1,
      },
      corrected_at: '2026-11-03T10:00:00Z',
    };

    const rapport = toReport(dto);

    expect(rapport.score).toBe(84);
    expect(rapport.passScore).toBe(75);
    expect(rapport.levelBefore).toBe(62);
    expect(rapport.levelAfter).toBe(70);
    expect(rapport.attempt).toBe(1);
  });

  it('convertit un certificat en conservant le score et les niveaux', () => {
    const dto: ServerCertificate = {
      id: 'cert-1',
      serial: 'WA-2026-000001',
      request_id: 'req-1',
      evaluation_id: 'ev-1',
      employee_id: 'emp-1',
      formation_title: 'TypeScript',
      skill_label: 'TypeScript',
      method: 'KNOWLEDGE_TEST',
      format: 'PRACTICAL',
      score: 100,
      level_before: 45,
      level_after: 80,
      criteria: ['Critère vérifié'],
      dossier: {},
      issued_at: '2026-11-03T10:00:00Z',
    };

    const certificat = toCertificate(dto, 'Nora Martin');

    expect(certificat.employeeName).toBe('Nora Martin');
    expect(certificat.score).toBe(100);
    expect(certificat.criteriaValidated).toEqual(['Critère vérifié']);
  });

  it('convertit une notification et son état de lecture', () => {
    const dto: ServerNotification = {
      id: 'not-1',
      employee_id: null,
      type: 'TRAINING_APPROVED',
      title: 'Parcours approuvé',
      message: 'Votre parcours est validé.',
      link: '/app/formations/req-1',
      audience: ['MANAGER', 'ADMIN'],
      read_at: null,
      created_at: '2026-11-03T10:00:00Z',
    };

    const notification = toNotification(dto);

    expect(notification.read).toBe(false);
    expect(notification.audience).toEqual(['MANAGER', 'ADMIN']);
  });

  it('convertit un indicateur en conservant sa définition', () => {
    const dto: ServerKpi = {
      code: 'SKILL_PRECISION',
      label: 'Précision des compétences',
      definition: 'Compétences adossées à une preuve vérifiée ÷ compétences suivies.',
      target: 80,
      current: 67,
      unit: 'PERCENT',
      direction: 'UP',
    };

    const kpi = toKpi(dto);

    expect(kpi.current).toBe(67);
    expect(kpi.target).toBe(80);
    expect(kpi.definition).toContain('preuve vérifiée');
  });

  it('convertit l’historique des niveaux', () => {
    const dto: ServerSkillHistory = {
      id: 'hist-1',
      at: '2026-11-03T10:00:00Z',
      skill_code: 'TS',
      skill_label: 'TypeScript',
      previous_level: 45,
      new_level: 62,
      cause: 'EVALUATION',
      confidence: 0.9,
    };

    const entree = toHistoryEntry('emp-1', dto);

    expect(entree.skillCode).toBe('TS');
    expect(entree.previousLevel).toBe(45);
    expect(entree.newLevel).toBe(62);
    expect(entree.cause).toBe('EVALUATION');
  });

  it('convertit un événement de collecte sans perte', () => {
    const dto: ServerCollectionEvent = {
      id: 'evt-1',
      at: '2026-11-03T10:00:00Z',
      source: 'COLLECTOR',
      type: 'SKILL_ACTIVITY',
      label: 'Révision de code',
      detail: 'Deux fichiers modifiés.',
      skill_codes: ['TS'],
      observed: true,
      confidence: 0.9,
      proof: 'Journal du collecteur.',
    };

    const evenement = toCollectionEvent(dto, 'emp-1');

    expect(evenement.skillCodes).toEqual(['TS']);
    expect(evenement.observed).toBe(true);
    expect(evenement.source).toBe('COLLECTOR');
  });

  it('déduit des initiales lisibles', () => {
    expect(initialsDe('Nora Martin')).toBe('NM');
    expect(initialsDe('Nora')).toBe('NO');
    expect(initialsDe('  ')).toBe('?');
  });
});

/* -------------------------------------------------------------------------- */
/* Fixtures                                                                    */
/* -------------------------------------------------------------------------- */

function compteDeBase(): ServerUser {
  return {
    id: 'usr-1',
    email: 'nora.martin@exemple.fr',
    full_name: 'Nora Martin',
    role: 'EMPLOYEE',
    employee_id: 'emp-1',
    department: 'Opérations',
    job_title: 'Analyste',
    role_source: 'SELF_REGISTRATION',
    role_validated: false,
    manager_id: null,
    is_active: true,
    role_rejection_reason: null,
  };
}

function profilDeBase(): ServerProfile {
  return {
    employee_id: 'emp-1',
    first_name: 'Nora',
    last_name: 'Martin',
    email: 'nora.martin@exemple.fr',
    department: 'Opérations',
    job_title: 'Analyste',
    domain: 'DEV',
    tools: ['TypeScript'],
    goals: 'Maîtriser le typage advanced.',
    cv: null,
    past_trainings: [],
    preferences: { formats: ['PRACTICAL'], seniority: 'CONFIRMED' },
    onboarding_completed_at: '2026-11-03T10:00:00Z',
  };
}

function demandeDeBase(): ServerTrainingRequest {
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
    justification: 'Écart observé pendant la collecte.',
    estimated_hours: 15,
    supervisor_note: null,
    modifications: [],
    requested_at: '2026-11-03T10:00:00Z',
    decided_at: null,
    started_at: null,
    completed_at: null,
    program_id: 'prog-1',
    progress_percent: 0,
    units_done: 0,
    units_total: 0,
    minutes_spent: 0,
    evaluation_score: null,
    evaluation_passed: null,
  };
}
