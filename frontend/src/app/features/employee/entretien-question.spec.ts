import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { DataService } from '../../core/data/data.service';
import { InterviewPage } from './interview';

/**
 * Entretien de diagnostic — question contextuelle.
 *
 * Le serveur reste l'autorité : il dépose le travail, applique le chemin de
 * transfert, et sert la question du questionnaire tant que rien de
 * vérifiable n'est prêt. L'interface ne présente jamais une question
 * déterministe comme une analyse, et elle ne laisse jamais le collaborateur
 * sans question.
 */
describe('Entretien — question contextuelle', () => {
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

  const QUESTION_AGENT = {
    theme: 'daily',
    question: 'Sur le parc Docker que vous citez, quelle procédure appliquez-vous ?',
    source: 'agent' as const,
    libelle: 'Question contextuelle formulée par l’agent.',
    statut: 'PRET' as const,
    codeErreur: null,
    message: null,
    elementsAttendus: ['procédure appliquée'],
    ancrages: [{ source: 'cv_experience_1', extrait: 'Maintenance du parc Docker' }],
  };

  const QUESTION_SERVEUR = {
    theme: 'daily',
    question: 'Question servie par le serveur.',
    source: 'deterministe' as const,
    libelle: 'Question du serveur (questionnaire métier, aucune inférence automatique).',
    statut: 'INDISPONIBLE' as const,
    codeErreur: 'DONNEES_REELLES_BLOQUEES',
    message: 'Question contextuelle indisponible : le transfert reste bloqué.',
    elementsAttendus: [],
    ancrages: [],
  };

  let requestQuestion: ReturnType<typeof vi.fn>;
  let refreshQuestion: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    requestQuestion = vi
      .fn()
      .mockImplementation((theme: string) =>
        Promise.resolve({ ...QUESTION_SERVEUR, theme }),
      );
    refreshQuestion = vi
      .fn()
      .mockImplementation((theme: string) =>
        Promise.resolve({ ...QUESTION_SERVEUR, theme }),
      );

    TestBed.configureTestingModule({
      providers: [
        {
          provide: DataService,
          useValue: {
            serverMode: true,
            profile: () => ({ firstName: 'Soufiane' }),
            interviewScript: () => SCRIPT_SERVEUR,
            interview: signal(undefined),
            saveInterview: vi.fn().mockResolvedValue(undefined),
            requestInterviewContextQuestion: requestQuestion,
            refreshInterviewContextQuestion: refreshQuestion,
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

  it('demande la question contextuelle du premier thème', async () => {
    page();

    await new Promise((resoudre) => setTimeout(resoudre, 0));

    expect(requestQuestion).toHaveBeenCalledWith('daily');
  });

  it('affiche la question contextuelle produite par l’agent', async () => {
    requestQuestion.mockImplementation((theme: string) =>
      Promise.resolve({ ...QUESTION_AGENT, theme }),
    );

    const entretien = page();
    await new Promise((resoudre) => setTimeout(resoudre, 0));

    expect(entretien.questionCourante()).toEqual(QUESTION_AGENT);
    // C'est la question de l'agent qui est effectivement posée.
    expect(entretien.questionAffichee()).toBe(QUESTION_AGENT.question);
  });

  it('conserve la question du serveur quand la question contextuelle est indisponible', async () => {
    const entretien = page();
    await new Promise((resoudre) => setTimeout(resoudre, 0));

    expect(entretien.questionCourante()?.source).toBe('deterministe');
    // Le collaborateur a toujours une question : celle du questionnaire.
    expect(entretien.questionAffichee()).toBe(SCRIPT_SERVEUR[0].prompt);
  });

  it('relit la question contextuelle tant que l’agent n’a rien produit', async () => {
    vi.useFakeTimers();
    try {
      const entretien = page();
      await vi.advanceTimersByTimeAsync(0);

      expect(refreshQuestion).not.toHaveBeenCalled();

      await vi.advanceTimersByTimeAsync(2000);
      expect(refreshQuestion).toHaveBeenCalledWith('daily');

      // Le tuteur n'a toujours rien produit : la surveillance continue.
      await vi.advanceTimersByTimeAsync(2000);
      expect(refreshQuestion).toHaveBeenCalledTimes(2);
      expect(entretien.questionCourante()?.source).toBe('deterministe');
    } finally {
      vi.useRealTimers();
    }
  });

  it('cesse la surveillance dès que l’agent a répondu', async () => {
    vi.useFakeTimers();
    try {
      refreshQuestion.mockImplementation((theme: string) =>
        Promise.resolve({ ...QUESTION_AGENT, theme }),
      );
      const entretien = page();
      await vi.advanceTimersByTimeAsync(0);

      await vi.advanceTimersByTimeAsync(2000);
      expect(refreshQuestion).toHaveBeenCalledTimes(1);
      expect(entretien.questionCourante()?.source).toBe('agent');

      await vi.advanceTimersByTimeAsync(6000);
      expect(refreshQuestion).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('redemande une question contextuelle au thème suivant', async () => {
    requestQuestion.mockImplementation((theme: string) =>
      Promise.resolve({ ...QUESTION_AGENT, theme }),
    );
    const entretien = page();
    await new Promise((resoudre) => setTimeout(resoudre, 0));

    entretien.skip();

    await new Promise((resoudre) => setTimeout(resoudre, 0));
    expect(requestQuestion).toHaveBeenLastCalledWith('recent');
    // La question du thème précédent n'est plus affichée.
    expect(entretien.questionCourante()?.theme).toBe('recent');
  });

  it('ignore une question servie pour un autre thème', async () => {
    // Course : le collaborateur change de thème pendant l'appel, et le
    // serveur répond pour l'ancien thème. Cette question ne doit jamais
    // remplacer celle du thème courant.
    requestQuestion.mockImplementation((theme: string) =>
      Promise.resolve(
        theme === 'daily'
          ? { ...QUESTION_AGENT, theme: 'daily' }
          : { ...QUESTION_AGENT, theme: 'daily' },
      ),
    );
    const entretien = page();
    await new Promise((resoudre) => setTimeout(resoudre, 0));

    entretien.skip();

    await new Promise((resoudre) => setTimeout(resoudre, 0));
    // La question de l'ancien thème est ignorée : la question du serveur
    // reste celle qui est affichée.
    expect(entretien.questionCourante()).toBeUndefined();
    expect(entretien.questionAffichee()).toBe(SCRIPT_SERVEUR[1].prompt);
  });

  it('ne demande rien en mode démonstration', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        {
          provide: DataService,
          useValue: {
            serverMode: false,
            profile: () => ({ firstName: 'Soufiane' }),
            interviewScript: () => SCRIPT_SERVEUR,
            interview: signal(undefined),
            saveInterview: vi.fn().mockResolvedValue(undefined),
          },
        },
      ],
    });

    page();
    await new Promise((resoudre) => setTimeout(resoudre, 0));

    expect(requestQuestion).not.toHaveBeenCalled();
  });
});
