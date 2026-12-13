import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { EVALUATION_METHOD_LABELS, FORMAT_LABELS } from '../../core/models';
import { DataService } from '../../core/data/data.service';

interface VerificationResult {
  status: string;
  serial: string;
  skillLabel: string | null;
  formationTitle: string | null;
  issuedAt: string | null;
  revokedAt: string | null;
}

@Component({
  selector: 'wa-certificates-page',
  imports: [RouterLink],
  styleUrl: '../pages.scss',
  template: `
    <div class="page">
      <header class="page-head">
        <div>
          <h1>Mes certificats</h1>
          <p>
            Un certificat est délivré uniquement après une évaluation réussie. Il porte la
            méthode utilisée, le score, le niveau avant et après, et les critères réellement
            validés. Aucun certificat n’est émis sur simple présence.
          </p>
        </div>
      </header>

      @if (certificates().length === 0) {
        <p class="empty">
          Aucun certificat pour l’instant. Terminez une formation, choisissez une méthode
          d’évaluation et réussissez-la.
        </p>
      } @else {
        <div class="cert-grid">
          @for (certificate of issued(); track certificate.id) {
            <article class="cert">
              <div class="cert__top">
                <span class="cert__id">{{ certificate.serial || 'Document interne' }}</span>
                @if (certificate.revokedAt) {
                  <span class="wa-chip wa-chip--danger">Révoqué</span>
                } @else {
                  <span class="material-symbols-outlined cert__seal">workspace_premium</span>
                }
              </div>
              <h2>{{ certificate.formationTitle }}</h2>
              <p class="cert__skill">{{ certificate.skillLabel }} · {{ formatLabels[certificate.format] }}</p>

              <div class="cert__score">
                <strong>{{ certificate.score }}</strong>
                <small>/ 100</small>
              </div>

              <div class="cert__levels">
                <span>Niveau {{ certificate.levelBefore }}</span>
                <span class="material-symbols-outlined">arrow_forward</span>
                <span>Niveau {{ certificate.levelAfter }}</span>
              </div>

              <p class="cert__method">{{ methodLabels[certificate.method] }}</p>

              <div class="cert__foot">
                <small>Délivré le {{ day(certificate.issuedAt) }} à {{ certificate.employeeName }}</small>
                <a class="btn btn--small btn--primary" [routerLink]="['/app/certificats', certificate.id]">
                  Ouvrir
                </a>
              </div>
            </article>
          }
        </div>

        <section class="panel">
          <h2>Comment un certificat est produit</h2>
          <div class="form-grid form-grid--3" style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px">
            <div class="kv">
              <span>1. Formation terminée</span>
              <strong>Preuve de fin déposée</strong>
              <p class="wa-small wa-muted" style="margin: 4px 0 0">
                Toutes les unités, points de contrôle et le livrable final sont exigés.
              </p>
            </div>
            <div class="kv">
              <span>2. Évaluation choisie puis réussie</span>
              <strong>Score ≥ seuil de la formation</strong>
              <p class="wa-small wa-muted" style="margin: 4px 0 0">
                Le seuil est défini par la formation, jamais par une constante globale.
              </p>
            </div>
            <div class="kv">
              <span>3. Résultat réinjecté</span>
              <strong>Écart recalculé</strong>
              <p class="wa-small wa-muted" style="margin: 4px 0 0">
                Le résultat de l’évaluation est réinjecté dans la collecte : le niveau réel est
                mis à jour et l’écart est clôturé.
              </p>
            </div>
          </div>
        </section>
      }

      <!--
        Vérification d'un certificat par son numéro de série.
        En mode serveur, la réponse vient du serveur : VALIDE, REVOQUE
        ou INCONNU. Aucun nom de titulaire n'est renvoyé — le vérificateur
        contrôle l'authenticité du document, pas l'identité du porteur.
      -->
      <section class="panel">
        <h2>Vérifier un certificat</h2>
        <p class="panel__sub">
          Saisissez le numéro de série imprimé sur l'attestation. Le serveur indique si le
          document est valide, révoqué, ou inconnu.
        </p>
        <form class="verify" (submit)="verify($event)">
          <input
            class="wa-input"
            type="text"
            name="serial"
            placeholder="WA-2026-000123"
            [value]="verifySerial()"
            (input)="verifySerial.set($any($event.target).value)"
            autocomplete="off"
            spellcheck="false"
          />
          <button class="btn btn--primary" type="submit" [disabled]="verifying()">
            <span class="material-symbols-outlined">verified</span>
            {{ verifying() ? 'Vérification…' : 'Vérifier' }}
          </button>
        </form>

        @if (verifyError()) {
          <p class="wa-small" style="color: var(--wa-danger); margin: 10px 0 0">
            {{ verifyError() }}
          </p>
        }

        @if (verifyResult(); as result) {
          <div class="verify__result" [class]="verdictClass(result)">
            <div>
              <strong>{{ verdictLabel(result) }}</strong>
              <p class="wa-small" style="margin: 4px 0 0">
                Série {{ result.serial }}
                @if (result.formationTitle) {
                  · {{ result.formationTitle }}
                }
                @if (result.skillLabel) {
                  · {{ result.skillLabel }}
                }
              </p>
            </div>
            @if (result.issuedAt) {
              <small class="wa-small wa-muted">Délivré le {{ day(result.issuedAt) }}</small>
            }
          </div>
        }
      </section>
    </div>
  `,
  styles: [
    `
      .cert-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
        gap: 14px;
      }
      .cert {
        position: relative;
        padding: 18px 20px;
        border-radius: var(--wa-radius);
        background:
          radial-gradient(circle at 90% 0%, rgba(124, 58, 237, 0.1), transparent 45%),
          #fff;
        border: 1px solid var(--wa-border);
        box-shadow: var(--wa-shadow);
      }
      .cert__top {
        display: flex;
        justify-content: space-between;
        align-items: center;
      }
      .cert__id {
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.06em;
        color: var(--wa-ink-faint);
      }
      .cert__seal {
        font-size: 26px;
        color: #7c3aed;
      }
      .cert h2 {
        margin: 10px 0 3px;
        font-size: 16px;
        line-height: 1.35;
      }
      .cert__skill {
        margin: 0;
        font-size: 11.5px;
        color: var(--wa-ink-soft);
      }
      .cert__score {
        display: flex;
        align-items: baseline;
        gap: 3px;
        margin: 12px 0 2px;
      }
      .cert__score strong {
        font-size: 30px;
        letter-spacing: -0.03em;
        color: var(--wa-primary-deep);
      }
      .cert__score small {
        font-size: 12px;
        color: var(--wa-ink-soft);
      }
      .cert__levels {
        display: flex;
        align-items: center;
        gap: 7px;
        font-size: 11.5px;
        font-weight: 600;
        color: var(--wa-ink-soft);
      }
      .cert__levels .material-symbols-outlined {
        font-size: 15px;
      }
      .cert__method {
        margin: 10px 0 12px;
        display: inline-block;
        font-size: 10.5px;
        font-weight: 700;
        padding: 3px 9px;
        border-radius: 999px;
        background: var(--wa-violet-soft);
        color: #5b21b6;
      }
      .cert__foot {
        border-top: 1px dashed var(--wa-border);
        padding-top: 10px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 10px;
      }
      .cert__foot small {
        font-size: 10.5px;
        color: var(--wa-ink-faint);
      }
      .verify {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
        align-items: center;
      }
      .verify .wa-input {
        flex: 1;
        min-width: 200px;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      }
      .verify__result {
        margin-top: 12px;
        padding: 12px 14px;
        border-radius: 10px;
        border-left: 4px solid var(--wa-border);
        background: var(--wa-surface-2);
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 12px;
        flex-wrap: wrap;
      }
      .verify__result--valid {
        border-left-color: var(--wa-success);
        background: #ecfdf5;
      }
      .verify__result--revoked {
        border-left-color: var(--wa-danger);
        background: #fef2f2;
      }
      .verify__result--unknown {
        border-left-color: var(--wa-ink-faint);
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class CertificatesPage {
  private readonly data = inject(DataService);

  readonly certificates = this.data.myCertificates;
  readonly issued = this.data.myIssuedCertificates;
  readonly methodLabels = EVALUATION_METHOD_LABELS;
  readonly formatLabels = FORMAT_LABELS;

  /** Numéro de série saisi pour vérification. */
  readonly verifySerial = signal('');
  readonly verifying = signal(false);
  readonly verifyResult = signal<VerificationResult | undefined>(undefined);
  readonly verifyError = signal('');

  /**
   * Interroge le serveur sur un numéro de série.
   *
   * En mode démonstration, la route n'existe pas : le service le dit et
   * l'interface affiche le message, plutôt que d'inventer un verdict.
   */
  async verify(event: Event): Promise<void> {
    event.preventDefault();
    const serial = this.verifySerial().trim();
    if (!serial) {
      this.verifyError.set('Saisissez un numéro de série.');
      this.verifyResult.set(undefined);
      return;
    }
    this.verifying.set(true);
    this.verifyError.set('');
    this.verifyResult.set(undefined);
    try {
      const result = await this.data.verifyCertificate(serial);
      if (!result) {
        this.verifyError.set(
          'La vérification est assurée par le serveur : elle n’est pas disponible en mode démonstration.',
        );
        return;
      }
      this.verifyResult.set(result);
    } catch {
      this.verifyError.set('Vérification impossible : le serveur n’a pas répondu.');
    } finally {
      this.verifying.set(false);
    }
  }

  verdictClass(result: VerificationResult): string {
    switch (result.status) {
      case 'VALIDE':
        return 'verify__result verify__result--valid';
      case 'REVOQUE':
        return 'verify__result verify__result--revoked';
      default:
        return 'verify__result verify__result--unknown';
    }
  }

  verdictLabel(result: VerificationResult): string {
    switch (result.status) {
      case 'VALIDE':
        return 'Certificat valide';
      case 'REVOQUE':
        return 'Certificat révoqué';
      default:
        return 'Certificat inconnu';
    }
  }

  day(value: string): string {
    return new Date(value).toLocaleDateString('fr-FR', { day: '2-digit', month: 'long', year: 'numeric' });
  }
}
