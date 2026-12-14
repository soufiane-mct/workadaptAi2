import { ChangeDetectionStrategy, Component, computed, OnDestroy, signal } from '@angular/core';
import { AiTutoredProgram, StepEvidence, TutorConversation, TutorSession } from '../../core/models';
import { apiErrorMessage } from '../../core/api/api.contract';
import { StepVerdict } from './step-verdict';
import { IaContent } from './ia-content';
import { WorkspaceBase } from './workspace-base';

/**
 * Un message du fil de conversation.
 *
 * Les tours viennent du **serveur** : ils sont conservés en base, et
 * l'interface ne les invente pas. L'ouverture de session est le seul
 * texte produit par les règles du serveur — c'est le parcours lui-même
 * qui l'écrit.
 */
interface ChatMessage {
  from: 'tutor' | 'me';
  text: string;
  /** Indices révélés par le tuteur, s'il y en a. */
  indices?: string[];
  /** Exercice supplémentaire proposé par le tuteur. */
  exercice?: { prompt: string; attendus: string[] };
  /**
   * Signal de compréhension : ce que le tuteur a compris de la réponse.
   *
   * Ce n'est **pas** un niveau : la maîtrise se prouve par une
   * évaluation, et l'évaluation appartient au serveur.
   */
  comprehension?: string | null;
}

interface AiTutorUnitState {
  promptIndex: number;
  exercise: string;
  exerciseHints: string[];
  draft: string;
}

/** Délai entre deux relances de la conversation, en millisecondes. */
const INTERVALLE_SUIVI_MS = 2_000;

/** Nombre maximal de relances avant d'abandonner l'attente. */
const SUIVI_MAXIMUM = 90;

function normalise(value: string): string {
  return value
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
}

