import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { CollectionEvent, CollectionRun, DataSource } from '../models';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';

/**
 * Compteurs de la page Collecte en mode serveur.
 *
 * Le serveur est l'autorité : le nombre d'événements des dernières 24 h, le
 * nombre de sources connectées, la dernière exécution et l'état d'échec
 * doivent venir des données réellement conservées, jamais du jeu de
 * démonstration qui affichait d'autres chiffres.
 */
describe('Compteurs de collecte — mode serveur', () => {
  let data: DataService;
  let evenements: ReturnType<typeof signal<CollectionEvent[]>>;
  let executions: ReturnType<typeof signal<CollectionRun[]>>;
  let sources: ReturnType<typeof signal<DataSource[]>>;

  function evenement(id: string, heures: number): CollectionEvent {
    return {
      employeeId: 'emp-0010',
      id,
      at: new Date(Date.now() - heures * 3600 * 1000).toISOString(),
      source: 'COLLECTOR',
      type: 'APP_USAGE',
      label: `Événement ${id}`,
      detail: 'Détail',
      skillCodes: [],
      observed: true,
      confidence: 0.8,
      proof: 'Collecteur local',
    };
  }

  function execution(id: string, startedAt: string, status: CollectionRun['status']): CollectionRun {
    return {
      employeeId: 'emp-0010',
      id,
      kind: 'DAILY',
      startedAt,
      eventsCount: 12,
      newGaps: 1,
      status,
      sourcesUsed: ['COLLECTOR'],
    };
  }

  function source(code: string, status: DataSource['status']): DataSource {
    return {
      employeeId: 'emp-0010',
      code: code as DataSource['code'],
      label: code,
      description: 'Source',
      status,
    };
  }

  beforeEach(() => {
    localStorage.clear();
    evenements = signal<CollectionEvent[]>([evenement('a', 1), evenement('b', 5)]);
    executions = signal<CollectionRun[]>([
      execution('r-ancien', '2026-12-07T08:00:00.000Z', 'SUCCESS'),
      execution('r-recent', '2026-12-08T08:00:00.000Z', 'FAILED'),
    ]);
    sources = signal<DataSource[]>([
      source('COLLECTOR', 'CONNECTED'),
      source('CV', 'PARTIAL'),
      source('TECH_WATCH', 'NOT_CONNECTED'),
    ]);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            collectionEvents: evenements,
            collectionRuns: executions,
            dataSources: sources,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('compte les événements réellement collectés sur les dernières 24 h', () => {
    evenements.set([evenement('a', 1), evenement('b', 5), evenement('c', 48)]);

    expect(data.collectionLast24h()).toBe(2);
  });

  it('compte les sources réellement connectées', () => {
    expect(data.collectionConnectedSources()).toBe(1);
  });

  it('retient la dernière exécution enregistrée, échec compris', () => {
    expect(data.collectionLastRun()?.id).toBe('r-recent');
    expect(data.collectionFailed()).toBe(true);
  });

  it('ne déclare pas d’échec quand la dernière exécution a réussi', () => {
    executions.set([execution('r-ok', '2026-12-08T08:00:00.000Z', 'SUCCESS')]);

    expect(data.collectionFailed()).toBe(false);
  });
});
