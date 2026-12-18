"""Types énumérés du domaine, alignés sur les contrats du frontend.

Les valeurs sont stockées en texte (VARCHAR + contrainte CHECK) : les évolutions
de libellés restent de simples migrations, sans type PostgreSQL à recréer.
"""

from enum import StrEnum


class Role(StrEnum):
    EMPLOYEE = "EMPLOYEE"
    MANAGER = "MANAGER"
    RH = "RH"
    ADMIN = "ADMIN"


class RoleSource(StrEnum):
    """Origine du rôle détenu par un compte.

    Le serveur est l'autorité : le rôle n'est jamais lu dans le navigateur.
    `SELF` désigne une inscription autonome (démonstration locale), `DEMO` un
    compte provisionné par la plateforme et `ADMIN` un rôle validé par un
    administrateur.
    """

    SELF = "SELF"
    DEMO = "DEMO"
    ADMIN = "ADMIN"


class Domain(StrEnum):
    DEV = "DEV"
    DATA_AI = "DATA_AI"
    ECOMMERCE = "ECOMMERCE"
    AUDIT_QUALITY = "AUDIT_QUALITY"
    MARKETING = "MARKETING"
    RH = "RH"
    FINANCE = "FINANCE"
    DESIGN = "DESIGN"
    CUSTOMER_SERVICE = "CUSTOMER_SERVICE"
    ADMINISTRATION = "ADMINISTRATION"
    OTHER = "OTHER"


class SkillSource(StrEnum):
    """Origine du niveau affiché pour une compétence.

    `EXPOSITION` ne dit rien de la maîtrise : c'est le simple constat qu'un
    outil a été observé sur le poste. Le niveau associé reste un placeholder
    technique (`0`) et n'est jamais présenté comme un niveau évalué.
    """

    OBSERVED = "OBSERVED"
    DECLARED = "DECLARED"
    ASSESSED = "ASSESSED"
    CERTIFIED = "CERTIFIED"
    EXPOSITION = "EXPOSITION"


class SkillChangeCause(StrEnum):
    FORMATION = "FORMATION"
    EVALUATION = "EVALUATION"
    ACTIVITE_OBSERVEE = "ACTIVITE_OBSERVEE"
    VEILLE = "VEILLE"


