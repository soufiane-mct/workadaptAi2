import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { computed, signal } from '@angular/core';
import { vi } from 'vitest';
import { DataService } from '../core/data/data.service';
import { SkillEstimate, TrainingRequest } from '../core/models';
import { provideWorkAdaptApi } from '../core/api/api.provider';
import { ProfilePage } from './employee/profile';
import { ManagerDashboard } from './supervisor/manager-dashboard';
import { ValidationDetail } from './supervisor/validation-detail';
import { ValidationsPage } from './supervisor/validations';

/**
 * Règles d'affichage : un fait est rattaché à un identifiant technique, et
 * l'origine d'un niveau est toujours dite.
 *
 * Deux corrections de la recette réelle sont vérifiées ici :
 *
 * - **B9 / I9** — deux collaborateurs distincts portent le même nom affiché
 *   (`emp-0001` et `emp-0010`, tous deux « Soufiane Mechta »). Une décision
 *   d'encadrement prise sur le seul nom affiché peut donc viser la mauvaise
 *   personne : les écrans d'encadrement affichent désormais l'identifiant
 *   technique à côté du nom.
 * - **C6** — une compétence déclarée ou observée n'est pas un niveau
 *   vérifié. L'interface dit donc la source du niveau (« Observé »,
 *   « Déclaré », « Évalué », « Certifié ») au lieu de présenter tout niveau
 *   comme validé.
 */

const DEMANDE: TrainingRequest = {
  id: 'demande-1',
  employeeId: 'emp-0010',
  employeeName: 'Soufiane Mechta',
  gapId: 'ecart-1',
  skillCode: 'docker',
  skillLabel: 'Docker',
  subject: 'Conteneurisation',
  objective: 'Fiabiliser la chaîne de livraison conteneurisée.',
  domain: 'DEV',
  format: 'INTERACTIVE',
  levelFrom: 45,
  levelTo: 80,
  status: 'PENDING',
  requestedAt: '2026-12-08T00:00:00.000Z',
  trainingId: 'prg-1',
  progressPercent: 0,
};

function donneesService(requests: TrainingRequest[]) {
  const pile = signal<TrainingRequest[]>(requests);
  return {
    requests: pile.asReadonly(),
    pendingRequests: computed(() => pile().filter((item) => item.status === 'PENDING')),
    supervisorInProgress: computed(() =>
      pile().filter((item) => item.status === 'IN_PROGRESS'),
    ),
    supervisorReports: vi.fn(() => []),
    queuedGaps: signal([]),
    supervisorTeam: vi.fn(() => []),
    loading: signal(false),
    parcoursTitle: vi.fn((id: string) => id),
    programFor: vi.fn(() => undefined),
    requestById: vi.fn((id: string) => pile().find((item) => item.id === id)),
    auditFor: vi.fn(() => []),
    skills: signal<SkillEstimate[]>([]),
    averageLevel: signal<number | null>(null),
    // L'agent de lecture du document : aucun travail n'est demandé ici,
    // l'interface affiche donc l'indisponibilité — jamais un contenu
    // statique présenté comme une lecture.
    agentCv: signal(undefined),
    profile: signal({
      firstName: 'Soufiane',
      lastName: 'Mechta',
      email: 'soufiane.mechta@workadapt.test',
      department: 'Ingénierie',
      jobTitle: 'Développeur',
      domain: 'DEV' as const,
      seniority: 'CONFIRME' as const,
      weeklyHours: 40,
      tools: ['Docker'],
      projects: [],
      objectives: [],
      preferences: [] as never[],
      consent: { collect: true, shareWithSupervisor: false, updatedAt: '' },
      pastTrainings: [],
      cv: {
        fileName: 'cv.txt',
        uploadedAt: '2026-12-08T00:00:00.000Z',
        experiences: [],
        skills: ['Docker'],
        tools: ['docker'],
        certifications: [],
        projects: [],
        catalogue: [
          {
            terme: 'postgresql',
            libelle: 'PostgreSQL',
            famille: 'Base de données',
            lignes: [12, 48],
          },
        ],
      },
    }),
  };
}

