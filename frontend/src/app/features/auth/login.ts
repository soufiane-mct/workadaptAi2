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

  /**
   * Défi de second facteur, quand le serveur en demande un.
   *
   * Tant qu'il est vide, l'écran demande le mot de passe. Dès qu'il est
   * rempli, il demande le code : les deux ne sont jamais demandés ensemble.
   */
  readonly challenge = signal<string | null>(null);
  /** Code à six chiffres présenté par la personne. */
  readonly code = signal('');

  /** Vrai quand le code de second facteur est attendu. */
  readonly mfaStep = computed(() => this.challenge() !== null);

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

  setCode(value: string): void {
    // Seuls les chiffres sont conservés : le code est une suite de six
    // chiffres, et le clavier du téléphone n'en propose pas d'autre.
    this.code.set(value.replace(/\D/g, '').slice(0, 8));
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
      if (this.mfaStep()) {
        await this.submitMfa();
        return;
      }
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
      const issue = await this.auth.loginWithPassword(email, this.password());
      this.password.set('');
      if (issue.kind === 'mfa') {
        // Le mot de passe est correct, mais la session n'est pas encore
        // ouverte : un code de vérification est demandé.
        this.challenge.set(issue.challenge);
        this.code.set('');
        return;
      }
      this.navigate();
    } catch (error) {
      // Un rôle refusé est présenté par le serveur : son motif est affiché
      // tel quel, sans code technique.
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Vérifie le code de second facteur.
   *
   * Le code est présenté au serveur avec le défi reçu : c'est lui qui
   * décide si le code est valable, et s'il a déjà servi.
   */
  private async submitMfa(): Promise<void> {
    const challenge = this.challenge();
    if (!challenge) {
      return;
    }
    if (this.code().length < 6) {
      this.error.set('Saisissez le code à six chiffres affiché par votre application.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      await this.auth.verifyMfaCode(challenge, this.code());
      this.code.set('');
      this.challenge.set(null);
      this.navigate();
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Renonce au second facteur et revient à la demande du mot de passe. */
  cancelMfa(): void {
    this.challenge.set(null);
    this.code.set('');
    this.error.set('');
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
