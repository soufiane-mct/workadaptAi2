import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { RhCertifications } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { ServerDataService } from '../../core/server/server-data.service';

/**
 * Vue RH des certificats en mode serveur.
 *
 * Le défaut corrigé : l'écran lisait l'espace **personnel** du compte
 * connecté. Pour les ressources humaines, cet espace ne contient aucun
 * certificat : la page affichait « 0 certificat délivré » alors que la
 * plateforme en compte. Les volumes viennent donc de l'agrégat du serveur.
 */
describe('Certifications RH — mode serveur', () => {
  let data: DataService;
  let agregat: ReturnType<typeof signal<RhCertifications | undefined>>;

  beforeEach(() => {
    localStorage.clear();
    agregat = signal<RhCertifications | undefined>({
      total: 2,
      averageScore: 91.5,
      skills: [
        {
          skill: 'Angular',
          count: 2,
          averageScore: 91.5,
          methods: ['Test de connaissances'],
          formats: ['Interactive'],
        },
      ],
      methods: [{ method: 'Test de connaissances', count: 2, averageScore: 91.5, share: 100 }],
      formats: [{ format: 'Interactive', count: 2, share: 100 }],
      timeline: [{ month: '2026-12', count: 2, averageScore: 91.5, share: 100 }],
    });

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            certificates: signal([]),
            certificationsAgregat: agregat,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('expose les volumes agrégés calculés par le serveur', () => {
    expect(data.certificationsAgregat()?.total).toBe(2);
    expect(data.certificationsAgregat()?.skills[0].skill).toBe('Angular');
    expect(data.certificationsAgregat()?.timeline[0].month).toBe('2026-12');
  });

  it('ne laisse pas un certificat à zéro alors que le serveur en compte', () => {
    expect(data.certificationsAgregat()?.total).toBeGreaterThan(0);
    expect(data.certificationsAgregat()?.methods[0].count).toBeGreaterThan(0);
  });
});
