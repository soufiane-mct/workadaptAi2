import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { Router } from '@angular/router';
import { ROLE_LABELS } from '../../core/models';
import { AuthService } from '../../core/auth/auth.service';

/**
 * Écran d'attente de la validation administrative.
 *
 * Le compte existe et la session est ouverte, mais le rôle demandé reste
 * « en attente » : aucun espace métier n'est accessible tant qu'un
 * administrateur ne l'a pas validé. Le serveur est l'autorité ; cet écran
 * ne fait que dire où en est la demande.
 */
@Component({
  selector: 'wa-pending-account',
  template: `
    <div class="pending">
      <span class="material-symbols-outlined">hourglass_top</span>
      <h1>Votre compte attend une validation</h1>

      <div class="pending__role">
        <span>Rôle demandé</span>
        <strong>{{ roleLabel() }}</strong>
        <span class="wa-chip wa-chip--warning">En attente</span>
      </div>

      <p>
        Votre compte a bien été créé et votre session est ouverte. Tant qu’un administrateur
        n’a pas validé le rôle demandé, aucun espace de travail n’est accessible : ni vos
        écarts, ni vos formations, ni vos certificats.
      </p>

      @if (serverMode) {
        <p class="pending__note">
          La décision est prise par un administrateur de la plateforme. Vous n’avez rien à
          faire d’autre : la page se met à jour dès que votre rôle est validé.
        </p>
      } @else {
        <p class="pending__note">
          Démonstration locale : un administrateur peut valider ce compte depuis l’espace
          « Vue système », ou le refuser avec un motif.
        </p>
      }

      <button class="btn" type="button" (click)="logout()">
        <span class="material-symbols-outlined">logout</span>
        Se déconnecter
      </button>
    </div>
  `,
  styles: [
    `
      .pending {
        max-width: 560px;
        margin: 8vh auto;
        text-align: center;
        background: #fff;
        border: 1px solid var(--wa-border);
        border-radius: var(--wa-radius-lg);
        box-shadow: var(--wa-shadow);
        padding: 40px 32px;
      }
      .material-symbols-outlined {
        font-size: 42px;
        color: #b45309;
      }
      h1 {
        margin: 10px 0 18px;
        font-size: 22px;
      }
      .pending__role {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 10px;
        padding: 12px;
        border-radius: 10px;
        background: var(--wa-surface-2);
        margin-bottom: 18px;
      }
      .pending__role span:first-child {
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        font-weight: 700;
        color: var(--wa-ink-faint);
      }
      .pending__role strong {
        font-size: 14px;
      }
      p {
        color: var(--wa-ink-soft);
        font-size: 13.5px;
        line-height: 1.6;
        margin: 0 0 14px;
      }
      .pending__note {
        font-size: 12.5px;
      }
      .btn {
        margin-top: 10px;
        cursor: pointer;
      }
    `,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PendingAccount {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  /** Vrai quand le serveur est l'autorité de la demande. */
  readonly serverMode = this.auth.serverMode;

  /** Libellé du rôle demandé : il est affiché comme « en attente ». */
  readonly roleLabel = computed(() => {
    const role = this.auth.user()?.role;
    return role ? ROLE_LABELS[role] : 'Non renseigné';
  });

  async logout(): Promise<void> {
    await this.auth.logout();
    void this.router.navigate(['/connexion']);
  }
}
