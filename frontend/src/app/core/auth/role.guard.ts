import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { Role } from '../models';
import { AuthService } from './auth.service';

/**
 * Espace d'accueil de chaque rôle.
 *
 * La redirection suit le rôle connecté : le collaborateur et l'encadrant
 * rejoignent leur tableau de bord, les ressources humaines leur pilotage,
 * l'administrateur son espace système.
 */
export const ACCUEIL_PAR_ROLE: Record<Role, string> = {
  EMPLOYEE: '/app/tableau-de-bord',
  MANAGER: '/app/tableau-de-bord',
  RH: '/app/rh',
  ADMIN: '/app/admin',
};

/** Espace d'accueil du rôle connecté, avec repli sur le tableau de bord. */
export function accueilDeRole(role: Role | null): string {
  return role ? ACCUEIL_PAR_ROLE[role] : '/app/tableau-de-bord';
}

/** Restreint une route à une liste de rôles (RBAC côté interface). */
export const roleGuard =
  (allowed: Role[]): CanActivateFn =>
  () => {
    const auth = inject(AuthService);
    const router = inject(Router);

    if (!auth.isAuthenticated()) {
      return router.createUrlTree(['/connexion']);
    }

    // Un rôle en attente de validation n'ouvre aucun espace métier : c'est
    // le serveur qui le refuse, l'interface l'annonce.
    if (auth.pending()) {
      return router.createUrlTree(['/compte-en-attente']);
    }

    if (auth.hasRole(...allowed)) {
      return true;
    }

    return router.createUrlTree(['/app/acces-refuse']);
  };

/**
 * Conduit chaque rôle vers son propre espace.
 *
 * Le tableau de bord est le point d'entrée du collaborateur et de
 * l'encadrant. Les ressources humaines et l'administrateur ont leur propre
 * espace : les y conduire ici les laisserait sur une adresse morte, ou sur un
 * écran qui n'est pas le leur.
 */
export const roleHomeGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);

  if (!auth.isAuthenticated()) {
    return router.createUrlTree(['/connexion']);
  }

  if (auth.pending()) {
    return router.createUrlTree(['/compte-en-attente']);
  }

  const accueil = accueilDeRole(auth.role());
  if (accueil !== '/app/tableau-de-bord') {
    return router.parseUrl(accueil);
  }

  return true;
};
