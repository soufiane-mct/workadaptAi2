import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import {
  CatalogueProposal,
  MarketRequirement,
  PROPOSAL_ORIGIN_LABELS,
  PROPOSAL_STATUS_LABELS,
  ProposalStatus,
} from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { apiErrorMessage } from '../../core/api/api.contract';

/**
 * Veille technologique — espace d'administration.
 *
 * Le cycle est court et lisible :
 *
 * 1. l'agent **produit** des propositions : un outil observé, une
 *    justification, des sources datées ;
 * 2. l'agent **ne publie jamais** : une proposition reste en attente ;
 * 3. l'administrateur **décide** — approuver, refuser, ou demander une
 *    modification — et le motif est conservé ;
 * 4. seule l'approbation **publie** une version du catalogue, et c'est
 *    le serveur qui l'écrit.
 *
 * L'interface ne calcule rien de tout cela : elle affiche ce que le
 * serveur renvoie. En mode démonstration, elle dit franchement que la
 * veille n'existe pas — elle n'invente ni proposition, ni version.
 */
@Component({
  selector: 'wa-veille-page',
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Veille technologique</h1>
          <p>
            L’agent de veille propose des outils à revoir ; il ne publie rien. Chaque
            proposition attend une décision motivée, et l’approbation est le seul chemin
            qui fasse entrer un outil au catalogue — avec une nouvelle version, tracée dans
            le journal d’audit.
          </p>
        </div>
        <div class="page-head__actions">
          <span class="wa-chip wa-chip--neutral">Catalogue {{ catalogueVersion() }}</span>
          <span class="wa-chip" [class]="pendingClass()">
            {{ pendingCount() }} proposition(s) en attente
          </span>
        </div>
      </header>

      @if (!serverMode) {
        <p class="note note--info">
          Cette information n’est disponible qu’en mode serveur : la veille s’appuie sur les
          observations du collecteur et sur le catalogue versionné, tous deux conservés par
          l’API. Aucune proposition n’est simulée ici.
        </p>
      } @else {
        @if (message()) {
          <p class="note" [class.note--ok]="messageOk()" [class.note--danger]="!messageOk()">
            {{ message() }}
          </p>
        }

        <div class="stat-grid">
          <div class="stat">
            <span>Version du catalogue</span>
            <strong>{{ catalogueVersion() }}</strong>
            <small>Empreinte {{ empreinte() }}</small>
          </div>
          <div class="stat">
            <span>Outils rattachés</span>
            <strong>{{ catalogueSuivies() }}</strong>
            <small>Compétences suivies</small>
          </div>
          <div class="stat">
            <span>Recherche web</span>
            <strong>{{ rechercheLabel() }}</strong>
            <small>{{ requetesJour() }} / {{ plafondJour() }} requêtes aujourd’hui</small>
          </div>
          <div class="stat">
            <span>Agent de veille</span>
            <strong>{{ agentStatut() }}</strong>
            <small>{{ agentMessage() }}</small>
          </div>
        </div>

        <section class="panel">
          <h2>Lancer une veille</h2>
          <p class="panel__sub">
            La recherche est exécutée sans modèle par le service de fond, puis un seul appel
            au modèle transforme le lot de résultats en propositions. Ce service HTTP ne
            contacte aucun fournisseur : il dépose un travail.
          </p>
          <div class="form-grid">
            <label class="wa-field">
              <span class="wa-field__label">Requêtes web (facultatif)</span>
              <input
                class="wa-input"
                type="text"
                placeholder="Séparez les requêtes par des virgules"
                [value]="requetesWeb()"
                (input)="requetesWeb.set($any($event.target).value)"
                [disabled]="busy()"
              />
            </label>
          </div>
          <div class="toolbar" style="margin-top: 10px">
            <button
              class="btn btn--primary"
              type="button"
              [disabled]="busy()"
              (click)="lancer()"
            >
              <span class="material-symbols-outlined">travel_explore</span>
              Lancer la veille
            </button>
            <button class="btn" type="button" [disabled]="busy()" (click)="refresh()">
              <span class="material-symbols-outlined">refresh</span>
              Actualiser
            </button>
          </div>
          @if (!rechercheDisponible()) {
            <p class="note" style="margin-top: 10px">
              Aucun fournisseur de recherche n’est configuré : la veille s’appuie uniquement sur
              les observations du collecteur. Rien n’est simulé en remplacement.
            </p>
          }
        </section>

        <section class="panel">
          <div class="toolbar" style="margin-bottom: 12px">
            <h2 style="margin: 0">Propositions à revoir</h2>
            <div class="toolbar__spacer"></div>
            <div class="filters">
              @for (statut of statuts; track statut) {
                <button
                  type="button"
                  class="filter"
                  [class.filter--on]="filtre() === statut"
                  (click)="filtre.set(statut)"
                >
                  {{ statutLabels[statut] }}
                </button>
              }
            </div>
          </div>

          @if (propositions().length === 0) {
            <p class="empty">
              Aucune proposition dans cet état. L’agent ne publie rien : une proposition
              n’apparaît ici que lorsqu’un outil observé est absent du catalogue.
            </p>
          } @else {
            <div class="list">
              @for (proposition of propositions(); track proposition.id) {
                <article class="proposal" [attr.data-statut]="proposition.statut">
                  <div class="proposal__head">
                    <div>
                      <strong>{{ proposition.libelle }}</strong>
                      <small class="wa-muted">
                        {{ proposition.outil }} · {{ proposition.famille }} ·
                        catalogue {{ proposition.catalogueVersion }}
                      </small>
                    </div>
                    <div class="chips">
                      <span class="wa-chip wa-chip--neutral">
                        {{ origineLabels[proposition.origine] }}
                      </span>
                      <span class="wa-chip" [class]="statutClass(proposition.statut)">
                        {{ statutLabels[proposition.statut] }}
                      </span>
                    </div>
                  </div>

                  <p class="proposal__justification">{{ proposition.justification }}</p>

                  <div class="proposal__sources">
                    <span class="proposal__sources-title">Sources citées</span>
                    <ul>
                      @for (source of proposition.sources; track source.url ?? source.reference) {
                        <li>
                          @if (source.url) {
                            <a [href]="source.url" target="_blank" rel="noopener noreferrer">
                              {{ source.titre || source.url }}
                            </a>
                          } @else {
                            <span>{{ source.titre || 'Observation' }}</span>
                          }
                          <span class="wa-muted">
                            · {{ source.date }}
                            @if (source.type === 'OBSERVATION') {
                              · référence pseudonyme {{ source.reference }}
                            }
                          </span>
                        </li>
                      }
                    </ul>
                  </div>

                  @if (proposition.motif) {
                    <p class="note note--info">Motif de la décision : {{ proposition.motif }}</p>
                  }

                  @if (proposition.statut === 'PENDING') {
                    @if (decisionFor() === proposition.id) {
                      <div class="decision">
                        <label class="wa-field">
                          <span class="wa-field__label">Motif de la décision (obligatoire)</span>
                          <textarea
                            class="wa-textarea"
                            [value]="motif()"
                            (input)="motif.set($any($event.target).value)"
                            placeholder="Expliquez la décision : elle est conservée et journalisée."
                          ></textarea>
                        </label>
                        @if (decision() === 'APPROVE') {
                          <label class="wa-field">
                            <span class="wa-field__label">Compétence visée (facultatif)</span>
                            <select
                              class="wa-select"
                              [value]="competenceCode()"
                              (change)="competenceCode.set($any($event.target).value)"
                            >
                              <option value="">— Aucune compétence rattachée —</option>
                              @for (competence of competences(); track competence.code) {
                                <option [value]="competence.code">
                                  {{ competence.label }} ({{ competence.category }})
                                </option>
                              }
                            </select>
                          </label>
                          <p class="wa-small wa-muted">
                            L’approbation publie une nouvelle version du catalogue. Le serveur
                            refuse une compétence qui n’existe pas.
                          </p>
                        }
                        <div class="toolbar">
                          <button
                            class="btn btn--primary"
                            type="button"
                            [disabled]="busy() || motif().trim().length < 3"
                            (click)="decider('APPROVE')"
                          >
                            Confirmer l’approbation
                          </button>
                          <button
                            class="btn"
                            type="button"
                            [disabled]="busy()"
                            (click)="cancel()"
                          >
                            Annuler
                          </button>
                        </div>
                      </div>
                    } @else {
                      <div class="toolbar">
                        <button
                          class="btn btn--primary btn--small"
                          type="button"
                          [disabled]="busy()"
                          (click)="openDecision(proposition, 'APPROVE')"
                        >
                          Approuver
                        </button>
                        <button
                          class="btn btn--small"
                          type="button"
                          [disabled]="busy()"
                          (click)="openDecision(proposition, 'REJECT')"
                        >
                          Refuser
                        </button>
                        <button
                          class="btn btn--small"
                          type="button"
                          [disabled]="busy()"
                          (click)="openDecision(proposition, 'CHANGES')"
                        >
                          Demander une modification
                        </button>
                      </div>
                    }
                  } @else if (proposition.versionAppliquee) {
                    <p class="wa-small wa-muted">
                      Publiée dans la version {{ proposition.versionAppliquee }}
                      @if (proposition.competenceCode) {
                        · rattachée à la compétence {{ proposition.competenceCode }}
                      }
                    </p>
                  }
                </article>
              }
            </div>
          }
        </section>

        <section class="panel">
          <div class="toolbar" style="margin-bottom: 12px">
            <h2 style="margin: 0">Veille métier — le marché réel</h2>
            <div class="toolbar__spacer"></div>
            <button class="btn" type="button" [disabled]="busy()" (click)="chargerMarche()">
              <span class="material-symbols-outlined">refresh</span>
              Actualiser le marché
            </button>
          </div>
          <p class="panel__sub">
            La veille marché est distincte de la veille technologique : celle-ci observe les
            postes, celle-là consulte les registres publics (npm, PyPI, GitHub) et énonce ce
            que le monde attend aujourd’hui de chaque compétence suivie. Chaque exigence porte
            sa source, sa date de publication, sa date de consultation et le modèle qui l’a
            formulée. Elle ne modifie ni niveau, ni cible, ni parcours.
          </p>

          @if (marche().length === 0) {
            <p class="empty">
              Aucune exigence de marché n’a encore été établie. La veille s’exécute une fois par
              jour et par organisation ; elle peut aussi être bloquée par un quota de recherche.
              Rien n’est simulé en remplacement.
            </p>
          } @else {
            <div class="stat-grid">
              <div class="stat">
                <span>Exigences établies</span>
                <strong>{{ marche().length }}</strong>
                <small>{{ competencesMarche() }} compétence(s) couverte(s)</small>
              </div>
              <div class="stat">
                <span>Sources distinctes</span>
                <strong>{{ sourcesMarche() }}</strong>
                <small>URL réellement consultées</small>
              </div>
              <div class="stat">
                <span>Dernière détection</span>
                <strong style="font-size: 15px">{{ derniereMarche() }}</strong>
                <small>Date de la veille</small>
              </div>
              <div class="stat">
                <span>Agent de veille métier</span>
                <strong>{{ marcheStatut() }}</strong>
                <small>{{ marcheMessage() }}</small>
              </div>
            </div>

            <div class="list" style="margin-top: 14px">
              @for (exigence of marche(); track exigence.id) {
                <article class="proposal">
                  <div class="proposal__head">
                    <div>
                      <strong>{{ exigence.exigence }}</strong>
                      <small class="wa-muted">
                        {{ exigence.competenceLabel }} · {{ exigence.nature }} ·
                        {{ exigence.importance }}
                      </small>
                    </div>
                    <div class="chips">
                      <span class="wa-chip wa-chip--info">{{ exigence.provider }}</span>
                      @if (exigence.model) {
                        <span class="wa-chip wa-chip--neutral">{{ exigence.model }}</span>
                      }
                    </div>
                  </div>
                  <p class="proposal__justification">{{ exigence.explicite }}</p>
                  <div class="proposal__sources">
                    <span class="proposal__sources-title">Source</span>
                    <ul>
                      <li>
                        <a [href]="exigence.sourceUrl" target="_blank" rel="noopener noreferrer">
                          {{ exigence.sourceTitle || exigence.sourceUrl }}
                        </a>
                        <span class="wa-muted">
                          · publiée le {{ exigence.sourceDate ? jour(exigence.sourceDate) : 'date inconnue' }}
                          · consultée le {{ exigence.retrievedAt ? jour(exigence.retrievedAt) : '—' }}
                        </span>
                      </li>
                    </ul>
                  </div>
                </article>
              }
            </div>
          }
        </section>
      }
    </div>
  `,
  styles: [
    `
      .proposal {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 14px 16px;
        border-radius: 12px;
        border: 1px solid var(--wa-border);
        background: #fff;
      }
      .proposal__head {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 12px;
        flex-wrap: wrap;
      }
      .proposal__head strong {
        display: block;
        font-size: 13px;
      }
      .proposal__head small {
        display: block;
        margin-top: 2px;
        font-size: 11px;
      }
      .proposal__justification {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--wa-ink);
      }
      .proposal__sources {
        padding: 10px 12px;
        border-radius: 10px;
        background: var(--wa-surface-2);
      }
      .proposal__sources-title {
        display: block;
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        font-weight: 700;
        color: var(--wa-ink-faint);
      }
      .proposal__sources ul {
        margin: 6px 0 0;
        padding-left: 18px;
        font-size: 11.5px;
        line-height: 1.55;
      }
      .decision {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 12px;
        border-radius: 10px;
        border: 1px dashed var(--wa-border-strong);
        background: var(--wa-surface-2);
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class VeillePage {
  private readonly data = inject(DataService);

  /** Vrai quand le serveur est l'autorité des données. */
  readonly serverMode = this.data.serverMode;

  /** État de la veille, servi par le serveur. */
  readonly veille = this.data.veille;

  readonly statutLabels = PROPOSAL_STATUS_LABELS;
  readonly origineLabels = PROPOSAL_ORIGIN_LABELS;
  readonly statuts: ProposalStatus[] = ['PENDING', 'APPROVED', 'CHANGES_REQUESTED', 'REJECTED'];

  readonly message = signal('');
  readonly error = signal('');
  readonly busy = signal(false);

  /** Filtre d'état des propositions. */
  readonly filtre = signal<ProposalStatus>('PENDING');

  /** Requêtes web demandées par l'administrateur, en texte libre. */
  readonly requetesWeb = signal('');

  /** Proposition dont la décision est en cours de saisie. */
  readonly decisionFor = signal<string | null>(null);

  /** Décision en cours : approbation, refus ou demande de modification. */
  readonly decision = signal<'APPROVE' | 'REJECT' | 'CHANGES'>('APPROVE');

  /** Motif de la décision, conservé par le serveur. */
  readonly motif = signal('');

  /** Compétence visée, pour une approbation. */
  readonly competenceCode = signal('');

  readonly catalogueVersion = computed(() => this.veille()?.catalogue.version ?? '—');
  readonly empreinte = computed(() => {
    const valeur = this.veille()?.catalogue.empreinte ?? '';
    return valeur ? `${valeur.slice(0, 12)}…` : '—';
  });
  readonly catalogueSuivies = computed(() => this.veille()?.catalogue.suivies ?? 0);
  readonly rechercheDisponible = computed(() => this.veille()?.rechercheWeb.disponible ?? false);
  readonly fournisseur = computed(() => this.veille()?.rechercheWeb.fournisseur ?? null);
  readonly rechercheLabel = computed(() => {
    if (!this.rechercheDisponible()) {
      return 'Indisponible';
    }
    if (this.fournisseur() === 'BRAVE') {
      return 'Brave';
    }
    if (this.fournisseur() === 'TAVILY') {
      return 'Tavily';
    }
    if (this.fournisseur() === 'REGISTRES') {
      return 'Registres publics (npm, PyPI, GitHub)';
    }
    return 'Aucun fournisseur';
  });
  readonly requetesJour = computed(() => this.veille()?.rechercheWeb.requetesJour ?? 0);
  readonly plafondJour = computed(() => this.veille()?.rechercheWeb.plafondJour ?? 0);
  readonly agentStatut = computed(() => {
    const statut = this.veille()?.agent?.['statut'];
    return typeof statut === 'string' ? statut : '—';
  });
  readonly agentMessage = computed(() => {
    const message = this.veille()?.agent?.['message'];
    return typeof message === 'string' ? message : '';
  });
  readonly pendingCount = computed(() => this.veille()?.propositions['PENDING'] ?? 0);
  readonly competences = computed(() => this.veille()?.competences ?? []);
  readonly propositions = computed(() => {
    const toutes = this.veille()?.propositionsListe ?? [];
    return toutes.filter((proposition) => proposition.statut === this.filtre());
  });

  /**
   * Exigences professionnelles du marché, lues depuis le serveur.
   *
   * Elles sont vides tant que la veille métier n'a rien établi : c'est un
   * état normal, et l'interface le dit. Aucune exigence n'est reconstituée
   * côté navigateur.
   */
  readonly marche = signal<MarketRequirement[]>([]);
  readonly marcheAgent = signal<Record<string, unknown>>({});
  readonly marcheCompteurs = signal<Record<string, unknown>>({});

  readonly competencesMarche = computed(
    () => new Set(this.marche().map((exigence) => exigence.skillCode)).size,
  );
  readonly sourcesMarche = computed(
    () => new Set(this.marche().map((exigence) => exigence.sourceUrl)).size,
  );
  readonly marcheStatut = computed(() => {
    const statut = this.marcheAgent()['statut'];
    return typeof statut === 'string' ? statut : '—';
  });
  readonly marcheMessage = computed(() => {
    const message = this.marcheAgent()['message'];
    return typeof message === 'string' ? message : '';
  });
  readonly derniereMarche = computed(() => {
    const date = this.marcheCompteurs()['derniere_detection'];
    return typeof date === 'string' ? this.jour(date) : '—';
  });

  readonly messageOk = computed(() => this.error().length === 0 && this.message().length > 0);

  constructor() {
    if (this.serverMode) {
      void this.refresh();
      void this.chargerMarche();
    }
  }

  /**
   * Charge l'état de la veille métier.
   *
   * Un échec de lecture laisse les compteurs vides : l'interface ne
   * montre alors aucune exigence, plutôt qu'une exigence sans source.
   */
  async chargerMarche(): Promise<void> {
    this.busy.set(true);
    try {
      const etat = await this.data.loadVeilleMetier();
      if (!etat) {
        this.marche.set([]);
        return;
      }
      this.marche.set(
        (etat.exigences ?? []).map((exigence) => ({
          id: exigence.id,
          skillCode: exigence.skill_code,
          competenceLabel: exigence.competence_label,
          exigence: exigence.exigence,
          nature: exigence.nature,
          importance: exigence.importance,
          explicite: exigence.explicite,
          sourceUrl: exigence.source_url,
          sourceTitle: exigence.source_title,
          sourceDate: exigence.source_date,
          retrievedAt: exigence.retrieved_at,
          provider: exigence.provider,
          model: exigence.model,
        })),
      );
      this.marcheAgent.set(etat.agent ?? {});
      this.marcheCompteurs.set(etat.marche ?? {});
    } catch (error) {
      this.error.set(apiErrorMessage(error));
      this.marche.set([]);
    } finally {
      this.busy.set(false);
    }
  }

  /** Date lisible, en français. */
  jour(value: string): string {
    return new Date(value).toLocaleDateString('fr-FR', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    });
  }

  pendingClass(): string {
    return this.pendingCount() > 0 ? 'wa-chip--warning' : 'wa-chip--neutral';
  }

  statutClass(statut: ProposalStatus): string {
    if (statut === 'APPROVED') {
      return 'wa-chip--success';
    }
    if (statut === 'REJECTED') {
      return 'wa-chip--danger';
    }
    if (statut === 'CHANGES_REQUESTED') {
      return 'wa-chip--warning';
    }
    return 'wa-chip--info';
  }

  /**
   * Recharge l'état de la veille.
   *
   * Tout vient du serveur : le catalogue, les propositions, le budget
   * de recherche et l'état de l'agent.
   */
  async refresh(): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    try {
      await this.data.loadVeille();
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Dépose une veille.
   *
   * Le service HTTP ne contacte aucun fournisseur : c'est le worker qui
   * fait la recherche web, puis l'appel au modèle. Le compte rendu dit
   * ce qui a été déposé, et ce qui a été bloqué.
   */
  async lancer(): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    try {
      const requetes = this.requetesWeb()
        .split(',')
        .map((requete) => requete.trim())
        .filter((requete) => requete.length > 0);
      const depose = await this.data.launchVeille(requetes);
      if (!depose) {
        this.error.set(
          "Cette information n'est disponible qu'en mode serveur : la veille s'appuie sur le catalogue versionné conservé par l'API.",
        );
        return;
      }
      await this.data.loadVeille();
      this.message.set(
        'Veille déposée : le service de fond prépare les sources, puis rédige les propositions. Rien n’est publié sans votre décision.',
      );
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Ouvre la saisie d'une décision sur une proposition. */
  openDecision(proposition: CatalogueProposal, decision: 'APPROVE' | 'REJECT' | 'CHANGES'): void {
    this.decisionFor.set(proposition.id);
    this.decision.set(decision);
    this.motif.set('');
    this.competenceCode.set(proposition.competenceCode ?? '');
    this.error.set('');
  }

  /** Abandonne la saisie de la décision : rien n'est envoyé au serveur. */
  cancel(): void {
    this.decisionFor.set(null);
    this.motif.set('');
    this.competenceCode.set('');
  }

  /**
   * Envoie la décision au serveur.
   *
   * Le serveur reste l'autorité : il refuse une compétence qui
   * n'existe pas, et il refuse d'approuver un outil déjà connu. Sa
   * réponse fait foi — l'interface ne conclut rien de son côté.
   */
  async decider(decision: 'APPROVE' | 'REJECT' | 'CHANGES'): Promise<void> {
    const propositionId = this.decisionFor();
    if (!propositionId) {
      return;
    }
    // Le motif est obligatoire : il est conservé, journalisé, et il
    // explique la décision. Le bouton est désactivé sans lui, mais la
    // garde est ici aussi : une décision sans motif ne part jamais.
    if (this.motif().trim().length < 3) {
      this.error.set(
        'Une décision de veille doit être motivée : le motif est conservé et journalisé.',
      );
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      await this.data.decideVeilleProposal(propositionId, decision, {
        motif: this.motif().trim(),
        competence_code: decision === 'APPROVE' ? this.competenceCode().trim() || null : null,
      });
      await this.data.loadVeille();
      this.cancel();
      this.message.set(
        decision === 'APPROVE'
          ? 'Proposition approuvée : le catalogue a publié une nouvelle version, journalisée.'
          : decision === 'REJECT'
            ? 'Proposition refusée : le motif est conservé.'
            : 'Proposition renvoyée au producteur : la demande de modification est conservée.',
      );
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }
}
