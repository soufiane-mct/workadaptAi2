import { Injectable, signal } from '@angular/core';
import { environment } from '../../../environments/environment';
import { ServerTokenPair } from './server.contract';

const STORAGE_KEY = 'workadapt.server.tokens';

interface StoredTokens {
  accessToken: string;
  refreshToken: string;
}

/**
 * Conservation de la session serveur.
 *
 * Deux modes coexistent, et le **serveur** décide lequel s'applique :
 *
 * - `bearer` — le serveur renvoie les jetons dans la réponse. C'est le mode
 *   de développement : le navigateur les conserve en mémoire et, si
 *   `environment.persistSession` l'autorise, dans le stockage local pour
 *   survivre à un rechargement de page.
 * - `cookie` — le serveur pose un cookie `httpOnly` : le navigateur n'a
 *   **aucun** jeton, et n'en a jamais besoin. Rien n'est écrit dans le
 *   stockage local, et un script tiers ne peut pas lire la session.
 *
 * Dans les deux cas, aucun écran ne lit ce service : il appartient à la
 * couche réseau.
 *
 * Ce service n'est **pas** fourni à la racine : il n'existe qu'en mode
 * serveur, où la pile réseau est branchée.
 */
@Injectable()
export class ServerTokenStore {
  private readonly _accessToken = signal<string | null>(null);
  private readonly _refreshToken = signal<string | null>(null);
  private readonly _mode = signal<'bearer' | 'cookie'>('bearer');
  private readonly _sessionActive = signal(false);

  readonly accessToken = this._accessToken.asReadonly();
  readonly refreshToken = this._refreshToken.asReadonly();
  readonly mode = this._mode.asReadonly();
  readonly sessionActive = this._sessionActive.asReadonly();
  readonly hasSession = () => this._sessionActive();

  constructor() {
    this.restore();
  }

  /** Mémorise le couple de jetons, ou acte la session par cookie. */
  save(pair: ServerTokenPair): void {
    if (pair.mode === 'cookie') {
      // Le serveur a posé un cookie httpOnly : le navigateur ne détient
      // aucun jeton. Les éventuels jetons d'une session précédente sont
      // effacés, pour qu'aucun mode ne se superpose à l'autre.
      this._mode.set('cookie');
      this._accessToken.set(null);
      this._refreshToken.set(null);
      this._sessionActive.set(true);
      this.forget();
      return;
    }
    this._mode.set('bearer');
    this._accessToken.set(pair.access_token);
    this._refreshToken.set(pair.refresh_token);
    this._sessionActive.set(true);
    this.persist();
  }

  /** Remplace le jeton d'accès après une rotation. */
  setAccessToken(token: string): void {
    this._accessToken.set(token);
    this._sessionActive.set(true);
    this.persist();
  }

  /** Ferme la session : les jetons sont oubliés, ici et dans le stockage. */
  clear(): void {
    this._accessToken.set(null);
    this._refreshToken.set(null);
    this._sessionActive.set(false);
    this.forget();
  }

  /** La session repose-t-elle sur un cookie httpOnly ? */
  isCookieSession(): boolean {
    return this._mode() === 'cookie';
  }

  private persist(): void {
    if (!environment.persistSession || this._mode() !== 'bearer') {
      this.forget();
      return;
    }
    const refreshToken = this._refreshToken();
    const accessToken = this._accessToken();
    if (!refreshToken || !accessToken) {
      return;
    }
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ accessToken, refreshToken }),
      );
    } catch {
      // La session reste valable en mémoire.
    }
  }

  private forget(): void {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Rien à faire : le stockage est déjà vide de ce point de vue.
    }
  }

  private restore(): void {
    if (!environment.persistSession) {
      // Déploiement : le stockage local ne doit rien contenir. Une
      // éventuelle trace d'une session antérieure est effacée.
      this.forget();
      return;
    }
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        return;
      }
      const parsed = JSON.parse(raw) as Partial<StoredTokens>;
      if (typeof parsed.accessToken === 'string' && typeof parsed.refreshToken === 'string') {
        this._mode.set('bearer');
        this._accessToken.set(parsed.accessToken);
        this._refreshToken.set(parsed.refreshToken);
        this._sessionActive.set(true);
      }
    } catch {
      this.clear();
    }
  }
}
