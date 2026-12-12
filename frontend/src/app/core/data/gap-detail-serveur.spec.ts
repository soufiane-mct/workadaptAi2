import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { SkillGap } from '../models';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';

/**
 * Détail d'un écart en mode serveur.
 *
 * Le serveur est l'autorité : le détail d'un écart ouvert depuis la liste des
 * écarts réels doit retrouver cet écart dans les données du serveur. Le jeu de
 * démonstration ne doit jamais être consulté en mode serveur, sinon la page
 * affiche « Écart introuvable » pour un écart parfaitement réel.
 */
describe('Détail d’un écart — mode serveur', () => {
  let data: DataService;
  let ecarts: ReturnType<typeof signal<SkillGap[]>>;

  function ecart(id: string, employeeId: string): SkillGap {
    return {
      id,
      employeeId,
      skillCode: 'docker',
      skillLabel: 'Docker',
      currentLevel: 30,
      targetLevel: 80,
      gap: 50,
      basis: 'VERIFIED',
      evaluated: true,
      status: 'NOUVEAU',
      priority: 'HIGH',
      confidence: 0.5,
      inference: 'Compétence déclarée dans le profil.',
      inferenceOrigin: 'DETERMINISTE',
      sources: ['DECLARED'],
      observedFacts: [],
      recommendedFormats: ['PRACTICAL'],
      detectedAt: '2026-12-08T00:00:00.000Z',
    } as SkillGap;
  }

  beforeEach(() => {
    localStorage.clear();
    ecarts = signal<SkillGap[]>([ecart('ecart-docker', 'emp-0010')]);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            gaps: ecarts,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('retrouve dans le serveur l’écart ouvert depuis la liste réelle', () => {
    const trouve = data.gapById('ecart-docker');

    expect(trouve).toBeDefined();
    expect(trouve?.skillLabel).toBe('Docker');
    expect(trouve?.gap).toBe(50);
  });

  it('ne renvoie pas d’écart pour un identifiant inconnu', () => {
    expect(data.gapById('ecart-inexistant')).toBeUndefined();
  });

  it('ne rend à un collaborateur que ses propres écarts', () => {
    // Hors session, le profil actif est celui de démonstration (emp-0001).
    const employe = 'emp-0001';
    ecarts.set([ecart('ecart-docker', employe), ecart('ecart-autre', 'emp-9999')]);

    expect(data.myGapById('ecart-autre')).toBeUndefined();
    expect(data.myGapById('ecart-docker')).toBeDefined();
  });
});
