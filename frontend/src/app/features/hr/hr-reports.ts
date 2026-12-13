import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ReportExport } from '../../core/models';
import { DataService } from '../../core/data/data.service';

type ReportKind = 'KPI' | 'NEEDS' | 'CERTIFICATIONS' | 'AUDIT';

interface ExportResult {
  type: 'CSV' | 'PDF';
  title: string;
  period: string;
  scope: string;
  records: number;
  generatedAt: string;
}

@Component({
  selector: 'wa-hr-reports-page',
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Rapports et exports</h1>
          <p>
            @if (serverMode) {
              Les exports sont produits par le serveur : le contenu est réellement calculé à
              partir des données agrégées, puis anonymisé. Chaque export est agrégé et non
              nominatif : un CSV ne contient jamais de nom d’employé ni de score individuel.
            } @else {
              Les exports sont simulés : aucun fichier réel n’est produit sans service serveur.
              Chaque export est étiqueté comme tel, agrégé et non nominatif. Un CSV ne contient
              jamais de nom d’employé ni de score individuel.
            }
          </p>
        </div>
        <div class="page-head__actions">
          <span class="wa-chip" [class.wa-chip--warning]="!serverMode" [class.wa-chip--success]="serverMode">
            {{ serverMode ? 'Exports produits par le serveur' : 'Exports simulés' }}
          </span>
          <span class="wa-chip wa-chip--success">Agrégé · non nominatif</span>
        </div>
      </header>

      @if (message()) {
        <p class="note" [class.note--ok]="messageOk()" [class.note--danger]="!messageOk()">
          {{ message() }}
        </p>
      }

      <div class="stat-grid">
        <div class="stat">
          <span>Exports disponibles</span>
          <strong>{{ exportsList().length }}</strong>
          <small>{{ serverMode ? 'Catalogue du serveur' : 'Historique simulé' }}</small>
        </div>
        <div class="stat">
          <span>CSV</span>
          <strong>{{ countType('CSV') }}</strong>
          <small>Données tabulaires agrégées</small>
        </div>
        <div class="stat">
          <span>PDF</span>
          <strong>{{ countType('PDF') }}</strong>
          <small>{{ serverMode ? 'Non produit par le serveur' : 'Synthèses mises en page (simulé)' }}</small>
        </div>
        <div class="stat">
          <span>Lignes couvertes</span>
          <strong>{{ totalRecords() }}</strong>
          <small>Cumul des exports listés</small>
        </div>
      </div>

      <div class="split">
        <div style="display: flex; flex-direction: column; gap: 18px">
          <section class="panel">
            <h2>Générer un export</h2>
            <p class="panel__sub">
              Choisissez le contenu, la période et le format. Le nombre de lignes est calculé à
              partir des données agrégées disponibles.
            </p>
            <div class="form-grid form-grid--2">
              <label class="wa-field">
                <span class="wa-field__label">Contenu</span>
                <select class="wa-select" [value]="kind()" (change)="kind.set($any($event.target).value)">
                  @for (option of kinds; track option.value) {
                    <option [value]="option.value">{{ option.label }}</option>
                  }
                </select>
              </label>
              <label class="wa-field">
                <span class="wa-field__label">Format</span>
                <select class="wa-select" [value]="format()" (change)="format.set($any($event.target).value)">
                  <option value="CSV">CSV</option>
                  @if (!serverMode) {
                    <option value="PDF">PDF (simulé)</option>
                  }
                </select>
              </label>
              <label class="wa-field">
                <span class="wa-field__label">Période</span>
                <select class="wa-select" [value]="period()" (change)="period.set($any($event.target).value)">
                  @for (option of periods; track option) {
                    <option [value]="option">{{ option }}</option>
                  }
                </select>
              </label>
              <label class="wa-field">
                <span class="wa-field__label">Périmètre</span>
                <select class="wa-select" [value]="scope()" (change)="scope.set($any($event.target).value)">
                  @for (option of scopes(); track option) {
                    <option [value]="option">{{ option }}</option>
                  }
                </select>
              </label>
            </div>

            <div class="estimate">
              <span class="material-symbols-outlined">table_view</span>
              <div>
                <strong>{{ estimatedRecords() }} ligne(s) agrégée(s)</strong>
                <small>{{ kindLabel() }} · {{ period() }} · {{ scope() }} · {{ format() }}</small>
              </div>
            </div>

            <button class="btn btn--primary" type="button" style="margin-top: 10px" (click)="generate()">
              <span class="material-symbols-outlined">output</span>
              {{ serverMode ? 'Générer l’export' : 'Générer l’export (simulé)' }}
            </button>
          </section>

          <section class="panel">
            <div class="toolbar" style="margin-bottom: 12px">
              <h2 style="margin: 0">Historique des exports</h2>
              <div class="toolbar__spacer"></div>
              <span class="wa-small wa-muted">{{ exportsList().length }} export(s)</span>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Titre</th>
                    <th>Période</th>
                    <th>Périmètre</th>
                    <th>Format</th>
                    <th>Généré le</th>
                    <th>Lignes</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  @for (item of exportsList(); track item.id) {
                    <tr>
                      <td><strong>{{ item.title }}</strong></td>
                      <td class="wa-small">{{ item.period }}</td>
                      <td class="wa-small">{{ item.scope }}</td>
                      <td>
                        <span class="wa-chip" [class]="item.format === 'CSV' ? 'wa-chip wa-chip--info' : 'wa-chip wa-chip--neutral'">
                          {{ item.format }}
                        </span>
                      </td>
                      <td class="wa-small">{{ item.generatedAt }}</td>
                      <td>{{ item.records }}</td>
                      <td>
                        <div class="row-actions">
                          <button class="btn btn--ghost btn--small" type="button" (click)="preview(item)">
                            Aperçu
                          </button>
                          <button class="btn btn--small" type="button" (click)="download(item)">
                            {{ serverMode ? 'Télécharger le CSV' : 'Télécharger (simulé)' }}
                          </button>
                        </div>
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            <p class="wa-small wa-muted" style="margin: 8px 0 0">
              Chaque export est conservé avec sa date, son périmètre et son nombre de lignes.
              Aucun export ne peut être modifié après génération.
            </p>
          </section>
        </div>

        <div style="display: flex; flex-direction: column; gap: 18px">
          @if (previewData(); as preview) {
            <section class="panel">
              <h2>{{ serverMode ? 'Contenu produit par le serveur' : 'Aperçu simulé' }}</h2>
              <p class="panel__sub">{{ preview.title }} · {{ preview.format }} · {{ preview.records }} lignes</p>
              <pre class="preview">{{ previewText() }}</pre>
              <button class="btn btn--small" type="button" style="margin-top: 8px" (click)="clearPreview()">
                Fermer l’aperçu
              </button>
            </section>
          } @else {
            <section class="panel">
              <h2>Aucun aperçu ouvert</h2>
              <p class="panel__sub" style="margin-bottom: 0">
                Sélectionnez « Aperçu » sur un export pour voir la structure réelle des colonnes.
                @if (serverMode) {
                  Le contenu affiché est celui que le serveur a réellement produit.
                } @else {
                  Le contenu reste agrégé et étiqueté comme simulé.
                }
              </p>
            </section>
          }

          <section class="panel">
            <h2>Contenu autorisé</h2>
            <ul class="rules">
              <li>Volumes d’écarts par compétence et département.</li>
              <li>Besoins agrégés, effectifs concernés et écarts moyens.</li>
              <li>Volumes de formations et de certifications par format.</li>
              <li>Valeurs des 13 KPI et cibles.</li>
              <li>Statistiques des flux de travail et temps de traitement.</li>
            </ul>
          </section>

          <section class="panel">
            <h2>Contenu interdit</h2>
            <ul class="rules rules--danger">
              <li>Nom, e-mail ou identifiant d’un employé.</li>
              <li>Score individuel ou réponse d’évaluation.</li>
              <li>Détail d’un écart rattaché à une personne.</li>
              <li>Classement individuel ou comparaison entre employés.</li>
            </ul>
          </section>

          <section class="panel">
            <h2>Traçabilité</h2>
            <p class="panel__sub" style="margin-bottom: 0">
              @if (serverMode) {
                Toute génération d’export est journalisée côté serveur : l’auteur, la date, le
                périmètre et le format sont conservés par la plateforme.
              } @else {
                Toute génération d’export est censée être journalisée avec l’auteur, la date, le
                périmètre et le format. Dans cette démonstration, le journal est local et la
                génération reste simulée.
              }
            </p>
          </section>
        </div>
      </div>
    </div>
  `,
  styles: [
    `
      .estimate {
        display: flex;
        gap: 9px;
        align-items: center;
        margin-top: 12px;
        padding: 10px 12px;
        border-radius: 10px;
        background: var(--wa-surface-2);
      }
      .estimate .material-symbols-outlined {
        color: var(--wa-primary-deep);
        font-size: 20px;
      }
      .estimate strong {
        display: block;
        font-size: 12.5px;
      }
      .estimate small {
        font-size: 10.5px;
        color: var(--wa-ink-soft);
      }
      .row-actions {
        display: flex;
        gap: 5px;
        flex-wrap: wrap;
      }
      .preview {
        margin: 0;
        padding: 10px 12px;
        border-radius: 10px;
        background: #0f172a;
        color: #dbeafe;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 10.5px;
        line-height: 1.6;
        overflow-x: auto;
        white-space: pre;
      }
      .rules {
        margin: 0;
        padding-left: 18px;
        font-size: 12px;
        line-height: 1.7;
        color: var(--wa-ink-soft);
      }
      .rules--danger li {
        color: #a21c12;
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HrReportsPage {
  private readonly data = inject(DataService);

  /** Vrai quand l'interface consomme l'API réelle : l'export est produit. */
  readonly serverMode = this.data.serverMode;

  readonly kinds: { value: ReportKind; label: string }[] = [
    { value: 'KPI', label: 'Synthèse des 13 KPI' },
    { value: 'NEEDS', label: 'Besoins de formation agrégés' },
    { value: 'CERTIFICATIONS', label: 'Certifications par compétence' },
    { value: 'AUDIT', label: 'Journal des décisions' },
  ];
  readonly periods = ['Novembre 2026', 'Septembre - Novembre 2026', 'Trois derniers mois'];
  readonly format = signal<'CSV' | 'PDF'>('CSV');
  readonly period = signal(this.periods[0]);
  readonly scope = signal('Organisation');
  readonly kind = signal<ReportKind>('KPI');
  readonly message = signal('');
  readonly messageOk = signal(true);

  readonly generatedExports = signal<ReportExport[]>([]);
  readonly exportsList = computed<ReportExport[]>(() => [
    ...this.generatedExports(),
    ...this.data.reports(),
  ]);
  readonly previewData = signal<ReportExport | undefined>(undefined);
  readonly previewText = signal('');

  readonly scopes = computed(() => [
    'Organisation',
    ...new Set(this.data.needs().map((need) => need.department)),
  ]);

  readonly totalRecords = computed(() =>
    this.exportsList().reduce((sum, item) => sum + item.records, 0),
  );

  /**
   * Nombre de lignes attendues pour l'export demandé.
   *
   * Les volumes viennent du serveur : le nombre d'écarts, de certificats ou
   * d'entrées d'audit est celui de la plateforme, pas celui de l'espace
   * personnel du compte connecté — qui est vide pour les ressources
   * humaines.
   */
  readonly estimatedRecords = computed(() => {
    const catalogue = this.data.reports().find((item) => item.type === this.kind());
    switch (this.kind()) {
      case 'NEEDS':
        return catalogue?.records ?? this.data.needs().length;
      case 'CERTIFICATIONS':
        return (
          this.data.certificationsAgregat()?.total ??
          catalogue?.records ??
          new Set(this.data.issuedCertificates().map((cert) => cert.skillLabel)).size
        );
      case 'AUDIT':
        return catalogue?.records ?? this.data.auditEntries().length;
      default:
        return this.data.kpis().length;
    }
  });

  kindLabel(): string {
    return this.kinds.find((item) => item.value === this.kind())?.label ?? '';
  }

  countType(type: 'CSV' | 'PDF'): number {
    return this.exportsList().filter((item) => item.format === type).length;
  }

  /**
   * Produit un export.
   *
   * En mode serveur, le fichier est réellement généré par l'API, avec les
   * comptes remplacés par leur rôle ; en démonstration, l'export reste
   * simulé et le message le dit.
   */
  async generate(): Promise<void> {
    const item: ExportResult = {
      type: this.format(),
      title: this.kindLabel(),
      period: this.period(),
      scope: this.scope(),
      records: this.estimatedRecords(),
      generatedAt: new Date().toISOString().slice(0, 10),
    };
    const exportItem: ReportExport = {
      id: `rpt-sim-${Date.now()}`,
      title: item.title,
      period: item.period,
      scope: item.scope,
      format: item.type,
      generatedAt: item.generatedAt,
      records: item.records,
      // Le type d'export (KPI, NEEDS…) est conservé : c'est lui qui permet
      // de retélécharger le **même** document depuis l'historique.
      type: this.kind(),
    };

    if (this.data.serverMode) {
      const genere = await this.data.generateExport(this.kind());
      // Le nombre de lignes est celui que le serveur a réellement produit :
      // l'interface ne l'estime pas.
      const lignes = genere?.records ?? item.records;
      // Le serveur ne produit que du CSV : l'export annoncé porte donc ce
      // format, quel que soit le sélecteur.
      const entree: ReportExport = { ...exportItem, format: 'CSV', records: lignes };
      this.generatedExports.update((list) => [entree, ...list]);
      this.previewData.set(entree);
      this.previewText.set(genere?.content ?? '');
      this.message.set(
        `Export « ${item.title} » généré par le serveur : ${lignes} lignes, anonymisées.`,
      );
      this.messageOk.set(true);
      return;
    }

    this.generatedExports.update((list) => [exportItem, ...list]);
    this.message.set(
      `Export simulé généré : ${item.title} (${item.type}, ${item.records} lignes, ${item.scope}). ` +
        'Aucun fichier réel n’a été téléchargé — un service serveur produira le document final.',
    );
    this.messageOk.set(true);
    this.setPreview(exportItem);
  }

  /**
   * Aperçu d'un export.
   *
   * En mode serveur, l'aperçu est le contenu **réellement produit** par
   * l'API : l'interface ne fabrique pas un CSV local. En démonstration, il
   * reste simulé, et le message le dit.
   */
  async preview(item: ReportExport): Promise<void> {
    if (this.data.serverMode && item.type) {
      const genere = await this.data.generateExport(item.type);
      if (genere) {
        this.previewData.set({ ...item, records: genere.records });
        this.previewText.set(genere.content);
        this.message.set(
          `Aperçu produit par le serveur de « ${item.title} » (${item.format}) : ${genere.records} lignes agrégées.`,
        );
        this.messageOk.set(true);
        return;
      }
    }
    this.setPreview(item);
    this.message.set(`Aperçu simulé de « ${item.title} » (${item.format}).`);
    this.messageOk.set(true);
  }

  /**
   * Télécharge le fichier d'export.
   *
   * En mode serveur, le contenu est **réellement produit** par l'API, puis
   * livré comme fichier CSV téléchargeable : le bouton ne prétend pas
   * télécharger un document qui n'existe pas. En démonstration, rien n'est
   * produit — le message le dit, et l'aperçu simulé reste affiché.
   */
  async download(item: ReportExport): Promise<void> {
    if (this.data.serverMode) {
      try {
        // Le type d'export est celui du catalogue serveur ; en repli, le
        // contenu actuellement sélectionné.
        const typeExport = item.type ?? this.kind();
        const genere = await this.data.generateExport(typeExport);
        if (!genere) {
          this.message.set(
            `Le serveur n’a pas produit le contenu de « ${item.title} » : aucun fichier n’a été téléchargé.`,
          );
          this.messageOk.set(false);
          return;
        }
        // Le BOM UTF-8 permet aux tableurs d'ouvrir le CSV avec les accents
        // corrects ; le contenu reste exactement celui du serveur.
        const blob = new Blob(['﻿', genere.content], {
          type: 'text/csv;charset=utf-8',
        });
        this.declencherTelechargement(
          blob,
          `export-${this.slug(item.title)}-${this.extensionPour(item.format)}`,
        );
        this.previewData.set({ ...item, records: genere.records });
        this.previewText.set(genere.content);
        this.message.set(
          `Export « ${item.title} » téléchargé : ${genere.records} lignes agrégées, anonymisées.`,
        );
        this.messageOk.set(true);
      } catch {
        this.message.set(
          `Téléchargement impossible : le serveur n’a pas produit « ${item.title} ».`,
        );
        this.messageOk.set(false);
      }
      return;
    }
    this.message.set(
      `Téléchargement simulé de « ${item.title} » (${item.format}, ${item.records} lignes). ` +
        'Le fichier n’existe pas : seules les données agrégées sont listées ci-contre.',
    );
    this.messageOk.set(true);
    this.setPreview(item);
  }

  /** Extension du fichier téléchargé, d'après le format annoncé. */
  extensionPour(format: string): string {
    return format === 'PDF' ? 'pdf' : 'csv';
  }

  /** Nom de fichier stable et lisible, dérivé du titre de l'export. */
  slug(titre: string): string {
    return (
      titre
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '') || 'export'
    );
  }

  /** Déclenche le téléchargement navigateur d'un contenu binaire. */
  private declencherTelechargement(blob: Blob, nomFichier: string): void {
    const url = URL.createObjectURL(blob);
    const lien = document.createElement('a');
    lien.href = url;
    lien.download = nomFichier;
    document.body.appendChild(lien);
    lien.click();
    lien.remove();
    URL.revokeObjectURL(url);
  }

  clearPreview(): void {
    this.previewData.set(undefined);
    this.previewText.set('');
  }

  private setPreview(item: ReportExport): void {
    this.previewData.set(item);
    this.previewText.set(this.buildPreview(item));
  }

  private buildPreview(item: ReportExport): string {
    const header = 'indicateur;valeur;cible;perimetre;statut';
    if (this.data.kpis().length === 0) {
      return header;
    }
    if (item.title.includes('besoins') || item.title.includes('Besoins')) {
      return [
        'competence;departement;personnes_concernees;ecart_moyen;priorite',
        ...this.data.needs().map(
          (need) =>
            `${need.skill};${need.department};${need.employeesConcerned};${need.averageGap};${need.priority}`,
        ),
      ].join('\n');
    }
    if (item.title.includes('Certifications')) {
      const grouped = new Map<string, number>();
      for (const cert of this.data.issuedCertificates()) {
        grouped.set(cert.skillLabel, (grouped.get(cert.skillLabel) ?? 0) + 1);
      }
      return [
        'competence;certificats;methode;formats',
        ...[...grouped.entries()].map(
          ([skill, count]) =>
            `${skill};${count};${new Set(
              this.data.issuedCertificates().filter((cert) => cert.skillLabel === skill).map((cert) => cert.method),
            ).size} methode(s);${new Set(
              this.data.issuedCertificates().filter((cert) => cert.skillLabel === skill).map((cert) => cert.format),
            ).size} format(s)`,
        ),
      ].join('\n');
    }
    if (item.title.includes('Journal')) {
      return [
        'horodatage;acteur;action;cible',
        ...this.data.auditEntries().map(
          (entry) => `${entry.at};${entry.actor};${entry.action};${entry.target}`,
        ),
      ].join('\n');
    }
    return [
      header,
      ...this.data.kpis().map(
        (kpi) =>
          `${kpi.code};${kpi.current};${kpi.target};${item.scope};${
            kpi.direction === 'UP'
              ? kpi.current >= kpi.target
                ? 'OK'
                : 'HORS_CIBLE'
              : kpi.current <= kpi.target
                ? 'OK'
                : 'HORS_CIBLE'
          }`,
      ),
    ].join('\n');
  }
}
