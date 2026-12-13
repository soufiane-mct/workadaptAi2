import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { ReportExport } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { HrReportsPage } from './hr-reports';

/**
 * Rapports RH — téléchargement du fichier produit par le serveur.
 *
 * Le bouton « Télécharger » doit produire un **vrai fichier** quand le
 * serveur est l'autorité, et rester explicitement simulé en mode
 * démonstration : aucun export n'est inventé dans le navigateur.
 */
describe('Rapports RH — téléchargement réel', () => {
  let fixture: ComponentFixture<HrReportsPage>;
  let cliquer: () => void;

  const exportItem: ReportExport = {
    id: 'export-kpi',
    type: 'KPI',
    title: 'Synthèse des 13 KPI',
    period: 'Novembre 2026',
    scope: 'Organisation',
    format: 'CSV',
    generatedAt: '2026-11-30',
    records: 13,
  };

  function rendre(options: { serveur: boolean; contenu?: string }): void {
    const fakeData = {
      serverMode: options.serveur,
      reports: signal([exportItem]),
      needs: signal([]),
      certificationsAgregat: signal(undefined),
      issuedCertificates: signal([]),
      auditEntries: signal([]),
      kpis: signal([]),
      generateExport: vi.fn().mockResolvedValue({
        records: 13,
        content: options.contenu ?? 'Code;Libellé\nKPI-01;Adoption\n',
      }),
    };

    TestBed.configureTestingModule({
      imports: [HrReportsPage],
      providers: [
        provideRouter([]),
        { provide: DataService, useValue: fakeData },
      ],
    });

    fixture = TestBed.createComponent(HrReportsPage);
    fixture.detectChanges();
  }

  beforeEach(() => {
    cliquer = vi.fn();    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {
      cliquer();
    });
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: vi.fn().mockReturnValue('blob:test'),
      revokeObjectURL: vi.fn(),
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    fixture?.destroy();
  });

  it('télécharge le fichier réellement produit par le serveur', async () => {
    rendre({ serveur: true });

    await fixture.componentInstance.download(exportItem);
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('téléchargé');
    expect(texte).not.toContain('simulé');
    // Un lien de téléchargement a été déclenché avec un nom de fichier.
    expect(cliquer).toHaveBeenCalled();
  });

  it('annonce que rien n’est téléchargé en mode démonstration', async () => {
    rendre({ serveur: false });

    await fixture.componentInstance.download(exportItem);
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('simulé');
    expect(cliquer).not.toHaveBeenCalled();
  });

  it('produit un nom de fichier lisible et une extension cohérente', () => {
    rendre({ serveur: true });

    expect(fixture.componentInstance.slug('Synthèse des 13 KPI')).toBe('synthese-des-13-kpi');
    expect(fixture.componentInstance.extensionPour('CSV')).toBe('csv');
  });
});
