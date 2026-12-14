"""Fournisseur Groq : le seul fournisseur LLM du V1.

Ce module encapsule tout ce qui est spécifique à Groq :

- l'API compatible OpenAI (`/chat/completions`), avec sortie structurée
  en `strict: true` ;
- la gestion du quota (429), avec respect du `Retry-After` et lecture des
  en-têtes `x-ratelimit-*` ;
- les reprises bornées sur erreur réseau ou 5xx ;
- le circuit breaker, qui cesse d'appeler un fournisseur en panne ;
- le repli automatique vers un autre modèle de la table de configuration.

Aucune donnée personnelle ne transite par les journaux : le journal d'un
appel contient l'identifiant du modèle, les compteurs de tokens, la
latence, le statut et les empreintes SHA-256 — jamais le contenu envoyé,
jamais la clé d'API.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.services.llm.base import (
    CircuitOuvert,
    ErreurLLM,
    ModeleIndisponible,
    QuotaDepasse,
    ReponseLLM,
    RequeteLLM,
    SortieInvalide,
)
from app.services.llm.catalogue import catalogue, cout_de

#: Journal d'agent : traces techniques, **jamais** de contenu ni de secret.
journal = logging.getLogger("workadapt.llm")

#: En-têtes de quota lus sur chaque réponse.
EN_TETES_QUOTA = (
    "x-ratelimit-limit-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-requests",
    "x-ratelimit-reset-tokens",
    "retry-after",
)


class CircuitBreaker:
    """Coupe l'appel au fournisseur après une série d'échecs.

    Cinq échecs consécutifs ouvrent le circuit pendant une minute. Le
    but n'est pas la performance : c'est d'éviter de marteler un fournisseur
    en panne, et de laisser le temps au service de se rétablir.
    """

    def __init__(self, *, seuil: int = 5, duree_s: float = 60.0) -> None:
        self.seuil = seuil
        self.duree_s = duree_s
        self._echecs = 0
        self._ouvert_jusqu_a = 0.0

    @property
    def ouvert(self) -> bool:
        """Vrai si le circuit est ouvert."""
        return time.monotonic() < self._ouvert_jusqu_a

    def enregistrer_succes(self) -> None:
        """Un appel réussi referme le circuit."""
        self._echecs = 0
        self._ouvert_jusqu_a = 0.0

    def enregistrer_echec(self) -> None:
        """Un échec compte ; au seuil, le circuit s'ouvre."""
        self._echecs += 1
        if self._echecs >= self.seuil:
            self._ouvert_jusqu_a = time.monotonic() + self.duree_s
            journal.warning(
                "circuit LLM ouvert après %d echecs consecutifs (duree %.0fs)",
                self._echecs,
                self.duree_s,
            )

    def temps_restant(self) -> float:
        """Secondes restantes avant réouverture, si le circuit est ouvert."""
        return max(0.0, self._ouvert_jusqu_a - time.monotonic())


