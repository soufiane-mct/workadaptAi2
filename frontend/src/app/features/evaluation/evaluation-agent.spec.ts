import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { signal } from '@angular/core';
import { vi } from 'vitest';
import {
  Certificate,
  EvaluationRecord,
  EvaluationReport,
} from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { CertificateDetail } from '../employee/certificate-detail';
import { EvaluationWorkspace } from './evaluation-workspace';

/**
 * Épreuve composée par un agent — origine, attente et corrigés.
 *
 * L'agent compose le **contenu libre** de l'épreuve : les mises en
 * situation et les corrigés des questions ouvertes. Le barème et la
 * correction restent ceux du serveur.
 *
 * Ces tests prouvent trois choses :
 *
 * 1. **l'origine est une donnée du serveur** — le badge n'apparaît que
 *    pour une épreuve composée par un agent, et il nomme le modèle
 *    réellement utilisé ;
 * 2. **l'attente est visible** — une épreuve en préparation n'est jamais
 *    présentée comme prête ;
 * 3. **le corrigé est un retour pédagogique** — il n'apparaît qu'après la
 *    correction, dans le rapport.
 */
describe('Épreuve composée par un agent — origine, attente et corrigés', () => {
  let fixture: ComponentFixture<EvaluationWorkspace>;

  const base: EvaluationRecord = {
    id: 'eval-agent',
    requestId: 'request-agent',
    trainingId: 'training-agent',
    employeeId: 'emp-0001',
    employeeName: 'Camille Martin',
    method: 'KNOWLEDGE_TEST',
    status: 'PRETE',
    document: {
      method: 'KNOWLEDGE_TEST',
      title: 'Test de connaissances',
      instructions: [],
      durationMinutes: 30,
      sections: [],
    },
    answers: {},
    corrections: [],
    score: 0,
    decision: 'REVUE_HUMAINE',
    attempt: 1,
    generatedAt: '2026-01-01T00:00:00.000Z',
    origin: 'DETERMINISTE',
  };

  function record(overrides: Partial<EvaluationRecord> = {}): EvaluationRecord {
    return { ...base, ...overrides };
  }

  function report(overrides: Partial<EvaluationReport> = {}): EvaluationReport {
    return {
      id: 'report-agent',
      evaluationId: base.id,
      requestId: base.requestId,
      method: 'KNOWLEDGE_TEST',
      score: 82,
      passScore: 75,
      decision: 'REUSSI',
      criteria: [],
      strengths: [],
      gaps: [],
      feedback: [],
      levelBefore: 40,
      levelAfter: 70,
      recommendations: [],
      corriges: [],
      at: '2026-01-01T00:05:00.000Z',
      attempt: 1,
      ...overrides,
    };
  }

  function render(
    epreuve: EvaluationRecord,
    resultat: EvaluationReport | undefined,
    origine: {
      origin: 'DETERMINISTE' | 'AGENT';
      model: string | null;
      label: string;
      agentStatus: string;
      agentMessage: string;
    },
  ): void {
    const fakeData = {
      myRequestById: vi.fn().mockReturnValue(undefined),
      myProgramFor: vi.fn().mockReturnValue(undefined),
      myEvaluationFor: vi.fn().mockReturnValue(epreuve),
      myReportFor: vi.fn().mockReturnValue(resultat),
      evaluationDraft: vi.fn().mockReturnValue({}),
      myCertificateFor: vi.fn().mockReturnValue(undefined),
      evaluationAttempts: vi.fn().mockReturnValue(1),
      canEvaluate: vi.fn().mockReturnValue({ allowed: true, reason: '' }),
      evaluationOrigin: vi.fn().mockResolvedValue(origine),
      refreshEvaluation: vi.fn().mockResolvedValue(undefined),
      loading: signal(false),
    };

    TestBed.configureTestingModule({
      imports: [EvaluationWorkspace],
      providers: [provideRouter([]), { provide: DataService, useValue: fakeData }],
    });

    fixture = TestBed.createComponent(EvaluationWorkspace);
    fixture.componentRef.setInput('requestId', base.requestId);
    fixture.detectChanges();
  }

  /**
   * Rendu, puis attente de la lecture de l'origine.
   *
   * L'origine est lue sur le serveur : le badge qui nomme le modèle ne
   * peut pas s'afficher avant la réponse. Le test attend donc la
   * stabilisation, comme le ferait un vrai navigateur.
   */
  async function renderEtAttendre(
    epreuve: EvaluationRecord,
    resultat: EvaluationReport | undefined,
    origine: {
      origin: 'DETERMINISTE' | 'AGENT';
      model: string | null;
      label: string;
      agentStatus: string;
      agentMessage: string;
    },
  ): Promise<void> {
    render(epreuve, resultat, origine);
    await fixture.whenStable();
    fixture.detectChanges();
  }

  function text(): string {
    return (fixture.nativeElement as HTMLElement).textContent ?? '';
  }

  const origineDeterministe = {
    origin: 'DETERMINISTE' as const,
    model: null,
    label: 'Épreuve construite par les règles du serveur',
    agentStatus: 'NON_DEMANDE',
    agentMessage: 'Aucune composition n’a été demandée à l’agent.',
  };

  const origineAgent = {
    origin: 'AGENT' as const,
    model: 'openai/gpt-oss-20b',
    label: 'Épreuve composée par le modèle openai/gpt-oss-20b',
    agentStatus: 'PRET',
    agentMessage: 'Épreuve composée : chaque question ouverte porte sa situation.',
  };

  it('n’affiche aucun badge d’origine pour une épreuve des règles du serveur', () => {
    render(record({ origin: 'DETERMINISTE' }), undefined, origineDeterministe);

    expect(text()).not.toContain('Composé par');
  });

  it('affiche le badge d’origine et nomme le modèle réellement utilisé', async () => {
    await renderEtAttendre(record({ origin: 'AGENT' }), undefined, origineAgent);

    expect(text()).toContain('Composé par le modèle openai/gpt-oss-20b');
    // Le barème reste au serveur : le badge le dit.
    expect(text()).toContain('barème conservé par le serveur');
  });

  it('présente une épreuve en préparation comme en préparation, jamais comme prête', () => {
    render(record({ status: 'GENERATION', origin: 'DETERMINISTE' }), undefined, origineDeterministe);

    expect(text()).toContain('Épreuve en préparation');
    expect(text()).toContain('Composition en cours');
    expect(text()).not.toContain('Commencer l’épreuve');
  });

  it('publie les corrigés dans le rapport, après la correction', () => {
    render(
      record({ status: 'CORRIGEE', origin: 'AGENT' }),
      report({
        corriges: [
          {
            id: 'sections.0.questions.2',
            label: 'Expliquez la reprise après incident',
            reponseAttendue: 'La réponse distingue les faits, le mécanisme et la décision.',
            justification: 'Une réponse maîtrisée s’appuie sur des faits vérifiables.',
          },
        ],
      }),
      origineAgent,
    );

    expect(text()).toContain('Corrigés des questions ouvertes');
    expect(text()).toContain('La réponse distingue les faits');
    expect(text()).toContain('Une réponse maîtrisée s’appuie sur des faits vérifiables');
  });

  it('ne publie aucun corrigé quand l’épreuve n’en comporte pas', () => {
    render(record({ status: 'CORRIGEE' }), report(), origineDeterministe);

    expect(text()).not.toContain('Corrigés des questions ouvertes');
  });
});

