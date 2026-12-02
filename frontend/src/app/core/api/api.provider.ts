import { provideHttpClient } from '@angular/common/http';
import { EnvironmentProviders, makeEnvironmentProviders } from '@angular/core';
import { environment } from '../../../environments/environment';
import { WorkAdaptApi } from './api.contract';
import { DemoWorkAdaptApi } from './demo.api';
import { HttpWorkAdaptApi } from './http.api';
import { HttpServerApi } from '../server/http-server.api';
import { ServerApi } from '../server/server.contract';
import { ServerDataService } from '../server/server-data.service';
import { ServerSessionService } from '../server/server-session.service';
import { ServerTokenStore } from '../server/server-token.store';

/**
 * Branche les ports API sur les adaptateurs choisis par l'environnement.
 *
 * Les écrans et les tests consomment `WorkAdaptApi` sans savoir si les
 * données viennent du navigateur ou d'un serveur. Le client HTTP n'est
 * fourni qu'en mode serveur : la démonstration garde un bundle léger et ses
 * tests n'ont besoin d'aucun fournisseur réseau.
 *
 * En mode serveur, la pile complète est fournie : le port `ServerApi`, la
 * session (compte connecté, jetons) et l'état des données. En mode
 * démonstration, cette pile **n'existe pas** : aucun chemin de code ne peut
 * donc appeler le serveur par accident.
 */
export function provideWorkAdaptApi(): EnvironmentProviders {
  const serveur = environment.apiMode === 'server';
  return makeEnvironmentProviders([
    ...(serveur
      ? [
          provideHttpClient(),
          { provide: ServerApi, useClass: HttpServerApi },
          { provide: ServerTokenStore, useClass: ServerTokenStore },
          { provide: ServerSessionService, useClass: ServerSessionService },
          { provide: ServerDataService, useClass: ServerDataService },
        ]
      : []),
    {
      provide: WorkAdaptApi,
      useClass: serveur ? HttpWorkAdaptApi : DemoWorkAdaptApi,
    },
  ]);
}
