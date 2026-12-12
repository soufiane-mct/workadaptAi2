import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { DataService } from '../../core/data/data.service';
import { SkillGap } from '../../core/models';
import { GapDetailPage } from './gap-detail';
import { GapsPage } from './gaps';

/**
 * Origine de l'inférence d'écart — affichage côté collaborateur.
 *
 * L'inférence affichée porte toujours sa provenance : une déduction
 * rédigée par un agent et une règle du serveur ne se confondent jamais.
 * Trois règles doivent rester visibles à l'écran :
 *
 * 1. le badge d'origine suit la **donnée** du serveur, jamais une
 *    déduction du navigateur ;
 * 2. une inférence d'agent affiche sa date et le modèle **réellement**
 *    utilisé, et cite les faits sur lesquels elle s'appuie ;
 * 3. une règle du serveur n'est jamais présentée comme une production
 *    d'IA.
 */
describe('Écarts — origine de l’inférence', () => {
  function ecart(origine: 'DETERMINISTE' | 'AGENT'): SkillGap {
    return {
      id: 'ecart-docker',
      employeeId: 'emp-0001',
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
      inference: 'Une inférence affichée sur la fiche de l’écart.',
      inferenceOrigin: origine,
      inferenceModel: origine === 'AGENT' ? 'openai/gpt-oss-20b' : null,
      inferenceAt: origine === 'AGENT' ? '2026-12-12T08:00:00.000Z' : null,
      inferenceSources: origine === 'AGENT' ? [{ id: 'fait-1', portee: 'Ce fait appuie l’inférence.' }] : [],
      inferenceDivergence:
        origine === 'AGENT'
          ? {
              nature: 'declaration_sans_observation',
              texte: 'La compétence est déclarée, mais aucune activité ne correspond.',
            }
          : null,
      sources: ['DECLARED'],
      observedFacts: [],
      recommendedFormats: ['PRACTICAL'],
      detectedAt: '2026-12-08T00:00:00.000Z',
    };
  }

  let ecarts: ReturnType<typeof signal<SkillGap[]>>;

  function monterListe(source: SkillGap): GapsPage {
    ecarts = signal<SkillGap[]>([source]);
    TestBed.configureTestingModule({
      imports: [GapsPage],
      providers: [
        provideRouter([]),
        {
          provide: DataService,
          useValue: {
            gaps: ecarts,
            actionableGaps: ecarts,
            queuedGaps: signal<SkillGap[]>([]),
            gapsInTraining: signal<SkillGap[]>([]),
            resolvedGaps: signal<SkillGap[]>([]),
            generateTrainingForGap: vi.fn(),
            serverMode: true,
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(GapsPage);
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  function monterDetail(source: SkillGap): GapDetailPage {
    ecarts = signal<SkillGap[]>([source]);
    TestBed.configureTestingModule({
      imports: [GapDetailPage],
      providers: [
        provideRouter([]),
        {
          provide: DataService,
          useValue: {
            gaps: ecarts,
            gapById: (id: string) => ecarts().find((item) => item.id === id),
            historyFor: () => [],
            eventsForSkill: () => [],
            generateTrainingForGap: vi.fn(),
            serverMode: true,
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(GapDetailPage);
    fixture.componentRef.setInput('gapId', source.id);
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  afterEach(() => TestBed.resetTestingModule());

  it('affiche « Règle serveur » quand l’inférence vient des règles du serveur', () => {
    const page = monterListe(ecart('DETERMINISTE'));

    expect(page.inferenceLabel(ecart('DETERMINISTE'))).toBe('Règle serveur');
  });

  it('affiche « Généré » quand l’inférence vient d’un agent', () => {
    const page = monterListe(ecart('AGENT'));

    expect(page.inferenceLabel(ecart('AGENT'))).toBe('Généré');
  });

  it('nffiche ni date ni modèle pour une règle du serveur', () => {
    const page = monterDetail(ecart('DETERMINISTE'));

    expect(page.inferenceTitle(ecart('DETERMINISTE'))).toBe('Inférence — règle du serveur');
  });

  it('nomme l’IA quand l’inférence vient d’un agent', () => {
    const page = monterDetail(ecart('AGENT'));

    expect(page.inferenceTitle(ecart('AGENT'))).toBe('Inférence de l’IA');
  });

  it('conserve la divergence détectée par le serveur', () => {
    const source = ecart('AGENT');
    const page = monterDetail(source);

    expect(page.gap()?.inferenceDivergence?.nature).toBe('declaration_sans_observation');
  });

  it('conserve les faits cités par l’inférence', () => {
    const source = ecart('AGENT');
    const page = monterDetail(source);

    expect(page.gap()?.inferenceSources?.length).toBe(1);
    expect(page.gap()?.inferenceSources?.[0].id).toBe('fait-1');
  });

  it('conserve le modèle réellement utilisé', () => {
    const source = ecart('AGENT');
    const page = monterDetail(source);

    expect(page.gap()?.inferenceModel).toBe('openai/gpt-oss-20b');
  });
});
