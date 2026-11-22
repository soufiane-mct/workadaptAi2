import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Role, ROLE_DESCRIPTIONS, ROLE_LABELS } from '../../core/models';
import { AuthService } from '../../core/auth/auth.service';

type RegisterField = 'firstName' | 'lastName' | 'email' | 'jobTitle' | 'accept';

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const FIELD_ORDER: RegisterField[] = ['firstName', 'lastName', 'email', 'jobTitle', 'accept'];

/**
 * Création d'un compte local de démonstration.
 *
 * L'identité et le rôle sont collectés ici ; l'étape suivante complète le
 * profil professionnel et les consentements. Aucun mot de passe n'est demandé
 * ni conservé tant que l'authentification serveur n'est pas branchée.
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

  readonly firstName = signal('');
  readonly lastName = signal('');
  readonly email = signal('');
  readonly department = signal('');
  readonly jobTitle = signal('');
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

  submit(event: Event): void {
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
      this.auth.register({
        firstName: this.firstName().trim(),
        lastName: this.lastName().trim(),
        email: this.email().trim(),
        jobTitle: this.jobTitle().trim(),
        department: this.department().trim(),
        role: this.selectedRole(),
      });
      void this.router.navigate(['/app/onboarding']);
    } catch (error) {
      this.serverError.set(
        error instanceof Error ? error.message : 'La création du compte a échoué.',
      );
    } finally {
      this.busy.set(false);
    }
  }

  private focusFirstError(): void {
    const field = FIELD_ORDER.find((candidate) => !!this.errors()[candidate]);
    if (field) {
      document.getElementById(`reg-${field}`)?.focus();
    }
  }
}
