import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { apiErrorMessage } from '../../core/api/api.contract';
import { AuthService } from '../../core/auth/auth.service';
import { ServerApi, ServerMfaEnrollement, ServerMfaState } from '../../core/server/server.contract';

/**
 * Sécurité du compte : double authentification.
 *
 * L'écran ne **décide** rien : il demande au serveur l'état du second
 * facteur, et lui renvoie ce que la personne saisit. C'est le serveur qui
 * chiffre le secret, qui vérifie le code, et qui refuse un code déjà
 * utilisé.
 *
 * Le secret n'est renvoyé qu'une seule fois, au moment de l'enrôlement :
 * il est affiché ici pour être copié dans l'application
 * d'authentification, et jamais redemandé ensuite.
 */
@Component({
  selector: 'wa-security-page',
  imports: [DatePipe],
  styleUrls: ['../pages.scss', './security.scss'],
  templateUrl: './security.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SecurityPage {
  private readonly auth = inject(AuthService);
  /** Absent en démonstration : il n'y a alors aucun second facteur réel. */
  private readonly api = inject(ServerApi, { optional: true });

  readonly serverMode = this.auth.serverMode;

  /** État du second facteur, lu sur le serveur. */
  readonly state = signal<ServerMfaState | null>(null);
  /** Enrôlement en cours : le secret y est montré une seule fois. */
  readonly enrolment = signal<ServerMfaEnrollement | null>(null);
  /** Code présenté par la personne. */
  readonly code = signal('');
  readonly busy = signal(false);
  readonly error = signal('');
  readonly notice = signal('');

  /** Vrai quand le second facteur est actif sur le compte. */
  readonly active = computed(() => this.state()?.active === true);
  /** Vrai quand le second facteur est exigé pour le rôle connecté. */
  readonly required = computed(() => this.state()?.exigee === true);

  constructor() {
    void this.load();
  }

  /** Lit l'état du second facteur sur le serveur. */
  async load(): Promise<void> {
    if (!this.api) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      this.state.set(await this.api.mfaState());
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  setCode(value: string): void {
    this.code.set(value.replace(/\D/g, '').slice(0, 8));
    this.error.set('');
  }

  /** Commence l'enrôlement : le serveur génère et chiffre le secret. */
  async startEnrolment(): Promise<void> {
    if (!this.api) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.notice.set('');
    try {
      this.enrolment.set(await this.api.mfaEnroll());
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Active le second facteur : le code présenté doit être correct. */
  async activate(): Promise<void> {
    const enrolement = this.enrolment();
    if (!this.api || !enrolement) {
      return;
    }
    if (this.code().length < 6) {
      this.error.set('Saisissez le code à six chiffres affiché par votre application.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      this.state.set(await this.api.mfaActivate({ secret: enrolement.secret, code: this.code() }));
      this.enrolment.set(null);
      this.code.set('');
      this.notice.set('Double authentification activée. Elle sera demandée à chaque connexion.');
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Désactive le second facteur : un code correct reste exigé. */
  async disable(): Promise<void> {
    if (!this.api) {
      return;
    }
    if (this.code().length < 6) {
      this.error.set('Saisissez le code à six chiffres affiché par votre application.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      this.state.set(await this.api.mfaDisable({ code: this.code() }));
      this.code.set('');
      this.notice.set('Double authentification désactivée.');
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Renonce à l'enrôlement en cours : le secret affiché est abandonné. */
  cancelEnrolment(): void {
    this.enrolment.set(null);
    this.code.set('');
    this.error.set('');
  }
}
