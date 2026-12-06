import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { TrainingRequest } from '../models';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';

/**
 * Suivi des formations de l'encadrant, en mode serveur.
 *
 * Le défaut corrigé : l'écran « Suivi des formations » lisait la progression
 * **de l'espace personnel** du compte connecté. Pour un encadrant, cet espace
 * ne contient aucune progression d'un collaborateur : le tableau affichait
 * « 0 % », « 0 / 0 », « 0 h » et « — » pour des parcours pourtant terminés
 * à 100 % et corrigés.
 *
 * Les compteurs viennent désormais du serveur, qui calcule le suivi de
 * chaque parcours de l'équipe.
 */
describe('Suivi des formations — mode serveur', () => {
  let data: DataService;
  let requests: ReturnType<typeof signal<TrainingRequest[]>>;

  beforeEach(() => {
    localStorage.clear();
    requests = signal<TrainingRequest[]>([
      {
        id: 'demande-1',
        employeeId: 'emp-0002',
        employeeName: 'Acceptance Approbation',
        gapId: 'ecart-1',
        skillCode: 'angular',
        skillLabel: 'Angular',
        subject: 'Applications maintenables',
        objective: 'Combler l’écart Angular',
        domain: 'DEV',
        format: 'PROJECT',
        levelFrom: 30,
        levelTo: 70,
        status: 'COMPLETED',
        requestedAt: '2026-12-06T02:00:00Z',
        trainingId: 'parcours-1',
        progressPercent: 100,
        unitsDone: 8,
        unitsTotal: 8,
        minutesSpent: 1200,
        evaluationScore: 99,
        evaluationPassed: true,
      },
    ]);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            requests,
            certificates: signal([]),
            programs: signal([]),
            progresses: signal([]),
            evaluationReports: signal([]),
            teamSkills: signal([]),
            teamMembers: signal([]),
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('affiche l’avancement réel du parcours de l’équipe', () => {
    const suivi = data.followUps();

    expect(suivi).toHaveLength(1);
    expect(suivi[0].progress).toBe(100);
    expect(suivi[0].unitsDone).toBe(8);
    expect(suivi[0].unitsTotal).toBe(8);
  });

  it('affiche le temps de curriculum validé et le score de la dernière épreuve', () => {
    const suivi = data.followUps();

    expect(suivi[0].minutesSpent).toBe(1200);
    expect(suivi[0].lastEvaluation).toBe(99);
    expect(suivi[0].status).toBe('COMPLETED');
  });

  it('ne laisse pas un parcours terminé à zéro', () => {
    const suivi = data.followUps();

    expect(suivi[0].progress).toBeGreaterThan(0);
    expect(suivi[0].unitsDone).toBeGreaterThan(0);
    expect(suivi[0].minutesSpent).toBeGreaterThan(0);
  });
});