@dataclass
class GroqFournisseur:
    """Client Groq.

    Le client HTTP est injectable : les tests doublent le transport et ne
    touchent jamais le réseau.
    """

    client: httpx.Client
    cle_api: str = ""
    base_url: str = "https://api.groq.com/openai/v1"
    timeout_s: float = 30.0
    max_retries: int = 2
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)
    #: Temporisation injectable, pour que les tests n'attendent jamais.
    temporisation: Any = time.sleep

    # -- Construction ---------------------------------------------------

    @classmethod
    def depuis_configuration(cls, client: httpx.Client | None = None) -> GroqFournisseur:
        """Fournisseur construit depuis la configuration du serveur."""
        return cls(
            client=client
            or httpx.Client(
                timeout=settings.llm_timeout_s,
                headers={"Content-Type": "application/json"},
            ),
            cle_api=settings.groq_api_key.strip(),
            base_url=settings.llm_base_url.rstrip("/"),
            timeout_s=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,
            breaker=CircuitBreaker(
                seuil=settings.llm_breaker_failures,
                duree_s=settings.llm_breaker_open_s,
            ),
        )

    # -- Contrat fournisseur --------------------------------------------

    def configure(self) -> bool:
        """Vrai si le fournisseur est utilisable."""
        return bool(self.cle_api)

    def modeles_disponibles(self) -> list[str]:
        """Modèles acceptés, d'après la table de configuration.

        Cette méthode ne fait **pas** d'appel réseau : elle répond à la
        question « quels modèles le produit est-il prêt à utiliser ». La
        vérification réelle se fait par le *smoke test* déclenché au
        démarrage, qui journalise le catalogue observé.
        """
        return catalogue().identifiants()

    def smoke_test(self) -> dict[str, Any]:
        """Vérifie, sur le réseau, quels modèles le compte accepte.

        Le résultat ne contient **aucun** secret : uniquement la liste des
        identifiants observés et le statut de l'appel.
        """
        if not self.configure():
            return {"configure": False, "modeles": [], "statut": 401}
        reponse = self.client.get(
            f"{self.base_url}/models",
            headers=self._entetes(),
            timeout=self.timeout_s,
        )
        if reponse.status_code != 200:
            return {
                "configure": True,
                "modeles": [],
                "statut": reponse.status_code,
            }
        donnees = reponse.json().get("data", [])
        observes = sorted(str(modele.get("id")) for modele in donnees if isinstance(modele, dict))
        return {"configure": True, "modeles": observes, "statut": 200}

    # -- Appel -----------------------------------------------------------

    def completer(self, requete: RequeteLLM) -> ReponseLLM:
        """Exécute un appel et renvoie une réponse validée.

        Le repli de modèle est géré ici : si le modèle demandé n'est plus
        accessible, l'appel est tenté avec le modèle suivant de la table
        de configuration, et la trace conserve le modèle **réellement**
        utilisé.
        """
        # Garde-fou « fail-closed » : tant que la rétention zéro (ZDR) du
        # compte Groq n'est pas **prouvée**, aucune donnée réelle de
        # collaborateur ne sort du serveur. Le refus est appliqué ici, dans
        # le fournisseur lui-même — avant toute requête réseau — pour qu'aucun
        # autre chemin d'appel ne puisse l contourner.
        #
        # Le drapeau `llm_allow_real_data` n'est pas une simple déclaration
        # affichée dans la sonde de santé : il est **exécuté**.
        if requete.donnees_reelles and not settings.llm_allow_real_data:
            raise ErreurLLM(
                "Le transfert de données réelles vers le fournisseur IA est "
                "bloqué : la rétention zéro (ZDR) du compte n'est pas prouvée.",
                code="DONNEES_REELLES_BLOQUEES",
            )
        if not self.configure():
            raise ErreurLLM(
                "Aucun fournisseur LLM n'est configuré : génération indisponible.",
                code="FOURNISSEUR_NON_CONFIGURE",
            )
        if self.breaker.ouvert:
            raise CircuitOuvert(
                "Le fournisseur LLM est momentanément indisponible "
                f"(circuit ouvert, {self.breaker.temps_restant():.0f}s restantes)."
            )

        chaines = catalogue().chaines_de_repli(requete.modele)
        derniere_erreur: ErreurLLM | None = None
        for identifiant in chaines:
            try:
                return self._appeler(requete, identifiant)
            except ModeleIndisponible as erreur:
                derniere_erreur = erreur
                journal.warning("modele LLM indisponible, repli tente : %s", identifiant)
                continue
        raise derniere_erreur or ErreurLLM("Aucun modele LLM disponible.")

    def _appeler(self, requete: RequeteLLM, identifiant: str) -> ReponseLLM:
        """Un appel, avec reprises bornées."""
        self._verifier_taille(requete)
        charge = self._charge(requete, identifiant)
        tentatives = 0
        while True:
            tentatives += 1
            try:
                reponse = self.client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._entetes(),
                    json=charge,
                    timeout=self.timeout_s,
                )
            except httpx.TimeoutException as erreur:
                self.breaker.enregistrer_echec()
                if tentatives > self.max_retries:
                    raise ErreurLLM(
                        f"Le fournisseur LLM n'a pas repondu dans le delai impose "
                        f"({self.timeout_s:.0f}s).",
                        code="DELAI_DEPASSE",
                    ) from erreur
                self._attendre(tentatives)
                continue
            except httpx.HTTPError as erreur:
                self.breaker.enregistrer_echec()
                if tentatives > self.max_retries:
                    raise ErreurLLM(
                        "Le fournisseur LLM est injoignable.",
                        code="RESEAU_INDISPONIBLE",
                    ) from erreur
                self._attendre(tentatives)
                continue

            if reponse.status_code == 200:
                self.breaker.enregistrer_succes()
                return self._lire(reponse, requete, identifiant)

            if reponse.status_code == 429:
                # Le quota n'est pas une panne : on ne boucle pas, on
                # signale l'attente. Le job repart plus tard, au délai
                # demandé par le fournisseur (`retry-after`), et non au
                # lendemain : le palier gratuit de Groq plafonne à
                # 8 000 tokens **par minute**.
                self.breaker.enregistrer_echec()
                delai = self._delai_retry_after(reponse)
                journal.warning("quota LLM atteint (429), tentative a nouveau dans %.1fs", delai)
                raise QuotaDepasse(
                    "Le quota de generations IA du fournisseur est atteint ; "
                    f"une nouvelle tentative est possible dans {delai:.0f}s.",
                    delai_s=delai,
                )

            if reponse.status_code in (404, 403):
                self.breaker.enregistrer_echec()
                raise ModeleIndisponible(
                    f"Le modele LLM « {identifiant} » n'est pas accessible sur ce compte."
                )

            if reponse.status_code == 413 and self._est_quota_tokens(reponse):
                # Le compte a atteint son plafond de tokens **par minute** :
                # la requête est bonne, c'est le débit qui est épuisé. Le
                # travail n'est pas perdu : il repart au tour suivant, une
                # fois la minute reconstituée.
                self.breaker.enregistrer_echec()
                delai = self._delai_retry_after(reponse)
                journal.warning(
                    "quota de tokens par minute atteint (%s), reprise dans %.0fs",
                    identifiant,
                    delai,
                )
                raise QuotaDepasse(
                    "Le quota de tokens par minute du fournisseur est atteint ; "
                    f"une nouvelle tentative est possible dans {delai:.0f}s.",
                    delai_s=delai,
                )

            if reponse.status_code >= 500:
                self.breaker.enregistrer_echec()
                if tentatives > self.max_retries:
                    raise ErreurLLM(
                        f"Le fournisseur LLM a repondu en erreur ({reponse.status_code}).",
                        code="ERREUR_FOURNISSEUR",
                    )
                self._attendre(tentatives)
                continue

            if reponse.status_code == 400 and self._est_sortie_invalide(reponse):
                # La **requête** est bonne : c'est la **génération** qui
                # n'a pas produit un document conforme au schéma. Le
                # fournisseur le dit lui-même (« Please adjust your
                # prompt ») : rejouer le même lot avec la même consigne
                # produit une autre génération, souvent conforme. Le
                # travail n'est donc pas perdu.
                if tentatives > self.max_retries:
                    raise ErreurLLM(
                        "Le fournisseur LLM n'a pas produit de document conforme "
                        "au schéma demandé.",
                        code="REQUETE_REFUSEE",
                    )
                journal.warning(
                    "sortie du fournisseur non conforme au schema, nouvelle "
                    "tentative (%d/%d)",
                    tentatives,
                    self.max_retries,
                )
                self._attendre(tentatives)
                continue

            # 4xx autre que 429 : la requête est mauvaise, rejouer ne
            # servirait à rien.
            self.breaker.enregistrer_echec()
            motif = self._motif_refus(reponse)
            raise ErreurLLM(
                f"Le fournisseur LLM a refuse la requete ({reponse.status_code})"
                + (f" : {motif}" if motif else "."),
                code="REQUETE_REFUSEE",
            )

    def _charge(self, requete: RequeteLLM, identifiant: str) -> dict[str, Any]:
        """Charge utile de l'appel, au format OpenAI."""
        charge: dict[str, Any] = {
            "model": identifiant,
            "messages": requete.messages,
            "temperature": requete.temperature,
            "max_tokens": requete.max_tokens,
        }
        if requete.seed is not None:
            charge["seed"] = requete.seed
        effort = settings.llm_reasoning_effort_table.get(identifiant)
        if effort:
            # Les modèles de raisonnement consomment le budget de tokens
            # **avant** de répondre : sans réglage, un lot structuré peut
            # être entièrement consommé par le raisonnement, et la réponse
            # arrive tronquée — ou pas du tout. Le paramètre n'est envoyé
            # qu'aux modèles qui le déclarent dans la table de
            # configuration.
            charge["reasoning_effort"] = effort
        if requete.schema is not None:
            charge["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": requete.nom_schema,
                    "strict": True,
                    "schema": requete.schema,
                },
            }
        return charge

    # -- Taille de la requête ------------------------------------------------

    @staticmethod
    def _tokens_estimes(requete: RequeteLLM) -> int:
        """Nombre de tokens **estimés** pour l'entrée de la requête.

        L'estimation est **prudente** : elle survole volontairement le
        nombre réel de tokens, pour que la vérification de taille refuse
        une requête *avant* le réseau, plutôt que de la laisser refusée
        par le fournisseur avec un message opaque.

        Le ratio retenu est de trois caractères par token : le français
        technique et le JSON en produisent un peu plus que la moyenne
        anglaise. Un surplus de tokens ne coûte qu'un appel refusé de
        plus ; un déficit ferait échouer la génération.
        """
        total = 0
        for message in requete.messages:
            total += len(str(message.get("content") or ""))
        if requete.schema is not None:
            total += len(json.dumps(requete.schema, ensure_ascii=False))
        return int(total / 3.0) + 64

    def _verifier_taille(self, requete: RequeteLLM) -> None:
        """Refuse une requête qui ne peut pas passer le plafond du compte.

        Le palier gratuit compte **les tokens d'entrée et les tokens de
        sortie demandés** dans le plafond de tokens par minute : une
        requête qui demande trop de tokens de sortie est refusée par le
        fournisseur, avec un message que le collaborateur ne verrait
        jamais.

        Le serveur le refuse **avant** l'appel, avec un code explicite :
        c'est à l'agent de réduire son lot, pas au fournisseur de décider.
        """
        plafond = int(settings.llm_minute_token_budget)
        estimes = self._tokens_estimes(requete)
        if estimes + int(requete.max_tokens) <= plafond:
            return
        raise ErreurLLM(
            "La requête dépasse le plafond de tokens par minute du compte : "
            f"environ {estimes} tokens d'entrée et {requete.max_tokens} "
            f"tokens de sortie demandés, pour un plafond de {plafond}. "
            "Le lot de travail est trop grand : il doit être réduit.",
            code="DEMANDE_TROP_LARGE",
        )

    def _entetes(self) -> dict[str, str]:
        """En-têtes de la requête, clé comprise.

        La clé ne doit jamais être journalisée : elle ne l'est pas, et
        aucune trace de cette méthode ne contient d'en-tête.
        """
        return {
            "Authorization": f"Bearer {self.cle_api}",
            "Content-Type": "application/json",
        }

    def _lire(
        self,
        reponse: httpx.Response,
        requete: RequeteLLM,
        identifiant: str,
    ) -> ReponseLLM:
        """Lit une réponse 200 : contenu, tokens, coût, latence."""
        quotas = {nom: reponse.headers[nom] for nom in EN_TETES_QUOTA if nom in reponse.headers}
        try:
            corps = reponse.json()
        except json.JSONDecodeError as erreur:
            raise SortieInvalide(
                "La reponse du fournisseur LLM n'est pas du JSON valide."
            ) from erreur

        choix = corps.get("choices") or []
        if not choix:
            raise SortieInvalide("La reponse du fournisseur LLM ne contient aucun choix.")
        message = choix[0].get("message") or {}
        contenu = message.get("content")
        if not isinstance(contenu, str) or not contenu.strip():
            raise SortieInvalide("La reponse du fournisseur LLM est vide.")

        usage = corps.get("usage") or {}
        tokens_entree = int(usage.get("prompt_tokens") or 0)
        tokens_sortie = int(usage.get("completion_tokens") or 0)

        modele_effectif = str(corps.get("model") or identifiant)
        cout = cout_de(modele_effectif, tokens_entree, tokens_sortie)

        return ReponseLLM(
            contenu=contenu,
            modele=modele_effectif,
            tokens_entree=tokens_entree,
            tokens_sortie=tokens_sortie,
            latence_ms=int(usage.get("total_time", 0.0) * 1000),
            cout_usd=cout,
            finish_reason=str(choix[0].get("finish_reason") or "stop"),
            quotas=quotas,
        )

    def _delai_retry_after(self, reponse: httpx.Response) -> float:
        """Délai d'attente demandé par le fournisseur, en secondes."""
        brut = reponse.headers.get("retry-after")
        if brut:
            try:
                return max(0.0, float(brut))
            except ValueError:
                pass
        # Repli : un délai fixe et borné. On ne boucle pas indéfiniment
        # sur un quota épuisé.
        return 60.0

    @staticmethod
    def _est_sortie_invalide(reponse: httpx.Response) -> bool:
        """Vrai si le refus 400 porte sur la **sortie**, pas la requête.

        Groq répond `400` avec le code `json_validate_failed` quand la
        génération n'a pas produit un document conforme au schéma
        demandé. La requête est alors parfaitement acceptable : c'est la
        réponse qui ne l'est pas. Rejouer le même lot est donc utile — un
        400 dû à une requête malformée, lui, échouera encore.
        """
        try:
            corps = reponse.json()
        except ValueError:
            return False
        if not isinstance(corps, dict):
            return False
        erreur = corps.get("error")
        if not isinstance(erreur, dict):
            return False
        code = str(erreur.get("code") or "").strip().lower()
        if code in ("json_validate_failed", "failed_generation"):
            return True
        message = str(erreur.get("message") or "").strip().lower()
        return "validate json" in message or "failed to validate" in message

    @staticmethod
    def _motif_refus(reponse: httpx.Response) -> str:
        """Motif **technique** du refus, sans le contenu produit.

        Le fournisseur explique *pourquoi* il refuse : un type de
        validation, un code d'erreur, un paramètre en cause. Ces
        informations sont techniques et ne disent rien du contenu
        rédigé : elles peuvent donc être journalisées, contrairement à la
        production elle-même, qui n'est jamais recopiée.
        """
        try:
            corps = reponse.json()
        except ValueError:
            return ""
        if not isinstance(corps, dict):
            return ""
        erreur = corps.get("error")
        if not isinstance(erreur, dict):
            return ""
        morceaux = [
            str(erreur.get("type") or "").strip(),
            str(erreur.get("code") or "").strip(),
        ]
        morceaux = [morceau for morceau in morceaux if morceau]
        return " / ".join(morceaux)[:200]

    @staticmethod
    def _est_quota_tokens(reponse: httpx.Response) -> bool:
        """Vrai si le refus 413 porte sur le **débit de tokens**.

        Groq répond `413` quand la requête dépasse le plafond de tokens
        par minute du compte. Le corps de la réponse le dit : c'est ce qui
        distingue un quota épuisé — la requête est bonne, elle attendra —
        d'une requête mal formée — qui ne repassera jamais.
        """
        try:
            corps = reponse.json()
        except ValueError:
            return False
        if not isinstance(corps, dict):
            return False
        erreur = corps.get("error")
        if not isinstance(erreur, dict):
            return False
        if str(erreur.get("type") or "").strip().lower() == "tokens":
            return True
        code = str(erreur.get("code") or "").strip().lower()
        return "token" in code

    def _attendre(self, tentative: int) -> None:
        """Attente exponentielle bornée entre deux tentatives."""
        delai = min(30.0, 2.0**tentative)
        self.temporisation(delai)
