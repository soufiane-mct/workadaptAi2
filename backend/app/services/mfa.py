"""Double facteur : secret TOTP, chiffrement et vérification.

Un mot de passe se prête, se devine, se réutilise. Pour les rôles qui
décident — administrateur, ressources humaines — il ne suffit pas. Ce
module met en place le second facteur : un code à six chiffres, calculé
par l'application d'authentification du téléphone, renouvelé toutes les
trente secondes (RFC 6238).

Trois décisions structurantes :

1. **Le secret est chiffré au repos.** Il est stocké chiffré, avec une clé
   dérivée du secret de signature du serveur. La clé de chiffrement peut
   être fournie explicitement (`MFA_ENCRYPTION_KEY`) : c'est la solution
   recommandée, parce qu'elle survit à une rotation du secret JWT. Sans
   elle, la clé est dérivée — et une rotation du secret JWT invalide
   alors les enrollements, qui doivent être refaits.

2. **Le code n'est jamais vérifié deux fois.** Une fenêtre d'une période
   est tolérée de part et d'autre : l'horloge d'un téléphone n'est jamais
   parfaitement synchronisée. Un code déjà utilisé est rejeté : le
   rejouer ne doit pas être possible.

3. **Rien n'est journalisé en clair.** Ni le secret, ni le code. Le
   journal d'audit dit *ce qui* s'est passé, jamais *avec quoi*.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

import pyotp
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.models.enums import Role

#: Longueur du secret TOTP, en octets. La recommandation de la RFC 4226
#: est de 160 bits : c'est cette longueur qui est retenue.
LONGUEUR_SECRET = 20

#: Étiquette de dérivation de la clé de chiffrement. Elle sépare
#: nettement la clé de chiffrement du secret de signature.
ETIQUETTE_DERIVATION = b"workadapt-mfa-chiffrement-v1"

#: Nombre de périodes acceptées de part et d'autre de la période courante.
#:
#: Un téléphone peut être en avance ou en retard de quelques secondes :
#: une fenêtre d'une période de chaque côté évite les refus injustes. Le
#: code reste à usage unique.
FENETRE_TOLERANCE = 1


class CodeInvalide(Exception):
    """Le code présenté ne correspond pas au secret du compte."""


def _cle_de_chiffrement() -> bytes:
    """Clé de chiffrement du secret TOTP.

    Si une clé est fournie, elle est utilisée telle quelle : elle doit
    alors être une clé Fernet valide. Sinon, la clé est dérivée du secret
    de signature par HMAC-SHA256 — la dérivation est **déterministe** et
    **séparée** du secret par une étiquette.
    """
    configuree = settings.mfa_encryption_key.strip()
    if configuree:
        return configuree.encode("utf-8")
    derivation = hmac.new(
        settings.jwt_secret.encode("utf-8"), ETIQUETTE_DERIVATION, hashlib.sha256
    ).digest()
    return base64.urlsafe_b64encode(derivation)


def role_exige(role: Role) -> bool:
    """Le second facteur est-il exigé pour ce rôle ?

    La liste vient de la **configuration** (`MFA_REQUIRED_ROLES`) : c'est
    une décision d'exploitation, lisible et auditable, jamais une
    hypothèse cachée dans le code. La garde de démarrage refuse, en
    production, une configuration qui ne couvre pas l'administrateur
    ni les ressources humaines.
    """
    return role.value in settings.mfa_required_role_list


def second_facteur_manquant(role: Role, actif: bool) -> bool:
    """Ce compte devrait-il avoir un second facteur, et n'en a pas ?

    C'est le cas d'un administrateur ou d'un responsable des ressources
    humaines dont le second facteur n'a pas été activé. Tant que c'est
    le cas, ses espaces métier lui sont refusés : la seule chose qu'il
    peut faire, c'est activer son second facteur.
    """
    return role_exige(role) and not actif


def generer_secret() -> str:
    """Nouveau secret TOTP, en base32 (le format attendu par les applications)."""
    return base64.b32encode(secrets.token_bytes(LONGUEUR_SECRET)).decode("ascii").rstrip("=")


def chiffrer(secret: str) -> str:
    """Chiffre un secret TOTP pour le stockage."""
    return Fernet(_cle_de_chiffrement()).encrypt(secret.encode("utf-8")).decode("utf-8")


def dechiffrer(chiffre: str) -> str:
    """Relit un secret TOTP chiffré.

    Une clé changée rend le secret illisible : l'appelant doit alors
    considérer que l'enrollement est à refaire, et non tenter de deviner.
    """
    try:
        return Fernet(_cle_de_chiffrement()).decrypt(chiffre.encode("utf-8")).decode("utf-8")
    except InvalidToken as error:
        raise CodeInvalide(
            "Le secret de double authentification n'est plus lisible : "
            "l'enrollement doit être refait."
        ) from error


def uri_de_configuration(secret: str, compte: str, *, organisme: str = "WorkAdapt") -> str:
    """Adresse `otpauth://` à flasher par l'application d'authentification.

    Elle contient le secret : c'est pourquoi elle n'est renvoyée qu'au
    moment de l'enrollement, et jamais journalisée.
    """
    return pyotp.TOTP(secret).provisioning_uri(name=compte, issuer_name=organisme)


def empreinte_code(code: str) -> str:
    """Empreinte d'un code, pour interdire son rejeu.

    L'empreinte est une empreinte SHA-256 du code : elle ne permet pas de
    retrouver le code, et elle suffit à savoir si le même code a déjà été
    accepté.
    """
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


def code_deja_utilise(empreinte_connue: str | None, code: str) -> bool:
    """Vrai si ce code a déjà été accepté pour ce compte."""
    if not empreinte_connue:
        return False
    return hmac.compare_digest(empreinte_connue, empreinte_code(code))


def verifier_code(secret: str, code: str, *, deja_utilise: bool = False) -> None:
    """Vérifie un code TOTP, ou lève `CodeInvalide`.

    Un code déjà utilisé est refusé : le rejouer ne doit pas être
    possible, même dans la fenêtre de tolérance.
    """
    chiffre = (code or "").strip().replace(" ", "")
    if deja_utilise:
        raise CodeInvalide("Ce code a déjà été utilisé. Utilisez le code suivant.")
    if not pyotp.TOTP(secret).verify(chiffre, valid_window=FENETRE_TOLERANCE):
        raise CodeInvalide("Le code est incorrect ou expiré.")
