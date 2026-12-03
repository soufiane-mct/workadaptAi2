import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

/**
 * Réserve l'écran d'attente aux comptes dont le rôle n'est pas encore validé.
 *
 * Un compte déjà validé n'a rien à attendre ici : il est renvoyé vers son
 * espace. Un visiteur non connecté est renvoyé vers la connexion.
 */
export const pendingAccountGuard: CanActivateFn = async () => {
  const auth = inject(AuthService);
  const router = inject(Router);

  await auth.ready();

  if (!auth.isAuthenticated()) {
    return router.createUrlTree(['/connexion']);
  }

  if (auth.pending()) {
    return true;
  }

  return router.createUrlTree(['/app/tableau-de-bord']);
};
