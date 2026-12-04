import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { DataService } from '../core/data/data.service';
import { provideWorkAdaptApi } from '../core/api/api.provider';
import { GapDetailPage } from './employee/gap-detail';

/**
 * Les faits observés doivent être affichés **tels que le serveur les
 * renvoie**, avec une qualification qui distingue un fait observé d'un fait
 * vérifié. L'interface ne classe rien elle-même : elle lit `verified`.
 */
describe('Faits observés d’un écart', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('distingue un fait observé d’un fait vérifié', () => {
    TestBed.configureTestingModule({
      imports: [GapDetailPage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const data = TestBed.inject(DataService);
    const fixture = TestBed.createComponent(GapDetailPage);
    const base = data.gaps()[0];
    vi.spyOn(data, 'gapById').mockReturnValue({
      ...base,
      basis: 'EXPOSITION',
      evaluated: false,
      currentLevel: 0,
      gap: 0,
      observedFacts: [
        {
          id: 'fait-1',
          at: '2026-11-03T23:05:02Z',
          source: 'COLLECTOR',
          statement: 'Exposition observée — Angular',
          observed: true,
          confidence: 0,
          verified: false,
        },
        {
          id: 'fait-2',
          at: '2026-11-04T09:12:00Z',
          source: 'EVALUATION_RESULT',
          statement: 'Évaluation réussie — QCM',
          observed: true,
          confidence: 0.95,
          verified: true,
        },
      ],
    });
    fixture.componentRef.setInput('gapId', 'gap-1');
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('Exposition observée — Angular');
    expect(texte).toContain('Évaluation réussie — QCM');
    expect(texte).toContain('Observé');
    expect(texte).toContain('Vérifié');
    // Un fait observé n'est jamais présenté comme une maîtrise déduite.
    expect(texte).toContain('Aucune maîtrise déduite');
  });
});
