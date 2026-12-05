import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Kpi, ROLE_LABELS, User } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { apiErrorMessage } from '../../core/api/api.contract';

@Component({
  selector: 'wa-admin-page',
  imports: [RouterLink],
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Administration du système</h1>
          <p>
            Vue technique de la plateforme : comptes, sources de collecte, agents, journal et
            paramètres de démonstration. L’administrateur ne peut ni modifier un niveau de
            compétence, ni valider un parcours, ni délivrer un certificat.
          </p>
        </div>
        <div class="page-head__actions">
          @if (!loading() && pending().total > 0) {
            <span class="wa-chip wa-chip--warning">{{ pending().total }} en attente</span>
          }
          <span class="wa-chip wa-chip--info">{{ kpisOnTarget() }} / {{ kpis().length }} KPI dans la cible</span>
          <button
            class="btn"
            type="button"
            [disabled]="busy()"
            (click)="refresh()"
          >
            <span class="material-symbols-outlined">refresh</span>
            {{ busy() ? 'Actualisation…' : 'Actualiser' }}
          </button>
          <a class="btn" routerLink="/app/agents">
            <span class="material-symbols-outlined">smart_toy</span>
            Agents IA
          </a>
          <a class="btn" routerLink="/app/rh/audit">
            <span class="material-symbols-outlined">history</span>
            Journal d’audit
          </a>
        </div>
      </header>

      @if (loading()) {
        <section class="panel" aria-busy="true">
          <p class="wa-loading">Chargement de la file d’approbation…</p>
        </section>
      } @else if (pending().total > 0) {
        <section class="panel approval" aria-labelledby="approbation-titre">
          <h2 id="approbation-titre">
            {{ pending().total }} inscription(s) attendent une validation
          </h2>
          <p class="panel__sub">
            Le rôle demandé reste inutilisable tant qu’il n’est pas validé. L’administrateur
            racine de la plateforme valide tous les rôles ; un administrateur validé valide
            les rôles collaborateur, encadrant et RH, mais jamais un compte administrateur.
          </p>
          <ul class="approval__list">
            @for (account of pending().accounts; track account.id) {
              <li class="approval__item">
                <div class="approval__identity">
                  <span class="account__initials">{{ account.initials }}</span>
                  <div>
                    <strong>{{ account.name }}</strong>
                    <span class="wa-small wa-muted">{{ account.email }}</span>
                  </div>
                </div>

                <dl class="approval__details">
                  <div>
                    <dt>Rôle demandé</dt>
                    <dd>
                      <span class="wa-chip wa-chip--neutral">{{ roleLabels[account.role] }}</span>
                    </dd>
                  </div>
                  <div>
                    <dt>Département</dt>
                    <dd>{{ account.department || '—' }}</dd>
                  </div>
                  <div>
                    <dt>Poste</dt>
                    <dd>{{ account.jobTitle || '—' }}</dd>
                  </div>
                  <div>
                    <dt>Statut</dt>
                    <dd><span class="wa-chip wa-chip--warning">En attente</span></dd>
                  </div>
                </dl>

                <div class="actions">
                  <button
                    class="btn btn--small"
                    type="button"
                    [disabled]="busy()"
                    (click)="validate(account)"
                  >
                    Valider
                  </button>
                  <button
                    class="btn btn--small btn--danger"
                    type="button"
                    [disabled]="busy()"
                    (click)="openRefusal(account)"
                  >
                    Refuser
                  </button>
                </div>

                @if (refusalFor() === account.id) {
                  <div class="approval__refusal">
                    <label class="wa-field">
                      <span class="wa-field__label">
                        Motif du refus (5 caractères minimum) *
                      </span>
                      <input
                        class="wa-input"
                        type="text"
                        [value]="refusalReason()"
                        (input)="refusalReason.set($any($event.target).value)"
                        placeholder="Ex. Le service demandé n’existe pas dans cette équipe."
                      />
                    </label>
                    <div class="actions">
                      <button
                        class="btn btn--small btn--danger"
                        type="button"
                        [disabled]="busy()"
                        (click)="refuse(account)"
                      >
                        Confirmer le refus
                      </button>
                      <button
                        class="btn btn--small"
                        type="button"
                        [disabled]="busy()"
                        (click)="cancelRefusal()"
                      >
                        Annuler
                      </button>
                    </div>
                  </div>
                }
              </li>
            }
          </ul>
        </section>
      } @else {
        <div class="note note--ok" role="status">
          Aucune inscription n’attend de validation : la file administrative est vide.
        </div>
      }

      @if (message()) {
        <p class="note note--ok">{{ message() }}</p>
      }

      @if (error()) {
        <p class="note note--danger" role="alert">{{ error() }}</p>
      }

      <div class="stat-grid">
        <div class="stat">
          <span>Comptes</span>
          <strong>{{ loading() ? '—' : accounts().length }}</strong>
          <small>Identités et rôles uniquement</small>
        </div>
        <div class="stat">
          <span>Sources connectées</span>
          <strong>
            @if (loading()) {
              —
            } @else {
              {{ connectedSources() }} / {{ sources().length }}
            }
          </strong>
          <small>Collecte permanente</small>
        </div>
        <div class="stat">
          <span>Agents sains</span>
          <strong>{{ loading() ? '—' : healthyAgents() + ' / ' + agents().length }}</strong>
          <small>Aucun agent en erreur silencieuse</small>
        </div>
        <div class="stat">
          <span>Traces d’audit</span>
          <strong>{{ loading() ? '—' : audit().length }}</strong>
          <small>Conservées 12 mois</small>
        </div>
      </div>

      <div class="split">
        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>État des sources de collecte</h2>
            <p class="panel__sub">
              Une source partielle ne bloque pas la collecte : elle réduit la confiance des
              niveaux estimés et doit rester visible.
            </p>
            @if (loading()) {
              <p class="wa-loading">Chargement des sources de collecte…</p>
            } @else if (sources().length === 0) {
              <p class="wa-empty">
                Aucune source de collecte enregistrée : le collecteur n’a encore rien
                synchronisé.
              </p>
            } @else {
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Source</th>
                      <th>Rôle</th>
                      <th>État</th>
                      <th>Dernière synchro</th>
                      <th>Éléments</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (source of sources(); track source.code) {
                      <tr>
                        <td><strong>{{ source.label }}</strong></td>
                        <td class="wa-small wa-muted">{{ source.description }}</td>
                        <td>
                          <span class="wa-chip" [class]="sourceClass(source.status)">
                            {{ sourceLabel(source.status) }}
                          </span>
                        </td>
                        <td class="wa-small">{{ source.lastSync ? when(source.lastSync) : '—' }}</td>
                        <td>{{ source.records ?? 0 }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
          </section>

          <section class="panel">
            <h2>Indicateurs du système</h2>
            <p class="panel__sub">
              Les 13 KPI du CDC sont suivis en continu. Un KPI hors cible n’est pas corrigé
              manuellement : il déclenche une analyse.
            </p>
            @if (loading()) {
              <p class="wa-loading">Chargement des indicateurs…</p>
            } @else if (kpis().length === 0) {
              <p class="wa-empty">Aucun indicateur n’est disponible pour le moment.</p>
            } @else {
              <div class="kpi-list">
                @for (kpi of kpis(); track kpi.code) {
                  <div class="kpi-line">
                    <div class="kpi-line__main">
                      <strong>{{ kpi.label }}</strong>
                      <small>{{ kpi.definition }}</small>
                    </div>
                    <div class="kpi-line__value" [class.kpi-line__value--off]="!isOnTarget(kpi)">
                      {{ kpi.current }}{{ unit(kpi) }}
                      <small>cible {{ kpi.target }}{{ unit(kpi) }}</small>
                    </div>
                  </div>
                }
              </div>
            }
          </section>

          <section class="panel">
            <h2>Comptes et rôles</h2>
            <p class="panel__sub">
              L’annuaire administratif ne contient ni niveau de compétence, ni écart, ni
              résultat d’évaluation. Ces données restent dans leurs domaines respectifs. Le
              statut indique si le rôle demandé a été validé, s’il attend une décision, ou
              s’il a été refusé — le motif du refus est alors indiqué. Les décisions
              d’approbation et de refus se prennent dans le panneau d’approbation, ci-dessus.
            </p>

            @if (loading()) {
              <p class="wa-loading">Chargement de l’annuaire des comptes…</p>
            } @else if (accounts().length === 0) {
              <p class="wa-empty">Aucun compte enregistré pour l’instant.</p>
            } @else {
              <ul class="account-list">
                @for (account of accounts(); track account.id) {
                  <li class="account-card">
                    <div class="account-card__head">
                      <span class="account">
                        <span class="account__initials">{{ account.initials }}</span>
                        <span class="account__identity">
                          <strong>{{ account.name }}</strong>
                          <small class="wa-small wa-muted">{{ account.email }}</small>
                        </span>
                      </span>
                      <div class="account-card__tags">
                        <span class="wa-chip wa-chip--neutral">{{ roleLabels[account.role] }}</span>
                        <span class="wa-chip" [class]="statusClass(statusOf(account))">
                          {{ statusLabel(statusOf(account)) }}
                        </span>
                      </div>
                    </div>

                    <div class="account-card__meta">
                      <span><small>Poste</small>{{ account.jobTitle || '—' }}</span>
                      <span><small>Département</small>{{ account.department || '—' }}</span>
                    </div>

                    @if (statusOf(account) === 'REFUSED' && account.roleRejectionReason) {
                      <p class="account-card__reason">
                        <span class="material-symbols-outlined">block</span>
                        Motif du refus : {{ account.roleRejectionReason }}
                      </p>
                    }

                    @if (account.role === 'EMPLOYEE') {
                      <div class="manager-picker">
                        <small class="wa-small wa-muted">Encadrant direct</small>
                        <select
                          class="wa-select"
                          [value]="managerChoiceFor(account)"
                          [disabled]="busy()"
                          (change)="chooseManager(account, $any($event.target).value)"
                        >
                          <option value="">— Aucun encadrant —</option>
                          @for (manager of managers(); track manager.id) {
                            <option [value]="manager.id">{{ manager.name }}</option>
                          }
                        </select>
                        <div class="actions">
                          <button
                            class="btn btn--small"
                            type="button"
                            [disabled]="busy()"
                            (click)="assignManager(account)"
                          >
                            Affecter
                          </button>
                          @if (account.managerId) {
                            <button
                              class="btn btn--small btn--danger"
                              type="button"
                              [disabled]="busy()"
                              (click)="removeManager(account)"
                            >
                              Retirer
                            </button>
                          }
                        </div>
                      </div>
                    }
                  </li>
                }
              </ul>
            }
          </section>
        </div>

        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>Paramètres</h2>
            @if (!serverMode) {
              <div class="setting">
                <div>
                  <strong>Mode démonstration</strong>
                  <p class="wa-small wa-muted">
                    Compression du temps (facteur ×20) pour dérouler la boucle complète. Les
                    conditions de fin restent réelles : la durée des unités est créditée. Hors
                    ce mode, le contrôle de cohérence temporelle des preuves s’applique.
                  </p>
                </div>
                <label class="switch">
                  <input type="checkbox" [checked]="demoMode()" (change)="toggleDemo($any($event.target).checked)" />
                  <span></span>
                </label>
              </div>
            }
            <div class="setting">
              <div>
                <strong>Collecte permanente</strong>
                <p class="wa-small wa-muted">
                  La collecte ne peut pas être arrêtée par l’administrateur. Seul l’employé peut
                  retirer son consentement ; les parcours en cours sont alors suspendus.
                </p>
              </div>
              <span class="wa-chip wa-chip--success">Toujours active</span>
            </div>
            <div class="setting">
              <div>
                <strong>Validation des parcours</strong>
                <p class="wa-small wa-muted">
                  Décision réservée au superviseur. Aucun rôle technique ne peut approuver un
                  curriculum.
                </p>
              </div>
              <span class="wa-chip wa-chip--warning">Humaine uniquement</span>
            </div>
            @if (!serverMode) {
              <div class="setting">
                <div>
                  <strong>Données de démonstration</strong>
                  <p class="wa-small wa-muted">
                    Rétablit le jeu initial de cette démonstration dans le navigateur. Les comptes,
                    la session et les accès restent disponibles ; toutes les données de travail sont
                    remplacées.
                  </p>
                </div>
                <button class="btn btn--danger" type="button" (click)="resetDemo()">
                  <span class="material-symbols-outlined">restart_alt</span>
                  Rétablir les données
                </button>
              </div>
            }
            <div class="setting">
              <div>
                <strong>Certification</strong>
                <p class="wa-small wa-muted">
                  Un certificat exige une évaluation réussie au seuil de la formation. Aucune
                  dérogation administrative.
                </p>
              </div>
              <span class="wa-chip wa-chip--neutral">Conditionnelle</span>
            </div>
          </section>

          <section class="panel">
            <h2>Limites techniques</h2>
            <div class="limits">
              <div>
                <span>Budget de style par composant</span>
                <strong>14 kB avertissement · 20 kB erreur</strong>
                <small>Vérifié à chaque construction.</small>
              </div>
              <div>
                <span>Persistance</span>
                @if (serverMode) {
                  <strong>PostgreSQL, côté serveur</strong>
                  <small>
                    Comptes, session et données métier sont conservés par le serveur ; le
                    navigateur ne garde que la session ouverte.
                  </small>
                } @else {
                  <strong>Simulée dans le navigateur</strong>
                  <small>
                    Comptes, session et espaces collaborateur dans le navigateur ; le mode
                    serveur les conserve en PostgreSQL.
                  </small>
                }
              </div>
              <div>
                <span>Données métier</span>
                <strong>Services typés</strong>
                <small>Aucune donnée métier écrite dans les composants.</small>
              </div>
              <div>
                <span>Exports</span>
                @if (serverMode) {
                  <strong>CSV réels et anonymisés</strong>
                  <small>
                    Exports RH agrégés produits par le serveur ; le journal nominatif reste
                    réservé à l’administrateur.
                  </small>
                } @else {
                  <strong>CSV / PDF simulés et étiquetés</strong>
                  <small>Aucun export réel n’est produit sans service serveur.</small>
                }
              </div>
            </div>
          </section>

          <section class="panel">
            <h2>Dernières traces</h2>
            @if (loading()) {
              <p class="wa-loading">Chargement du journal d’audit…</p>
            } @else if (audit().length === 0) {
              <p class="wa-empty">Aucune trace d’audit pour le moment.</p>
            } @else {
              <div class="traces">
                @for (entry of audit().slice(0, 6); track entry.id) {
                  <div class="trace">
                    <strong>{{ entry.action }}</strong>
                    <p>{{ entry.detail }}</p>
                    <small>{{ entry.actor }} · {{ when(entry.at) }} · {{ entry.ip }}</small>
                  </div>
                }
              </div>
            }
          </section>
        </div>
      </div>
    </div>
  `,
  styles: [
    `
      .kpi-list {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      .kpi-line {
        display: flex;
        justify-content: space-between;
        gap: 14px;
        align-items: flex-start;
        padding: 8px 10px;
        border-radius: 9px;
        background: var(--wa-surface-2);
      }
      .kpi-line__main strong {
        display: block;
        font-size: 12px;
      }
      .kpi-line__main small {
        font-size: 10.5px;
        line-height: 1.4;
        color: var(--wa-ink-soft);
      }
      .kpi-line__value {
        flex: none;
        text-align: right;
        font-size: 15px;
        font-weight: 700;
        color: #0a6b3d;
      }
      .kpi-line__value--off {
        color: #a21c12;
      }
      .kpi-line__value small {
        display: block;
        font-size: 9.5px;
        font-weight: 600;
        color: var(--wa-ink-faint);
      }
      .account {
        display: inline-flex;
        align-items: center;
        gap: 7px;
      }
      .approval {
        border-color: var(--wa-warning);
      }
      .approval__list {
        list-style: none;
        margin: 12px 0 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }
      .approval__item {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 12px;
        border: 1px solid var(--wa-border);
        border-radius: 12px;
        background: var(--wa-surface-2);
      }
      .approval__identity {
        display: flex;
        align-items: center;
        gap: 9px;
      }
      .approval__identity > div {
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .approval__identity strong {
        font-size: 13px;
      }
      .approval__details {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
        gap: 8px 14px;
        margin: 0;
      }
      .approval__details dt {
        font-size: 9.5px;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        font-weight: 700;
        color: var(--wa-ink-faint);
      }
      .approval__details dd {
        margin: 2px 0 0;
        font-size: 12px;
        color: var(--wa-ink);
        overflow-wrap: anywhere;
      }
      .approval__refusal {
        display: flex;
        flex-direction: column;
        gap: 8px;
        padding: 10px;
        border-radius: 10px;
        background: var(--wa-surface);
        border: 1px dashed var(--wa-border);
      }
      .approval__refusal .wa-field {
        display: block;
      }
      .account-list {
        list-style: none;
        margin: 12px 0 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .account-card {
        display: flex;
        flex-direction: column;
        gap: 8px;
        padding: 11px 12px;
        border: 1px solid var(--wa-border);
        border-radius: 11px;
        background: var(--wa-surface-2);
      }
      .account-card__head {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 10px;
        flex-wrap: wrap;
      }
      .account__identity {
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .account__identity strong {
        font-size: 12.5px;
      }
      .account-card__tags {
        display: flex;
        gap: 6px;
        flex-wrap: wrap;
      }
      .account-card__meta {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
        gap: 8px 14px;
        font-size: 12px;
      }
      .account-card__meta small {
        display: block;
        font-size: 9.5px;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        font-weight: 700;
        color: var(--wa-ink-faint);
      }
      .account-card__reason {
        display: flex;
        align-items: center;
        gap: 6px;
        margin: 0;
        font-size: 11.5px;
        color: #a21c12;
      }
      .account-card__reason .material-symbols-outlined {
        font-size: 15px;
      }
      .actions {
        display: flex;
        gap: 6px;
        flex-wrap: wrap;
      }
      .manager-picker {
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 170px;
      }
      .manager-picker .wa-select {
        font-size: 11.5px;
        padding: 4px 6px;
      }
      .btn--small {
        padding: 5px 10px;
        font-size: 11.5px;
      }
      .account__initials {
        width: 24px;
        height: 24px;
        flex: none;
        border-radius: 7px;
        background: var(--wa-primary-soft);
        color: var(--wa-primary-deep);
        display: grid;
        place-items: center;
        font-size: 9.5px;
        font-weight: 700;
      }
      .setting {
        display: flex;
        justify-content: space-between;
        gap: 14px;
        align-items: flex-start;
        padding: 11px 0;
        border-bottom: 1px dashed var(--wa-border);
      }
      .setting:last-child {
        border-bottom: none;
      }
      .setting strong {
        font-size: 12.5px;
      }
      .setting p {
        margin: 3px 0 0;
        max-width: 38ch;
      }
      .switch {
        position: relative;
        flex: none;
        width: 42px;
        height: 23px;
        cursor: pointer;
      }
      .switch input {
        opacity: 0;
        width: 0;
        height: 0;
      }
      .switch span {
        position: absolute;
        inset: 0;
        border-radius: 999px;
        background: #cbd5e1;
        transition: background 0.18s;
      }
      .switch span::before {
        content: '';
        position: absolute;
        top: 3px;
        left: 3px;
        width: 17px;
        height: 17px;
        border-radius: 50%;
        background: #fff;
        transition: transform 0.18s;
      }
      .switch input:checked + span {
        background: var(--wa-primary);
      }
      .switch input:checked + span::before {
        transform: translateX(19px);
      }
      .limits {
        display: grid;
        gap: 8px;
      }
      .limits div {
        padding: 9px 11px;
        border-radius: 10px;
        background: var(--wa-surface-2);
      }
      .limits span {
        display: block;
        font-size: 9.5px;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        font-weight: 700;
        color: var(--wa-ink-faint);
      }
      .limits strong {
        display: block;
        font-size: 12px;
      }
      .limits small {
        font-size: 10.5px;
        line-height: 1.4;
        color: var(--wa-ink-soft);
      }
      .traces {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .trace strong {
        font-size: 12px;
      }
      .trace p {
        margin: 2px 0;
        font-size: 11.5px;
        line-height: 1.45;
        color: var(--wa-ink-soft);
      }
      .trace small {
        font-size: 10px;
        color: var(--wa-ink-faint);
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AdminPage {
  private readonly data = inject(DataService);

  readonly accounts = this.data.accounts;
  /** File des comptes en attente : l'effectif est celui du serveur. */
  readonly pending = this.data.pendingAccounts;
  readonly sources = this.data.dataSources;
  readonly agents = computed(() => this.data.agents);
  readonly kpis = computed(() => this.data.kpis());
  readonly roleLabels = ROLE_LABELS;
  readonly demoMode = this.data.demoMode;
  readonly audit = this.data.auditEntries;

  /** Vrai quand le serveur est l'autorité des données. */
  readonly serverMode = this.data.serverMode;

  /** Vrai pendant le chargement : les compteurs ne sont pas encore connus. */
  readonly loading = this.data.loading;

  readonly message = signal('');
  readonly error = signal('');
  readonly busy = signal(false);

  /** Compte dont le refus est en cours de saisie. */
  readonly refusalFor = signal<string | null>(null);
  readonly refusalReason = signal('');

  /**
   * Encadrants proposés pour chaque collaborateur.
   *
   * Seuls les comptes `MANAGER` validés peuvent recevoir une équipe : la
   * règle est celle du serveur, l'interface ne fait que la représenter.
   */
  readonly managers = computed(() =>
    this.accounts().filter(
      (account) => account.role === 'MANAGER' && account.roleValidated !== false,
    ),
  );

  /** Choix en cours de saisie, par compte collaborateur. */
  private readonly managerChoice = signal<Record<string, string>>({});

  readonly connectedSources = computed(
    () => this.sources().filter((source) => source.status === 'CONNECTED').length,
  );
  readonly healthyAgents = computed(
    () => this.agents().filter((agent) => agent.health !== 'ERROR').length,
  );
  readonly kpisOnTarget = computed(() => this.kpis().filter((kpi) => this.isOnTarget(kpi)).length);

  toggleDemo(value: boolean): void {
    this.data.setDemoMode(value);
    this.message.set(
      value
        ? 'Mode démonstration activé : le temps est compressé (×20). Les conditions de fin restent réelles.'
        : 'Mode démonstration désactivé : le temps réel des unités s’applique.',
    );
  }

  /**
   * Rétablit le jeu de démonstration après une confirmation explicite.
   *
   * Les comptes et la session sont conservés : la confirmation porte
   * uniquement sur les données de travail de la démonstration.
   */
  resetDemo(): void {
    const confirmed = window.confirm(
      'Rétablir toutes les données de démonstration ? Les comptes et la session de ce navigateur seront conservés.',
    );
    if (!confirmed) {
      this.message.set('La réinitialisation a été annulée : les données sont inchangées.');
      return;
    }

    this.data.resetDemo();
    this.message.set(
      'Les données de démonstration ont été rétablies. Les comptes et la session restent disponibles.',
    );
  }

  /**
   * Recharge l'espace d'administration.
   *
   * L'annuaire, la file d'attente et les sources de collecte sont relus sur
   * le serveur : une inscription qui vient d'arriver devient visible sans
   * recharger le navigateur.
   */
  async refresh(): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    try {
      await this.data.refreshAdmin();
      this.message.set('Administration actualisée : comptes, file d’attente et sources relus.');
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Statut de validation d'un compte, tel que le serveur l'a décidé.
   *
   * Trois états, jamais deux : un rôle en attente de décision, un rôle
   * validé, un rôle refusé. Un compte refusé est désactivé par le serveur :
   * l'interface ne lui propose plus de décision et affiche le motif.
   */
  statusOf(account: User): 'PENDING' | 'VALIDATED' | 'REFUSED' {
    if (account.isActive === false || account.roleRejectionReason) {
      return 'REFUSED';
    }
    if (account.roleValidated === false) {
      return 'PENDING';
    }
    return 'VALIDATED';
  }

  /** Libellé du statut de validation. */
  statusLabel(status: 'PENDING' | 'VALIDATED' | 'REFUSED'): string {
    switch (status) {
      case 'PENDING':
        return 'En attente';
      case 'REFUSED':
        return 'Refusé';
      default:
        return 'Validé';
    }
  }

  /** Classe du badge de statut. */
  statusClass(status: 'PENDING' | 'VALIDATED' | 'REFUSED'): string {
    switch (status) {
      case 'PENDING':
        return 'wa-chip wa-chip--warning';
      case 'REFUSED':
        return 'wa-chip wa-chip--danger';
      default:
        return 'wa-chip wa-chip--success';
    }
  }

  /**
   * Valide le rôle demandé d'un compte.
   *
   * Le serveur est l'autorité : il refuse lui-même une validation qui
   * dépasserait le niveau de l'administrateur connecté.
   */
  async validate(account: User): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    this.message.set('');
    try {
      await this.data.validateAccount(account.id);
      this.message.set(`Le rôle ${this.roleLabels[account.role]} de ${account.name} est validé.`);
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Encadrant retenu pour un collaborateur.
   *
   * Le choix en cours de saisie prime ; sinon c'est l'affectation déjà
   * décidée qui fait foi.
   */
  managerChoiceFor(account: User): string {
    return this.managerChoice()[account.id] ?? account.managerId ?? '';
  }

  /** Mémorise l'encadrant choisi pour un collaborateur. */
  chooseManager(account: User, managerId: string): void {
    this.error.set('');
    this.message.set('');
    this.managerChoice.update((choices) => ({ ...choices, [account.id]: managerId }));
  }

  /**
   * Affecte l'encadrant choisi à un collaborateur.
   *
   * Le serveur est l'autorité : il refuse une affectation invalide et
   * l'annuaire affiché est celui qu'il renvoie.
   */
  async assignManager(account: User): Promise<void> {
    const managerId = this.managerChoiceFor(account) || null;
    this.busy.set(true);
    this.error.set('');
    this.message.set('');
    try {
      await this.data.assignManager(account.id, managerId);
      this.managerChoice.update((choices) => {
        const suivant = { ...choices };
        delete suivant[account.id];
        return suivant;
      });
      const encadrant = this.managers().find((manager) => manager.id === managerId);
      this.message.set(
        encadrant
          ? `${account.name} est désormais rattaché à ${encadrant.name}.`
          : `${account.name} n’a plus d’encadrant direct : il n’apparaît dans aucune équipe.`,
      );
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Retire l'encadrant direct d'un collaborateur. */
  async removeManager(account: User): Promise<void> {
    this.managerChoice.set({ ...this.managerChoice(), [account.id]: '' });
    await this.assignManager(account);
  }

  /** Ouvre la saisie du motif de refus. */
  openRefusal(account: User): void {
    this.error.set('');
    this.message.set('');
    this.refusalReason.set('');
    this.refusalFor.set(account.id);
  }

  /** Ferme la saisie du motif de refus. */
  cancelRefusal(): void {
    this.refusalFor.set(null);
    this.refusalReason.set('');
  }

  /**
   * Refuse le rôle demandé d'un compte : le motif est conservé par le serveur.
   *
   * Le refus désactive le compte : il perd tout accès protégé. L'action est
   * donc confirmée explicitement, après le motif, avant d'appeler le serveur.
   */
  async refuse(account: User): Promise<void> {
    const motif = this.refusalReason().trim();
    if (motif.length < 5) {
      this.error.set('Le motif du refus doit comporter au moins 5 caractères.');
      return;
    }
    const confirmed = window.confirm(
      `Refuser le rôle demandé par ${account.name} ? Le compte sera désactivé et n’ouvrira plus aucun espace protégé.`,
    );
    if (!confirmed) {
      this.error.set('');
      this.message.set('Refus annulé : le compte reste en attente de validation.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.message.set('');
    try {
      await this.data.refuseAccount(account.id, motif);
      this.cancelRefusal();
      this.message.set(`Le rôle demandé par ${account.name} a été refusé.`);
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  isOnTarget(kpi: Kpi): boolean {
    return kpi.direction === 'UP' ? kpi.current >= kpi.target : kpi.current <= kpi.target;
  }

  unit(kpi: Kpi): string {
    switch (kpi.unit) {
      case 'PERCENT':
        return ' %';
      case 'POINTS':
        return ' pts';
      case 'MINUTES':
        return ' min';
      case 'SECONDS':
        return ' s';
      default:
        return '';
    }
  }

  sourceLabel(status: 'CONNECTED' | 'PARTIAL' | 'NOT_CONNECTED'): string {
    return status === 'CONNECTED'
      ? 'Connectée'
      : status === 'PARTIAL'
        ? 'Partielle'
        : 'Non connectée';
  }

  sourceClass(status: 'CONNECTED' | 'PARTIAL' | 'NOT_CONNECTED'): string {
    return status === 'CONNECTED'
      ? 'wa-chip wa-chip--success'
      : status === 'PARTIAL'
        ? 'wa-chip wa-chip--warning'
        : 'wa-chip wa-chip--neutral';
  }

  when(value: string): string {
    return new Date(value).toLocaleString('fr-FR', {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    });
  }
}