@Component({
  selector: 'wa-ai-tutored-workspace',
  imports: [IaContent, StepVerdict],
  template: `
    <div class="tutor">
      <aside class="ws-panel tutor__side">
        <h2>Sessions de tutorat</h2>
        <p class="ws-panel__sub">{{ units().length }} dialogues socratiques</p>
        <div class="ws-list">
          @for (unit of units(); track unit.id; let index = $index) {
            <button
              type="button"
              class="ws-unit"
              [class.ws-unit--active]="activeUnit()?.id === unit.id"
              [class.ws-unit--done]="isDone(unit.id)"
              [class.ws-unit--locked]="isLocked(unit.id)"
              (click)="openSession(unit.id)"
            >
              <span class="ws-unit__index">{{ isDone(unit.id) ? '✓' : index + 1 }}</span>
              <span class="ws-unit__title">
                {{ unit.title }}
                <span class="ws-unit__kind">{{ unit.minutes }} min · dialogue</span>
              </span>
            </button>
          }
        </div>
        <div class="profile-card">
          <span class="profile-card__avatar material-symbols-outlined">psychology</span>
          <div>
            <strong>Tuteur socratique</strong>
            <small>Il ne donne pas la réponse : il questionne jusqu’à ce que vous la construisiez.</small>
          </div>
        </div>
      </aside>

      @if (session(); as current) {
        <main class="ws-main">
          <section class="ws-panel session-head">
            <div>
              <span class="ws-tag">Session {{ current.order }}</span>
              <h2 style="margin-top: 8px">{{ current.topic }}</h2>
              <p class="ws-panel__sub" style="margin-bottom: 0">{{ current.objective }}</p>
            </div>
            <button class="btn" type="button" (click)="toggleLevels()">
              <span class="material-symbols-outlined">layers</span>
              {{ showLevels() ? 'Masquer les niveaux' : 'Niveaux d’explication' }}
            </button>
          </section>

          @if (activeUnit()?.reason; as raison) {
            <p class="ws-unit__reason">
              <span class="material-symbols-outlined">lightbulb</span>
              <span><strong>Pourquoi cette session :</strong> {{ raison }}</span>
            </p>
          }

          @if (current.ia) {
            <wa-ia-content [content]="current.ia" />
          }

          @if (showLevels()) {
            <section class="ws-panel levels">
              <h2>Trois niveaux d’explication</h2>
              <p class="ws-panel__sub">Le tuteur reformule si vous bloquez — jamais avant.</p>
              @for (level of current.explanationLevels; track level; let index = $index) {
                <div class="level">
                  <span class="level__num">{{ index + 1 }}</span>
                  <p>{{ level }}</p>
                </div>
              }
            </section>
          }

          <section class="ws-panel chat-panel">
            <div class="chat">
              @for (message of messages(); track $index) {
                <div class="bubble" [class.bubble--me]="message.from === 'me'">
                  <span class="bubble__who">{{ message.from === 'tutor' ? 'Tuteur' : 'Vous' }}</span>
                  <p>{{ message.text }}</p>
                  @if (message.comprehension) {
                    <span class="bubble__signal">
                      <span class="material-symbols-outlined">psychology</span>
                      {{ comprehensionLabel(message.comprehension) }}
                    </span>
                  }
                  @if (message.indices?.length) {
                    <ul class="bubble__indices">
                      @for (indice of message.indices; track indice) {
                        <li>{{ indice }}</li>
                      }
                    </ul>
                  }
                  @if (message.exercice; as exercice) {
                    <div class="bubble__exercice">
                      <strong>Exercice supplémentaire</strong>
                      <p>{{ exercice.prompt }}</p>
                      <details>
                        <summary>Ce qui est attendu</summary>
                        <ul>
                          @for (attendu of exercice.attendus; track attendu) {
                            <li>{{ attendu }}</li>
                          }
                        </ul>
                      </details>
                    </div>
                  }
                </div>
              }
              @if (typing()) {
                <div class="bubble">
                  <span class="bubble__who">Tuteur</span>
                  <p class="dots"><i></i><i></i><i></i></p>
                </div>
              }
            </div>
            @if (erreur()) {
              <p class="hint hint--erreur">
                <span class="material-symbols-outlined">error</span>
                {{ erreur() }}
              </p>
            }
            @if (!serveurDisponible()) {
              <p class="hint">
                <span class="material-symbols-outlined">info</span>
                Le tuteur conversationnel est un service du serveur : il n’est disponible qu’en
                mode serveur. Aucune réponse n’est simulée ici.
              </p>
            }
            <div class="composer">
              <textarea
                class="wa-textarea"
                rows="2"
                [value]="draft()"
                [disabled]="!editable() || isDone(current.id) || !serveurDisponible()"
                (input)="draft.set($any($event.target).value)"
                (keydown.enter)="send($event)"
                placeholder="Expliquez avec vos mots. Une réponse vague déclenchera une relance."
              ></textarea>
              <button class="btn btn--primary" type="button" [disabled]="!canSend()" (click)="send($event)">
                <span class="material-symbols-outlined">send</span>
                Envoyer
              </button>
            </div>
            @if (coverage() < 40) {
              <p class="hint">Relance du tuteur : votre réponse ne couvre pas encore les notions clés. Précisez le mécanisme, pas seulement le résultat.</p>
            }
          </section>

          <section class="ws-panel">
            <h2>Exercice guidé</h2>
            <p class="ws-panel__sub">{{ current.exercise.prompt }}</p>
            <textarea
              class="wa-textarea"
              rows="3"
              [value]="exercise()"
              [disabled]="!editable() || isDone(current.id)"
              (input)="setExercise($any($event.target).value)"
              placeholder="Votre solution, étape par étape."
            ></textarea>
            <div class="ws-actions" style="margin-top: 10px">
              <button class="btn" type="button" (click)="revealHint()">
                <span class="material-symbols-outlined">lightbulb</span>
                Indice
              </button>
              <span class="wa-small wa-muted">{{ exerciseHints().length }} / {{ current.exercise.hints.length }} indices consultés</span>
            </div>
            @for (hint of exerciseHints(); track hint) {
              <p class="hint">{{ hint }}</p>
            }
            <details class="expected">
              <summary>Comparer à l’attendu</summary>
              <ul>
                @for (item of current.exercise.expected; track item) {
                  <li>{{ item }}</li>
                }
              </ul>
            </details>
          </section>

          <section class="ws-panel teach">
            <h2>Teach-back — preuve de fin de session</h2>
            <p class="ws-panel__sub">
              Expliquez la notion à un collègue qui ne la connaît pas. Le tuteur vérifie que
              toutes les notions clés sont présentes.
            </p>
            <p class="teach__prompt">{{ current.teachBack.prompt }}</p>
            <textarea
              class="wa-textarea"
              rows="4"
              [value]="teachBack()"
              [disabled]="!editable() || isDone(current.id)"
              (input)="setNotes($any($event.target).value)"
              placeholder="Expliquez sans jargon inutile, avec un exemple concret."
            ></textarea>
            <div class="keywords">
              @for (keyword of current.teachBack.keywords; track keyword) {
                <span class="keyword" [class.keyword--hit]="hasKeyword(keyword)">{{ keyword }}</span>
              }
            </div>
            <div class="ws-actions">
              <button
                class="btn btn--primary"
                type="button"
                [disabled]="!canFinish(current)"
                (click)="finish(current)"
              >
                <span class="material-symbols-outlined">fact_check</span>
                {{ isDone(current.id) ? 'Session validée' : 'Faire vérifier par l’agent' }}
              </button>
              <span class="wa-small wa-muted">{{ keywordCount() }} / {{ current.teachBack.keywords.length }} notions couvertes</span>
            </div>

            <wa-step-verdict [verification]="verification()" />
          </section>

          <section class="ws-panel final">
            <span class="ws-tag">Dialogue de maîtrise</span>
            <h2 style="margin-top: 8px">{{ ap().masteryDialogue.prompt }}</h2>
            <ul>
              @for (criterion of ap().masteryDialogue.criteria; track criterion) {
                <li>{{ criterion }}</li>
              }
            </ul>
          </section>
        </main>
      }
    </div>
  `,
  styleUrl: './workspace.scss',
  styles: [
    `
      .tutor {
        display: grid;
        grid-template-columns: 300px minmax(0, 1fr);
        gap: 18px;
        align-items: start;
      }
      .tutor__side {
        position: sticky;
        top: 88px;
      }
      .profile-card {
        display: flex;
        gap: 10px;
        margin-top: 16px;
        padding: 12px;
        border-radius: 12px;
        background: #e7f7ef;
      }
      .profile-card__avatar {
        display: grid;
        place-items: center;
        width: 34px;
        height: 34px;
        flex: none;
        border-radius: 9px;
        background: #0f9d58;
        color: #fff;
        font-size: 19px;
      }
      .profile-card strong {
        display: block;
        font-size: 12.5px;
      }
      .profile-card small {
        font-size: 10.5px;
        line-height: 1.45;
        color: #256b48;
      }
      .session-head {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 14px;
        flex-wrap: wrap;
      }
      .levels {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .level {
        display: flex;
        gap: 10px;
        align-items: flex-start;
        padding: 10px 12px;
        border-radius: 10px;
        background: var(--wa-surface-2);
      }
      .level p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.55;
      }
      .level__num {
        flex: none;
        width: 22px;
        height: 22px;
        border-radius: 6px;
        background: #e7f7ef;
        color: #0f9d58;
        display: grid;
        place-items: center;
        font-size: 10.5px;
        font-weight: 700;
      }
      .chat-panel {
        padding: 0;
        overflow: hidden;
      }
      .chat {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 18px;
        max-height: 380px;
        overflow-y: auto;
        background: linear-gradient(180deg, #f7fbf8, #ffffff);
      }
      .bubble {
        align-self: flex-start;
        max-width: 78%;
        padding: 9px 13px;
        border-radius: 13px 13px 13px 4px;
        background: #e7f7ef;
      }
      .bubble--me {
        align-self: flex-end;
        border-radius: 13px 13px 4px 13px;
        background: var(--wa-primary-soft);
      }
      .bubble__who {
        display: block;
        font-size: 9.5px;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        color: var(--wa-ink-faint);
        margin-bottom: 3px;
        font-weight: 700;
      }
      .bubble__signal {
        display: inline-flex;
        gap: 4px;
        align-items: center;
        margin-top: 6px;
        padding: 2px 8px;
        border-radius: 999px;
        background: rgba(15, 157, 88, 0.12);
        color: #0a6b3d;
        font-size: 10px;
        font-weight: 600;
      }
      .bubble__signal .material-symbols-outlined {
        font-size: 13px;
      }
      .bubble__indices {
        margin: 8px 0 0;
        padding-left: 18px;
        font-size: 11.5px;
        line-height: 1.5;
        color: var(--wa-ink-faint);
      }
      .bubble__exercice {
        margin-top: 8px;
        padding: 9px 11px;
        border-radius: 10px;
        background: rgba(255, 255, 255, 0.72);
        border: 1px solid rgba(15, 157, 88, 0.22);
      }
      .bubble__exercice strong {
        display: block;
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #0a6b3d;
        margin-bottom: 4px;
      }
      .bubble__exercice p {
        font-size: 12px;
      }
      .bubble__exercice ul {
        margin: 4px 0 0;
        padding-left: 18px;
        font-size: 11.5px;
        line-height: 1.5;
      }
      .hint--erreur {
        display: flex;
        gap: 6px;
        align-items: flex-start;
        color: var(--wa-danger, #b3261e);
      }
      .bubble p {
        margin: 0;
        font-size: 13px;
        line-height: 1.5;
      }
      .dots {
        display: inline-flex;
        gap: 4px;
        padding: 4px 0;
      }
      .dots i {
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: #0f9d58;
        animation: blink 1.1s infinite;
      }
      .dots i:nth-child(2) {
        animation-delay: 0.18s;
      }
      .dots i:nth-child(3) {
        animation-delay: 0.36s;
      }
      @keyframes blink {
        50% {
          opacity: 0.25;
        }
      }
      .composer {
        display: flex;
        gap: 10px;
        align-items: flex-end;
        padding: 12px 14px;
        border-top: 1px solid var(--wa-border);
        background: #fff;
      }
      .composer textarea {
        flex: 1;
      }
      .hint {
        margin: 10px 14px 14px;
        padding: 10px 12px;
        border-radius: 10px;
        background: var(--wa-warning-soft);
        color: #7a4d00;
        font-size: 12px;
        line-height: 1.5;
      }
      .expected {
        margin-top: 12px;
        font-size: 12.5px;
      }
      .expected summary {
        cursor: pointer;
        color: var(--wa-primary-deep);
        font-weight: 600;
      }
      .expected ul {
        margin: 8px 0 0;
        padding-left: 18px;
        line-height: 1.65;
      }
      .teach {
        border-left: 4px solid #0f9d58;
      }
      .teach__prompt {
        margin: 0 0 10px;
        padding: 11px 13px;
        border-radius: 11px;
        background: #e7f7ef;
        color: #14532d;
        font-size: 12.5px;
        font-weight: 600;
        line-height: 1.5;
      }
      .keywords {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin: 10px 0;
      }
      .keyword {
        font-size: 11px;
        padding: 4px 9px;
        border-radius: 999px;
        background: var(--wa-surface-3);
        color: var(--wa-ink-soft);
      }
      .keyword--hit {
        background: #e7f7ef;
        color: #0a6b3d;
        font-weight: 600;
      }
      .final {
        border-left: 4px solid #0f9d58;
      }
      .final ul {
        margin: 0;
        padding-left: 18px;
        font-size: 12.5px;
        line-height: 1.7;
      }
      @media (max-width: 1000px) {
        .tutor {
          grid-template-columns: 1fr;
        }
        .tutor__side {
          position: static;
        }
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AiTutoredWorkspace extends WorkspaceBase implements OnDestroy {
  readonly ap = computed(() => this.program() as AiTutoredProgram);
  readonly session = computed(() =>
    this.ap().tutorSessions.find((item) => item.id === this.activeUnit()?.id),
  );

  /**
   * Conversation du tuteur, **conservée par le serveur**.
   *
   * L'interface ne la recompose pas et ne la simule pas : elle relit ce
   * que le serveur a écrit, et elle le relit après chaque tour.
   */
  readonly conversation = signal<TutorConversation | undefined>(undefined);

  /** Message d'erreur lisible, quand un appel au serveur échoue. */
  readonly erreur = signal('');

  /** Vrai quand le tuteur attend sa réponse : l'interface l'annonce. */
  readonly typing = signal(false);

  readonly draft = signal('');
  readonly promptIndex = signal(0);
  readonly showLevels = signal(false);
  readonly exercise = signal('');
  readonly exerciseHints = signal<string[]>([]);
  readonly teachBack = computed(() => this.notes());

  /** Vrai si le service du tuteur est joignable (mode serveur). */
  readonly serveurDisponible = computed(() => this.data.serverMode);

  /**
   * Fil de conversation affiché.
   *
   * Il est composé de l'**ouverture** de la session — un texte du
   * parcours, écrit par les règles du serveur — et des tours réellement
   * conservés par le serveur. Rien n'est ajouté : une réponse absente
   * reste absente.
   */
  readonly messages = computed<ChatMessage[]>(() => {
    const ouverture: ChatMessage[] = this.session()
      ? [{ from: 'tutor', text: this.session()!.opening }]
      : [];
    const conversation = this.conversation();
    if (!conversation) {
      return ouverture;
    }
    return [
      ...ouverture,
      ...conversation.tours.map((tour) => ({
        from: tour.role === 'TUTEUR' ? ('tutor' as const) : ('me' as const),
        text: tour.contenu,
        indices: tour.indices.length > 0 ? tour.indices : undefined,
        exercice: tour.exerciceSupplementaire
          ? {
              prompt: tour.exerciceSupplementaire.prompt,
              attendus: tour.exerciceSupplementaire.attendus,
            }
          : undefined,
        comprehension: tour.comprehension,
      })),
    ];
  });

  readonly coverage = computed(() => {
    const texts = this.messages()
      .filter((message) => message.from === 'me')
      .map((message) => message.text)
      .join(' ');
    if (texts.length === 0) {
      return 0;
    }
    const keywords = this.session()?.teachBack.keywords ?? [];
    if (keywords.length === 0) {
      return 100;
    }
    return Math.round((this.countKeywords(texts) / keywords.length) * 100);
  });

  readonly keywordCount = computed(() => this.countKeywords(this.teachBack()));

  /**
   * Restaure l'exercice et le teach-back de la session active.
   *
   * Le **dialogue** n'est plus restauré localement : il est conservé par
   * le serveur, et relu depuis lui. Les anciennes notes (avant le format
   * structuré) restent lisibles.
   */
  protected override restoreUnitState(unitId: string): void {
    const state = this.unitState<AiTutorUnitState>(unitId);

    this.promptIndex.set(state?.promptIndex ?? 0);
    this.exercise.set(state?.exercise ?? '');
    this.exerciseHints.set([...(state?.exerciseHints ?? [])]);
    this.draft.set(state?.draft ?? '');
    this.showLevels.set(false);
    this.erreur.set('');
    this.conversation.set(undefined);
    void this.chargerConversation(unitId);

    if (state) {
      return;
    }

    const legacy = this.savedNotes(unitId);
    const marker = '\n\nTeach-back :';
    const markerIndex = legacy.lastIndexOf(marker);
    if (markerIndex >= 0) {
      const teachBack = legacy.slice(markerIndex + marker.length);
      this.notes.set(teachBack);
    }
  }

  openSession(unitId: string): void {
    this.saveSessionState(this.activeUnit()?.id ?? '');
    this.select(unitId);
  }

  toggleLevels(): void {
    this.showLevels.update((value) => !value);
  }

  canSend(): boolean {
    return (
      this.editable() &&
      this.serveurDisponible() &&
      !this.typing() &&
      !this.isDone(this.session()?.id ?? '') &&
      this.draft().trim().length >= 15
    );
  }

  /**
   * Envoie un message au tuteur.
   *
   * Le message est **conservé par le serveur** avant l'appel au modèle :
   * la conversation ne perd jamais un tour, même si la réponse échoue.
   * L'interface relit ensuite la conversation jusqu'à ce que la réponse
   * du tuteur soit écrite.
   */
  async send(event: Event): Promise<void> {
    event.preventDefault();
    if (!this.canSend()) {
      return;
    }
    const current = this.session();
    if (!current) {
      return;
    }
    const text = this.draft().trim();
    this.erreur.set('');
    this.typing.set(true);

    try {
      const conversation = await this.data.sendTutorMessage(
        this.request().id,
        current.id,
        text,
      );
      if (!conversation) {
        this.typing.set(false);
        this.erreur.set(
          'Le tuteur conversationnel est un service du serveur : aucune réponse n’est simulée ici.',
        );
        return;
      }
      this.conversation.set(conversation);
      this.draft.set('');
      this.saveSessionState(current.id);
      this.suivreConversation(current.id);
    } catch (error) {
      this.typing.set(false);
      this.erreur.set(apiErrorMessage(error));
    }
  }

  /**
   * Relit la conversation jusqu'à ce que le tuteur ait répondu.
   *
   * La réponse du tuteur est produite par le worker : elle arrive donc
   * **après** l'appel HTTP. L'interface relit la conversation, et elle
   * s'arrête dès que la réponse est là — ou quand le délai maximal est
   * atteint, sans jamais inventer de réponse.
   */
  private suivreConversation(unitId: string): void {
    this.arreterSuivi();
    let tentatives = 0;
    const tuteursAvant = (this.conversation()?.tours ?? []).filter(
      (tour) => tour.role === 'TUTEUR',
    ).length;

    const suivre = async (): Promise<void> => {
      tentatives += 1;
      if (tentatives > SUIVI_MAXIMUM || this.activeUnit()?.id !== unitId) {
        this.typing.set(false);
        return;
      }
      try {
        const conversation = await this.data.tutorConversation(this.request().id, unitId);
        if (!conversation) {
          this.typing.set(false);
          return;
        }
        this.conversation.set(conversation);
        const tuteurs = conversation.tours.filter((tour) => tour.role === 'TUTEUR').length;
        if (tuteurs > tuteursAvant) {
          // La réponse du tuteur est écrite : l'attente est terminée.
          this.typing.set(false);
          return;
        }
      } catch {
        // Un échec de relecture ne détruit rien : le message du collaborateur
        // est déjà conservé par le serveur. On continue de relire.
      }
      this.suivi = setTimeout(() => void suivre(), INTERVALLE_SUIVI_MS);
    };

    this.suivi = setTimeout(() => void suivre(), INTERVALLE_SUIVI_MS);
  }

  /** Interrompt le suivi de la conversation. */
  private arreterSuivi(): void {
    if (this.suivi) {
      clearTimeout(this.suivi);
      this.suivi = undefined;
    }
  }

  /**
   * Relit la conversation d'une unité.
   *
   * Un échec de lecture laisse la conversation vide : l'interface ne
   * montre alors aucun tour, plutôt qu'un tour inventé.
   */
  private async chargerConversation(unitId: string): Promise<void> {
    if (!this.serveurDisponible()) {
      return;
    }
    try {
      const conversation = await this.data.tutorConversation(this.request().id, unitId);
      if (this.activeUnit()?.id === unitId) {
        this.conversation.set(conversation);
      }
    } catch (error) {
      if (this.activeUnit()?.id === unitId) {
        this.erreur.set(apiErrorMessage(error));
      }
    }
  }

  /**
   * Libellés des signaux de compréhension.
   *
   * Ce signal décrit ce que le tuteur a compris de la réponse : il ne
   * dit **jamais** le niveau de maîtrise du collaborateur.
   */
  comprehensionLabel(signal: string): string {
    if (signal === 'SOLIDE') {
      return 'Réponse comprise';
    }
    if (signal === 'PARTIELLE') {
      return 'Réponse partiellement comprise';
    }
    if (signal === 'FAIBLE') {
      return 'Réponse encore floue';
    }
    return 'Signal du tuteur';
  }

  revealHint(): void {
    const hints = this.session()?.exercise.hints ?? [];
    if (this.exerciseHints().length < hints.length) {
      this.exerciseHints.update((list) => [...list, hints[list.length]]);
      this.saveSessionState(this.activeUnit()?.id ?? '');
    }
  }

  setExercise(value: string): void {
    this.exercise.set(value);
    this.saveSessionState(this.activeUnit()?.id ?? '');
  }

  private saveSessionState(unitId: string): void {
    if (!unitId) {
      return;
    }
    this.saveUnitState(
      unitId,
      {
        promptIndex: this.promptIndex(),
        exercise: this.exercise(),
        exerciseHints: [...this.exerciseHints()],
        draft: this.draft(),
      } satisfies AiTutorUnitState,
      this.notes(),
    );
  }

  hasKeyword(keyword: string): boolean {
    return normalise(this.teachBack()).includes(normalise(keyword).slice(0, 6));
  }

  /**
   * La session n'est validée que si l exchanges, l'exercice et le teach-back
   * sont là : sans cela l'agent ne peut pas vérifier le travail réel.
   */
  canFinish(session: TutorSession): boolean {
    if (!this.editable() || this.isDone(session.id)) {
      return false;
    }
    const covered = session.teachBack.keywords.filter((keyword) => this.hasKeyword(keyword)).length;
    const hasExercise = this.exercise().trim().length >= 30;
    const hasExchange = this.messages().length > 1;
    return (
      hasExercise &&
      hasExchange &&
      this.teachBack().trim().length >= 60 &&
      covered >= Math.ceil(session.teachBack.keywords.length * 0.7)
    );
  }

  /**
   * La session n’est validée que si l’agent valide le teach-back : notions
   * couvertes, exercice réalisé et échange avec le tuteur.
   */
  async finish(session: TutorSession): Promise<void> {
    if (!this.canFinish(session)) {
      return;
    }
    const dialogue = this.messages()
      .map((message) => `${message.from === 'tutor' ? 'Tuteur' : 'Employé'} : ${message.text}`)
      .join('\n');
    this.saveSessionState(session.id);

    const evidence: StepEvidence = {
      unitId: session.id,
      format: 'AI_TUTORED',
      kind: 'TEXTE',
      steps: [
        {
          label: 'Exercice réalisé',
          done: this.exercise().trim().length >= 30,
          detail: this.exercise(),
        },
        {
          label: 'Notions du teach-back couvertes',
          done: this.keywordCount() === session.teachBack.keywords.length,
          detail: this.teachBack(),
        },
        {
          label: 'Échanges avec le tuteur',
          done: this.messages().length > 1,
          detail: dialogue,
        },
      ],
      criteria: session.teachBack.keywords.map((keyword) => ({
        label: keyword,
        done: this.hasKeyword(keyword),
        detail: this.teachBack(),
      })),
      // La restitution contient le dialogue et le teach-back : l'agent
      // vérifie ce qui a réellement été produit, pas un simple booléen.
      narrative: `${dialogue}\n\nTeach-back : ${this.teachBack()}`,
      durationMinutes: this.minutesOn(session.id),
      expectedMinutes: session.estimatedMinutes,
    };

    const verification = await this.verifyStep({
      unitId: session.id,
      unitTitle: session.topic,
      format: 'AI_TUTORED',
      notions: [session.objective, ...session.teachBack.keywords],
      evidence,
    });

    await this.completeValidated(session.id, session.estimatedMinutes, verification);
  }

  private countKeywords(value: string): number {
    const keywords = this.session()?.teachBack.keywords ?? [];
    const text = normalise(value);
    return keywords.filter((keyword) => text.includes(normalise(keyword).slice(0, 6))).length;
  }

  /** Minuterie de relecture de la conversation. */
  private suivi: ReturnType<typeof setTimeout> | undefined;

  /**
   * Libère la relecture de la conversation.
   *
   * Une relecture laissée active continuerait de relire une conversation
   * après la fermeture de l'espace : elle s'arrête ici.
   */
  override ngOnDestroy(): void {
    this.arreterSuivi();
    super.ngOnDestroy();
  }
}
