import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Role, ROLE_DESCRIPTIONS, ROLE_LABELS } from '../../core/models';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError, apiErrorMessage } from '../../core/api/api.contract';

type RegisterField = 'firstName' | 'lastName' | 'email' | 'jobTitle' | 'accept' | 'password';

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const FIELD_ORDER: RegisterField[] = [
  'firstName',
  'lastName',
  'email',
  'jobTitle',
  'password',
  'accept',
];

/**
 * Création d'un compte.
 *
 * Deux modes, une seule identité :
 *
 * - en **démonstration**, le compte est local, aucun mot de passe n'est
 *   demandé et le rôle choisi attend une validation, comme sur le serveur ;
 * - en **mode serveur**, le compte est créé par l'API : un mot de passe est
 *   exigé, sa politique est vérifiée côté serveur et le rôle demandé est
 *   enregistré, en attente de validation.
 */
@Component({
  selector: 'wa-register',
  imports: [RouterLink],
  templateUrl: './register.html',
  styleUrl: './register.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Register {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  readonly roles: Role[] = ['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'];
  readonly labels = ROLE_LABELS;
  readonly descriptions = ROLE_DESCRIPTIONS;

  /** Vrai quand le compte est créé par le serveur. */
  readonly serverMode = this.auth.serverMode;

  readonly firstName = signal('');
  readonly lastName = signal('');
  readonly email = signal('');
  readonly department = signal('');
  readonly jobTitle = signal('');
  readonly password = signal('');
  readonly selectedRole = signal<Role>('EMPLOYEE');
  readonly accepted = signal(false);
  readonly showErrors = signal(false);
  readonly busy = signal(false);
  readonly serverError = signal('');

  readonly errors = computed<Partial<Record<RegisterField, string>>>(() => {
    if (!this.showErrors()) {
      return {};
    }
    const errors: Partial<Record<RegisterField, string>> = {};
    if (!this.firstName().trim()) {
      errors.firstName = 'Le prénom est obligatoire.';
    }
    if (!this.lastName().trim()) {
      errors.lastName = 'Le nom est obligatoire.';
    }
    const email = this.email().trim();
    if (!email) {
      errors.email = 'L’adresse professionnelle est obligatoire.';
    } else if (!EMAIL_PATTERN.test(email)) {
      errors.email = 'Saisissez une adresse professionnelle valide (ex. prenom.nom@entreprise.fr).';
    }
    if (!this.jobTitle().trim()) {
      errors.jobTitle = 'Le poste occupé est obligatoire.';
    }
    if (this.serverMode) {
      const password = this.password();
      if (password.length < 10) {
        errors.password = 'Le mot de passe doit contenir au moins 10 caractères.';
      } else if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
        errors.password = 'Le mot de passe doit contenir au moins une lettre et un chiffre.';
      }
    }
    if (!this.accepted()) {
      errors.accept = 'Vous devez accepter les conditions pour créer un compte.';
    }
    return errors;
  });

  select(role: Role): void {
    this.selectedRole.set(role);
  }

  errorFor(field: RegisterField): string {
    return this.errors()[field] ?? '';
  }

  async submit(event: Event): Promise<void> {
    event.preventDefault();
    this.serverError.set('');
    this.showErrors.set(true);
    if (Object.keys(this.errors()).length > 0) {
      this.focusFirstError();
      return;
    }
    if (this.busy()) {
      return;
    }

    this.busy.set(true);
    try {
      if (this.serverMode) {
        await this.auth.registerWithPassword(
          {
            firstName: this.firstName().trim(),
            lastName: this.lastName().trim(),
            email: this.email().trim(),
            jobTitle: this.jobTitle().trim(),
            department: this.department().trim(),
            role: this.selectedRole(),
          },
          this.password(),
        );
      } else {
        this.auth.register({
          firstName: this.firstName().trim(),
          lastName: this.lastName().trim(),
          email: this.email().trim(),
          jobTitle: this.jobTitle().trim(),
          department: this.department().trim(),
          role: this.selectedRole(),
        });
      }
      this.password.set('');
      // Le rôle demandé reste en attente de validation : la personne est
      // d'abord envoyée sur l'écran d'attente, jamais sur un espace métier.
      void this.router.navigate(['/compte-en-attente']);
    } catch (error) {
      this.serverError.set(this.messageFor(error));
    } finally {
      this.busy.set(false);
    }
  }

  /**
   * Message affichable en cas d'échec.
   *
   * Les erreurs de l'API sont déjà formulées en français ; une erreur de
   * règle métier (adresse déjà utilisée, rôle refusé) porte elle-même son
   * message. Tout le reste reçoit une formulation neutre.
   */
  private messageFor(error: unknown): string {
    if (error instanceof ApiError) {
      return error.userMessage;
    }
    if (error instanceof Error && error.message.trim()) {
      return error.message;
    }
    return apiErrorMessage(error);
  }

  private focusFirstError(): void {
    const field = FIELD_ORDER.find((candidate) => !!this.errors()[candidate]);
    if (field) {
      document.getElementById(`reg-${field}`)?.focus();
    }
  }
}
