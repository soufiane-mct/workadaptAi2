import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { TrainingRequest } from '../models';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';
import { ServerStepEvidence } from '../server/server.contract';

/**
 * Preuves de formation et notes libres en mode serveur.
 *
 * Le serveur est l'autorité : l'historique des verdicts affiché dans le
 * parcours vient des preuves réellement déposées, et les notes libres du
 * collaborateur sont conservées par la progression du serveur — pas par le
 * jeu de démonstration, qui les perdait.
 */
describe('Preuves et notes de formation — mode serveur', () => {
  let data: DataService;
  let preuves: ReturnType<typeof signal<Record<string, ServerStepEvidence[]>>>;
  let saveUnitNotes: ReturnType<typeof vi.fn>;

  const demande: TrainingRequest = {
    id: 'demande-1',
    employeeId: 'emp-0010',
    employeeName: 'Soufiane Mechta',
    gapId: 'ecart-1',
    skillCode: 'docker',
    skillLabel: 'Docker',
    subject: 'Conteneurisation',
    objective: '',
    domain: 'DEV',
    format: 'PRACTICAL',
    levelFrom: 30,
    levelTo: 80,
    status: 'IN_PROGRESS',
    requestedAt: '2026-12-08T00:00:00.000Z',
    decidedAt: null,
    startedAt: '2026-12-08T00:10:00.000Z',
    completedAt: null,
    trainingId: 'prg-1',
    progressPercent: 8,
    unitsDone: 1,
    unitsTotal: 12,
    minutesSpent: 75,
    evaluationScore: null,
    evaluationPassed: null,
  } as unknown as TrainingRequest;

  function preuve(id: string, unitId: string, verdict: string): ServerStepEvidence {
    return {
      id,
      request_id: 'demande-1',
      unit_id: unitId,
      verified: verdict === 'VALIDE',
      verdict,
      score: verdict === 'VALIDE' ? 96 : 62,
      confidence: 0.88,
      checked: ['4 action(s) imposée(s) réalisée(s) et tracée(s).'],
      gaps: verdict === 'VALIDE' ? [] : ['Preuve trop succincte.'],
      feedback: 'Preuve vérifiée : l’étape est validée et versée au dossier de maîtrise.',
      created_at: '2026-12-08T22:39:41.658680Z',
    };
  }

  beforeEach(() => {
    localStorage.clear();
    preuves = signal<Record<string, ServerStepEvidence[]>>({
      'demande-1': [
        preuve('p-1', 'lab-1', 'VALIDE'),
        preuve('p-2', 'lab-2', 'INCOMPLET'),
      ],
    });
    saveUnitNotes = vi.fn().mockResolvedValue(undefined);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            stepEvidenceByRequest: preuves,
            requests: signal<TrainingRequest[]>([demande]),
            saveUnitNotes,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('relit les verdicts réellement déposés sur le parcours', () => {
    const verdicts = data.stepVerifications('demande-1');

    expect(verdicts).toHaveLength(2);
    expect(verdicts.map((verdict) => verdict.verdict)).toEqual(['VALIDE', 'INCOMPLET']);
    expect(verdicts[0].score).toBe(96);
    expect(verdicts[0].feedback).toContain('Preuve vérifiée');
  });

  it('retrouve le dernier verdict d’une unité précise', () => {
    const verdict = data.lastStepVerification('demande-1', 'lab-2');

    expect(verdict?.verdict).toBe('INCOMPLET');
    expect(verdict?.gaps).toContain('Preuve trop succincte.');
  });

  it('ne renvoie aucun verdict pour une unité sans preuve', () => {
    expect(data.lastStepVerification('demande-1', 'lab-99')).toBeUndefined();
  });

  it('confie les notes libres au serveur', async () => {
    await data.saveTrainingNotes('demande-1', 'lab-1', 'Note de terrain');

    expect(saveUnitNotes).toHaveBeenCalledWith('demande-1', 'lab-1', 'Note de terrain');
  });
});
