import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { UnitIaContent } from '../../core/models';

/**
 * Une section de contenu rédigé par un agent.
 *
 * Elle porte un libellé, une icône, et les éléments à afficher. Les
 * sections **vides** n'existent pas : l'interface ne montre jamais un
 * titre suivi de rien.
 */
export interface IaSection {
  /** Libellé de la section. */
  label: string;
  /** Icône Material, pour la reconnaissance visuelle. */
  icon: string;
  /** Éléments affichés : du texte, ou une liste. */
  items: string[];
}

/**
 * Contenu pédagogique rédigé par un agent pour une unité.
 *
 * Ce contenu est **ajouté** au parcours déterministe : il ne le remplace
 * pas. Les durées, les seuils de maîtrise et les critères de validation
 * restent ceux du serveur, et ce composant ne les affiche pas — il ne
 * fait que montrer le **texte** que l'agent a écrit pour ce collaborateur.
 *
 * Un champ absent est un champ qui **ne concernait pas** le format
 * demandé : le composant ne comble jamais le vide, et il n'invente
 * aucune section.
 */
@Component({
  selector: 'wa-ia-content',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (sections().length > 0) {
      <section class="ia-content">
        <header class="ia-content__head">
          <span class="material-symbols-outlined">auto_awesome</span>
          <div>
            <strong>Contenu personnalisé pour vous</strong>
            <small>
              Rédigé par un agent, puis validé par le serveur. Les durées, les seuils et
              les critères de validation restent ceux du serveur.
            </small>
          </div>
        </header>

        @for (section of sections(); track section.label) {
          <div class="ia-content__section">
            <h5>
              <span class="material-symbols-outlined">{{ section.icon }}</span>
              {{ section.label }}
            </h5>
            @if (section.items.length === 1) {
              <p>{{ section.items[0] }}</p>
            } @else {
              <ul>
                @for (item of section.items; track item) {
                  <li>{{ item }}</li>
                }
              </ul>
            }
          </div>
        }
      </section>
    }
  `,
  styles: [
    `
      .ia-content {
        display: flex;
        flex-direction: column;
        gap: 12px;
        padding: 14px 16px;
        border-radius: 12px;
        background: var(--wa-primary-soft);
        border: 1px solid color-mix(in srgb, var(--wa-primary) 18%, transparent);
      }
      .ia-content__head {
        display: flex;
        gap: 10px;
        align-items: flex-start;
      }
      .ia-content__head > .material-symbols-outlined {
        color: var(--wa-primary-deep);
        font-size: 20px;
      }
      .ia-content__head strong {
        display: block;
        font-size: 12.5px;
      }
      .ia-content__head small {
        display: block;
        font-size: 10.5px;
        line-height: 1.5;
        color: var(--wa-ink-faint);
        margin-top: 2px;
      }
      .ia-content__section h5 {
        display: flex;
        gap: 6px;
        align-items: center;
        margin: 0 0 5px;
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--wa-primary-deep);
      }
      .ia-content__section h5 .material-symbols-outlined {
        font-size: 15px;
      }
      .ia-content__section p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.6;
      }
      .ia-content__section ul {
        margin: 0;
        padding-left: 18px;
        font-size: 12.5px;
        line-height: 1.6;
      }
    `,
  ],
})
export class IaContent {
  /** Contenu rédigé par l'agent pour l'unité affichée. */
  readonly content = input.required<UnitIaContent>();

  /**
   * Sections réellement affichables.
   *
   * Les champs vides sont écartés : une section vide est un bruit, et le
   * collaborateur ne doit pas lire « Questions » suivi de rien.
   */
  readonly sections = computed<IaSection[]>(() => {
    const contenu = this.content();
    const candidates: IaSection[] = [
      { label: 'Ce que vous allez faire', icon: 'flag', items: texte(contenu.resume) },
      { label: 'Consignes', icon: 'checklist', items: liste(contenu.consignes) },
      { label: 'Exemples', icon: 'lightbulb', items: liste(contenu.exemples) },
      { label: 'Notions clés', icon: 'school', items: liste(contenu.notions) },
      { label: 'Questions à vous poser', icon: 'help', items: liste(contenu.questions) },
      { label: 'Indices', icon: 'tips_and_updates', items: liste(contenu.indices) },
      { label: 'Relances socratiques', icon: 'forum', items: liste(contenu.prompts) },
      { label: 'Niveaux d’explication', icon: 'layers', items: liste(contenu.niveauxExplication) },
      { label: 'Signaux à surveiller', icon: 'sensors', items: liste(contenu.signaux) },
      { label: 'Critères de réussite', icon: 'fact_check', items: liste(contenu.criteres) },
      {
        label: 'Objectif de l’itération',
        icon: 'groups',
        items: texte(contenu.objectifEquipe),
      },
      {
        label: 'Votre contribution',
        icon: 'person',
        items: texte(contenu.tacheIndividuelle),
      },
      { label: 'Livrable attendu', icon: 'inventory', items: texte(contenu.livrable) },
      { label: 'Énoncé de l’exercice', icon: 'assignment', items: texte(contenu.exercice) },
      {
        label: 'Attendu dans votre réponse',
        icon: 'done_all',
        items: liste(contenu.attentesExercice),
      },
    ];
    return candidates.filter((section) => section.items.length > 0);
  });
}

/** Liste nettoyée : les éléments vides sont écartés. */
function liste(valeur: string[] | undefined): string[] {
  return (valeur ?? []).map((item) => item.trim()).filter((item) => item.length > 0);
}

/** Texte nettoyé : une chaîne vide est une absence. */
function texte(valeur: string | undefined): string[] {
  const nettoye = (valeur ?? '').trim();
  return nettoye ? [nettoye] : [];
}
