import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { Certificate, TeamMemberProfile, TeamMemberSkill } from '../models';
import { DataService } from './data.service';
import { ServerDataService } from '../server/server-data.service';

/**
 * Fiche d'équipe en mode serveur.
 *
 * Le défaut corrigé : l'encadrant lisait « Niveau non évalué » pour un
 * collaborateur pourtant certifié, et un poste et un service vides. Les
 * compétences et l'identité des membres sont lues sur l'espace
 * d'encadrement : le serveur filtre l'équipe et le consentement.
 */
describe('Fiche d’équipe — mode serveur', () => {
  let data: DataService;
  let teamSkills: ReturnType<typeof signal<TeamMemberSkill[]>>;
  let teamMembers: ReturnType<typeof signal<TeamMemberProfile[]>>;
  let certificats: ReturnType<typeof signal<Certificate[]>>;

  beforeEach(() => {
    localStorage.clear();
    teamSkills = signal<TeamMemberSkill[]>([
      {
        employeeId: 'emp-0003',
        code: 'angular',
        label: 'Angular',
        level: 70,
        target: 80,
        confidence: 0.95,
        source: 'CERTIFIED',
      },
    ]);
    teamMembers = signal<TeamMemberProfile[]>([
      {
        employeeId: 'emp-0003',
        name: 'Acceptance Approbation',
        jobTitle: 'Développeur serveur',
        department: 'Ingénierie',
        status: 'ACTIVE',
      },
    ]);
    certificats = signal<Certificate[]>([]);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: ServerDataService,
          useValue: {
            requests: signal([]),
            certificates: certificats,
            programs: signal([]),
            evaluationReports: signal([]),
            teamSkills,
            teamMembers,
          },
        },
      ],
    });
    data = TestBed.inject(DataService);
  });

  afterEach(() => localStorage.clear());

  it('affiche le niveau certifié du collaborateur, et non « non évalué »', () => {
    const equipe = data.supervisorTeam();

    expect(equipe).toHaveLength(1);
    expect(equipe[0].averageLevel).toBe(70);
    expect(equipe[0].skillsTracked).toBe(1);
    expect(equipe[0].skills?.[0].source).toBe('CERTIFIED');
  });

  it('affiche le poste et le service du collaborateur', () => {
    const equipe = data.supervisorTeam();

    expect(equipe[0].name).toBe('Acceptance Approbation');
    expect(equipe[0].jobTitle).toBe('Développeur serveur');
    expect(equipe[0].department).toBe('Ingénierie');
  });

  it('laisse « non évalué » quand le collaborateur n’a aucun niveau', () => {
    teamSkills.set([]);

    const equipe = data.supervisorTeam();

    expect(equipe[0].averageLevel).toBeNull();
    expect(equipe[0].skillsTracked).toBe(0);
  });
});
