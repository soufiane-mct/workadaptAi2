import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { DataService } from '../../core/data/data.service';
import { InterviewRelance } from '../../core/models';
import { InterviewPage } from './interview';

/**
 * Entretien — relance servie par le serveur.
 *
 * Le serveur est l'autorité de la relance : il compte les relances, refuse
 * la troisième, et décide si un travail part dans la file. La question
 * affichée porte **son étiquette** : une question produite par les règles
 * déterministes du serveur ne doit jamais ressembler à une analyse de
 * modèle.
 */
describe('Entretien — relance servie par le serveur', () => {
  const SCRIPT_SERVEUR = [
    {
      id: 'daily',
      theme: 'Pratiques quotidiennes',
      prompt: 'Question servie par le serveur.',
      hint: 'Indication servie par le serveur.',
      keywords: ['conteneur', 'docker', 'pipeline'],
    },
  ];

  const VAGUE = 'Je fais beaucoup de choses, ca depend des jours et des activites.';

  let requestRelance: ReturnType<typeof vi.fn>;
  let saveInterview: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    requestRelance = vi.fn();
    saveInterview = vi.fn().mockResolvedValue(undefined);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: DataService,
          useValue: {
            serverMode: true,
            profile: () => ({ firstName: 'Camille' }),
            interviewScript: () => SCRIPT_SERVEUR,
            interview: signal(undefined),
            requestRelance,
            saveInterview,
          },
        },
      ],
    });
  });

  function page(): InterviewPage {
    const instance = TestBed.runInInjectionContext(() => new InterviewPage());
    TestBed.tick();
    return instance;
  }

  function waitForAgent(): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, 800));
  }

  function relance(partial: Partial<InterviewRelance> = {}): InterviewRelance {
    return {
      theme: 'daily',
      question: 'Précisez un exemple concret qui mobilise conteneur, docker, pipeline.',
      source: 'deterministe',
      libelle:
        'Question de relance du serveur (règles déterministes, aucune inférence automatique).',
      statut: 'EN_ATTENTE',
      relance: 1,
      maxRelances: 2,
      ...partial,
    };
  }

  it('demande la relance au serveur quand la réponse reste déclarative', async () => {
    requestRelance.mockResolvedValue(relance());
    const entretien = page();

    entretien.draft.set(VAGUE);
    entretien.send();
    await waitForAgent();

    expect(requestRelance).toHaveBeenCalledTimes(1);
    expect(requestRelance.mock.calls[0][0]).toBe('daily');
    expect(requestRelance.mock.calls[0][1]).toBe(VAGUE);
  });

  it('affiche la question du serveur avec son étiquette', async () => {
    requestRelance.mockResolvedValue(relance());
    const entretien = page();

    entretien.draft.set(VAGUE);
    entretien.send();
    await waitForAgent();

    const courante = entretien.relanceCourante();
    expect(courante?.question).toContain('exemple concret');
    expect(courante?.source).toBe('deterministe');
    expect(courante?.libelle).toContain('déterministes');
    expect(courante?.libelle).toContain('inférence automatique');
  });

  it('distingue la question produite par l’agent', async () => {
    requestRelance.mockResolvedValue(
      relance({
        question: 'Quel outil avez-vous utilisé pour cette mise en place ?',
        source: 'agent',
        libelle: 'Question de relance formulée par l’agent.',
        statut: 'PRET',
      }),
    );
    const entretien = page();

    entretien.draft.set(VAGUE);
    entretien.send();
    await waitForAgent();

    const courante = entretien.relanceCourante();
    expect(courante?.source).toBe('agent');
    expect(courante?.libelle).toContain('agent');
  });

  it('n’affiche aucune relance quand le serveur n’en renvoie pas', async () => {
    requestRelance.mockResolvedValue(undefined);
    const entretien = page();

    entretien.draft.set(VAGUE);
    entretien.send();
    await waitForAgent();

    expect(entretien.relanceCourante()).toBeUndefined();
    // La relance reste comptée : c'est le serveur qui compte, et la
    // demande a bien eu lieu.
    expect(entretien.relanceCount('daily')).toBe(1);
  });

  it("relit la relance jusqu'à ce que la question de l'agent soit prête", async () => {
    const refreshRelance = vi.fn().mockResolvedValue(
      relance({
        question: 'Quel outil avez-vous utilisé pour cette mise en place ?',
        source: 'agent',
        libelle: "Question de relance formulée par l'agent.",
        statut: 'PRET',
      }),
    );
    requestRelance.mockResolvedValue(relance());
    TestBed.overrideProvider(DataService, {
      useValue: {
        serverMode: true,
        profile: () => ({ firstName: 'Camille' }),
        interviewScript: () => SCRIPT_SERVEUR,
        interview: signal(undefined),
        requestRelance,
        refreshRelance,
        saveInterview,
      },
    });
    const entretien = page();

    entretien.draft.set(VAGUE);
    entretien.send();
    await waitForAgent();
    // La première réponse du serveur est déterministe et en attente : la
    // page relit la relance après deux secondes pour afficher la question
    // de l'agent dès qu'elle est prête.
    expect(entretien.relanceCourante()?.source).toBe('deterministe');
    await new Promise((resolve) => setTimeout(resolve, 2400));

    expect(refreshRelance).toHaveBeenCalledWith('daily');
    expect(entretien.relanceCourante()?.source).toBe('agent');
    expect(entretien.relanceCourante()?.libelle).toContain('agent');
  });

  it('transmet le nombre de relances à l’enregistrement', async () => {
    requestRelance.mockResolvedValue(relance());
    const entretien = page();

    entretien.draft.set(VAGUE);
    entretien.send();
    await waitForAgent();

    entretien.skip();
    await waitForAgent();

    expect(saveInterview).toHaveBeenCalledTimes(1);
    expect(saveInterview.mock.calls[0][0].relances).toEqual({ daily: 1 });
  });
});
