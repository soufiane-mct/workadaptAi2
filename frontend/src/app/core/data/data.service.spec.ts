import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { Certificate, TrainingRequest } from '../models';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';

/**
 * Garde d'évaluation en mode serveur.
 *
 * Le serveur est l'autorité : une évaluation ne s'ouvre qu'après la fin
 * réelle du parcours et tant qu'aucun certificat n'a été délivré. La
 * façade applique la même règle que le serveur, avec les mêmes libellés.
 */
describe('Garde d’évaluation — mode serveur', () => {
  let data: DataService;
  let requests: ReturnType<typeof signal<TrainingRequest[]>>;
  let certificats: ReturnType<typeof signal<Certificate[]>>;

  function demande(statut: TrainingRequest['status']): TrainingRequest {
    return {
      id: 'demande-1',
      employeeId: 'emp-0001',
      employeeName: 'Camille Martin',
      gapId: 'ecart-1',
      skillCode: 'GIT',
      skillLabel: 'Git',
      subject: 'Travail collaboratif avec Git',
      objective: 'Maîtriser les échanges',
      domain: 'DEV',
      format: 'INTERACTIVE',
      levelFrom: 40,
      levelTo: 75,
      status: statut,
      requestedAt: '2026-01-01T00:00:00.000Z',
      trainingId: 'parcours-1',
      progressPercent: 100,
    };
  }

  function certificat(): Certificate {
    return {
      id: 'certificat-1',
      requestId: 'demande-1',
      trainingId: 'parcours-1',
      evaluationId: 'epreuve-1',
      employeeId: 'emp-0001',
      employeeName: 'Camille Martin',
      formationTitle: 'Travail collaboratif avec Git',
      skillLabel: 'Git',
      method: 'KNOWLEDGE_TEST',
      score: 84,
      levelBefore: 62,
      levelAfter: 70,
      criteriaValidated: [],
      issuedAt: '2026-01-02T00:00:00.000Z',
      format: 'INTERACTIVE',
    };
  }

  beforeEach(() => {
    localStorage.clear();
    requests = signal<TrainingRequest[]>([demande('COMPLETED')]);
    certificats = signal<Certificate[]>([]);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            requests,
            certificates: certificats,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('autorise l’évaluation après la fin complète de la formation', () => {
    expect(data.canEvaluate('demande-1')).toEqual({ allowed: true, reason: '' });
  });

  it('refuse l’évaluation tant que la formation n’est pas terminée', () => {
    requests.set([demande('IN_PROGRESS')]);

    const garde = data.canEvaluate('demande-1');

    expect(garde.allowed).toBe(false);
    expect(garde.reason).toContain('après la fin complète de la formation');
  });

  it('refuse une nouvelle évaluation quand un certificat a été délivré', () => {
    certificats.set([certificat()]);

    const garde = data.canEvaluate('demande-1');

    expect(garde.allowed).toBe(false);
    expect(garde.reason).toContain('Un certificat a déjà été délivré');
  });

  it('signale une demande absente de l’espace du collaborateur', () => {
    expect(data.canEvaluate('demande-inconnue')).toEqual({
      allowed: false,
      reason: 'Demande de formation introuvable.',
    });
  });
});
