import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { TechSignal } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { TechWatchPage } from './tech-watch';

/**
 * Veille technologique — des signaux **sourcés**, et rien d'autre.
 *
 * Ces tests prouvent trois choses :
 *
 * 1. **la provenance est visible** — un signal affiche sa source, son
 *    adresse, sa date de publication et sa date de consultation ;
 * 2. **la pertinence vient du serveur** — l'interface nomme la valeur
 *    reçue, elle ne la recalcule pas ;
 * 3. **l'absence de signal est dite** — un écran vide ne fabrique aucun
 *    signal pour se remplir.
 *
 * Le composant lit `DataService.techSignals`, qui sert les signaux du
 * serveur en mode serveur, et les fixtures isolées de la démonstration
 * en mode démonstration. Ces tests fixent le contrat d'affichage, pas la
 * source.
 */
describe('Veille technologique — signaux sourcés', () => {
  let fixture: ComponentFixture<TechWatchPage>;

  const signalSource: TechSignal = {
    id: 'sig-docker',
    employeeId: 'emp-0001',
    title: 'Docker v29.10.2',
    summary: 'Le poste attend la version courante de l’outil.',
    source: 'Moby — release Docker v29.10.2',
    url: 'https://github.com/moby/moby/releases/tag/docker-v29.10.2',
    relevance: 0.8,
    relevanceLabel: 'HAUTE',
    skillCode: 'docker',
    skillLabel: 'Docker',
    nature: 'OUTIL',
    importance: 'IMPORTANTE',
    explicite: 'Le poste attend la version courante de l’outil.',
    sourceTitle: 'Moby — release Docker v29.10.2',
    sourceDate: '2026-12-11T00:00:00.000Z',
    retrievedAt: '2026-12-16T06:26:00.000Z',
    detectedAt: '2026-12-16T06:26:00.000Z',
    status: 'NOUVEAU',
    suggestedFormats: ['PRACTICAL', 'PROJECT'],
    hasGap: false,
  };

  function render(signaux: TechSignal[]): void {
    const promote = vi.fn().mockResolvedValue({ ok: true, message: 'Écart créé.' });
    const dismiss = vi.fn().mockResolvedValue(undefined);
    const fakeData = {
      techSignals: signal(signaux),
      gaps: signal([]),
      promoteSignal: promote,
      dismissSignal: dismiss,
    };
    TestBed.configureTestingModule({
      imports: [TechWatchPage],
      providers: [
        provideRouter([]),
        { provide: DataService, useValue: fakeData },
      ],
    });
    fixture = TestBed.createComponent(TechWatchPage);
    fixture.detectChanges();
  }

  function text(): string {
    return (fixture.nativeElement as HTMLElement).textContent ?? '';
  }

  it('affiche la provenance complète d’un signal', () => {
    render([signalSource]);

    expect(text()).toContain('Docker v29.10.2');
    expect(text()).toContain('Moby — release Docker v29.10.2');
    // La date de publication et la date de consultation sont distinctes.
    expect(text()).toContain('Publié le');
    expect(text()).toContain('Consulté le');
    const lien = (fixture.nativeElement as HTMLElement).querySelector(
      'a.signal__source',
    ) as HTMLAnchorElement | null;
    expect(lien).not.toBeNull();
    expect(lien?.getAttribute('href')).toBe(signalSource.url);
  });

  it('nomme la pertinence servie par le serveur, sans la recalculer', () => {
    render([signalSource]);

    expect(text()).toContain('Pertinence haute');
    // La nature et l'importance sont celles du serveur.
    expect(text()).toContain('Outil');
    expect(text()).toContain('Importante');
  });

  it('filtre les signaux par nature', () => {
    render([signalSource]);

    expect(text()).toContain('Docker v29.10.2');
    // Le filtre « Pratiques » ne doit plus rien afficher.
    const boutons = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('button.filter'),
    ) as HTMLButtonElement[];
    const pratiques = boutons.find((bouton) => bouton.textContent?.includes('Pratiques'));
    expect(pratiques).toBeDefined();
    pratiques?.click();
    fixture.detectChanges();

    expect(text()).toContain('Aucun signal dans ce filtre');
  });

  it('dit explicitement qu’aucun signal n’a été établi', () => {
    render([]);

    expect(text()).toContain('Aucun signal dans ce filtre');
    // Aucun signal inventé pour occuper l’écran.
    expect(text()).not.toContain('Docker v29.10.2');
  });

  it('propose de transformer un signal en écart, jamais quand un écart existe', () => {
    render([signalSource]);

    const boutons = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
    ) as HTMLButtonElement[];
    expect(
      boutons.some((bouton) => bouton.textContent?.includes('Transformer en écart')),
    ).toBe(true);
  });

  it('affiche « Écart déjà créé » quand le serveur le dit', () => {
    render([{ ...signalSource, hasGap: true }]);

    expect(text()).toContain('Écart déjà créé');
    expect(text()).not.toContain('Transformer en écart');
  });
});
