import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { ApiError, WorkAdaptApi } from '../../core/api/api.contract';
import { DataService } from '../../core/data/data.service';
import {
  CollectionEvent,
  CollectionRun,
  CollectorStatus,
  CollectorSyncReport,
  DataSource,
} from '../../core/models';
import { CollectePage } from './collecte';

/**
 * Panneau du collecteur ActivityWatch sur la page Collecte.
 *
 * Le serveur reste l'autorité : l'écran affiche l'état qu'il renvoie, propose
 * les actions quand elles sont permises et ne masque jamais un manque de
 * consentement ni une indisponibilité de l'API locale.
 */
describe('Collecte - panneau du collecteur ActivityWatch', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function donnees(serveur: boolean) {
    const collector = signal<CollectorStatus | undefined>(undefined);
    const data = {
      collectionEvents: signal<CollectionEvent[]>([]),
      collectionRuns: signal<CollectionRun[]>([]),
      dataSources: signal<DataSource[]>([]),
      collectionLast24h: signal(0),
      collectionConnectedSources: signal(0),
      collectionLastRun: signal<CollectionRun | undefined>(undefined),
      collectionRunning: signal(false),
      collectionFailed: signal(false),
      queuedGaps: signal<unknown[]>([]),
      serverMode: serveur,
      collectorStatus: collector,
      skillByCode: vi.fn().mockReturnValue(undefined),
      runDailyCollection: vi.fn(),
      retryCollection: vi.fn(),
      purgeCollection: vi.fn(),
      refreshCollector: vi.fn().mockResolvedValue(undefined),
      refreshCollection: vi.fn().mockResolvedValue(undefined),
      startCollector: vi.fn(),
      stopCollector: vi.fn(),
      syncCollector: vi.fn(),
    };
    TestBed.configureTestingModule({
      imports: [CollectePage],
      providers: [
        provideRouter([]),
        { provide: DataService, useValue: data },
        { provide: WorkAdaptApi, useValue: {} },
      ],
    });
    return { data, collector };
  }

  function boutons(fixture: { nativeElement: HTMLElement }): HTMLButtonElement[] {
    return Array.from(fixture.nativeElement.querySelectorAll('button')) as HTMLButtonElement[];
  }

  it('affiche l\'état réel et le lien de consentement quand il est retiré', () => {
    const { collector } = donnees(true);
    collector.set({
      active: false,
      available: true,
      consent: false,
      lastError: 'Consentement de collecte retiré.',
    });
    const fixture = TestBed.createComponent(CollectePage);
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('Collecteur ActivityWatch');
    expect(texte).toContain('Collecte arrêtée');
    expect(texte).toContain('Disponible');
    expect(texte).toContain('Le consentement de collecte est retiré');
    expect(fixture.nativeElement.querySelector('a[href="/app/confidentialite"]')).not.toBeNull();
    const demarrer = boutons(fixture).find((bouton) =>
      bouton.textContent?.includes('Démarrer la collecte'),
    );
    expect(demarrer).toBeDefined();
    expect(demarrer?.disabled).toBe(true);
    fixture.destroy();
  });

  it('démarre, synchronise et arrête le collecteur selon l\'état du serveur', async () => {
    const { data, collector } = donnees(true);
    collector.set({ active: false, available: true, consent: true });
    data.startCollector.mockResolvedValue({
      active: true,
      available: true,
      consent: true,
      startedAt: '2026-12-22T10:00:00Z',
    });
    data.syncCollector.mockResolvedValue({
      active: true,
      available: true,
      consent: true,
      received: 2,
      accepted: 1,
      duplicates: 1,
      rejected: 0,
      message: '1 événement(s) ingéré(s), 1 doublon(s).',
    } satisfies CollectorSyncReport);
    data.stopCollector.mockResolvedValue({
      active: false,
      available: true,
      consent: true,
      stoppedAt: '2026-12-22T10:05:00Z',
    });

    const fixture = TestBed.createComponent(CollectePage);
    fixture.detectChanges();
    const composant = fixture.componentInstance;

    await composant.startCollector();
    expect(data.startCollector).toHaveBeenCalledOnce();
    expect(composant.collectorMessage()).toContain('démarrée');

    collector.set({ active: true, available: true, consent: true });
    fixture.detectChanges();
    await composant.syncCollector();
    expect(data.syncCollector).toHaveBeenCalledOnce();
    expect(composant.collectorMessage()).toContain('1 événement(s) ingéré(s), 1 doublon(s).');

    await composant.stopCollector();
    expect(data.stopCollector).toHaveBeenCalledOnce();
    expect(composant.collectorMessage()).toContain('arrêtée');
    expect(composant.collectorError()).toBe(false);
    fixture.destroy();
  });

  it('signale une synchronisation impossible quand ActivityWatch ne répond pas', async () => {
    const { data, collector } = donnees(true);
    collector.set({ active: true, available: false, consent: true });
    data.syncCollector.mockRejectedValue(
      new ApiError("ActivityWatch n'est pas joignable sur ce poste.", 503),
    );
    const fixture = TestBed.createComponent(CollectePage);
    fixture.detectChanges();

    await fixture.componentInstance.syncCollector();

    expect(fixture.componentInstance.collectorError()).toBe(true);
    expect(fixture.componentInstance.collectorMessage()).toContain('ActivityWatch');
    fixture.destroy();
  });

  it('relit le collecteur et le fil toutes les dix secondes puis nettoie à la fermeture', async () => {
    const { data, collector } = donnees(true);
    collector.set({ active: false, available: true, consent: true });
    const intervalSpy = vi
      .spyOn(globalThis, 'setInterval')
      .mockReturnValue(4242 as unknown as ReturnType<typeof setInterval>);
    const clearSpy = vi.spyOn(globalThis, 'clearInterval').mockImplementation(() => undefined);
    const fixture = TestBed.createComponent(CollectePage);
    fixture.detectChanges();
    await Promise.resolve();

    expect(intervalSpy).toHaveBeenCalledWith(expect.any(Function), 10_000);
    expect(data.refreshCollector).toHaveBeenCalledTimes(1);
    expect(data.refreshCollection).toHaveBeenCalledTimes(1);

    const appel = intervalSpy.mock.calls.find(([, delai]) => delai === 10_000);
    expect(appel).toBeDefined();
    const rappel = appel?.[0] as unknown as () => void;
    rappel();
    await Promise.resolve();
    expect(data.refreshCollector).toHaveBeenCalledTimes(2);

    fixture.destroy();
    expect(clearSpy).toHaveBeenCalledWith(4242);
  });
});