describe('Dossier de certification — ce que l’agent rédige', () => {
  let fixture: ComponentFixture<CertificateDetail>;

  const base: Certificate = {
    id: 'certificat-1',
    requestId: 'request-1',
    trainingId: 'request-1',
    evaluationId: 'eval-1',
    employeeId: 'emp-0001',
    employeeName: 'Camille Martin',
    formationTitle: 'Docker appliqué',
    skillLabel: 'Docker',
    method: 'KNOWLEDGE_TEST',
    score: 88,
    levelBefore: 30,
    levelAfter: 70,
    criteriaValidated: ['Maîtrise des commandes de base'],
    issuedAt: '2026-01-02T00:00:00.000Z',
    format: 'PRACTICAL',
  };

  function render(certificat: Certificate): void {
    const fakeData = {
      myCertificateById: vi.fn().mockReturnValue(certificat),
      myRequestById: vi.fn().mockReturnValue(undefined),
    };

    TestBed.configureTestingModule({
      imports: [CertificateDetail],
      providers: [provideRouter([]), { provide: DataService, useValue: fakeData }],
    });

    fixture = TestBed.createComponent(CertificateDetail);
    fixture.componentRef.setInput('id', certificat.id);
    fixture.detectChanges();
  }

  function text(): string {
    return (fixture.nativeElement as HTMLElement).textContent ?? '';
  }

  it('affiche le dossier rédigé, avec son périmètre, ses preuves et ses limites', () => {
    render({
      ...base,
      dossier: {
        resume: 'Le collaborateur a démontré une maîtrise opérationnelle des gestes du poste.',
        perimetre: 'Docker appliqué, évalué par test de connaissances.',
        niveau: 'Niveau 70 sur 100.',
        preuves: [
          {
            preuve: 'p1',
            portee: 'La preuve atteste la maîtrise des commandes de base.',
          },
        ],
        limites: ['Le certificat ne couvre pas les environnements de production.'],
        origin: 'AGENT',
        modele: 'openai/gpt-oss-20b',
      },
    });

    expect(text()).toContain('Dossier de certification');
    expect(text()).toContain('maîtrise opérationnelle des gestes du poste');
    expect(text()).toContain('La preuve atteste la maîtrise des commandes de base.');
    expect(text()).toContain('ne couvre pas les environnements de production');
    expect(text()).toContain('modèle openai/gpt-oss-20b');
    // Le dossier ne délivre rien : c'est dit.
    expect(text()).toContain('La délivrance reste une décision du serveur');
  });

  it('reste valable sans dossier : l’absence est dite, jamais masquée', () => {
    render(base);

    expect(text()).toContain('Dossier de certification');
    expect(text()).toContain('Aucun dossier rédigé n’accompagne ce certificat');
    expect(text()).toContain('Le certificat reste valable');
  });
});
