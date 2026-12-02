import { Injectable, signal } from '@angular/core';
import { ServerTokenPair } from './server.contract';

const STORAGE_KEY = 'workadapt.server.tokens';

interface StoredTokens {
  accessToken: string;
  refreshToken: string;
}

/**
 * Conservation des jetons de session serveur.
 *
 * Le jeton d'accès est court-lived et le jeton de rafraîchissement est
 * opaque : tous deux sont remplacés à chaque rotation. Les jetons vivent
 * dans le navigateur, jamais dans les écrans : aucun composant ne les lit.
 *
 * Ce service n'est **pas** fourni à la racine : il n'existe qu'en mode
 * serveur, où la pile réseau est branchée.
 */
@Injectable()
export class ServerTokenStore {
  private readonly _accessToken = signal<string | null>(null);
  private readonly _refreshToken = signal<string | null>(null);

  readonly accessToken = this._accessToken.asReadonly();
  readonly refreshToken = this._refreshToken.asReadonly();
  readonly hasSession = () => this._refreshToken() !== null;

  constructor() {
    this.restore();
  }

  /** Mémorise un couple de jetons et le conserve pour la session suivante. */
  save(pair: ServerTokenPair): void {
    this._accessToken.set(pair.access_token);
    this._refreshToken.set(pair.refresh_token);
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ accessToken: pair.access_token, refreshToken: pair.refresh_token }),
      );
    } catch {
      // Un stockage indisponible n'empêche pas la session en cours.
    }
  }

  /** Remplace le jeton d'accès après une rotation. */
  setAccessToken(token: string): void {
    this._accessToken.set(token);
    this.persist();
  }

  /** Ferme la session : les jetons sont oubliés, ici et dans le stockage. */
  clear(): void {
    this._accessToken.set(null);
    this._refreshToken.set(null);
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Rien à faire : le stockage est déjà vide de ce point de vue.
    }
  }

  private persist(): void {
    const refreshToken = this._refreshToken();
    const accessToken = this._accessToken();
    if (!refreshToken || !accessToken) {
      return;
    }
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ accessToken, refreshToken }));
    } catch {
      // La session reste valable en mémoire.
    }
  }

  private restore(): void {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        return;
      }
      const parsed = JSON.parse(raw) as Partial<StoredTokens>;
      if (typeof parsed.accessToken === 'string' && typeof parsed.refreshToken === 'string') {
        this._accessToken.set(parsed.accessToken);
        this._refreshToken.set(parsed.refreshToken);
      }
    } catch {
      this.clear();
    }
  }
}
