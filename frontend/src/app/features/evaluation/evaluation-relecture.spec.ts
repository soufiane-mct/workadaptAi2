import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import {
  EvaluationRecord,
  EvaluationRelecture,
  EvaluationReport,
} from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { EvaluationWorkspace } from './evaluation-workspace';

/**
 * Évaluation — lecture qualitative des réponses libres.
 *
 * La lecture est un **retour** : elle explique ce que la réponse démontre.
 * Elle ne modifie ni la note, ni le seuil, ni la décision, qui restent ceux
 * du serveur. L'interface ne présente jamais une lecture absente comme une
 * analyse, et elle ne présente jamais les commentaires du serveur comme
 * s'ils venaient d'un modèle.
 */
describe('Évaluation — lecture des réponses libres', () => {
  let fixture: ComponentFixture<EvaluationWorkspace>;

  const record: EvaluationRecord = {
    id: 'eval-relecture',
    requestId: 'request-relecture',
    trainingId: 'training-relecture',
    employeeId: 'emp-0001',
    employeeName: 'Camille Martin',
    method: 'CASE_ANALYSIS',
    status: 'CORRIGEE',
    document: {
      method: 'CASE_ANALYSIS',
      title: 'Analyse de cas',
      instructions: [],
      durationMinutes: 90,
      caseFile: {
        context: 'Contexte du dossier.',
        role: 'Référent.',
        symptoms: ['Latence constatée.'],
        data: [],
        constraints: [],
      },
      questions: [],
    },
    answers: {},
    corrections: [],
    score: 82,
    decision: 'REUSSI',
    attempt: 1,
    generatedAt: '2026-01-01T00:00:00.000Z',
    origin: 'DETERMINISTE',
  };

  function report(): EvaluationReport {
    return {
      id: 'report-relecture',
      evaluationId: record.id,
      requestId: record.requestId,
      method: record.method,
      score: 82,
      passScore: 75,
      decision: 'REUSSI',
      criteria: [],
      strengths: [],
      gaps: [],
      feedback: [{ notion: 'Diagnostic', detail: ' raisonnement structuré.', advice: 'À consolider.' }],
      levelBefore: 40,
      levelAfter: 70,
      recommendations: [],
      at: '2026-01-01T00:05:00.000Z',
      attempt: 1,
    };
  }

  const LECTURE: EvaluationRelecture = {
    status: 'PRET',
    message: 'Relecture disponible : la note reste celle du serveur.',
    codeErreur: null,
    origin: 'AGENT',
    model: 'openai/gpt-oss-120b',
    generatedAt: '2026-01-01T00:06:00.000Z',
    items: [
      {
        item: 'ca-q1',
        verdict: 'PARTIEL',
        resume: 'La réponse distingue les faits observés des hypothèses, mais sans les étayer.',
        pointsForts: ['Les faits et les hypothèses sont distingués.'],
        pointsAameliorer: ['Les sources des faits ne sont pas citées.'],
        citations: [{ extrait: 'Les logs du conteneur montrent la latence.' }],
      },
    ],
  };

  function render(relecture: EvaluationRelecture | undefined): void {
    const fakeData = {
      myRequestById: vi.fn().mockReturnValue(undefined),
      myProgramFor: vi.fn().mockReturnValue(undefined),
      myEvaluationFor: vi.fn().mockReturnValue(record),
      myReportFor: vi.fn().mockReturnValue(report()),
      evaluationDraft: vi.fn().mockReturnValue({}),
      myCertificateFor: vi.fn().mockReturnValue(undefined),
      evaluationAttempts: vi.fn().mockReturnValue(1),
      canEvaluate: vi.fn().mockReturnValue({ allowed: true, reason: '' }),
      evaluationOrigin: vi.fn().mockResolvedValue({
        origin: 'DETERMINISTE',
        model: null,
        label: 'Épreuve construite par les règles du serveur',
        agentStatus: 'NON_DEMANDE',
        agentMessage: 'Aucune composition n’a été demandée à l’agent.',
      }),
      evaluationRelecture: vi.fn().mockResolvedValue(
        relecture ?? {
          status: 'NON_DEMANDE',
          message: 'Aucune relecture n’a été demandée à l’agent.',
          codeErreur: null,
          items: [],
          origin: null,
          model: null,
          generatedAt: null,
        },
      ),
      refreshEvaluation: vi.fn().mockResolvedValue(undefined),
      loading: signal(false),
    };

    TestBed.configureTestingModule({
      imports: [EvaluationWorkspace],
      providers: [
        provideRouter([]),
        { provide: DataService, useValue: fakeData },
      ],
    });

    fixture = TestBed.createComponent(EvaluationWorkspace);
    fixture.componentRef.setInput('requestId', record.requestId);
    fixture.detectChanges();
  }

  /**
   * Rendu, puis attente de la lecture de la relecture.
   *
   * La relecture est lue **sur le serveur**, comme l'origine : le bandeau
   * ne peut pas s'afficher avant la réponse. Le test attend donc la
   * stabilisation, puis le rendu, comme le ferait un vrai navigateur.
   */
  async function renderEtAttendre(relecture: EvaluationRelecture | undefined): Promise<void> {
    render(relecture);
    await fixture.whenStable();
    fixture.detectChanges();
  }

  function text(): string {
    return (fixture.nativeElement as HTMLElement).textContent ?? '';
  }

  it('affiche la lecture produite par l’agent', async () => {
    await renderEtAttendre(LECTURE);

    expect(text()).toContain('Lecture de vos réponses');
    expect(text()).toContain('Réponse partielle');
    expect(text()).toContain('Les faits et les hypothèses sont distingués.');
    expect(text()).toContain('Les logs du conteneur montrent la latence.');
    expect(text()).toContain('openai/gpt-oss-120b');
  });

  it('rappelle que la note reste celle du serveur', async () => {
    await renderEtAttendre(LECTURE);

    expect(text()).toContain('ne modifie pas votre note');
    expect(text()).toContain('le score, le seuil et');
    expect(text()).toContain('la décision restent ceux du serveur');
  });

  it('n’attribue jamais les commentaires du serveur à un modèle', async () => {
    await renderEtAttendre(LECTURE);

    // Les commentaires de correction sont ceux des règles du serveur : ils
    // ne sont pas présentés comme une analyse de modèle.
    expect(text()).toContain('Commentaire du serveur');
    expect(text()).not.toContain('Retour de l’IA');
  });

  it('affiche un repli explicite quand rien n’a été produit', async () => {
    await renderEtAttendre(undefined);

    expect(text()).toContain('Lecture de vos réponses');
    expect(text()).toContain('Aucune relecture n’a été demandée');
    expect(text()).not.toContain('Réponse partielle');
  });
});
