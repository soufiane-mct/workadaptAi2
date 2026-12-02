import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

/**
 * Protège les pages de l'application.
 *
 * En mode serveur, la session est restaurée à partir du jeton de
 * rafraîchissement : la garde attend ce verdict avant de décider. Sans
 * cette attente, un utilisateur connecté serait renvoyé vers l'écran de
 * connexion au premier rechargement de page.
 */
export const authGuard: CanActivateFn = async (_route, state) => {
  const auth = inject(AuthService);
  const router = inject(Router);

  await auth.ready();

  if (auth.isAuthenticated()) {
    return true;
  }

  return router.createUrlTree(['/connexion'], {
    queryParams: { redirect: state.url },
  });
};
