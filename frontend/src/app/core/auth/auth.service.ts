import { computed, Injectable, inject, signal } from '@angular/core';
import { environment } from '../../../environments/environment';
import { PendingAccounts, Role, User } from '../models';
import { DEMO_ACCOUNTS } from '../data/mock-data';
import { ServerSessionService } from '../server/server-session.service';

const STORAGE_KEY = 'workadapt.session';
const ACCOUNTS_KEY = 'workadapt.accounts';
const ACCOUNT_GRANTS_KEY = 'workadapt.account-roles';
const MANAGER_ASSIGNMENTS_KEY = 'workadapt.manager-assignments';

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
 * Issue d'une connexion par mot de passe.
 *
 * Deux formes : la session est ouverte, ou le serveur demande un second
 * facteur. Tant que le code n'est pas présenté, aucune session n'existe.
 */
export type AuthLoginOutcome =
  | { kind: 'session'; user: User }
  | { kind: 'mfa'; challenge: string };

/**
 * Session de l'application.
 *
 * Deux modes, une seule façade :
 *
 * - en **démonstration**, les comptes sont sélectionnés localement, sans
 *   secret ;
 * - en **mode serveur**, la session est celle du serveur : le rôle affiché
 *   vient de sa réponse, et les jetons sont conservés par la
 *   `ServerSessionService`.
 *
 * Dans les deux cas, les écrans ne manipulent que `user`, `role` et
 * `isAuthenticated`.
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  /** Vrai quand l'application est branchée sur le serveur. */
  readonly serverMode = environment.apiMode === 'server';

  private readonly serverSession = inject(ServerSessionService, { optional: true });
  private readonly _registeredAccounts = signal<User[]>(this.restoreRegisteredAccounts());
  private readonly _demoUser = signal<User | null>(this.restore());
  /**
   * Affectations d'encadrant direct décidées par l'administrateur.
   *
   * Une clé présente vaut décision explicite : l'identifiant de
   * l'encadrant, ou `null` pour un retrait. L'absence de clé laisse le
   * rattachement par défaut du jeu de démonstration.
   */
  private readonly _managerAssignments = signal<Record<string, string | null>>(
    this.restoreManagerAssignments(),
  );

  private restorePromise: Promise<void> | undefined;

  readonly user = computed<User | null>(() =>
    this.serverMode ? (this.serverSession?.user() ?? null) : this._demoUser(),
  );
  readonly registeredAccounts = computed(() =>
    this.serverMode ? [] : this._registeredAccounts(),
  );
  readonly accounts = computed(() => {
    if (this.serverMode) {
      const user = this.user();
      return user ? [user] : [];
    }
    const affectations = this._managerAssignments();
    return [...DEMO_ACCOUNTS, ...this._registeredAccounts()].map((account) =>
      this.appliquerAffectation(account, affectations),
    );
  });
  readonly isAuthenticated = computed(() => this.user() !== null);
  readonly role = computed<Role | null>(() => this.user()?.role ?? null);

  /**
   * Vrai quand le rôle du compte attend encore une validation.
   *
   * Le serveur est l'autorité : il indique si le rôle a été validé. Un
   * compte en attente peut lire son profil, mais aucun espace métier.
   */
  readonly pending = computed(() => this.user()?.roleValidated === false);

  /**
   * File des comptes en attente de validation.
   *
   * En mode serveur, l'effectif est celui du serveur ; en démonstration, il
   * est établi sur les comptes de ce navigateur. Un compte **refusé** quitte
   * la file : sa décision est prise, il ne peut plus être validé.
   */
  readonly pendingAccounts = computed<PendingAccounts>(() => {
    const accounts = this.accounts().filter(
      (account) => account.roleValidated === false && !account.roleRejectionReason,
    );
    return { total: accounts.length, accounts };
  });

  /**
   * Ouvre une session de démonstration pour un rôle.
   *
   * Réservé au mode hors ligne : en mode serveur, la connexion exige une
   * adresse e-mail et un mot de passe.
   */
  login(role: Role): User {
    this.assertDemo();
    const account = DEMO_ACCOUNTS.find((candidate) => candidate.role === role);
    if (!account) {
      throw new Error(`Aucun compte de démonstration pour le rôle ${role}`);
    }
    this.openSession(account);
    return account;
  }

  /**
   * Rouvre un compte créé sur ce navigateur.
   *
   * Un compte dont le rôle a été refusé ne peut pas être rouvert : le motif
   * du refus est présenté, comme le fait le serveur.
   */
  loginById(id: string): User | undefined {
    this.assertDemo();
    const account = this.accounts().find((candidate) => candidate.id === id);
    if (!account) {
      return undefined;
    }
    if (account.roleRejectionReason) {
      throw new Error(account.roleRejectionReason);
    }
    this.openSession(account);
    return account;
  }

  /**
   * Inscription simulée : crée un compte local et ouvre la session.
   *
   * Le rôle demandé reste **en attente** : il porte la mention `SELF` et ne
   * devient utilisable qu'après une validation administrative, exactement
   * comme sur le serveur. Le rôle accordé est aussi consigné dans un registre
   * séparé : à la restauration, un rôle modifié dans le stockage des comptes
   * ne suffit donc pas à usurper un autre espace.
   */
  register(input: RegistrationInput): User {
    this.assertDemo();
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
      roleValidated: false,
      roleSource: 'SELF',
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

  /**
   * Valide le rôle d'un compte : miroir de la décision administrative.
   *
   * Réservé à la démonstration locale : en mode serveur, la décision
   * appartient à l'API et passe par `ServerDataService`.
   */
  validateAccount(id: string): void {
    this.assertDemo();
    this.updateRegisteredAccount(id, (account) => ({
      ...account,
      roleValidated: true,
      roleSource: 'ADMIN',
      roleRejectionReason: undefined,
    }));
  }

  /**
   * Refuse le rôle d'un compte : le motif est conservé et sera présenté.
   *
   * Réservé à la démonstration locale : en mode serveur, la décision et son
   * motif appartiennent à l'API.
   */
  refuseAccount(id: string, reason: string): void {
    this.assertDemo();
    this.updateRegisteredAccount(id, (account) => ({
      ...account,
      roleValidated: false,
      roleRejectionReason: reason,
    }));
  }

  /**
   * Affecte (ou retire) l'encadrant direct d'un collaborateur.
   *
   * Réservé à la démonstration locale : en mode serveur, la décision et son
   * contrôle appartiennent à l'API et passent par `ServerDataService`.
   */
  assignManager(accountId: string, managerId: string | null): void {
    this.assertDemo();
    const affectations = { ...this._managerAssignments(), [accountId]: managerId };
    this._managerAssignments.set(affectations);
    localStorage.setItem(MANAGER_ASSIGNMENTS_KEY, JSON.stringify(affectations));
    const compte = this._registeredAccounts().find((account) => account.id === accountId);
    if (compte && this._demoUser()?.id === accountId) {
      this.openSession(this.appliquerAffectation(compte, affectations));
    }
  }

  /**
   * Connexion serveur : l'adresse et le mot de passe sont vérifiés par l'API.
   *
   * Le serveur peut exiger un second facteur : dans ce cas, la session
   * n'est **pas** ouverte, et le résultat porte le défi à vérifier.
   */
  async loginWithPassword(email: string, password: string): Promise<AuthLoginOutcome> {
    const session = this.requireServerSession();
    return session.login(email, password);
  }

  /**
   * Vérifie le code de second facteur et ouvre enfin la session.
   *
   * Le code est présenté avec le défi reçu à la connexion. Un code déjà
   * utilisé est refusé par le serveur.
   */
  async verifyMfaCode(challenge: string, code: string): Promise<User> {
    const session = this.requireServerSession();
    return session.verifyMfa(challenge, code);
  }

  /** Inscription serveur : le compte est créé par l'API, pas dans le navigateur. */
  async registerWithPassword(input: RegistrationInput, password: string): Promise<User> {
    const session = this.requireServerSession();
    return session.register({ ...input, password });
  }

  /**
   * Ferme la session, démonstration ou serveur.
   *
   * En mode serveur, le jeton de rafraîchissement est révoqué côté API :
   * l'opération est donc asynchrone. En démonstration, la fermeture est
   * immédiate.
   */
  async logout(): Promise<void> {
    if (this.serverMode) {
      await this.serverSession?.logout();
      return;
    }
    this._demoUser.set(null);
    localStorage.removeItem(STORAGE_KEY);
  }

  /**
   * Attend que la session soit connue.
   *
   * En mode serveur, la session est restaurée à partir du jeton de
   * rafraîchissement : les gardes de route doivent attendre ce verdict pour
   * ne pas renvoyer un utilisateur connecté vers l'écran de connexion.
   */
  async ready(): Promise<void> {
    if (!this.serverMode) {
      return;
    }
    this.restorePromise ??= (this.serverSession?.ready() ?? Promise.resolve(null)).then(
      () => undefined,
    );
    await this.restorePromise;
  }

  hasRole(...roles: Role[]): boolean {
    const current = this.user()?.role;
    return !!current && roles.includes(current);
  }

  private openSession(account: User): void {
    this._demoUser.set(account);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(account));
  }

  /** Met à jour un compte inscrit et le conserve dans le stockage local. */
  private updateRegisteredAccount(id: string, change: (account: User) => User): void {
    const accounts = this._registeredAccounts();
    const existant = accounts.find((account) => account.id === id);
    if (!existant) {
      return;
    }
    const mis_a_jour = accounts.map((account) => (account.id === id ? change(account) : account));
    this._registeredAccounts.set(mis_a_jour);
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(mis_a_jour));
    if (this._demoUser()?.id === id) {
      this.openSession(mis_a_jour.find((account) => account.id === id)!);
    }
  }

  private assertDemo(): void {
    if (this.serverMode) {
      throw new Error('Cette action est réservée à la démonstration hors ligne.');
    }
  }

  private requireServerSession(): ServerSessionService {
    const session = this.serverSession;
    if (!session) {
      throw new Error('Le service de session n’est pas disponible.');
    }
    return session;
  }

  private restore(): User | null {
    if (this.serverMode) {
      return null;
    }
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        return null;
      }
      const parsed = JSON.parse(raw) as User;
      // On ne fait pas confiance au stockage : on retrouve un compte connu.
      const known = [...DEMO_ACCOUNTS, ...this._registeredAccounts()];
      const compte = known.find((candidate) => candidate.id === parsed.id);
      return compte
        ? this.appliquerAffectation(compte, this.restoreManagerAssignments())
        : null;
    } catch {
      return null;
    }
  }

  private restoreRegisteredAccounts(): User[] {
    if (this.serverMode) {
      return [];
    }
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

  /**
   * Restaure les affectations d'encadrant décidées sur ce navigateur.
   *
   * Le stockage n'est pas une source de vérité : seules les affectations
   * bien formées sont conservées.
   */
  private restoreManagerAssignments(): Record<string, string | null> {
    try {
      const raw = localStorage.getItem(MANAGER_ASSIGNMENTS_KEY);
      if (!raw) {
        return {};
      }
      const parsed = JSON.parse(raw) as unknown;
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return {};
      }
      const affectations: Record<string, string | null> = {};
      for (const [id, value] of Object.entries(parsed as Record<string, unknown>)) {
        if (value === null || (typeof value === 'string' && value.length > 0)) {
          affectations[id] = value as string | null;
        }
      }
      return affectations;
    } catch {
      return {};
    }
  }

  /**
   * Applique l'affectation décidée à un compte.
   *
   * L'absence de décision explicite conserve le rattachement par défaut du
   * jeu de démonstration ; une décision de retrait (`null`) efface ce
   * rattachement.
   */
  private appliquerAffectation(
    account: User,
    affectations: Record<string, string | null>,
  ): User {
    if (!(account.id in affectations)) {
      return account;
    }
    const managerId = affectations[account.id];
    return { ...account, managerId: managerId ?? undefined };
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
