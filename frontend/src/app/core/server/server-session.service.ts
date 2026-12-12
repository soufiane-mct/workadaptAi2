import { Injectable, computed, inject, signal } from '@angular/core';
import { Role, User } from '../models';
import { ServerApi } from './server.contract';
import { ServerTokenStore } from './server-token.store';
import { toUser } from './server.mappers';

/** Identité demandée à l'inscription, telle que le serveur la reçoit. */
export interface ServerRegistrationInput {
  firstName: string;
  lastName: string;
  email: string;
  jobTitle: string;
  department: string;
  role: Role;
  password: string;
}

/**
 * Issue d'une connexion.
 *
 * Elle a deux formes : la session est ouverte, ou un second facteur est
 * demandé. Tant que le code n'est pas présenté, **aucune session
 * n'existe** — c'est le serveur qui le décide, jamais l'écran.
 */
export type ServerLoginOutcome =
  | { kind: 'session'; user: User }
  | { kind: 'mfa'; challenge: string };

/**
 * Session serveur : compte connecté, jetons et restauration.
 *
 * Le serveur est l'autorité : le rôle affiché vient de la réponse du
 * serveur, jamais d'une valeur choisie dans le navigateur. La session
 * survit à un rechargement grâce au jeton de rafraîchissement, dont la
 * rotation est pilotée par l'adaptateur HTTP.
 *
 * Ce service n'est **pas** fourni à la racine : en mode démonstration, la
 * pile serveur est absente de l'injecteur et aucun chemin de code ne peut
 * donc l'appeler par accident.
 */
@Injectable()
export class ServerSessionService {
  private readonly api = inject(ServerApi);
  private readonly tokens = inject(ServerTokenStore);

  private readonly _user = signal<User | null>(null);
  private readonly _restored = signal(false);
  /** Restauration en cours : elle n'est tentée qu'une fois par session. */
  private restorePromise: Promise<User | null> | null = null;

  readonly user = this._user.asReadonly();
  readonly isAuthenticated = computed(() => this._user() !== null);
  readonly role = computed<Role | null>(() => this._user()?.role ?? null);
  /** Vrai une fois la restauration tentée, quoi qu'elle ait produit. */
  readonly restored = this._restored.asReadonly();

  /**
   * Ouvre une session à partir d'une adresse e-mail et d'un mot de passe.
   *
   * Quand le serveur demande un second facteur, la session **n'est pas
   * ouverte** : le résultat porte le défi à vérifier, et aucun jeton
   * n'a été conservé.
   */
  async login(email: string, password: string): Promise<ServerLoginOutcome> {
    const reponse = await this.api.login({ email: email.trim(), password });
    if (reponse.mfa_required) {
      if (!reponse.challenge) {
        throw new Error('Le serveur a demandé un code de vérification sans fournir de défi.');
      }
      return { kind: 'mfa', challenge: reponse.challenge };
    }
    this.tokens.save(reponse);
    const user = toUser(await this.api.me());
    this._user.set(user);
    return { kind: 'session', user };
  }

  /**
   * Vérifie le code de second facteur et ouvre enfin la session.
   *
   * Le code est présenté avec le défi reçu à la connexion. Un code déjà
   * utilisé est refusé par le serveur.
   */
  async verifyMfa(challenge: string, code: string): Promise<User> {
    const reponse = await this.api.verifyMfa({ challenge, code });
    this.tokens.save(reponse);
    const user = toUser(await this.api.me());
    this._user.set(user);
    return user;
  }

  /** Crée un compte et ouvre la session. */
  async register(input: ServerRegistrationInput): Promise<User> {
    const pair = await this.api.register({
      email: input.email.trim(),
      password: input.password,
      first_name: input.firstName.trim(),
      last_name: input.lastName.trim(),
      role: input.role,
      department: input.department.trim() || null,
      job_title: input.jobTitle.trim() || null,
    });
    this.tokens.save(pair);
    const user = toUser(await this.api.me());
    this._user.set(user);
    return user;
  }

  /**
   * Ferme la session.
   *
   * Le jeton de rafraîchissement est révoqué côté serveur ; la session
   * locale est fermée quoi qu'il arrive, pour ne jamais laisser
   * l'utilisateur coincé sur une erreur réseau.
   */
  async logout(): Promise<void> {
    const refreshToken = this.tokens.refreshToken();
    const cookieSession = this.tokens.isCookieSession();
    this._user.set(null);
    try {
      if (refreshToken || cookieSession) {
        await this.api.logout(refreshToken ?? '');
      }
    } finally {
      // Si une nouvelle session a été ouverte entre-temps, ses jetons sont
      // conservés : on ne ferme que la session qui part.
      if (this.tokens.refreshToken() === refreshToken) {
        this.tokens.clear();
      }
    }
  }

  /**
   * Restaure la session au démarrage.
   *
   * Le jeton d'accès est essayé en premier : un simple rechargement de page
   * ne consomme donc pas le jeton de rafraîchissement, dont l'échange est
   * réservé au cas où le jeton d'accès a réellement expiré.
   *
   * Le renouvellement n'est tenté qu'ensuite. S'il échoue, l'utilisateur
   * repart simplement de l'écran de connexion.
   *
   * Quand aucun jeton n'est conservé, le serveur est interrogé directement :
   * il peut répondre qu'une session par cookie est encore ouverte.
   */
  async restore(): Promise<User | null> {
    const refreshToken = this.tokens.refreshToken();
    if (!refreshToken) {
      // Aucun jeton conservé : c'est le cas d'un déploiement, où la session
      // vit dans un cookie `httpOnly`. Le serveur est simplement interrogé :
      // c'est lui qui décide si une session est encore ouverte.
      try {
        this._user.set(toUser(await this.api.me()));
      } catch {
        // Aucune session ouverte : l'écran de connexion est proposé.
        this._user.set(null);
      }
      this._restored.set(true);
      return this._user();
    }

    if (this.tokens.accessToken()) {
      try {
        this._user.set(toUser(await this.api.me()));
        this._restored.set(true);
        return this._user();
      } catch {
        // Le jeton d'accès n'est plus valable : on passe au renouvellement.
      }
    }

    try {
      const pair = await this.api.refresh(refreshToken);
      this.tokens.save(pair);
      this._user.set(toUser(await this.api.me()));
    } catch {
      this.tokens.clear();
      this._user.set(null);
    }
    this._restored.set(true);
    return this._user();
  }

  /**
   * Attend que la session soit connue.
   *
   * La restauration n'est tentée qu'une fois : tous les appelants obtiennent
   * le même verdict et la même identité. Le rôle du compte connecté n'est
   * donc jamais lu « dans le vide », au milieu d'un rechargement de page.
   */
  ready(): Promise<User | null> {
    this.restorePromise ??= this.restore();
    return this.restorePromise;
  }
}
