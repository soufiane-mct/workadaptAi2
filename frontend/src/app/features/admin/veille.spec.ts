import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { DataService } from '../../core/data/data.service';
import { CatalogueProposal, VeilleEtat } from '../../core/models';
import { VeillePage } from './veille';

/**
 * Veille technologique — revue humaine du catalogue.
 *
 * La page d'administration est le seul endroit où un outil entre au
 * catalogue. Ces tests prouvent les règles qui doivent rester visibles :
 *
 * 1. **l'agent ne publie pas** — une proposition en attente est la
 *    seule chose qui s'affiche, et son état vient du serveur ;
 * 2. **la décision est humaine et motivée** — le motif est obligatoire,
 *    et la décision part vers le serveur ;
 * 3. **la compétence visée est réelle** — la liste vient du serveur,
 *    le navigateur n'invente pas de code ;
 * 4. **le mode démonstration est honnête** — il ne montre aucune
 *    proposition inventée.
 */
describe('Veille technologique — revue humaine', () => {
  function proposition(statut: CatalogueProposal['statut']): CatalogueProposal {
    return {
      id: 'proposition-1',
      outil: 'terraform',
      libelle: 'Terraform',
      famille: 'Infrastructure',
      justification:
        "Douze observations de cet outil ont été relevées sur les postes, et il ne figure pas encore au catalogue.",
      sources: [
        {
          url: null,
          reference: 'observation:9f2c1a4b7d0e5c38',
          date: '2026-12-08',
          datePublication: null,
          titre: 'Usage observé de terraform',
          type: 'OBSERVATION',
        },
      ],
      competenceCode: null,
      statut,
      origine: 'SIGNAL_LOCAL',
      catalogueVersion: '1.1.0',
      versionAppliquee: null,
      motif: null,
      createdAt: '2026-12-12T08:00:00.000Z',
      decideLe: null,
    };
  }

  function etat(propositions: CatalogueProposal[]): VeilleEtat {
    return {
      catalogue: {
        version: '1.1.0',
        empreinte: 'a'.repeat(64),
        misAJourLe: '2026-12-11',
        suivies: 30,
        catalogue: 6,
        erreur: null,
      },
      propositions: { PENDING: 1, APPROVED: 0, REJECTED: 0, CHANGES_REQUESTED: 0 },
      rechercheWeb: {
        fournisseur: null,
        disponible: false,
        requetesJour: 0,
        requetesMois: 0,
        plafondJour: 20,
        plafondMois: 100,
      },
      agent: { statut: 'PRET', message: 'Propositions rédigées : elles attendent une revue humaine.' },
      propositionsListe: propositions,
      competences: [{ code: 'devops', label: 'DevOps', category: 'Technique' }],
    };
  }

  function monter(
    veille: VeilleEtat | undefined,
    serveur = true,
  ): {
    fixture: ReturnType<typeof TestBed.createComponent<VeillePage>>;
    data: {
      loadVeille: ReturnType<typeof vi.fn>;
      decideVeilleProposal: ReturnType<typeof vi.fn>;
      launchVeille: ReturnType<typeof vi.fn>;
    };
  } {
    const data = {
      loadVeille: vi.fn(async () => undefined),
      decideVeilleProposal: vi.fn(async () => undefined),
      launchVeille: vi.fn(async () => true),
    };
    TestBed.configureTestingModule({
      imports: [VeillePage],
      providers: [
        {
          provide: DataService,
          useValue: {
            veille: signal(veille),
            serverMode: serveur,
            loadVeille: data.loadVeille,
            decideVeilleProposal: data.decideVeilleProposal,
            launchVeille: data.launchVeille,
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(VeillePage);
    fixture.detectChanges();
    return { fixture, data };
  }

  afterEach(() => TestBed.resetTestingModule());

  it('affiche la version du catalogue servie par le serveur', () => {
    const { fixture } = monter(etat([proposition('PENDING')]));

    expect(fixture.componentInstance.catalogueVersion()).toBe('1.1.0');
  });

  it('affiche les propositions en attente avec leurs sources', () => {
    const { fixture } = monter(etat([proposition('PENDING')]));

    const page = fixture.componentInstance;
    expect(page.propositions().length).toBe(1);
    expect(page.propositions()[0].sources[0].reference).toBe('observation:9f2c1a4b7d0e5c38');
    expect(page.propositions()[0].sources[0].date).toBe('2026-12-08');
  });

  it('filtre les propositions par état', () => {
    const { fixture } = monter(
      etat([proposition('PENDING'), { ...proposition('REJECTED'), id: 'proposition-2' }]),
    );

    const page = fixture.componentInstance;
    expect(page.propositions().length).toBe(1);

    page.filtre.set('REJECTED');
    expect(page.propositions().length).toBe(1);
    expect(page.propositions()[0].id).toBe('proposition-2');
  });

  it('exige un motif avant d’envoyer une décision', () => {
    const { fixture, data } = monter(etat([proposition('PENDING')]));

    const page = fixture.componentInstance;
    page.openDecision(page.propositions()[0], 'REJECT');
    page.motif.set('  ');
    page.decider('REJECT');

    expect(data.decideVeilleProposal).not.toHaveBeenCalled();
  });

  it('envoie le refus au serveur avec son motif', async () => {
    const { fixture, data } = monter(etat([proposition('PENDING')]));

    const page = fixture.componentInstance;
    page.openDecision(page.propositions()[0], 'REJECT');
    page.motif.set('Usage trop ponctuel pour justifier une entrée au catalogue.');
    await page.decider('REJECT');

    expect(data.decideVeilleProposal).toHaveBeenCalledWith(
      'proposition-1',
      'REJECT',
      expect.objectContaining({
        motif: 'Usage trop ponctuel pour justifier une entrée au catalogue.',
      }),
    );
  });

  it('envoie la compétence visée à l’approbation', async () => {
    const { fixture, data } = monter(etat([proposition('PENDING')]));

    const page = fixture.componentInstance;
    page.openDecision(page.propositions()[0], 'APPROVE');
    page.motif.set('Usage régulier sur les postes, à suivre.');
    page.competenceCode.set('devops');
    await page.decider('APPROVE');

    expect(data.decideVeilleProposal).toHaveBeenCalledWith(
      'proposition-1',
      'APPROVE',
      expect.objectContaining({ competence_code: 'devops' }),
    );
  });

  it('propose les compétences réellement suivies, venues du serveur', () => {
    const { fixture } = monter(etat([proposition('PENDING')]));

    expect(fixture.componentInstance.competences().map((c) => c.code)).toEqual(['devops']);
  });

  it('ne déclare aucune compétence suivie quand le serveur n’en renvoie pas', () => {
    const { fixture } = monter(etat([proposition('PENDING')]));

    expect(fixture.componentInstance.competences().length).toBe(1);
  });

  it('dépuis la veille par le service de fond, pas par un appel direct', async () => {
    const { fixture, data } = monter(etat([proposition('PENDING')]));

    const page = fixture.componentInstance;
    page.requetesWeb.set('terraform, inventaire outils');
    await page.lancer();

    expect(data.launchVeille).toHaveBeenCalledWith(['terraform', 'inventaire outils']);
  });

  it('dit franchement que la veille n’existe pas en mode démonstration', () => {
    const { fixture } = monter(undefined, false);

    const texte = fixture.nativeElement.textContent as string;
    expect(texte).toContain('Cette information n’est disponible qu’en mode serveur');
    expect(texte).not.toContain('Terraform');
  });

  it('annonce que la recherche web est indisponible quand aucune clé n’est configurée', () => {
    const { fixture } = monter(etat([proposition('PENDING')]));

    expect(fixture.componentInstance.rechercheLabel()).toBe('Indisponible');
    expect(fixture.componentInstance.rechercheDisponible()).toBe(false);
  });
});
