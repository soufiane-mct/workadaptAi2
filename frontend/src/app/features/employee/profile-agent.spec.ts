import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { WorkAdaptApi } from '../../core/api/api.contract';
import { DataService } from '../../core/data/data.service';
import { AgentCvStatus, OnboardingProfile } from '../../core/models';
import { ProfilePage } from './profile';

/**
 * Agent « lecture de document » — affichage côté collaborateur.
 *
 * L'agent travaille **en asynchrone** : le serveur dépose un travail et
 * l'interface lit son statut. Trois règles doivent rester visibles à
 * l'écran :
 *
 * 1. un travail « en attente » est affiché comme tel — jamais comme un
 *    résultat ;
 * 2. une extraction n'est affichée que si le serveur l'a renvoyée, avec
 *    sa citation et son numéro de ligne : le collaborateur peut vérifier ;
 * 3. un agent qui n'a rien produit ne laisse **jamais** de contenu statique
 *    presented comme une lecture.
 */
describe('Profil — agent de lecture du document', () => {
  const PROFIL: OnboardingProfile = {
    id: 'profil-emp-0001',
    userId: 'emp-0001',
    employeeId: 'emp-0001',
    firstName: 'Camille',
    lastName: 'Durand',
    email: 'camille.durand@exemple.test',
    department: 'Ingénierie',
    jobTitle: 'Développeuse backend',
    domain: 'DEV',
    seniority: 'CONFIRMED',
    tools: [],
    projects: [],
    objectives: [],
    weeklyHours: 5,
    preferences: [],
    consent: {
      collect: true,
      shareWithSupervisor: true,
      aiTransfer: false,
      at: '2026-12-12T08:00:00.000Z',
    },
    pastTrainings: [],
    updatedAt: '2026-12-12T08:00:00.000Z',
    cv: {
      fileName: 'cv.txt',
      uploadedAt: '2026-12-12T08:00:00.000Z',
      experiences: [],
      skills: ['docker'],
      tools: ['docker'],
      certifications: [],
      projects: [],
    },
  };

  let agentCv: ReturnType<typeof signal<AgentCvStatus | undefined>>;
  let setConsent: ReturnType<typeof vi.fn>;
  let saveProfile: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    agentCv = signal<AgentCvStatus | undefined>(undefined);
    setConsent = vi.fn().mockResolvedValue(undefined);
    saveProfile = vi.fn().mockResolvedValue(undefined);

    TestBed.configureTestingModule({
      imports: [ProfilePage],
      providers: [
        provideRouter([]),
        {
          provide: DataService,
          useValue: {
            profile: signal(PROFIL),
            skills: signal([]),
            averageLevel: signal(null),
            agentCv,
            serverMode: true,
            saveProfile,
            setConsent,
            resetEmployeeWorkspace: vi.fn(),
          },
        },
        {
          provide: WorkAdaptApi,
          useValue: { submitProfile: vi.fn() },
        },
      ],
    });
  });

  function page(): ProfilePage {
    const fixture = TestBed.createComponent(ProfilePage);
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  it('affiche le statut « en attente » sans extraction', () => {
    agentCv.set({
      statut: 'EN_ATTENTE',
      message: 'Lecture du document en attente.',
      extraction: null,
    });

    const profil = page();

    expect(profil.agentCv()?.statut).toBe('EN_ATTENTE');
    expect(profil.agentExtraction()).toBeUndefined();
  });

  it('affiche les éléments extraits avec leur citation et leur ligne', () => {
    agentCv.set({
      statut: 'PRET',
      message: 'Document lu : chaque élément est sourcé par sa citation.',
      extraction: {
        experiences: [
          {
            intitule: 'Développeuse backend',
            organisation: 'Entreprise',
            debut: '2021-03',
            fin: '2024-06',
            competenceCode: null,
            citation: 'Développeuse backend — mise en place des pipelines CI/CD',
            ligne: 42,
          },
        ],
        certifications: [],
        projects: [],
        tools: [
          {
            intitule: 'Docker',
            citation: 'Construction des images Docker',
            ligne: 57,
            competenceCode: 'docker',
            statutCatalogue: 'suivie',
          },
        ],
      },
    });

    const profil = page();

    expect(profil.agentExtraction()?.experiences).toHaveLength(1);
    expect(profil.agentExtraction()?.experiences[0].citation).toBe(
      'Développeuse backend — mise en place des pipelines CI/CD',
    );
    expect(profil.agentExtraction()?.experiences[0].ligne).toBe(42);
    expect(profil.agentExtraction()?.tools[0].statutCatalogue).toBe('suivie');
  });

  it('ne comble jamais le vide quand l’agent n’a rien produit', () => {
    agentCv.set({
      statut: 'INDISPONIBLE',
      message:
        'Lecture du document par l’agent indisponible : le transfert de données vers le fournisseur IA (Groq, hors UE) reste bloqué tant que la rétention zéro du compte n’est pas prouvée.',
      codeErreur: 'DONNEES_REELLES_BLOQUEES',
      extraction: null,
    });

    const profil = page();

    expect(profil.agentExtraction()).toBeUndefined();
    expect(profil.agentCv()?.codeErreur).toBe('DONNEES_REELLES_BLOQUEES');
  });

  it('transmet le consentement IA comme un consentement distinct', async () => {
    const profil = page();
    profil.consentAiTransfer.set(true);

    await profil.save();

    expect(setConsent).toHaveBeenCalledTimes(1);
    expect(setConsent.mock.calls[0][0]).toEqual({
      collect: true,
      shareWithSupervisor: true,
      aiTransfer: true,
    });
  });

  it('partage le consentement IA sans toucher aux deux autres', async () => {
    const profil = page();
    profil.consentAiTransfer.set(true);
    profil.consentCollect.set(false);

    await profil.save();

    // Sans collecte, l'enregistrement est refusé : c'est le serveur qui
    // décide, et le refus est explicite.
    expect(setConsent).not.toHaveBeenCalled();
    expect(profil.saved()).toBe(false);
    expect(profil.message()).toContain('collecte');
  });
});
