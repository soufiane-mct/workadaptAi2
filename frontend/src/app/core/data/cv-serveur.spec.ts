import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';
import { toCvExtraction } from '../server/server.mappers';

/**
 * Dépôt du CV réel en mode serveur.
 *
 * Le serveur est l'autorité : le fichier transmis part tel quel, et c'est
 * l'analyse conservée par le serveur qui est affichée. L'interface ne
 * déduit jamais les compétences du nom du fichier.
 */
describe('Dépôt du CV — mode serveur', () => {
  let data: DataService;
  let uploadCv: ReturnType<typeof vi.fn>;

  const reponseServeur = {
    employee_id: 'emp-0010',
    first_name: 'Soufiane',
    last_name: 'Mechta',
    email: 'soufiane.mechta@workadapt.test',
    department: 'Ingénierie',
    job_title: 'Développeur',
    domain: 'DEV',
    tools: [],
    goals: null,
    cv: {
      fileName: 'CV ANALYSE.pdf',
      uploadedAt: '2026-12-09T08:00:00.000Z',
      nature: 'pdf',
      size: 42137,
      skills: ['Docker', 'Git'],
      tools: ['docker', 'gitlab'],
      competences: [
        { terme: 'docker', code: 'docker', libelle: 'Docker', lignes: [4, 9] },
        { terme: 'gitlab', code: 'cicd', libelle: 'CI/CD', lignes: [11] },
      ],
      text: 'Curriculum vitae…',
      texteTronque: false,
      experiences: [],
      certifications: [],
      projects: [],
    },
    past_trainings: [],
    preferences: {},
    onboarding_completed_at: '2026-12-09T08:00:00.000Z',
  };

  beforeEach(() => {
    localStorage.clear();
    // Le service serveur renvoie l'analyse du document, déjà convertie.
    uploadCv = vi.fn().mockResolvedValue(toCvExtraction(reponseServeur.cv));
    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            uploadCv,
            profile: signal(undefined),
            requests: signal([]),
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('transmet le fichier réel au serveur', async () => {
    const fichier = new File(['contenu du cv'], 'CV ANALYSE.pdf', {
      type: 'application/pdf',
    });

    await data.uploadCv(fichier);

    expect(uploadCv).toHaveBeenCalledTimes(1);
    expect(uploadCv.mock.calls[0][0]).toBe(fichier);
    expect(uploadCv.mock.calls[0][0].name).toBe('CV ANALYSE.pdf');
  });

  it('affiche les compétences réellement citées par le serveur', async () => {
    const fichier = new File(['contenu du cv'], 'CV ANALYSE.pdf', {
      type: 'application/pdf',
    });

    const analyse = await data.uploadCv(fichier);

    expect(analyse?.fileName).toBe('CV ANALYSE.pdf');
    expect(analyse?.skills).toEqual(['Docker', 'Git']);
    expect(analyse?.mentions?.[0].lignes).toEqual([4, 9]);
  });

  it('ne déduit jamais les compétences du nom du fichier', () => {
    // Un fichier dont le nom annonce « docker » ne doit produire aucune
    // compétence tant que le serveur n'a pas répondu.
    const analyse = toCvExtraction({ fileName: 'docker.pdf', competences: [] });

    expect(analyse.skills).toEqual([]);
    expect(analyse.mentions).toEqual([]);
  });

  it('conserve les lignes où le terme apparaît', () => {
    // Le relevé est vérifiable : chaque mention indique où elle se trouve.
    const analyse = toCvExtraction(reponseServeur.cv);

    expect(analyse.mentions).toHaveLength(2);
    expect(analyse.mentions?.[0]).toEqual({
      terme: 'docker',
      code: 'docker',
      libelle: 'Docker',
      lignes: [4, 9],
    });
    expect(analyse.nature).toBe('pdf');
    expect(analyse.size).toBe(42137);
  });
});
