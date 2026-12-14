import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { DataService } from '../../core/data/data.service';
import { GapService } from '../../core/data/gap.service';
import { TrainingService } from '../../core/data/training.service';
import { AiTutoredProgram, TutorConversation, TutorTurn } from '../../core/models';
import { AiTutoredWorkspace } from './ai-tutored-workspace';

/**
 * Tuteur conversationnel — mode serveur.
 *
 * Le serveur est l'**unique** source de vérité de la conversation :
 * l'interface ne recompose pas le fil, elle ne l'invente pas. Le message
 * du collaborateur est conservé par le serveur **avant** l'appel au
 * modèle, et la réponse du tuteur arrive ensuite : l'interface relit
 * alors la conversation jusqu'à ce que la réponse soit écrite.
 *
 * En mode démonstration, il n'y a **aucun** tuteur : l'interface le dit,
 * elle n'invente pas une réponse.
 */
describe('Tuteur conversationnel — mode serveur', () => {
  let sendTutorMessage: ReturnType<typeof vi.fn>;
  let tutorConversation: ReturnType<typeof vi.fn>;
  let serverMode: boolean;

  /** Un tour de conversation, tel que le serveur l'écrit. */
  function tour(role: TutorTurn['role'], contenu: string): TutorTurn {
    return {
      id: `tour-${role}-${contenu.length}`,
      unitId: 'unite-1',
      role,
      contenu,
      indices: [],
      exerciceSupplementaire: null,
      comprehension: role === 'TUTEUR' ? 'SOLIDE' : null,
      agentRunId: role === 'TUTEUR' ? 'run-1' : null,
      at: '2026-12-14T08:00:00.000Z',
    };
  }

  /** Une conversation, telle que le serveur la renvoie. */
  function conversation(tours: TutorTurn[]): TutorConversation {
    return {
      requestId: 'request-1',
      unitId: 'unite-1',
      tours,
      unite: { id: 'unite-1' },
      agent: { statut: 'PRET' },
      message: 'Conversation servie par le serveur.',
    };
  }

  beforeEach(() => {
    serverMode = true;
    sendTutorMessage = vi.fn().mockResolvedValue(conversation([tour('COLLABORATEUR', 'Ma question.')]));
    tutorConversation = vi.fn().mockResolvedValue(conversation([]));

    TestBed.configureTestingModule({
      providers: [
        {
          provide: DataService,
          useValue: {
            get serverMode() {
              return serverMode;
            },
            stepVerifications: () => [],
            progressFor: () => undefined,
            saveTrainingNotes: vi.fn(),
            lastStepVerification: () => undefined,
            workflow: { demoMode: () => false, timeFactor: () => 1 },
            tutorConversation,
            sendTutorMessage,
          },
        },
      ],
    });
  });

  /** Parcours « tutoré » du collaborateur de démonstration. */
  function parcours() {
    const training = TestBed.inject(TrainingService);
    const gap = TestBed.inject(GapService).gaps()[0]!;
    const request = training.generateForGap({ gap, format: 'AI_TUTORED' });
    training.approve(request.id, 'Parcours approuvé pour le test.');
    training.start(request.id);
    const program = training.programFor(request.id) as AiTutoredProgram;
    const progress = training.progressFor(request.id)!;
    return { request, program, progress };
  }

  function rendre() {
    const { request, program, progress } = parcours();
    const fixture = TestBed.createComponent(AiTutoredWorkspace);
    fixture.componentRef.setInput('request', request);
    fixture.componentRef.setInput('program', program);
    fixture.componentRef.setInput('progress', progress);
    fixture.componentRef.setInput('editable', true);
    fixture.detectChanges();
    return fixture;
  }

  it('montre l’ouverture de session, écrite par le serveur', () => {
    const fixture = rendre();
    const element = fixture.nativeElement as HTMLElement;
    const session = (fixture.componentInstance as AiTutoredWorkspace).ap().tutorSessions[0];

    expect(element.textContent).toContain(session.opening);
    fixture.destroy();
  });

  it('envoie le message au serveur, sans composer la réponse', async () => {
    const fixture = rendre();
    const workspace = fixture.componentInstance as AiTutoredWorkspace;
    workspace.draft.set('Explique-moi le mécanisme d’invalidation du cache.');
    fixture.detectChanges();

    await workspace.send(new Event('submit'));
    fixture.detectChanges();

    expect(sendTutorMessage).toHaveBeenCalledTimes(1);
    expect(sendTutorMessage.mock.calls[0][2]).toContain('mécanisme d’invalidation');
    // La réponse affichée vient du serveur, pas du navigateur.
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Ma question.');
    fixture.destroy();
  });

  it('relit la conversation jusqu’à ce que la réponse du tuteur soit écrite', async () => {
    vi.useFakeTimers();
    try {
      const fixture = rendre();
      const workspace = fixture.componentInstance as AiTutoredWorkspace;
      workspace.draft.set('Explique-moi le mécanisme d’invalidation du cache.');
      fixture.detectChanges();

      // Le serveur conserve le message, mais la réponse n'est pas encore là.
      sendTutorMessage.mockResolvedValue(conversation([tour('COLLABORATEUR', 'Ma question.')]));
      await workspace.send(new Event('submit'));

      // Une relecture donne encore la conversation sans réponse du tuteur.
      tutorConversation.mockResolvedValue(conversation([tour('COLLABORATEUR', 'Ma question.')]));
      await vi.advanceTimersByTimeAsync(2_000);
      fixture.detectChanges();
      expect(workspace.typing()).toBe(true);
      expect((fixture.nativeElement as HTMLElement).textContent).not.toContain(
        'Réponse du tuteur conservée',
      );

      // La réponse arrive : le fil s'arrête, et l'interface l'affiche.
      tutorConversation.mockResolvedValue(
        conversation([
          tour('COLLABORATEUR', 'Ma question.'),
          tour('TUTEUR', 'Réponse du tuteur conservée'),
        ]),
      );
      await vi.advanceTimersByTimeAsync(2_000);
      fixture.detectChanges();

      expect(workspace.typing()).toBe(false);
      expect((fixture.nativeElement as HTMLElement).textContent).toContain(
        'Réponse du tuteur conservée',
      );
      // Et le signal de compréhension est montré comme un signal, pas comme
      // un niveau.
      expect((fixture.nativeElement as HTMLElement).textContent).toContain('Réponse comprise');
      fixture.destroy();
    } finally {
      vi.useRealTimers();
    }
  });

  it('n’invente aucune réponse quand le serveur n’en fournit pas', async () => {
    serverMode = false;
    const fixture = rendre();
    const workspace = fixture.componentInstance as AiTutoredWorkspace;
    workspace.draft.set('Explique-moi le mécanisme d’invalidation du cache.');
    fixture.detectChanges();

    await workspace.send(new Event('submit'));
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(sendTutorMessage).not.toHaveBeenCalled();
    expect(element.textContent).toContain('Le tuteur conversationnel est un service du serveur');
    expect(element.textContent).toContain('Aucune réponse n’est simulée ici');
    fixture.destroy();
  });

  it('montre le contenu rédigé par l’agent pour la session', () => {
    const { request, program, progress } = parcours();
    (program as AiTutoredProgram).tutorSessions[0].ia = {
      resume: 'Vous allez expliquer le mécanisme d’invalidation du cache.',
      consignes: ['Décrivez la clé et sa durée de vie.'],
    };

    const fixture = TestBed.createComponent(AiTutoredWorkspace);
    fixture.componentRef.setInput('request', request);
    fixture.componentRef.setInput('program', program);
    fixture.componentRef.setInput('progress', progress);
    fixture.componentRef.setInput('editable', true);
    fixture.detectChanges();

    const bloc = (fixture.nativeElement as HTMLElement).querySelector('wa-ia-content');
    expect(bloc).not.toBeNull();
    expect(bloc?.textContent).toContain('Contenu personnalisé pour vous');
    expect(bloc?.textContent).toContain('Décrivez la clé et sa durée de vie.');
    fixture.destroy();
  });
});