describe('Identifiant technique et origine du niveau', () => {
  afterEach(() => vi.restoreAllMocks());

  describe('File de validation', () => {
    it('affiche l’identifiant technique à côté du nom affiché', () => {
      TestBed.configureTestingModule({
        imports: [ValidationsPage],
        providers: [
          provideRouter([]),
          { provide: DataService, useValue: donneesService([DEMANDE]) },
        ],
      });

      const fixture = TestBed.createComponent(ValidationsPage);
      fixture.detectChanges();

      const texte = fixture.nativeElement.textContent as string;
      expect(texte).toContain('Soufiane Mechta');
      expect(texte).toContain('emp-0010');
    });
  });

  describe('Détail d’une validation', () => {
    it('affiche l’identifiant technique du collaborateur', () => {
      TestBed.configureTestingModule({
        imports: [ValidationDetail],
        providers: [
          provideRouter([]),
          { provide: DataService, useValue: donneesService([DEMANDE]) },
        ],
      });

      const fixture = TestBed.createComponent(ValidationDetail);
      fixture.componentRef.setInput('requestId', 'demande-1');
      fixture.detectChanges();

      const texte = fixture.nativeElement.textContent as string;
      expect(texte).toContain('Soufiane Mechta');
      expect(texte).toContain('emp-0010');
    });
  });

  describe('Tableau de bord de l’encadrant', () => {
    it('affiche l’identifiant technique dans la file de validation', () => {
      TestBed.configureTestingModule({
        imports: [ManagerDashboard],
        providers: [
          provideRouter([]),
          { provide: DataService, useValue: donneesService([DEMANDE]) },
        ],
      });

      const fixture = TestBed.createComponent(ManagerDashboard);
      fixture.detectChanges();

      const texte = fixture.nativeElement.textContent as string;
      expect(texte).toContain('Soufiane Mechta');
      expect(texte).toContain('emp-0010');
    });
  });

  describe('Fiche profil', () => {
    it('distingue déclaré, évalué et certifié', () => {
      const donnees = donneesService([]);
      donnees.skills.set([
        {
          employeeId: 'emp-0010',
          code: 'docker',
          label: 'Docker',
          category: 'Infrastructure',
          level: 45,
          target: 80,
          confidence: 0.72,
          trend: 1,
          source: 'OBSERVED',
          evaluated: false,
          evidence: [],
          lastAssessed: undefined,
          updatedAt: '2026-12-08T00:00:00.000Z',
        },
        {
          employeeId: 'emp-0010',
          code: 'cicd',
          label: 'CI/CD',
          category: 'Industrialisation',
          level: 70,
          target: 80,
          confidence: 0.95,
          trend: 1,
          source: 'CERTIFIED',
          evaluated: true,
          evidence: [],
          lastAssessed: '2026-12-01T00:00:00.000Z',
          updatedAt: '2026-12-01T00:00:00.000Z',
        },
      ]);

      TestBed.configureTestingModule({
        imports: [ProfilePage],
        providers: [
          provideRouter([]),
          provideWorkAdaptApi(),
          { provide: DataService, useValue: donnees },
        ],
      });

      const fixture = TestBed.createComponent(ProfilePage);
      fixture.detectChanges();

      const texte = fixture.nativeElement.textContent as string;
      expect(texte).toContain('Observé');
      expect(texte).toContain('Certifié');
    });

    it('trace les outils cités sans compétence suivie', () => {
      const donnees = donneesService([]);

      TestBed.configureTestingModule({
        imports: [ProfilePage],
        providers: [
          provideRouter([]),
          provideWorkAdaptApi(),
          { provide: DataService, useValue: donnees },
        ],
      });

      const fixture = TestBed.createComponent(ProfilePage);
      fixture.detectChanges();

      const texte = fixture.nativeElement.textContent as string;
      expect(texte).toContain('Outils cités sans compétence suivie');
      expect(texte).toContain('PostgreSQL');
      expect(texte).toContain('Base de données');
    });
  });
});
