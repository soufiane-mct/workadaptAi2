import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { RhBoucle } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { ServerDataService } from '../../core/server/server-data.service';

/**
 * Compteurs de la boucle RH en mode serveur.
 *
 * Le défaut corrigé : l'écran RH lisait ces volumes dans l'espace du
 * collaborateur connecté. En mode serveur, il affichait « 0 écart,
 * 0 parcours, 0 certificat » alors que la boucle avait fonctionné.
 */
describe('Boucle RH — mode serveur', () => {
  let data: DataService;
  let boucle: ReturnType<typeof signal<RhBoucle | undefined>>;

  beforeEach(() => {
    localStorage.clear();
    boucle = signal<RhBoucle | undefined>({
      ecartsDetectes: 7,
      parcoursGeneres: 4,
      parcoursApprouves: 3,
      formationsTerminees: 2,
      evaluationsCorrigees: 2,
      certificatsDelivres: 1,
    });

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            gaps: signal([]),
            requests: signal([]),
            evaluationReports: signal([]),
            certificates: signal([]),
            boucle,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('expose les compteurs agrégés calculés par le serveur', () => {
    expect(data.boucle()?.ecartsDetectes).toBe(7);
    expect(data.boucle()?.certificatsDelivres).toBe(1);
  });

  it('ne laisse aucun volume à zéro tant que le serveur a répondu', () => {
    const volumes = [
      data.boucle()?.ecartsDetectes,
      data.boucle()?.parcoursGeneres,
      data.boucle()?.parcoursApprouves,
      data.boucle()?.formationsTerminees,
      data.boucle()?.evaluationsCorrigees,
      data.boucle()?.certificatsDelivres,
    ];

    expect(volumes.every((volume) => volume !== undefined && volume > 0)).toBe(true);
  });
});
