import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Certificate } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { CertificatesPage } from './certificates';

/**
 * Certificats — vérification par numéro de série.
 *
 * La vérification est une opération **serveur** : elle distingue un
 * certificat valide, révoqué et inconnu. En mode démonstration, la route
 * n'existe pas : l'interface doit le dire, jamais inventer un verdict.
 */
describe('Certificats — vérification par numéro de série', () => {
  let fixture: ComponentFixture<CertificatesPage>;

  const certificat: Certificate = {
    id: 'certificat-1',
    requestId: 'demande-1',
    trainingId: 'demande-1',
    evaluationId: 'epreuve-1',
    employeeId: 'emp-0001',
    employeeName: 'Camille Martin',
    formationTitle: 'Docker pour l’équipe',
    skillLabel: 'Docker',
    method: 'KNOWLEDGE_TEST',
    score: 88,
    levelBefore: 40,
    levelAfter: 62,
    criteriaValidated: [],
    issuedAt: '2026-01-01T00:00:00.000Z',
    format: 'PRACTICAL',
    serial: 'WA-2026-000123',
    revokedAt: null,
    revokedReason: null,
  };

  function rendre(
    options: {
      certificats?: Certificate[];
      verifier?: ReturnType<typeof vi.fn>;
    } = {},
  ): void {
    const fakeData = {
      myCertificates: signal(options.certificats ?? [certificat]),
      myIssuedCertificates: signal(options.certificats ?? [certificat]),
      verifyCertificate:
        options.verifier ??
        vi.fn().mockResolvedValue({
          status: 'VALIDE',
          serial: 'WA-2026-000123',
          skillLabel: 'Docker',
          formationTitle: 'Docker pour l’équipe',
          issuedAt: '2026-01-01T00:00:00.000Z',
          revokedAt: null,
        }),
    };

    TestBed.configureTestingModule({
      imports: [CertificatesPage],
      providers: [
        provideRouter([]),
        { provide: DataService, useValue: fakeData },
      ],
    });

    fixture = TestBed.createComponent(CertificatesPage);
    fixture.detectChanges();
  }

  function saisir(serie: string): void {
    const champ = fixture.nativeElement.querySelector(
      'input[name="serial"]',
    ) as HTMLInputElement;
    champ.value = serie;
    champ.dispatchEvent(new Event('input'));
    fixture.detectChanges();
  }

  function soumettre(): Promise<void> {
    fixture.componentInstance.verify(new Event('submit'));
    fixture.detectChanges();
    return Promise.resolve();
  }

  afterEach(() => {
    fixture?.destroy();
  });

  it('affiche le numéro de série porté par le certificat', () => {
    rendre();
    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('WA-2026-000123');
  });

  it('signale un certificat révoqué', () => {
    rendre({
      certificats: [{ ...certificat, revokedAt: '2026-02-01T00:00:00.000Z' }],
    });
    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('Révoqué');
  });

  it('demande au serveur le verdict du numéro de série saisi', async () => {
    const verifier = vi.fn().mockResolvedValue({
      status: 'VALIDE',
      serial: 'WA-2026-000123',
      skillLabel: 'Docker',
      formationTitle: 'Docker pour l’équipe',
      issuedAt: '2026-01-01T00:00:00.000Z',
      revokedAt: null,
    });
    rendre({ verifier });

    saisir('WA-2026-000123');
    await soumettre();
    fixture.detectChanges();

    expect(verifier).toHaveBeenCalledWith('WA-2026-000123');
    expect(fixture.nativeElement.textContent).toContain('Certificat valide');
  });

  it('distingue un certificat révoqué', async () => {
    const verifier = vi.fn().mockResolvedValue({
      status: 'REVOQUE',
      serial: 'WA-2026-000123',
      skillLabel: 'Docker',
      formationTitle: 'Docker pour l’équipe',
      issuedAt: '2026-01-01T00:00:00.000Z',
      revokedAt: '2026-02-01T00:00:00.000Z',
    });
    rendre({ verifier });

    saisir('WA-2026-000123');
    await soumettre();
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Certificat révoqué');
  });

  it('ne fabrique aucun verdict quand le serveur ne peut pas vérifier', async () => {
    const verifier = vi.fn().mockResolvedValue(undefined);
    rendre({ verifier });

    saisir('WA-2026-000123');
    await soumettre();
    fixture.detectChanges();

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('mode démonstration');
    expect(texte).not.toContain('Certificat valide');
  });
});
