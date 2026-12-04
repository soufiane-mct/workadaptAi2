import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { DataService } from '../core/data/data.service';
import { provideWorkAdaptApi } from '../core/api/api.provider';
import { HttpServerApi } from '../core/server/http-server.api';
import { ServerTokenStore } from '../core/server/server-token.store';
import { CollectePage } from './employee/collecte';
import { GapDetailPage } from './employee/gap-detail';

/**
 * Non-régression du niveau affiché et de la purge volontaire.
 *
 * Deux règles sont vérifiées ici :
 *
 * - un écart d'exposition n'affiche jamais un déficit, même nul ;
 * - une purge est irréversible pour les données brutes : elle exige une
 *   confirmation explicite, et une annulation ne touche à rien.
 */
describe('Niveau non évalué et purge volontaire', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('n’affiche pas de déficit pour un écart d’exposition', () => {
    TestBed.configureTestingModule({
      imports: [GapDetailPage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const data = TestBed.inject(DataService);
    const fixture = TestBed.createComponent(GapDetailPage);
    const gaps = data.gaps();
    vi.spyOn(data, 'gapById').mockReturnValue({
      ...gaps[0],
      basis: 'EXPOSITION',
      evaluated: false,
      currentLevel: 0,
      gap: 0,
    });
    fixture.componentRef.setInput('gapId', 'gap-1');
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('Non évalué');
    expect(texte).toContain('Exposition observée');
    expect(texte).toContain('Aucune maîtrise déduite');
  });

  it('affiche le déficit d’un écart vérifié', () => {
    TestBed.configureTestingModule({
      imports: [GapDetailPage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const data = TestBed.inject(DataService);
    const fixture = TestBed.createComponent(GapDetailPage);
    const gaps = data.gaps();
    vi.spyOn(data, 'gapById').mockReturnValue({
      ...gaps[0],
      basis: 'VERIFIED',
      evaluated: true,
      currentLevel: 45,
      gap: 35,
    });
    fixture.componentRef.setInput('gapId', 'gap-1');
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('35');
    expect(texte).not.toContain('Aucune maîtrise déduite');
  });

  it('exige une confirmation avant la purge des données de collecte', () => {
    TestBed.configureTestingModule({
      imports: [CollectePage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const data = TestBed.inject(DataService);
    const fixture = TestBed.createComponent(CollectePage);
    const component = fixture.componentInstance;
    const purgeSpy = vi.spyOn(data, 'purgeCollection');
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false);

    component.purge();

    expect(confirmSpy).toHaveBeenCalledOnce();
    expect(purgeSpy).not.toHaveBeenCalled();
    expect(component.message()).toContain('annulée');
  });

  it('purge les données après confirmation et rend le compte rendu', async () => {
    TestBed.configureTestingModule({
      imports: [CollectePage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const data = TestBed.inject(DataService);
    const fixture = TestBed.createComponent(CollectePage);
    const component = fixture.componentInstance;
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.spyOn(data, 'purgeCollection').mockResolvedValue({
      employeeId: 'emp-1',
      totalSupprime: 12,
      evenementsSupprimes: 10,
      executionsSupprimees: 1,
      preuvesSupprimees: 0,
      ecartsSupprimes: 1,
      estimationsSupprimees: 0,
      historiqueSupprime: 0,
      notificationsSupprimees: 0,
      jetonsRevoques: 1,
      conservees: { certificats: 2, consentements: 1 },
    });

    await component.purge();

    expect(component.message()).toContain('Purge effectuée');
    expect(component.purgeReport()?.totalSupprime).toBe(12);
    expect(component.purgeReport()?.conservees['certificats']).toBe(2);
  });
});

describe('Purge : appel HTTP', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ServerTokenStore, useClass: ServerTokenStore },
      ],
    });
  });

  afterEach(() => localStorage.clear());

  it('appelle la route de purge du profil avec le jeton du collaborateur', async () => {
    const jetons = TestBed.inject(ServerTokenStore);
    jetons.save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });
    const api = TestBed.runInInjectionContext(() => new HttpServerApi());

    const promesse = api.purgeCollection();
    const requete = TestBed.inject(HttpTestingController).expectOne(
      (candidat) => candidat.url.endsWith('/profil/collecte'),
    );

    expect(requete.request.method).toBe('DELETE');
    expect(requete.request.headers.get('Authorization')).toBe('Bearer access-1');
    requete.flush({
      employee_id: 'emp-1',
      total_supprime: 4,
      evenements_supprimes: 3,
      executions_supprimees: 1,
      preuves_supprimees: 0,
      ecarts_supprimes: 0,
      estimations_supprimees: 0,
      historique_supprime: 0,
      notifications_supprimees: 0,
      jetons_revoques: 0,
      conservees: { certificats: 1 },
    });
    await promesse;
  });
});
