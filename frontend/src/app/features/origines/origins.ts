import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { apiErrorMessage } from '../../core/api/api.contract';
import { AuthService } from '../../core/auth/auth.service';
import { ServerApi, ServerOrigineContenu } from '../../core/server/server.contract';

/**
 * « Comment sont produits vos résultats ».
 *
 * La page ne **compose** rien : elle demande au serveur la provenance de
 * chaque contenu et la restitue telle quelle. C'est le serveur qui décide
 * de l'origine, qui lit le modèle réellement utilisé dans la base, et qui
 * écrit la date.
 *
 * Le message central est simple : un contenu écrit par les règles du
 * serveur est **dit** comme tel, et un contenu composé par un modèle porte
 * le nom du modèle, sa date et sa version. Rien n'est présenté comme
 * généré par une IA quand il ne l'a pas été.
 */
@Component({
  selector: 'wa-origines-page',
  imports: [DatePipe],
  styleUrls: ['../pages.scss', './origins.scss'],
  templateUrl: './origines.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class OriginsPage {
  private readonly auth = inject(AuthService);
  /** Absent en démonstration : aucune provenance réelle n’y est branchée. */
  private readonly api = inject(ServerApi, { optional: true });

  readonly serverMode = this.auth.serverMode;

  /** Contenus du parcours, avec leur provenance. */
  readonly contenus = signal<ServerOrigineContenu[]>([]);
  /** Résumé de la répartition, calculé par le serveur. */
  readonly resume = signal<{ total: number; produits_par_un_modele: number } | null>(null);
  readonly busy = signal(false);
  readonly error = signal('');

  /** Contenus produits par un modèle. */
  readonly produits = computed(() => this.contenus().filter((c) => c.origin === 'AGENT'));
  /** Contenus écrits par les règles du serveur. */
  readonly deterministes = computed(() =>
    this.contenus().filter((c) => c.origin !== 'AGENT'),
  );

  constructor() {
    void this.load();
  }

  /** Charge la provenance depuis le serveur. */
  async load(): Promise<void> {
    if (!this.api) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      const reponse = await this.api.origins();
      this.contenus.set(reponse.contenus ?? []);
      this.resume.set(reponse.resume ?? null);
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  /** Libellé du type de contenu. */
  typeLabel(type: string): string {
    switch (type) {
      case 'PARCOURS':
        return 'Parcours de formation';
      case 'EPREUVE':
        return 'Épreuve';
      case 'ECART':
        return 'Explication d’écart';
      default:
        return 'Contenu';
    }
  }

  /** Classe CSS du badge d'origine. */
  originClass(origin: string): string {
    return origin === 'AGENT' ? 'wa-chip wa-chip--agent' : 'wa-chip wa-chip--neutral';
  }
}
