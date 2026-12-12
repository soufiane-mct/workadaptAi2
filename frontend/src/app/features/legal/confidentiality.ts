import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { DataService } from '../../core/data/data.service';

@Component({
  selector: 'wa-confidentiality-page',
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Confidentialité et usage des données</h1>
          <p>
            WorkAdapt AI collecte des données professionnelles pour produire un diagnostic de
            compétences. Cette page décrit ce qui est collecté, pourquoi, qui peut le voir et
            comment le retirer. Aucune donnée n’est utilisée pour évaluer une personne en dehors
            de la finalité de développement des compétences.
          </p>
        </div>
        <div class="page-head__actions">
          <span class="wa-chip wa-chip--success">Consentement {{ consent() ? 'actif' : 'retiré' }}</span>
          <span class="wa-chip" [class]="aiTransfer() ? 'wa-chip wa-chip--warning' : 'wa-chip wa-chip--neutral'">
            {{ aiTransfer() ? 'Transfert IA autorisé' : 'Transfert IA retiré' }}
          </span>
        </div>
      </header>

      <div class="split">
        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>Ce qui est collecté</h2>
            <p class="panel__sub">
              Seules les sources autorisées sont utilisées. Chaque événement porte sa source, son
              horodatage et un niveau de confiance.
            </p>
            <div class="list">
              @for (source of sources(); track source.code) {
                <div class="row" style="align-items: flex-start">
                  <span class="icon-round material-symbols-outlined">database</span>
                  <div class="row__main">
                    <strong>{{ source.label }}</strong>
                    <p>{{ source.description }}</p>
                  </div>
                  <span class="wa-chip" [class]="source.status === 'CONNECTED' ? 'wa-chip wa-chip--success' : 'wa-chip wa-chip--neutral'">
                    {{ statusLabel(source.status) }}
                  </span>
                </div>
              }
            </div>
          </section>

          <section class="panel">
            <h2>Ce qui n’est jamais fait</h2>
            <ul class="rules">
              <li>Aucune capture d’écran permanente, aucun enregistrement de frappe.</li>
              <li>Aucune lecture des messages privés, fichiers personnels ou navigation hors périmètre professionnel.</li>
              <li>Aucun niveau de compétence inventé : une donnée déclarée n’est jamais présentée comme observée.</li>
              <li>Aucune décision de sanction, de licenciement ou de promotion prise automatiquement.</li>
              <li>Aucun accès RH aux données nominatives individuelles : les vues RH sont agrégées.</li>
            </ul>
          </section>

          <section class="panel">
            <h2>Qui voit quoi</h2>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Donnée</th>
                    <th>Employé</th>
                    <th>Superviseur</th>
                    <th>RH</th>
                    <th>Admin</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Profil nominatif</td>
                    <td>Lecture / écriture</td>
                    <td>Avec consentement</td>
                    <td>Non</td>
                    <td>Technique</td>
                  </tr>
                  <tr>
                    <td>Écarts et niveaux</td>
                    <td>Lecture</td>
                    <td>Équipe encadrée</td>
                    <td>Agrégé</td>
                    <td>Non nominatif</td>
                  </tr>
                  <tr>
                    <td>Parcours et décisions</td>
                    <td>Lecture</td>
                    <td>Lecture / décision</td>
                    <td>Agrégé</td>
                    <td>Journal</td>
                  </tr>
                  <tr>
                    <td>Évaluations et certificats</td>
                    <td>Lecture</td>
                    <td>Résultat</td>
                    <td>Agrégé</td>
                    <td>Journal</td>
                  </tr>
                  <tr>
                    <td>Journal d’audit</td>
                    <td>Non</td>
                    <td>Non</td>
                    <td>Non</td>
                    <td>Lecture</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section class="panel">
            <h2>Durées et droits</h2>
            <div class="kv-grid">
              <div class="kv">
                <span>Données brutes de collecte</span>
                <strong>30 jours</strong>
                <p class="wa-small wa-muted" style="margin: 4px 0 0">
                  Relevés, exécutions et preuves de collecte : effacés automatiquement, chaque
                  jour, par le service de conservation.
                </p>
              </div>
              <div class="kv">
                <span>Parcours, épreuves et certificats</span>
                <strong>6 ans</strong>
                <p class="wa-small wa-muted" style="margin: 4px 0 0">
                  Conservés comme preuve de formation et de certification ; jamais effacés
                  automatiquement.
                </p>
              </div>
              <div class="kv">
                <span>Niveaux et historique</span>
                <strong>5 ans</strong>
                <p class="wa-small wa-muted" style="margin: 4px 0 0">
                  Preuve de compétence et de parcours professionnel.
                </p>
              </div>
              <div class="kv">
                <span>Journal d’audit</span>
                <strong>10 ans</strong>
                <p class="wa-small wa-muted" style="margin: 4px 0 0">
                  Accès et décisions tracés, horodatés, non supprimables par un administrateur.
                </p>
              </div>
            </div>
            <ul class="rules" style="margin-top: 12px">
              <li>Droit d’accès : exporter votre profil et vos preuves.</li>
              <li>Droit de rectification : corriger une donnée déclarée inexacte.</li>
              <li>
                Droit de retrait : couper la collecte, ce qui suspend le diagnostic, ou retirer le
                transfert vers le fournisseur IA, ce qui coupe immédiatement tout appel sortant.
              </li>
              <li>Droit d’opposition : refuser le partage avec le superviseur, sans perte de certificat déjà obtenu.</li>
            </ul>
            <p class="wa-small wa-muted" style="margin-top: 10px">
              Ces durées sont celles appliquées par l’installation. Elles sont paramétrables par
              l’entreprise cliente et décrites dans la politique de conservation remise avec le
              produit.
            </p>
          </section>
        </div>

        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>Vos consentements</h2>
            <div class="checks">
              <label class="check">
                <input type="checkbox" [checked]="consent()" (change)="toggleConsent($any($event.target).checked)" />
                <span>
                  <strong>Collecte permanente</strong><br />
                  <span class="wa-small wa-muted">
                    Nécessaire pour détecter les écarts et suivre la progression. Son retrait
                    suspend le diagnostic et le parcours en cours.
                  </span>
                </span>
              </label>
              <label class="check">
                <input type="checkbox" [checked]="share()" (change)="toggleShare($any($event.target).checked)" />
                <span>
                  <strong>Partage avec le superviseur</strong><br />
                  <span class="wa-small wa-muted">
                    Permet à votre superviseur de suivre votre progression et vos résultats.
                    Son retrait lui cache votre parcours et vos résultats ; la validation de la
                    demande reste possible.
                  </span>
                </span>
              </label>
              <label class="check">
                <input
                  type="checkbox"
                  [checked]="aiTransfer()"
                  (change)="toggleAiTransfer($any($event.target).checked)"
                />
                <span>
                  <strong>Transfert vers le fournisseur IA (Groq, hors Union européenne)</strong><br />
                  <span class="wa-small wa-muted">
                    Ce consentement est <strong>distinct</strong> des deux précédents. Il autorise
                    l’envoi de faits minimisés et pseudonymisés à <strong>Groq</strong>, un
                    fournisseur établi aux <strong>États-Unis</strong> : les données quittent donc
                    l’Union européenne. Sans lui, aucun appel n’est fait vers un modèle : les
                    contenus produits par les règles du serveur continuent de fonctionner, et le
                    diagnostic n’est pas suspendu. Son retrait est <strong>immédiat</strong> : le
                    travail en file est refusé avant tout appel sortant.
                  </span>
                </span>
              </label>
            </div>
            <p class="note" style="margin-top: 10px">
              Retirer un consentement prend effet immédiatement. Les parcours en cours sont
              suspendus, pas supprimés, afin de conserver la traçabilité.
            </p>
          </section>

          <section class="panel">
            <h2>Transparence de l’IA</h2>
            <p class="panel__sub" style="margin-bottom: 10px">
              Chaque conclusion de l’IA est séparée des faits qui la fondent. Une inférence peut
              être contestée : le désaccord est conservé dans l’audit.
            </p>
            <ul class="rules">
              <li>Les faits observés portent leur source et leur date.</li>
              <li>Les déclarations sont marquées comme déclaratives.</li>
              <li>Les décisions de validation restent humaines.</li>
              <li>
                Le fournisseur IA du V1 est <strong>Groq</strong>. Avant tout envoi, les données
                sont minimisées et pseudonymisées : ni nom, ni adresse, ni matricule, ni verbatim.
              </li>
              <li>
                Le barème, les seuils, la correction et les certificats restent produits par le
                serveur : un modèle rédige, il ne décide rien.
              </li>
            </ul>
            <p class="wa-small wa-muted" style="margin-top: 10px">
              La page « Origine des résultats » indique, pour chaque contenu que vous lisez, s’il
              vient des règles du serveur ou d’un modèle — et, dans ce cas, lequel.
            </p>
          </section>

          <section class="panel">
            <h2>Contact</h2>
            <p class="panel__sub" style="margin-bottom: 0">
              Pour toute demande d’accès, de rectification ou de suppression :
              <strong>dpo&#64;workadapt.demo</strong>. Une réponse est apportée sous 30 jours.
              Les demandes sont journalisées et ne peuvent pas être supprimées par un
              administrateur.
            </p>
          </section>
        </div>
      </div>
    </div>
  `,
  styles: [
    `
      .rules {
        margin: 0;
        padding-left: 18px;
        font-size: 12.5px;
        line-height: 1.7;
        color: var(--wa-ink-soft);
      }
      .checks {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ConfidentialityPage {
  private readonly data = inject(DataService);

  readonly sources = this.data.dataSources;
  readonly consent = computed(() => this.data.profile().consent.collect);
  readonly share = computed(() => this.data.profile().consent.shareWithSupervisor);
  readonly aiTransfer = computed(() => this.data.profile().consent.aiTransfer);

  async toggleConsent(value: boolean): Promise<void> {
    await this.data.setConsent({ collect: value });
  }

  async toggleShare(value: boolean): Promise<void> {
    await this.data.setConsent({ shareWithSupervisor: value });
  }

  async toggleAiTransfer(value: boolean): Promise<void> {
    await this.data.setConsent({ aiTransfer: value });
  }

  statusLabel(status: string): string {
    return status === 'CONNECTED' ? 'Connectée' : status === 'PARTIAL' ? 'Partielle' : 'Non connectée';
  }
}
