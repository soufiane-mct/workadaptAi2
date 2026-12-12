import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AuthService } from '../../core/auth/auth.service';
import { ServerApi } from '../../core/server/server.contract';
import { OriginsPage } from './origins';

/**
 * « Comment sont produits vos résultats ».
 *
 * La page ne compose rien : elle restitue la provenance décidée par le
 * serveur. Un contenu statique ne doit jamais porter l'étiquette « modèle ».
 */
describe('Origine des résultats', () => {
  let fixture: ComponentFixture<OriginsPage>;
  let component: OriginsPage;
  let api: { origins: ReturnType<typeof vi.fn> };

  beforeEach(async () => {
    api = {
      origins: vi.fn().mockResolvedValue({
        employee_id: 'emp-1',
        contenus: [
          {
            type: 'ECART',
            reference: 'gap-1',
            titre: 'Docker',
            origin: 'DETERMINISTE',
            model: null,
            version: null,
            generated_at: '2026-12-12T09:00:00Z',
            libelle: 'Explication calculée par les règles du serveur',
          },
          {
            type: 'PARCOURS',
            reference: 'prog-1',
            titre: 'Parcours Docker',
            origin: 'AGENT',
            model: 'openai/gpt-oss-120b',
            version: 2,
            generated_at: '2026-12-12T10:00:00Z',
            libelle: 'Curriculum composé par le modèle openai/gpt-oss-120b',
          },
        ],
        resume: { total: 2, par_origine: { DETERMINISTE: 1, AGENT: 1 }, produits_par_un_modele: 1 },
      }),
    };

    await TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: AuthService, useValue: { serverMode: true } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(OriginsPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('demande la provenance au serveur', async () => {
    await fixture.whenStable();

    expect(api.origins).toHaveBeenCalled();
    expect(component.contenus().length).toBe(2);
  });

  it('sépare les contenus produits par un modèle des règles du serveur', async () => {
    await fixture.whenStable();

    expect(component.produits().length).toBe(1);
    expect(component.deterministes().length).toBe(1);
  });

  it('nomme le modèle réellement utilisé', async () => {
    await fixture.whenStable();

    expect(component.produits()[0].model).toBe('openai/gpt-oss-120b');
    expect(component.produits()[0].version).toBe(2);
  });

  it('affiche l’erreur du serveur quand la lecture échoue', async () => {
    api.origins.mockRejectedValue(new Error('Service indisponible.'));

    await component.load();

    expect(component.error()).not.toBe('');
  });

  it('distingue visuellement les deux origines', () => {
    expect(component.originClass('AGENT')).toContain('wa-chip--agent');
    expect(component.originClass('DETERMINISTE')).toContain('wa-chip--neutral');
  });
});
