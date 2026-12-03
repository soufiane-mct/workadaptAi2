import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

/**
 * Réserve les pages publiques (connexion, inscription) aux visiteurs.
 *
 * Un utilisateur déjà connecté ne doit pas pouvoir créer un second compte
 * par accident depuis la page d'inscription : sa session serait remplacée
 * sans qu'il l'ait explicitement demandé.
 *
 * En mode serveur, la session est restaurée avant la décision, afin qu'un
 * rechargement de page ne suffise pas à faire apparaître l'écran public.
 */
export const publicOnlyGuard: CanActivateFn = async () => {
  const auth = inject(AuthService);
  const router = inject(Router);

  await auth.ready();

  if (!auth.isAuthenticated()) {
    return true;
  }

  // Un compte en attente de validation n'a rien à faire sur l'écran de
  // connexion : il lui reste l'écran d'attente.
  if (auth.pending()) {
    return router.createUrlTree(['/compte-en-attente']);
  }

  return router.createUrlTree(['/app/tableau-de-bord']);
};
