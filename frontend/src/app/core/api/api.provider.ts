import { provideHttpClient } from '@angular/common/http';
import { EnvironmentProviders, makeEnvironmentProviders } from '@angular/core';
import { environment } from '../../../environments/environment';
import { WorkAdaptApi } from './api.contract';
import { DemoWorkAdaptApi } from './demo.api';
import { HttpWorkAdaptApi } from './http.api';

/**
 * Branche le port API sur l'adaptateur choisi par l'environnement.
 *
 * Les écrans et les tests consomment `WorkAdaptApi` sans savoir si les
 * données viennent du navigateur ou d'un serveur. Le client HTTP n'est
 * fourni qu'en mode serveur : la démonstration garde un bundle léger et ses
 * tests n'ont besoin d'aucun fournisseur réseau.
 */
export function provideWorkAdaptApi(): EnvironmentProviders {
  return makeEnvironmentProviders([
    ...(environment.apiMode === 'server' ? [provideHttpClient()] : []),
    {
      provide: WorkAdaptApi,
      useFactory: (): WorkAdaptApi =>
        environment.apiMode === 'server' ? new HttpWorkAdaptApi() : new DemoWorkAdaptApi(),
    },
  ]);
}
