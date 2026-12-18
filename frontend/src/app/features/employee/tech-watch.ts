import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TechSignal } from '../../core/models';
import { DataService } from '../../core/data/data.service';

/**
 * Veille technologique du collaborateur.
 *
 * Chaque signal est la **projection** d'une exigence de marché réellement
 * consultée sur les compétences que le collaborateur suit. La provenance
 * est donc affichée : la source, son adresse, la date de **publication**
 * et la date de **consultation**.
 *
 * Un signal ne dit rien de la maîtrise : il dit que le marché exige
 * aujourd'hui telle technologie ou telle pratique. Le niveau reste mesuré
 * par l'évaluation, et la pertinence est **décrite par le serveur**.
 */
@Component({
  selector: 'wa-tech-watch-page',
  imports: [RouterLink],
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Veille technologique</h1>
          <p>
            L’agent de veille établit ce que le marché exige aujourd’hui sur vos compétences, à
            partir de sources réellement consultées. Un signal n’est pas un écart : il devient un
            écart seulement si vous ou votre superviseur décidez de le traiter.
          </p>
        </div>
        <div class="page-head__actions">
          <span class="wa-chip wa-chip--info">{{ signals().length }} signaux actifs</span>
          <span class="wa-chip wa-chip--warning">{{ high().length }} à forte pertinence</span>
        </div>
      </header>

      @if (message()) {
        <p class="note" [class.note--ok]="messageOk()" [class.note--danger]="!messageOk()">
          {{ message() }}
        </p>
      }

      <div class="stat-grid">
        <div class="stat">
          <span>Technologies</span>
          <strong>{{ byNature().technologie }}</strong>
          <small>Ce que le marché attend aujourd’hui</small>
        </div>
        <div class="stat">
          <span>Outils</span>
          <strong>{{ byNature().outil }}</strong>
          <small>Versions et outils proprement sourcés</small>
        </div>
        <div class="stat">
          <span>Pratiques</span>
          <strong>{{ byNature().pratique }}</strong>
          <small>Façons de faire attendues au poste</small>
        </div>
        <div class="stat">
          <span>Signaux convertis</span>
          <strong>{{ converted() }}</strong>
          <small>Devenus des écarts à traiter</small>
        </div>
      </div>

      <div class="split">
        <section class="panel">
          <div class="toolbar" style="margin-bottom: 12px">
            <h2 style="margin: 0">Signaux de veille</h2>
            <div class="toolbar__spacer"></div>
            <div class="filters">
              @for (filter of filters; track filter.value) {
                <button
                  type="button"
                  class="filter"
                  [class.filter--on]="active() === filter.value"
                  (click)="active.set(filter.value)"
                >
                  {{ filter.label }}
                </button>
              }
            </div>
          </div>

          <div class="list">
            @for (signal of filtered(); track signal.id) {
              <article class="signal" [attr.data-nature]="signal.nature">
                <div class="signal__head">
                  <div>
                    <strong>{{ signal.title }}</strong>
                    <span class="wa-small wa-muted"> · {{ signal.skillLabel }}</span>
                  </div>
                  <div class="chips">
                    <span class="wa-chip" [class]="relevanceClass(signal)">{{ relevanceLabel(signal) }}</span>
                    <span class="wa-chip wa-chip--neutral">{{ natureLabel(signal.nature) }}</span>
                    <span class="wa-chip wa-chip--neutral">{{ importanceLabel(signal.importance) }}</span>
                  </div>
                </div>

                <p class="signal__why">{{ signal.summary || signal.explicite }}</p>

                @if (signal.suggestedFormats.length > 0) {
                  <div class="signal__action">
                    <span class="material-symbols-outlined">lightbulb</span>
                    <p>
                      Formats que le serveur recommande pour cette compétence :
                      {{ formatLabels(signal.suggestedFormats) }}.
                    </p>
                  </div>
                }

                <div class="signal__foot">
                  <span>Compétence : {{ signal.skillLabel }}</span>
                  @if (signal.url) {
                    <a class="signal__source" [href]="signal.url" target="_blank" rel="noopener">
                      <span class="material-symbols-outlined">link</span>
                      {{ signal.sourceTitle || signal.source || signal.url }}
                    </a>
                  } @else {
                    <span>Source : {{ signal.source }}</span>
                  }
                  @if (signal.sourceDate) {
                    <span title="Date de publication de la source">Publié le {{ day(signal.sourceDate) }}</span>
                  }
                  @if (signal.retrievedAt) {
                    <span title="Date de consultation de la source">Consulté le {{ day(signal.retrievedAt) }}</span>
                  }
                  <div class="toolbar__spacer"></div>
                  @if (hasGap(signal)) {
                    <span class="wa-chip wa-chip--neutral" title="Un écart existe déjà sur cette compétence">
                      <span class="material-symbols-outlined">check_circle</span>
                      Écart déjà créé
                    </span>
                  } @else {
                    <button
                      class="btn btn--primary btn--small"
                      type="button"
                      [disabled]="pending() === signal.id"
                      (click)="promote(signal)"
                    >
                      <span class="material-symbols-outlined">add_task</span>
                      Transformer en écart
                    </button>
                  }
                  <button class="btn btn--ghost btn--small" type="button" (click)="dismiss(signal)">
                    Écarter
                  </button>
                </div>
              </article>
            }
            @if (filtered().length === 0) {
              <p class="empty">
                Aucun signal dans ce filtre. La veille n’a rien établi sur vos compétences, ou tout
                ce qu’elle a établi a été écarté.
              </p>
            }
          </div>
        </section>

        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>Règle de conversion</h2>
            <p class="panel__sub" style="margin-bottom: 10px">
              La veille ne déclenche jamais une formation directement. Elle produit un signal
              sourcé, qui peut devenir un écart proposé.
            </p>
            <ol class="steps">
              <li>Un signal est établi à partir d’une source réellement consultée.</li>
              <li>Sa pertinence est calculée par le serveur, à partir de l’importance de marché.</li>
              <li>Vous décidez de le transformer en écart, ou de l’écarter.</li>
              <li>L’écart devra être confirmé par une évaluation : aucune pratique observée ne peut être inventée.</li>
            </ol>
          </section>

          <section class="panel">
            <h2>Ce que l’agent ne fait pas</h2>
            <ul class="steps">
              <li>Il ne modifie pas vos niveaux de compétence.</li>
              <li>Il ne crée pas de formation sans validation humaine.</li>
              <li>Il ne déduit pas une maîtrise d’une simple lecture d’article.</li>
            </ul>
            <a class="btn btn--small" routerLink="/app/ecarts" style="margin-top: 10px">
              <span class="material-symbols-outlined">track_changes</span>
              Voir mes écarts
            </a>
          </section>
        </div>
      </div>
    </div>
  `,
  styles: [
    `
      .signal {
        padding: 14px 16px;
        border-radius: 13px;
        border: 1px solid var(--wa-border);
        background: #fff;
        border-left-width: 4px;
        border-left-color: var(--wa-ink-faint);
      }
      .signal[data-nature='TECHNOLOGIE'] {
        border-left-color: #7c3aed;
      }
      .signal[data-nature='OUTIL'] {
        border-left-color: #b26a00;
      }
      .signal[data-nature='PRATIQUE'] {
        border-left-color: #0f9d58;
      }
      .signal__head {
        display: flex;
        justify-content: space-between;
        gap: 12px;
        align-items: flex-start;
        flex-wrap: wrap;
      }
      .signal__head strong {
        font-size: 14px;
      }
      .signal__why {
        margin: 9px 0;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--wa-ink-soft);
      }
      .signal__action {
        display: flex;
        gap: 8px;
        padding: 10px 12px;
        border-radius: 10px;
        background: var(--wa-surface-2);
      }
      .signal__action .material-symbols-outlined {
        font-size: 17px;
        color: #b26a00;
      }
      .signal__action p {
        margin: 0;
        font-size: 12px;
        line-height: 1.5;
      }
      .signal__foot {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        margin-top: 10px;
        font-size: 10.5px;
        color: var(--wa-ink-faint);
      }
      .signal__source {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        color: var(--wa-ink-soft);
      }
      .signal__source .material-symbols-outlined {
        font-size: 14px;
      }
      .steps {
        margin: 0;
        padding-left: 18px;
        font-size: 12.5px;
        line-height: 1.7;
        color: var(--wa-ink-soft);
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TechWatchPage {
  private readonly data = inject(DataService);

  /** Signaux : ceux du serveur, ou ceux de la vitrine de démonstration. */
  readonly signals = this.data.techSignals;

  readonly high = computed(() =>
    this.signals().filter((signal) => signal.relevanceLabel === 'HAUTE'),
  );

  /** Répartition par nature d'exigence — ce que la veille a établi. */
  readonly byNature = computed(() => ({
    technologie: this.signals().filter((signal) => signal.nature === 'TECHNOLOGIE').length,
    outil: this.signals().filter((signal) => signal.nature === 'OUTIL').length,
    pratique: this.signals().filter((signal) => signal.nature === 'PRATIQUE').length,
    cadre: this.signals().filter((signal) => signal.nature === 'CADRE').length,
  }));

  readonly filters: { value: 'ALL' | TechSignal['nature']; label: string }[] = [
    { value: 'ALL', label: 'Tous' },
    { value: 'TECHNOLOGIE', label: 'Technologies' },
    { value: 'OUTIL', label: 'Outils' },
    { value: 'PRATIQUE', label: 'Pratiques' },
    { value: 'CADRE', label: 'Cadres' },
  ];

  readonly active = signal<'ALL' | TechSignal['nature']>('ALL');
  readonly message = signal('');
  readonly messageOk = signal(true);
  /** Signal en cours de traitement : le bouton ne peut pas être relancé. */
  readonly pending = signal('');

  readonly filtered = computed(() => {
    const filter = this.active();
    return filter === 'ALL'
      ? this.signals()
      : this.signals().filter((signal) => signal.nature === filter);
  });

  readonly converted = computed(
    () =>
      this.data
        .gaps()
        .filter((gap) => gap.observedFacts.some((fact) => fact.source === 'TECH_WATCH')).length,
  );

  /**
   * Un écart existe déjà sur cette compétence : proposer de le transformer
   * à nouveau mènerait à un cul-de-sac. C'est le **serveur** qui le dit —
   * l'interface ne recompose pas cette information.
   */
  hasGap(signal: TechSignal): boolean {
    return signal.hasGap;
  }

  async promote(signal: TechSignal): Promise<void> {
    this.pending.set(signal.id);
    this.message.set('');
    try {
      const result = await this.data.promoteSignal(signal.id);
      this.message.set(result.message);
      this.messageOk.set(result.ok);
    } finally {
      this.pending.set('');
    }
  }

  async dismiss(signal: TechSignal): Promise<void> {
    await this.data.dismissSignal(signal.id);
    this.message.set(
      `Signal « ${signal.title} » écarté. Il ne produira ni écart ni formation.`,
    );
    this.messageOk.set(true);
  }

  /** La pertinence est **décrite par le serveur** : elle n'est pas recalculée. */
  relevanceLabel(signal: TechSignal): string {
    return signal.relevanceLabel === 'HAUTE'
      ? 'Pertinence haute'
      : signal.relevanceLabel === 'MOYENNE'
        ? 'Pertinence moyenne'
        : 'Pertinence faible';
  }

  relevanceClass(signal: TechSignal): string {
    return signal.relevanceLabel === 'HAUTE'
      ? 'wa-chip wa-chip--warning'
      : signal.relevanceLabel === 'MOYENNE'
        ? 'wa-chip wa-chip--info'
        : 'wa-chip wa-chip--neutral';
  }

  natureLabel(nature: TechSignal['nature']): string {
    switch (nature) {
      case 'TECHNOLOGIE':
        return 'Technologie';
      case 'OUTIL':
        return 'Outil';
      case 'PRATIQUE':
        return 'Pratique';
      case 'CADRE':
        return 'Cadre';
      default:
        return 'Exigence';
    }
  }

  importanceLabel(importance: TechSignal['importance']): string {
    switch (importance) {
      case 'CRITIQUE':
        return 'Critique';
      case 'IMPORTANTE':
        return 'Importante';
      default:
        return 'Émergente';
    }
  }

  /** Formats recommandés par le serveur, nommés pour le collaborateur. */
  formatLabels(formats: string[]): string {
    const noms: Record<string, string> = {
      EBOOK: 'ebook',
      VIDEO: 'vidéo',
      INTERACTIVE: 'interactif',
      MULTIMEDIA: 'multimédia',
      PRACTICAL: 'pratique',
      PROJECT: 'projet',
      COACHING: 'coaching',
    };
    return formats.map((format) => noms[format] ?? format.toLowerCase()).join(', ');
  }

  day(value: string): string {
    return new Date(value).toLocaleDateString('fr-FR', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    });
  }
}
