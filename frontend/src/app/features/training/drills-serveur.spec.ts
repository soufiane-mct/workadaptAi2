import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { DataService } from '../../core/data/data.service';
import {
  DrillVerdict,
  InteractiveProgram,
  TrainingProgress,
  TrainingRequest,
} from '../../core/models';
import { ServerDataService } from '../../core/server/server-data.service';
import { HttpServerApi } from '../../core/server/http-server.api';
import { ServerTokenStore } from '../../core/server/server-token.store';
import { toDrillVerdict } from '../../core/server/server.mappers';
import { InteractiveWorkspace } from './interactive-workspace';

/**
 * Correction des drills : la décision appartient au serveur.
 *
 * Avant ce lot, le programme servi au navigateur portait la clé de correction
 * (`correctIndexes`, `explanation`) et la maîtrise était calculée dans le
 * navigateur. Ces tests vérifient le comportement corrigé :
 *
 * - l'adaptateur HTTP poste les réponses sur la route de correction ;
 * - la façade délègue la correction au serveur quand le mode serveur est actif ;
 * - l'espace interactif **n'ajoute plus de note** : il affiche la maîtrise et
 *   la correction renvoyées par le serveur, et signale son indisponibilité.
 */

const PROGRAMME_SERVEUR: InteractiveProgram = {
  id: 'prg-1',
  requestId: 'demande-1',
  format: 'INTERACTIVE',
  skillCode: 'docker',
  skillLabel: 'Docker',
  title: 'Docker — parcours interactif',
  summary: 'Parcours de drills.',
  domain: 'DEV',
  subject: 'Conteneurisation',
  levelFrom: 20,
  levelTo: 80,
  estimatedHours: 5,
  estimatedDays: 3,
  objectives: ['Comprendre'],
  studyPlan: [],
  completion: {},
  complementary: [],
  recommendedEvaluation: [],
  status: 'READY',
  generatedAt: '2026-12-08T00:00:00.000Z',
  drillSets: [
    {
      id: 'deck-1',
      order: 1,
      title: 'Deck 1 — Images',
      notion: 'Images Docker',
      cards: [{ front: 'Question', back: 'Réponse' }],
      // Aucune clé de correction : le programme servi par le serveur n'en
      // contient pas. Le navigateur ne peut donc pas noter seul.
      drills: [
        {
          id: 'q1',
          type: 'QCM',
          prompt: 'Quelle instruction déclare l’image de départ ?',
          options: ['FROM', 'BASE'],
          points: 1,
          critical: true,
        },
      ],
      masteryThreshold: 80,
      spacedReview: [],
      estimatedMinutes: 55,
    },
  ],
  finalChallenge: { title: 'Défi final', rules: [], questions: [] },
} as unknown as InteractiveProgram;

const DEMANDE = {
  id: 'demande-1',
  employeeId: 'emp-0010',
  employeeName: 'Soufiane Mechta',
  gapId: 'ecart-1',
  skillCode: 'docker',
  skillLabel: 'Docker',
  subject: 'Conteneurisation',
  objective: '',
  domain: 'DEV',
  format: 'INTERACTIVE',
  levelFrom: 20,
  levelTo: 80,
  status: 'IN_PROGRESS',
  requestedAt: '2026-12-08T00:00:00.000Z',
  decidedAt: null,
  startedAt: '2026-12-08T00:10:00.000Z',
  completedAt: null,
  trainingId: 'prg-1',
  progressPercent: 0,
  unitsDone: 0,
  unitsTotal: 1,
  minutesSpent: 0,
  evaluationScore: null,
  evaluationPassed: null,
} as unknown as TrainingRequest;

const PROGRESSION = {
  requestId: 'demande-1',
  programId: 'prg-1',
  units: [{ unitId: 'deck-1', status: 'AVAILABLE', minutesSpent: 0 }],
  startedAt: '2026-12-08T00:10:00.000Z',
  lastActivityAt: '2026-12-08T00:10:00.000Z',
  completedAt: null,
  capstoneSubmitted: false,
  capstoneValidated: false,
} as unknown as TrainingProgress;

function verdictServeur(score: number, correct: boolean): DrillVerdict {
  return {
    deckId: 'deck-1',
    score,
    threshold: 80,
    passed: correct,
    answered: 1,
    total: 1,
    results: [
      {
        id: 'q1',
        correct,
        answered: true,
        gradable: true,
        picked: [0],
        correctIndexes: [0],
        explanation: 'FROM déclare l’image de départ.',
      },
    ],
  };
}