class GapPriority(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class GapBasis(StrEnum):
    """Nature de l'écart : vérifié, ou simple exposition observée.

    Un écart `VERIFIED` repose sur une évaluation ou une formation : il
    chiffre un déficit réel. Un écart `EXPOSITION` ne dit que « un outil a été
    observé » : son déficit est nul par construction, et il ne compte jamais
    dans les besoins RH.
    """

    VERIFIED = "VERIFIED"
    EXPOSITION = "EXPOSITION"


class GapLifecycle(StrEnum):
    NOUVEAU = "NOUVEAU"
    EN_ATTENTE = "EN_ATTENTE"
    RECONNU = "RECONNU"
    EN_FORMATION = "EN_FORMATION"
    PARTIELLEMENT_RESOLU = "PARTIELLEMENT_RESOLU"
    RESOLU = "RESOLU"
    TOUJOURS_OUVERT = "TOUJOURS_OUVERT"
    # Écart suspendu : le collaborateur a retiré son consentement de collecte.
    # Les données ne sont pas supprimées, l'analyse est simplement arrêtée.
    SUSPENDU = "SUSPENDU"


class InferenceOrigin(StrEnum):
    """Origine de l'inférence affichée sur un écart.

    `DETERMINISTE` est l'inférence produite par les **règles du serveur** :
    c'est le filet de sécurité, toujours présent, et son texte le dit
    explicitement. `AGENT` est une inférence **rédigée** par l'agent
    « analyste », à partir des faits que le serveur lui a fournis, puis
    validée par le serveur.

    La valeur est décidée par le serveur : elle n'est jamais recopiée depuis
    la sortie du modèle.
    """

    #: Inférence calculée par les règles du serveur.
    DETERMINISTE = "DETERMINISTE"
    #: Inférence rédigée par l'agent, validée par le serveur.
    AGENT = "AGENT"


class CollectionSource(StrEnum):
    CV = "CV"
    INTERVIEW = "INTERVIEW"
    COLLECTOR = "COLLECTOR"
    CONNECTED_APP = "CONNECTED_APP"
    PAST_TRAINING = "PAST_TRAINING"
    TRAINING_COMPLETION = "TRAINING_COMPLETION"
    TRAINING_STEP = "TRAINING_STEP"
    EVALUATION_RESULT = "EVALUATION_RESULT"
    TECH_WATCH = "TECH_WATCH"


class CollectionEventType(StrEnum):
    APP_USAGE = "APP_USAGE"
    PROJECT_ACTIVITY = "PROJECT_ACTIVITY"
    CERTIFICATION = "CERTIFICATION"
    TRAINING_DONE = "TRAINING_DONE"
    STEP_VERIFICATION = "STEP_VERIFICATION"
    ASSESSMENT_DONE = "ASSESSMENT_DONE"
    TECH_SIGNAL = "TECH_SIGNAL"
    PROFILE_UPDATE = "PROFILE_UPDATE"


class CollectionRunKind(StrEnum):
    INITIAL = "INITIAL"
    DAILY = "DAILY"


class CollectionRunStatus(StrEnum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class DataSourceStatus(StrEnum):
    CONNECTED = "CONNECTED"
    PARTIAL = "PARTIAL"
    NOT_CONNECTED = "NOT_CONNECTED"


class AgentJobStatus(StrEnum):
    """État d'un travail d'agent dans la file.

    `PENDING` couvre deux cas très différents, et c'est volontaire :
    un travail qui attend son tour, et un travail **mis en attente** parce
    que le quota de générations est atteint. Dans les deux cas, rien n'est
    perdu et rien n'est signalé à l'utilisateur comme une erreur.
    """

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class AgentRunStatus(StrEnum):
    """État d'une exécution d'agent.

    `REJECTED` signifie que la sortie ne respectait pas le schéma : elle
    est **rejetée**, jamais stockée, et jamais présentée comme le
    résultat d'un agent.
    """

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class ProposalStatus(StrEnum):
    """État d'une proposition de catalogue.

    `PENDING` est le seul état qui autorise une publication : c'est
    l'administrateur qui décide, jamais l'agent. `APPROVED` signifie que
    la proposition est entrée dans le catalogue versionné ; `REJECTED` et
    `CHANGES_REQUESTED` sont des décisions motivées, conservées en base.
    """

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"


class ProposalOrigin(StrEnum):
    """Origine d'une proposition de catalogue.

    - `SIGNAL_LOCAL` : un outil **réellement observé** sur un poste, absent
      du catalogue ;
    - `WEB` : une recherche web, avec ses URL et ses dates.
    """

    SIGNAL_LOCAL = "SIGNAL_LOCAL"
    WEB = "WEB"


class WebProvider(StrEnum):
    """Fournisseur de recherche web.

    `REGISTRES` est le fournisseur **sans clé** : les registres publics
    (npm, PyPI, GitHub) sont interrogeables sans compte ni secret. Il
    n'est pas un moteur de recherche — il ne devine pas une adresse — mais
    il apporte des **versions courantes datées** de technologies réelles,
    ce qui suffit à établir l'état actuel du marché pour une compétence.
    """

    BRAVE = "BRAVE"
    TAVILY = "TAVILY"
    REGISTRES = "REGISTRES"


class WebSearchStatus(StrEnum):
    """État d'une recherche web enregistrée."""

    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


class TrainingFormat(StrEnum):
    MULTIMEDIA = "MULTIMEDIA"
    INTERACTIVE = "INTERACTIVE"
    PRACTICAL = "PRACTICAL"
    PROJECT = "PROJECT"
    SIMULATION = "SIMULATION"
    AI_TUTORED = "AI_TUTORED"
    COLLABORATIVE = "COLLABORATIVE"


class TrainingRequestStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class ProgramOrigin(StrEnum):
    """Origine d'un parcours : les règles du serveur, ou un agent.

    `DETERMINISTE` est le parcours écrit par le serveur : c'est le filet de
    sécurité, toujours présent. `AGENT` est un parcours **composé** par un
    agent à partir du catalogue d'unités du serveur : les questions, les
    critères et le seuil y restent ceux du serveur, seule la composition
    change.
    """

    #: Parcours écrit par les règles du serveur.
    DETERMINISTE = "DETERMINISTE"
    #: Parcours composé par un agent, validé par le serveur.
    AGENT = "AGENT"


class EvaluationMethod(StrEnum):
    KNOWLEDGE_TEST = "KNOWLEDGE_TEST"
    TECHNICAL_CHALLENGE = "TECHNICAL_CHALLENGE"
    CASE_ANALYSIS = "CASE_ANALYSIS"
    PROFESSIONAL_DOSSIER = "PROFESSIONAL_DOSSIER"
    DEFENSE_INTERVIEW = "DEFENSE_INTERVIEW"


class EvaluationStatus(StrEnum):
    EN_FILE = "EN_FILE"
    GENERATION = "GENERATION"
    PRETE = "PRETE"
    EN_COURS = "EN_COURS"
    SOUMISE = "SOUMISE"
    CORRECTION = "CORRECTION"
    CORRIGEE = "CORRIGEE"
    ECHEC = "ECHEC"


class EvaluationOrigin(StrEnum):
    """Origine d'une épreuve : les règles du serveur, ou un agent.

    `DETERMINISTE` est l'épreuve construite par le serveur : c'est le filet
    de sécurité, toujours présent, et son barème est intégralement celui
    du serveur. `AGENT` est une épreuve dont l'agent a composé les **mises
    en situation** et les **corrigés** des questions ouvertes ; le barème,
    lui, reste intégralement celui du serveur.

    La valeur est décidée par le serveur : elle n'est jamais recopiée
    depuis la sortie du modèle.
    """

    #: Épreuve construite par les règles du serveur.
    DETERMINISTE = "DETERMINISTE"
    #: Épreuve composée par un agent, validée par le serveur.
    AGENT = "AGENT"


class RemediationStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class AppNotificationType(StrEnum):
    GAP_DETECTED = "GAP_DETECTED"
    GAP_QUEUED = "GAP_QUEUED"
    TRAINING_SUBMITTED = "TRAINING_SUBMITTED"
    TRAINING_APPROVED = "TRAINING_APPROVED"
    TRAINING_REJECTED = "TRAINING_REJECTED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    TRAINING_STARTED = "TRAINING_STARTED"
    TRAINING_MILESTONE = "TRAINING_MILESTONE"
    TRAINING_STEP_REJECTED = "TRAINING_STEP_REJECTED"
    TRAINING_COMPLETED = "TRAINING_COMPLETED"
    EVALUATION_READY = "EVALUATION_READY"
    EVALUATION_PASSED = "EVALUATION_PASSED"
    EVALUATION_FAILED = "EVALUATION_FAILED"
    CERTIFICATE_ISSUED = "CERTIFICATE_ISSUED"
    REMEDIATION_CREATED = "REMEDIATION_CREATED"
    COLLECTION_FAILED = "COLLECTION_FAILED"
    PROFILE_UPDATED = "PROFILE_UPDATED"
    # Exposition observée : l'activité a été relevée, la compétence reste non
    # évaluée. La notification l'annonce comme telle, jamais comme un déficit.
    SKILL_EXPOSED = "SKILL_EXPOSED"
