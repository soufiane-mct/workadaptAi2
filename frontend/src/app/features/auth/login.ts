import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Role, ROLE_DESCRIPTIONS, ROLE_LABELS } from '../../core/models';
import { AuthService } from '../../core/auth/auth.service';
import { accueilDeRole } from '../../core/auth/role.guard';
import { apiErrorMessage } from '../../core/api/api.contract';
import { DEMO_ACCOUNTS } from '../../core/data/mock-data';

const ROLES: Role[] = ['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'];

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

@Component({
  selector: 'wa-login',
  imports: [RouterLink],
  templateUrl: './login.html',
  styleUrl: './login.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Login {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly roles = ROLES;
  readonly labels = ROLE_LABELS;
  readonly descriptions = ROLE_DESCRIPTIONS;
  readonly selected = signal<Role>('EMPLOYEE');
  readonly selectedAccount = computed(() =>
    DEMO_ACCOUNTS.find((account) => account.role === this.selected()),
  );
  readonly registeredAccounts = this.auth.registeredAccounts;

  /** Vrai quand la connexion passe par le serveur. */
  readonly serverMode = this.auth.serverMode;

  readonly email = signal('');
  readonly password = signal('');
  readonly error = signal('');
  readonly busy = signal(false);

  select(role: Role): void {
    this.selected.set(role);
  }

  setEmail(value: string): void {
    this.email.set(value);
    this.error.set('');
  }

  setPassword(value: string): void {
    this.password.set(value);
    this.error.set('');
  }

  /**
   * Ouvre la session.
   *
   * En démonstration, un rôle suffit : aucun secret n'est demandé. En mode
   * serveur, l'adresse et le mot de passe sont vérifiés par l'API, et
   * l'erreur affichée est celle du service, jamais un statut technique.
   */
  async submit(event: Event): Promise<void> {
    event.preventDefault();
    if (this.serverMode) {
      await this.submitServer();
      return;
    }
    this.auth.login(this.selected());
    this.navigate();
  }

  private async submitServer(): Promise<void> {
    const email = this.email().trim();
    if (!EMAIL_PATTERN.test(email)) {
      this.error.set('Renseignez votre adresse professionnelle.');
      return;
    }
    if (!this.password()) {
      this.error.set('Renseignez votre mot de passe.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      await this.auth.loginWithPassword(email, this.password());
      this.password.set('');
      this.navigate();
    } catch (error) {
      // Un rôle refusé est présenté par le serveur : son motif est affiché
      // tel quel, sans code technique.
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  openRegisteredAccount(id: string): void {
    try {
      if (this.auth.loginById(id)) {
        this.navigate();
      }
    } catch (error) {
      this.error.set(error instanceof Error ? error.message : apiErrorMessage(error));
    }
  }

  private navigate(): void {
    // Un compte dont le rôle attend une validation ne rejoint pas son espace :
    // il est envoyé sur l'écran d'attente.
    if (this.auth.pending()) {
      void this.router.navigate(['/compte-en-attente']);
      return;
    }
    // La redirection suit le rôle connecté : l'administrateur rejoint son
    // espace système, les ressources humaines leur pilotage, le collaborateur
    // et l'encadrant leur tableau de bord. Une destination demandée
    // explicitement reste prioritaire : les gardes de route decident alors si
    // elle est ouverte au rôle.
    const redirect = this.route.snapshot.queryParamMap.get('redirect');
    void this.router.navigateByUrl(redirect ?? accueilDeRole(this.auth.role()));
  }
}