describe('Correction des drills — le serveur décide', () => {
  afterEach(() => localStorage.clear());

  describe('Adaptateur HTTP', () => {
    beforeEach(() => {
      localStorage.clear();
      TestBed.configureTestingModule({
        providers: [
          provideHttpClient(),
          provideHttpClientTesting(),
          { provide: ServerTokenStore, useClass: ServerTokenStore },
        ],
      });
    });

    it('poste les réponses sur la route de correction du deck', async () => {
      const api = TestBed.runInInjectionContext(() => new HttpServerApi());
      TestBed.inject(ServerTokenStore).save({
        access_token: 'access-1',
        refresh_token: 'refresh-1',
        token_type: 'bearer',
        expires_in: 900,
      });

      const promesse = api.submitDrillAnswers('demande-1', 'deck-1', { q1: [0] });
      const requete = TestBed.inject(HttpTestingController).expectOne(
        '/formations/demandes/demande-1/drills/deck-1/reponses',
      );

      expect(requete.request.method).toBe('POST');
      expect(requete.request.body).toEqual({ answers: { q1: [0] } });

      requete.flush({
        deck_id: 'deck-1',
        score: 100,
        threshold: 80,
        passed: true,
        answered: 1,
        total: 1,
        results: [
          {
            id: 'q1',
            correct: true,
            answered: true,
            gradable: true,
            picked: [0],
            correct_indexes: [0],
            explanation: 'FROM déclare l’image de départ.',
          },
        ],
      });

      await promesse;
    });
  });

  describe('Conversion du verdict', () => {
    it('renomme les champs du serveur sans perdre le barème de retour', () => {
      const verdict = toDrillVerdict({
        deck_id: 'deck-1',
        score: 100,
        threshold: 80,
        passed: true,
        answered: 1,
        total: 1,
        results: [
          {
            id: 'q1',
            correct: true,
            answered: true,
            gradable: true,
            picked: [0],
            correct_indexes: [0],
            explanation: 'FROM déclare l’image de départ.',
          },
        ],
      });

      expect(verdict.deckId).toBe('deck-1');
      expect(verdict.score).toBe(100);
      expect(verdict.results[0].correctIndexes).toEqual([0]);
      expect(verdict.results[0].explanation).toContain('FROM');
    });
  });

  describe('Façade en mode serveur', () => {
    it('confie la correction au serveur', async () => {
      const submitDrillAnswers = vi.fn().mockResolvedValue(verdictServeur(100, true));
      TestBed.configureTestingModule({
        providers: [
          {
            provide: ServerDataService,
            useValue: { submitDrillAnswers },
          },
        ],
      });
      const data = TestBed.inject(DataService);

      const verdict = await data.submitDrillAnswers('demande-1', 'deck-1', { q1: [0] });

      expect(submitDrillAnswers).toHaveBeenCalledWith('demande-1', 'deck-1', { q1: [0] });
      expect(verdict.score).toBe(100);
    });
  });

  describe('Espace interactif', () => {
    function ouvrirEspace(verdict: DrillVerdict | Error): {
      fixture: ReturnType<typeof TestBed.createComponent<InteractiveWorkspace>>;
      submitDrillAnswers: ReturnType<typeof vi.fn>;
    } {
      const submitDrillAnswers = vi.fn();
      if (verdict instanceof Error) {
        submitDrillAnswers.mockRejectedValue(verdict);
      } else {
        submitDrillAnswers.mockResolvedValue(verdict);
      }

      TestBed.configureTestingModule({
        providers: [
          {
            provide: DataService,
            useValue: {
              submitDrillAnswers,
              workflow: { demoMode: () => false, timeFactor: () => 1 },
              progressFor: () => undefined,
              stepVerifications: () => [],
              lastStepVerification: () => undefined,
              saveTrainingNotes: vi.fn(),
              verifyTrainingStep: vi.fn(),
              completeTrainingUnit: vi.fn(),
            },
          },
        ],
      });

      const fixture = TestBed.createComponent(InteractiveWorkspace);
      fixture.componentRef.setInput('request', DEMANDE);
      fixture.componentRef.setInput('program', PROGRAMME_SERVEUR);
      fixture.componentRef.setInput('progress', PROGRESSION);
      fixture.componentRef.setInput('editable', true);
      fixture.detectChanges();
      return { fixture, submitDrillAnswers };
    }

    it('n’ajoute aucune note avant la réponse du serveur', () => {
      const { fixture } = ouvrirEspace(verdictServeur(100, true));

      expect(fixture.componentInstance.mastery()).toBe(0);
      expect(fixture.componentInstance.deckVerdict()).toBeUndefined();
      fixture.destroy();
    });

    it('affiche la maîtrise renvoyée par le serveur', async () => {
      const { fixture, submitDrillAnswers } = ouvrirEspace(verdictServeur(83, true));
      const espace = fixture.componentInstance;

      espace.toggleOption(espace.deck()!.drills[0], 0);
      await espace.reveal('q1');

      expect(submitDrillAnswers).toHaveBeenCalledWith('demande-1', 'deck-1', { q1: [0] });
      expect(espace.mastery()).toBe(83);
      expect(espace.deckVerdict()?.passed).toBe(true);
      expect(espace.isCorrect(espace.deck()!.drills[0])).toBe(true);
      expect(espace.correctIndexes('q1')).toEqual([0]);
      expect(espace.explanation('q1')).toContain('FROM');
      fixture.destroy();
    });

    it('refuse de valider un deck dont la maîtrise est sous le seuil', async () => {
      const { fixture } = ouvrirEspace(verdictServeur(20, false));
      const espace = fixture.componentInstance;

      espace.toggleOption(espace.deck()!.drills[0], 1);
      await espace.reveal('q1');

      expect(espace.mastery()).toBe(20);
      expect(espace.deckVerdict()?.passed).toBe(false);
      expect(espace.isCorrect(espace.deck()!.drills[0])).toBe(false);
      fixture.destroy();
    });

    it('signale l’indisponibilité de la correction serveur', async () => {
      const { fixture } = ouvrirEspace(new Error('Le service de correction est indisponible.'));
      const espace = fixture.componentInstance;

      espace.toggleOption(espace.deck()!.drills[0], 0);
      await espace.reveal('q1');

      expect(espace.correctionError()).toContain('indisponible');
      expect(espace.mastery()).toBe(0);
      expect(espace.revealed()['q1']).toBeUndefined();
      fixture.destroy();
    });
  });
});
