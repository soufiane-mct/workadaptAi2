import {
  ChangeDetectionStrategy,
  Component,
  inject,
  OnDestroy,
  OnInit,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import {
  COLLECTION_SOURCE_LABELS,
  CollectionSource,
  PurgeReport,
} from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { WorkAdaptApi, apiErrorMessage } from '../../core/api/api.contract';

@Component({
  selector: 'wa-collecte-page',
  imports: [RouterLink],
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Collecte permanente</h1>
          <p>
            La collecte ne s’arrête jamais : après le diagnostic initial, elle continue pendant
            les formations et les évaluations. Chaque événement est horodaté, sourcé et
            vérifiable ; l’IA n’invente aucun fait.
          </p>
        </div>
        <div class="page-head__actions">
          <button class="btn btn--primary" type="button" [disabled]="running() || busy()" (click)="run()">
            <span class="material-symbols-outlined">{{ busy() ? 'hourglass_top' : 'sync' }}</span>
            {{ busy() ? 'Collecte en cours…' : 'Relire la collecte' }}
          </button>
          @if (!serverMode) {
            <button class="btn" type="button" [disabled]="running() || busy()" (click)="simulateFailure()">
              <span class="material-symbols-outlined">wifi_off</span>
              Simuler un échec
            </button>
          }
          @if (failed()) {
            <button class="btn" type="button" [disabled]="busy()" (click)="retry()">
              <span class="material-symbols-outlined">restart_alt</span>
              Reprendre
            </button>
          }
        </div>
      </header>

      @if (serverMode) {
        <section class="panel">
          <div
            class="page-head__actions"
            style="justify-content: space-between; align-items: flex-start"
          >
            <div>
              <h2>Collecteur ActivityWatch</h2>
              <p class="panel__sub">
                Le serveur relève l'API locale ActivityWatch de ce poste et ingère les événements
                observés dans votre fil de collecte. La collecte continue même si vous fermez
                cette page ; elle s'arrête si vous retirez votre consentement ou purgez vos
                données.
              </p>
            </div>
            <span class="wa-chip" [class]="collectorClass()">{{ collectorLabel() }}</span>
          </div>

          @if (collector(); as etat) {
            <div class="kv-grid" style="margin-top: 14px">
              <div class="kv">
                <span>API ActivityWatch locale</span>
                <strong>{{ etat.available ? 'Disponible' : 'Indisponible' }}</strong>
              </div>
              <div class="kv">
                <span>Dernière synchronisation</span>
                <strong>{{ when(etat.lastSyncAt) }}</strong>
              </div>
              <div class="kv">
                <span>Dernière tentative</span>
                <strong>{{ when(etat.lastAttemptAt) }}</strong>
              </div>
              <div class="kv">
                <span>Collecte démarrée</span>
                <strong>{{ when(etat.startedAt) }}</strong>
              </div>
            </div>

            @if (!etat.consent) {
              <p class="note note--danger" style="margin-top: 12px">
                Le consentement de collecte est retiré : le collecteur ne peut ni démarrer ni
                synchroniser.
                <a routerLink="/app/confidentialite">Gérer mes consentements</a>.
              </p>
            }
            @if (etat.lastError) {
              <p class="note note--danger" style="margin-top: 12px">{{ etat.lastError }}</p>
            }
          } @else {
            <p class="panel__sub" style="margin-top: 12px">
              État du collecteur en cours de lecture…
            </p>
          }

          <div class="page-head__actions" style="margin-top: 14px">
            <button
              class="btn btn--primary"
              type="button"
              [disabled]="collectorBusy() || !canStartCollector()"
              (click)="startCollector()"
            >
              <span class="material-symbols-outlined">play_arrow</span>
              Démarrer la collecte
            </button>
            <button
              class="btn"
              type="button"
              [disabled]="collectorBusy() || !canStopCollector()"
              (click)="stopCollector()"
            >
              <span class="material-symbols-outlined">stop_circle</span>
              Arrêter
            </button>
            <button
              class="btn"
              type="button"
              [disabled]="collectorBusy() || !canSyncCollector()"
              (click)="syncCollector()"
            >
              <span class="material-symbols-outlined">sync</span>
              Synchroniser
            </button>
          </div>

          @if (collectorMessage()) {
            <p
              class="note"
              [class.note--ok]="!collectorError()"
              [class.note--danger]="collectorError()"
            >
              {{ collectorMessage() }}
            </p>
          }
        </section>
      }

      <div class="stat-grid">
        <div class="stat">
          <span>Sources connectées</span>
          <strong>{{ connected() }} / {{ sources().length }}</strong>
          <small>Desktop, applications, veille</small>
        </div>
        <div class="stat">
          <span>Événements (24 h)</span>
          <strong>{{ last24h() }}</strong>
          <small>{{ events().length }} événements conservés</small>
        </div>
        <div class="stat">
          <span>Dernière exécution</span>
          <strong>{{ lastRun()?.status === 'FAILED' ? 'Échec' : 'Réussie' }}</strong>
          <small>{{ when(lastRun()?.startedAt) }}</small>
        </div>
        <div class="stat">
          <span>Écarts en attente</span>
          <strong>{{ queuedGaps().length }}</strong>
          <small>Détectés pendant un cycle actif</small>
        </div>
      </div>

      @if (message()) {
        <p class="note" [class.note--ok]="!failed() && !apiError()" [class.note--danger]="failed() || apiError()">{{ message() }}</p>
      }

      <div class="split">
        <section class="panel">
          <h2>Fil des événements</h2>
          <p class="panel__sub">
            Les faits observés et les déclarations sont distingués. Une déclaration ne devient
            jamais une preuve sans évaluation.
          </p>
          <div class="timeline">
            @for (event of events(); track event.id) {
              <article class="event">
                <div class="event__dot" [class.event__dot--observed]="event.observed"></div>
                <div class="event__body">
                  <div class="event__head">
                    <strong>{{ event.label }}</strong>
                    <span class="wa-chip wa-chip--neutral">{{ sourceLabel(event.source) }}</span>
                    <span class="event__type">{{ event.observed ? 'Observé' : 'Déclaré' }}</span>
                  </div>
                  <p>{{ event.detail }}</p>
                  <div class="event__foot">
                    <span>{{ when(event.at) }}</span>
                    <span>confiance {{ Math.round(event.confidence * 100) }} %</span>
                    <span class="wa-mono">{{ event.proof }}</span>
                  </div>
                  @if (event.skillCodes.length > 0) {
                    <div class="chips" style="margin-top: 6px">
                      @for (code of event.skillCodes; track code) {
                        <span class="wa-chip wa-chip--info">{{ skillLabel(code) }}</span>
                      }
                    </div>
                  }
                </div>
              </article>
            }
            @if (events().length === 0) {
              <p class="empty">Aucun événement collecté pour l’instant.</p>
            }
          </div>
        </section>

        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>Sources</h2>
            <p class="panel__sub">Chaque source peut être partielle ou indisponible sans bloquer les autres.</p>
            <div class="list">
              @for (source of sources(); track source.code) {
                <div class="row">
                  <span class="icon-round material-symbols-outlined">{{ iconFor(source.code) }}</span>
                  <div class="row__main">
                    <strong>{{ source.label }}</strong>
                    <p>{{ source.description }}</p>
                    <small class="wa-small wa-muted">Dernière synchro : {{ when(source.lastSync) }} · {{ source.records ?? 0 }} enregistrements</small>
                  </div>
                  <div class="row__meta">
                    <span class="wa-chip" [class]="statusClass(source.status)">{{ statusLabel(source.status) }}</span>
                  </div>
                </div>
              }
            </div>
          </section>

          <section class="panel">
            <h2>Exécutions récentes</h2>
            <p class="panel__sub">Un échec est conservé, jamais masqué.</p>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Événements</th>
                    <th>Nouveaux écarts</th>
                    <th>Statut</th>
                  </tr>
                </thead>
                <tbody>
                  @for (run of runs(); track run.id) {
                    <tr>
                      <td>{{ run.kind === 'INITIAL' ? 'Initiale' : 'Quotidienne' }}<br /><small class="wa-muted">{{ when(run.startedAt) }}</small></td>
                      <td>{{ run.eventsCount }}</td>
                      <td>{{ run.newGaps }}</td>
                      <td>
                        <span class="wa-chip" [class]="runClass(run.status)">{{ runLabel(run.status) }}</span>
                        @if (run.error) {
                          <div class="wa-small wa-muted" style="margin-top: 4px">{{ run.error }}</div>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </div>

      <section class="panel">
        <h2>Ce que la collecte réinjecte dans la boucle</h2>
        <div class="form-grid form-grid--2">
          <div class="kv">
            <span>Fin de formation</span>
            <strong>Fin de formation réinjectée</strong>
            <p class="wa-small wa-muted" style="margin: 4px 0 0">
              Recalcule le niveau et passe l’écart en « partiellement résolu » : seule
              l’évaluation peut prouver la maîtrise.
            </p>
          </div>
          <div class="kv">
            <span>Résultat d’évaluation</span>
            <strong>Résultat d’évaluation réinjecté</strong>
            <p class="wa-small wa-muted" style="margin: 4px 0 0">
              Fixe le niveau réel, clôt l’écart en cas de réussite, sinon le maintient ouvert et
              déclenche une remédiation.
            </p>
          </div>
        </div>
      </section>

      @if (serverMode) {
        <section class="panel">
          <h2>Purger les données de collecte</h2>
          <p class="panel__sub">
            Cette action est volontaire et irréversible pour les relevés bruts : ils sont
            effacés de la plateforme. Vos consentements, votre historique d’audit, vos niveaux
            vérifiés, votre historique de formation et vos certificats sont conservés. Le poste
            émetteur cesse immédiatement de transmettre.
          </p>
          <div class="page-head__actions">
            <button
              class="btn btn--danger"
              type="button"
              [disabled]="busy()"
              (click)="purge()"
            >
              <span class="material-symbols-outlined">delete_forever</span>
              Purger mes données de collecte
            </button>
          </div>
          @if (purgeReport(); as rapport) {
            <div class="kv-grid" style="margin-top: 14px">
              <div class="kv">
                <span>Éléments effacés</span>
                <strong>{{ rapport.totalSupprime }}</strong>
              </div>
              <div class="kv">
                <span>Relevés effacés</span>
                <strong>{{ rapport.evenementsSupprimes }}</strong>
              </div>
              <div class="kv">
                <span>Postes arrêtés</span>
                <strong>{{ rapport.jetonsRevoques }}</strong>
              </div>
              <div class="kv">
                <span>Certificats conservés</span>
                <strong>{{ rapport.conservees['certificats'] ?? 0 }}</strong>
              </div>
            </div>
          }
        </section>
      }
    </div>
  `,
  styles: [
    `
      .timeline {
        display: flex;
        flex-direction: column;
        gap: 0;
      }
      .event {
        display: flex;
        gap: 12px;
        padding: 12px 0;
        border-bottom: 1px dashed var(--wa-border);
      }
      .event:last-child {
        border-bottom: none;
      }
      .event__dot {
        width: 11px;
        height: 11px;
        margin-top: 5px;
        flex: none;
        border-radius: 50%;
        background: #c7d2fe;
        box-shadow: 0 0 0 3px #eef2ff;
      }
      .event__dot--observed {
        background: #0f9d58;
        box-shadow: 0 0 0 3px #e7f7ef;
      }
      .event__body {
        flex: 1;
        min-width: 0;
      }
      .event__head {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .event__head strong {
        font-size: 12.5px;
      }
      .event__type {
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--wa-ink-faint);
        font-weight: 700;
      }
      .event p {
        margin: 3px 0 0;
        font-size: 12px;
        line-height: 1.5;
        color: var(--wa-ink-soft);
      }
      .event__foot {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        margin-top: 5px;
        font-size: 10.5px;
        color: var(--wa-ink-faint);
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class CollectePage implements OnInit, OnDestroy {
  private readonly data = inject(DataService);
  private readonly api = inject(WorkAdaptApi);

  readonly events = this.data.collectionEvents;
  readonly runs = this.data.collectionRuns;
  readonly sources = this.data.dataSources;
  readonly last24h = this.data.collectionLast24h;
  readonly connected = this.data.collectionConnectedSources;
  readonly lastRun = this.data.collectionLastRun;
  readonly running = this.data.collectionRunning;
  readonly failed = this.data.collectionFailed;
  readonly queuedGaps = this.data.queuedGaps;
  readonly Math = Math;

  readonly message = signal('');
  readonly busy = signal(false);
  readonly apiError = signal(false);
  /** Compte rendu de la dernière purge volontaire. */
  readonly purgeReport = signal<PurgeReport | null>(null);

  /** Vrai quand le fil de collecte est alimenté par le serveur. */
  readonly serverMode = this.data.serverMode;

  /** État réel du collecteur ActivityWatch (mode serveur). */
  readonly collector = this.data.collectorStatus;
  readonly collectorBusy = signal(false);
  readonly collectorMessage = signal('');
  readonly collectorError = signal(false);

  /** Rafraîchissement périodique du collecteur et du fil pendant que la page est ouverte. */
  private collectorTimer: ReturnType<typeof setInterval> | undefined;

  ngOnInit(): void {
    if (!this.serverMode) {
      return;
    }
    void this.rafraichirCollecteurEtFil();
    this.collectorTimer = setInterval(() => void this.rafraichirCollecteurEtFil(), 10_000);
  }

  ngOnDestroy(): void {
    if (this.collectorTimer !== undefined) {
      clearInterval(this.collectorTimer);
      this.collectorTimer = undefined;
    }
  }

  /**
   * Relit l'état du collecteur et le fil de collecte sans message d'erreur
   * visible : une indisponibilité passagère ne doit pas effacer l'affichage.
   */
  private async rafraichirCollecteurEtFil(): Promise<void> {
    if (!this.serverMode || this.collectorBusy()) {
      return;
    }
    try {
      await this.data.refreshCollector();
      await this.data.refreshCollection();
    } catch {
      // Lecture silencieuse : le prochain cycle réessaie.
    }
  }

  collectorLabel(): string {
    const etat = this.collector();
    if (!etat) {
      return 'État inconnu';
    }
    return etat.active ? 'Collecte active' : 'Collecte arrêtée';
  }

  collectorClass(): string {
    return this.collector()?.active ? 'wa-chip wa-chip--success' : 'wa-chip wa-chip--neutral';
  }

  canStartCollector(): boolean {
    const etat = this.collector();
    return !!etat && !etat.active && etat.consent;
  }

  canStopCollector(): boolean {
    return this.collector()?.active === true;
  }

  canSyncCollector(): boolean {
    const etat = this.collector();
    return !!etat && etat.active && etat.consent;
  }

  /** Démarre la collecte ActivityWatch côté serveur. */
  async startCollector(): Promise<void> {
    if (this.collectorBusy()) {
      return;
    }
    this.collectorBusy.set(true);
    this.collectorError.set(false);
    try {
      const etat = await this.data.startCollector();
      if (!etat) {
        this.collectorError.set(true);
        this.collectorMessage.set('Démarrage disponible uniquement en mode serveur.');
        return;
      }
      this.collectorMessage.set(
        'Collecte ActivityWatch démarrée : les relevés du poste sont synchronisés par le serveur.',
      );
    } catch (error) {
      this.collectorError.set(true);
      this.collectorMessage.set(apiErrorMessage(error));
    } finally {
      this.collectorBusy.set(false);
    }
  }

  /** Arrête la collecte ActivityWatch côté serveur. */
  async stopCollector(): Promise<void> {
    if (this.collectorBusy()) {
      return;
    }
    this.collectorBusy.set(true);
    this.collectorError.set(false);
    try {
      const etat = await this.data.stopCollector();
      if (!etat) {
        this.collectorError.set(true);
        this.collectorMessage.set('Arrêt disponible uniquement en mode serveur.');
        return;
      }
      this.collectorMessage.set(
        etat.active ? 'La collecte est toujours active.' : 'Collecte ActivityWatch arrêtée.',
      );
    } catch (error) {
      this.collectorError.set(true);
      this.collectorMessage.set(apiErrorMessage(error));
    } finally {
      this.collectorBusy.set(false);
    }
  }

  /** Relève immédiatement ActivityWatch et affiche le compte rendu. */
  async syncCollector(): Promise<void> {
    if (this.collectorBusy()) {
      return;
    }
    this.collectorBusy.set(true);
    this.collectorError.set(false);
    try {
      const rapport = await this.data.syncCollector();
      if (!rapport) {
        this.collectorError.set(true);
        this.collectorMessage.set('Synchronisation disponible uniquement en mode serveur.');
        return;
      }
      this.collectorMessage.set(
        `Synchronisation : ${rapport.message} (${rapport.received} relevé(s) lu(s)).`,
      );
    } catch (error) {
      this.collectorError.set(true);
      this.collectorMessage.set(apiErrorMessage(error));
    } finally {
      this.collectorBusy.set(false);
    }
  }

  async run(): Promise<void> {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.apiError.set(false);
    try {
      if (this.serverMode) {
        // En mode serveur, l'interface ne déclenche pas d'exécution : elle
        // relit le fil réel, alimenté par le collecteur local.
        const run = await this.data.runDailyCollection();
        this.message.set(
          `Collecte relue : ${run.eventsCount} événement(s) enregistré(s), ${run.newGaps} écart(s) mis à jour.`,
        );
        return;
      }
      const run = await this.api.runCollection();
      this.message.set(
        `Collecte terminée : ${run.eventsCount} événement(s), ${run.newGaps} écart(s) mis à jour.`,
      );
    } catch (error) {
      this.apiError.set(true);
      this.message.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  async simulateFailure(): Promise<void> {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.apiError.set(false);
    try {
      await this.api.runCollection({ simulateFailure: true });
      this.message.set(
        'Échec simulé : le Collecteur local n’a pas répondu. Les autres sources ont été conservées.',
      );
    } catch (error) {
      this.apiError.set(true);
      this.message.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  async retry(): Promise<void> {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.apiError.set(false);
    try {
      if (this.serverMode) {
        const run = await this.data.retryCollection();
        this.message.set(`Reprise effectuée : ${run.eventsCount} événement(s) collecté(s).`);
        return;
      }
      const run = await this.api.retryCollection();
      this.message.set(`Reprise effectuée : ${run.eventsCount} événement(s) collecté(s).`);
    } catch (error) {
      this.apiError.set(true);
      this.message.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Purge volontaire des données de collecte.
   *
   * L'action est irréversible : elle demande une confirmation explicite, et
   * le message de retour indique ce qui a été effacé et ce qui a été
   * conservé.
   */
  async purge(): Promise<void> {
    if (this.busy()) {
      return;
    }
    const confirme = window.confirm(
      'Purger vos données de collecte ? Cette action est irréversible : les relevés bruts ' +
        'seront effacés. Vos consentements, votre audit, vos niveaux vérifiés, votre ' +
        'historique de formation et vos certificats sont conservés.',
    );
    if (!confirme) {
      this.message.set('Purge annulée : aucune donnée n’a été effacée.');
      return;
    }
    this.busy.set(true);
    this.apiError.set(false);
    try {
      const rapport = await this.data.purgeCollection();
      if (!rapport) {
        this.message.set('Purge indisponible : la collecte affichée est une démonstration.');
        return;
      }
      this.purgeReport.set(rapport);
      this.message.set(
        `Purge effectuée : ${rapport.totalSupprime} élément(s) effacé(s). ` +
          `Vos consentements, votre audit, vos niveaux vérifiés, votre historique de ` +
          `formation et vos certificats sont conservés.`,
      );
    } catch (error) {
      this.apiError.set(true);
      this.message.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  skillLabel(code: string): string {
    return this.data.skillByCode(code)?.label ?? code;
  }

  sourceLabel(source: CollectionSource): string {
    return COLLECTION_SOURCE_LABELS[source];
  }

  iconFor(source: CollectionSource): string {
    const icons: Record<CollectionSource, string> = {
      CV: 'description',
      INTERVIEW: 'record_voice_over',
      COLLECTOR: 'computer',
      CONNECTED_APP: 'hub',
      PAST_TRAINING: 'history_edu',
      TRAINING_COMPLETION: 'school',
      TRAINING_STEP: 'fact_check',
      EVALUATION_RESULT: 'grading',
      TECH_WATCH: 'radar',
    };
    return icons[source];
  }

  statusLabel(status: string): string {
    return status === 'CONNECTED' ? 'Connectée' : status === 'PARTIAL' ? 'Partielle' : 'Non connectée';
  }

  statusClass(status: string): string {
    return status === 'CONNECTED'
      ? 'wa-chip wa-chip--success'
      : status === 'PARTIAL'
        ? 'wa-chip wa-chip--warning'
        : 'wa-chip wa-chip--neutral';
  }

  /** Libellé français du statut d'une exécution de collecte. */
  runLabel(status: string): string {
    switch (status) {
      case 'SUCCESS':
        return 'Réussie';
      case 'PARTIAL':
        return 'Partielle';
      case 'FAILED':
        return 'Échec';
      default:
        return 'En cours';
    }
  }

  runClass(status: string): string {
    return status === 'SUCCESS'
      ? 'wa-chip wa-chip--success'
      : status === 'PARTIAL'
        ? 'wa-chip wa-chip--warning'
        : 'wa-chip wa-chip--danger';
  }

  when(value?: string): string {
    if (!value) {
      return 'jamais';
    }
    return new Date(value).toLocaleString('fr-FR', {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    });
  }
}
