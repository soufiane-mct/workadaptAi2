import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { DataService } from '../../core/data/data.service';
import { InterviewPage } from './interview';

/**
 * Entretien de diagnostic — mode serveur.
 *
 * Le serveur est l'autorité : il sert le questionnaire, conserve les
 * réponses et recalcule le diagnostic. L'interface ne pose jamais une
 * question que le serveur ne connaît pas, et n'affiche jamais un score
 * qu'elle aurait calculé elle-même.
 */
describe('Entretien — mode serveur', () => {
  const SCRIPT_SERVEUR = [
    {
      id: 'daily',
      theme: 'Pratiques quotidiennes',
      prompt: 'Question servie par le serveur.',
      hint: 'Indication servie par le serveur.',
      keywords: ['docker', 'test'],
    },
    {
      id: 'recent',
      theme: 'Résolution de problème',
      prompt: 'Deuxième question servie par le serveur.',
      hint: 'Autre indication.',
      keywords: ['cause', 'logs'],
    },
  ];

  let saveInterview: ReturnType<typeof vi.fn>;
  let session: ReturnType<typeof signal>;

  beforeEach(() => {
    saveInterview = vi.fn().mockResolvedValue({
      id: 'session-1',
      at: '2026-12-09T08:00:00.000Z',
      answers: { daily: 'une réponse' },
      statuses: { daily: 'VALIDE' },
      diagnostic: {
        id: 'diag-serveur',
        at: '2026-12-09T08:00:00.000Z',
        quizScore: 61,
        scenarioScore: 42,
        globalScore: 54,
        strengths: ['Point d’appui calculé par le serveur'],
        watchpoints: [],
        actions: [],
      },
      citations: [],
    });
    session = signal(undefined);

    TestBed.configureTestingModule({
      providers: [
        {
          provide: DataService,
          useValue: {
            serverMode: true,
            profile: () => ({ firstName: 'Soufiane' }),
            interviewScript: () => SCRIPT_SERVEUR,
            interview: session,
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

  it('pose les questions servies par le serveur', () => {
    const entretien = page();

    expect(entretien.script()).toEqual(SCRIPT_SERVEUR);
    expect(entretien.current().prompt).toBe('Question servie par le serveur.');
  });

  it('transmet les réponses et affiche le diagnostic calculé par le serveur', async () => {
    const entretien = page();
    entretien.skip();
    entretien.skip();

    expect(saveInterview).toHaveBeenCalledTimes(1);
    expect(saveInterview.mock.calls[0][0].statuses).toEqual({
      daily: 'PASSEE',
      recent: 'PASSEE',
    });

    await new Promise((resoudre) => setTimeout(resoudre, 0));

    expect(entretien.finished()).toBe(true);
    expect(entretien.savedByServer()).toBe(true);
    // Le score affiché est celui du serveur, pas un score local.
    expect(entretien.result()?.globalScore).toBe(54);
    expect(entretien.result()?.strengths).toEqual(['Point d’appui calculé par le serveur']);
  });

  it('relit un entretien conservé par le serveur', () => {
    session.set({
      id: 'session-1',
      at: '2026-12-09T08:00:00.000Z',
      answers: { daily: 'une réponse conservée' },
      statuses: { daily: 'VALIDE' },
      diagnostic: undefined,
      citations: [],
    });

    const entretien = page();

    expect(entretien.answers()['daily']).toBe('une réponse conservée');
    expect(entretien.index()).toBe(1);
    expect(entretien.finished()).toBe(false);
  });
});
