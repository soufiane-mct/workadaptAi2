import { computed, Injectable, signal } from '@angular/core';
import { Role, User } from '../models';
import { DEMO_ACCOUNTS } from '../data/mock-data';

const STORAGE_KEY = 'workadapt.session';
const ACCOUNTS_KEY = 'workadapt.accounts';
const ACCOUNT_GRANTS_KEY = 'workadapt.account-roles';

const ROLES: Role[] = ['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'];

interface AccountGrant {
  role: Role;
  employeeId: string;
}

type GrantRegistry = Record<string, AccountGrant>;

export interface RegistrationInput {
  firstName: string;
  lastName: string;
  email: string;
  jobTitle: string;
  department: string;
  role: Role;
}

/**
 * Authentification simulée et locale.
 *
 * Les comptes de démonstration sont sélectionnables par rôle. Les comptes
 * créés dans l'application restent disponibles sur ce navigateur et peuvent
 * être rouverts sans les confondre avec les profils de démonstration.
 * Aucun secret ni jeton réel n'est stocké : le backend remplacera cette couche
 * sans modifier les règles de rôle du frontend.
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly _registeredAccounts = signal<User[]>(this.restoreRegisteredAccounts());
  private readonly _user = signal<User | null>(this.restore());

  readonly user = this._user.asReadonly();
  readonly registeredAccounts = this._registeredAccounts.asReadonly();
  readonly accounts = computed(() => [...DEMO_ACCOUNTS, ...this._registeredAccounts()]);
  readonly isAuthenticated = computed(() => this._user() !== null);
  readonly role = computed<Role | null>(() => this._user()?.role ?? null);

  login(role: Role): User {
    const account = DEMO_ACCOUNTS.find((candidate) => candidate.role === role);
    if (!account) {
      throw new Error(`Aucun compte de démonstration pour le rôle ${role}`);
    }
    this.openSession(account);
    return account;
  }

  /** Rouvre un compte créé sur ce navigateur. */
  loginById(id: string): User | undefined {
    const account = this.accounts().find((candidate) => candidate.id === id);
    if (!account) {
      return undefined;
    }
    this.openSession(account);
    return account;
  }

  logout(): void {
    this._user.set(null);
    localStorage.removeItem(STORAGE_KEY);
  }

  /**
   * Inscription simulée : crée un compte local avec le rôle choisi et ouvre
   * la session. Le rôle accordé est aussi consigné dans un registre séparé :
   * à la restauration, un rôle modifié dans le stockage des comptes ne suffit
   * donc pas à usurper un autre espace.
   */
  register(input: RegistrationInput): User {
    if (!ROLES.includes(input.role)) {
      throw new Error('Rôle inconnu : la création du compte est refusée.');
    }

    const email = input.email.trim().toLowerCase();
    if (this.accounts().some((account) => account.email.toLowerCase() === email)) {
      throw new Error('Un compte utilise déjà cette adresse professionnelle.');
    }

    const initials = `${input.firstName.trim().charAt(0)}${input.lastName.trim().charAt(0)}`.toUpperCase();
    const id = `usr-reg-${Date.now()}`;
    const user: User = {
      id,
      name: `${input.firstName.trim()} ${input.lastName.trim()}`.trim(),
      email: input.email.trim(),
      role: input.role,
      jobTitle: input.jobTitle.trim(),
      department: input.department.trim() || 'Non renseigné',
      initials,
      employeeId: `emp-${id}`,
    };

    const accounts = [...this._registeredAccounts(), user];
    this._registeredAccounts.set(accounts);
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(accounts));

    const grants: GrantRegistry = {
      ...this.restoreGrants(),
      [id]: { role: user.role, employeeId: user.employeeId! },
    };
    localStorage.setItem(ACCOUNT_GRANTS_KEY, JSON.stringify(grants));

    this.openSession(user);
    return user;
  }

  hasRole(...roles: Role[]): boolean {
    const current = this._user()?.role;
    return !!current && roles.includes(current);
  }

  private openSession(account: User): void {
    this._user.set(account);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(account));
  }

  private restore(): User | null {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        return null;
      }
      const parsed = JSON.parse(raw) as User;
      // On ne fait pas confiance au stockage : on retrouve un compte connu.
      const known = [...DEMO_ACCOUNTS, ...this._registeredAccounts()];
      return known.find((candidate) => candidate.id === parsed.id) ?? null;
    } catch {
      return null;
    }
  }

  private restoreRegisteredAccounts(): User[] {
    try {
      const raw = localStorage.getItem(ACCOUNTS_KEY);
      if (!raw) {
        return [];
      }
      const parsed = JSON.parse(raw) as unknown;
      const grants = this.restoreGrants();
      return Array.isArray(parsed)
        ? parsed.filter((account): account is User => this.isUser(account, grants))
        : [];
    } catch {
      return [];
    }
  }

  /**
   * Registre des rôles accordés lors de l'inscription.
   *
   * Les comptes créés avant l'arrivée de ce registre restent des comptes
   * employés : c'est la seule hypothèse compatible avec leur stockage.
   */
  private restoreGrants(): GrantRegistry {
    try {
      const raw = localStorage.getItem(ACCOUNT_GRANTS_KEY);
      if (!raw) {
        return {};
      }
      const parsed = JSON.parse(raw) as unknown;
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return {};
      }
      const grants: GrantRegistry = {};
      for (const [id, value] of Object.entries(parsed as Record<string, unknown>)) {
        if (!value || typeof value !== 'object') {
          continue;
        }
        const candidate = value as Partial<AccountGrant>;
        if (
          typeof candidate.role === 'string' &&
          ROLES.includes(candidate.role as Role) &&
          typeof candidate.employeeId === 'string' &&
          candidate.employeeId === `emp-${id}`
        ) {
          grants[id] = { role: candidate.role as Role, employeeId: candidate.employeeId };
        }
      }
      return grants;
    } catch {
      return {};
    }
  }

  private isUser(value: unknown, grants: GrantRegistry): value is User {
    if (!value || typeof value !== 'object') {
      return false;
    }
    const candidate = value as Partial<User>;
    if (
      typeof candidate.id !== 'string' ||
      !candidate.id.startsWith('usr-reg-') ||
      typeof candidate.name !== 'string' ||
      typeof candidate.email !== 'string' ||
      typeof candidate.role !== 'string' ||
      !ROLES.includes(candidate.role as Role) ||
      typeof candidate.employeeId !== 'string' ||
      candidate.employeeId !== `emp-${candidate.id}` ||
      typeof candidate.jobTitle !== 'string' ||
      typeof candidate.department !== 'string' ||
      typeof candidate.initials !== 'string'
    ) {
      return false;
    }

    const grant = grants[candidate.id];
    if (!grant) {
      // Comptes historiques : créés avant le registre, donc employés uniquement.
      return candidate.role === 'EMPLOYEE';
    }

    return grant.role === candidate.role && grant.employeeId === candidate.employeeId;
  }
}
