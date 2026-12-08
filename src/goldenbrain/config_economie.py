"""Réglage du curseur Performance ↔ Économie (`[economie]` de config.toml).

Rôle : porter et valider les seuils, la famille et l'effort par défaut ; réexporté par `config`.
Frontières : aucun calcul de rythme (voir `economie`), aucune lecture de fichier.
Invariants portés : INV-ECO-1, INV-ECO-2, INV-ECO-3, INV-QUOTA-1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

FAMILLES_MODELE = ("rapide", "sonnet", "opus")

POSITIONS = ("economie_max", "economie", "intelligent", "performance", "performance_max")


@dataclass
class ConfigEconomie:
    """Curseur Performance ↔ Économie (`[economie]`, INV-ECO-1, INV-ECO-2).

    `position` : réglage général (surcharge par la clé `economie:` d'un `contexte.md` ou d'une tâche).
    `famille_defaut` : famille d'une tâche que les règles du profil ne classent pas.
    `effort_defaut`, `effort_conception` : effort de réflexion du tour (`effort:` d'une tâche l'emporte).
    `quotas` : fenêtres de quota par harnais, ex. `{ claude = { source = "fichier", chemin = "…" } }`.
    `quota_bascule`, `quota_attente` : sur quota épuisé, bascule ou attente de la reprise (INV-QUOTA-1)."""
    position: str = "intelligent"
    famille_defaut: str = "sonnet"     # INV-ECO-3 : exécution ; opus vient des règles de conception
    effort_defaut: str = "high"        # INV-ECO-3 : effort passé au lancement (claude --effort, codex @effort)
    effort_conception: str = "xhigh"   # conception, débogage, architecture
    seuil_haut: float = 1.15     # rythme au-delà duquel on consomme trop vite
    seuil_bas: float = 0.85      # rythme en deçà duquel il restera du crédit
    hysteresis: float = 0.1      # marge pour quitter un état du mode intelligent
    proche_renouvellement: float = 0.25  # part de la fenêtre restant à courir
    ecart_bascule: float = 0.3   # écart de rythme qui fait changer de fournisseur
    quotas: dict = field(default_factory=dict)
    quota_bascule: bool = True
    quota_attente: bool = True

    def __post_init__(self):
        from . import langues  # import tardif : langues importe config
        if self.position not in POSITIONS:
            raise ValueError(langues.t("serveur.config.economie_position", valeur=self.position))
        if self.famille_defaut not in FAMILLES_MODELE:
            raise ValueError(langues.t("serveur.config.economie_famille", valeur=self.famille_defaut))
        for e in (self.effort_defaut, self.effort_conception):
            if e not in ("low", "medium", "high", "xhigh", "max"):
                raise ValueError(langues.t("serveur.config.economie_effort", valeur=e))
        if not 0 < self.seuil_bas < 1 < self.seuil_haut:
            raise ValueError(langues.t("serveur.config.economie_seuils"))
