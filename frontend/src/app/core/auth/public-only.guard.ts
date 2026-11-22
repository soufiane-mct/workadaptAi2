import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

/**
 * Réserve les pages publiques (connexion, inscription) aux visiteurs.
 *
 * Un utilisateur déjà connecté ne doit pas pouvoir créer un second compte
 * par accident depuis la page d'inscription : sa session serait remplacée
 * sans qu'il l'ait explicitement demandé.
 */
export const publicOnlyGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);

  if (!auth.isAuthenticated()) {
    return true;
  }

  return router.createUrlTree(['/app/tableau-de-bord']);
};
