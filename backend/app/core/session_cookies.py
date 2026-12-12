"""Session par cookie `httpOnly`.

En mode `cookie`, la session ne vit pas dans le navigateur : le serveur pose
un cookie `httpOnly`, que le JavaScript de la page **ne peut pas lire**. Un
script tiers ne peut donc pas voler la session, et un rechargement de page
ne perd pas la connexion.

Deux cookies sont posés :

- `wa_access` — le jeton d'accès, court (quinze minutes par défaut). Il est
  envoyé automatiquement par le navigateur à chaque appel.
- `wa_refresh` — le jeton de rafraîchissement, long. Il n'est échangé que
  contre un nouveau jeton d'accès, et l'ancien est révoqué au passage.

Les deux cookies sont `SameSite=Strict` : ils ne partent pas lors d'une
navigation venue d'un autre site. En production, ils sont `Secure` : ils ne
circulent qu'en HTTPS.
"""

from __future__ import annotations

from fastapi import Request, Response

from app.core.config import settings

#: Cookie du jeton d'accès.
COOKIE_ACCES = "wa_access"

#: Cookie du jeton de rafraîchissement.
COOKIE_REFRESH = "wa_refresh"


def cookies_actifs() -> bool:
    """La session repose-t-elle sur des cookies `httpOnly` ?"""
    return settings.auth_mode == "cookie"


def poser_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Pose les deux cookies de session.

    Les jetons ne sont **jamais** renvoyés dans le corps de la réponse en
    mode `cookie` : c'est le cookie `httpOnly` qui les porte.
    """
    response.set_cookie(
        COOKIE_ACCES,
        access_token,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        samesite="strict",
        secure=settings.app_env == "production",
        path="/",
    )
    response.set_cookie(
        COOKIE_REFRESH,
        refresh_token,
        max_age=settings.refresh_token_days * 24 * 3600,
        httponly=True,
        samesite="strict",
        secure=settings.app_env == "production",
        path="/",
    )


def effacer_cookies(response: Response) -> None:
    """Efface les cookies de session du navigateur."""
    response.delete_cookie(COOKIE_ACCES, path="/")
    response.delete_cookie(COOKIE_REFRESH, path="/")


def lire_cookie_acces(request: Request) -> str | None:
    """Jeton d'accès présenté par le cookie, s'il y en a un."""
    valeur = request.cookies.get(COOKIE_ACCES)
    return valeur.strip() if valeur and valeur.strip() else None


def lire_cookie_refresh(request: Request) -> str | None:
    """Jeton de rafraîchissement présenté par le cookie, s'il y en a un."""
    valeur = request.cookies.get(COOKIE_REFRESH)
    return valeur.strip() if valeur and valeur.strip() else None
