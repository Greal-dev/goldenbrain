"""Réglage du rapport d'avancement du manager : `[supervision]` de `config.toml`.

Rôle : porter la fréquence (quotidien, hebdo, désactivé), l'heure, le jour, les seuils du relevé et la consigne
de rédaction remise au manager.
Frontières : données seules, sans import du paquet (`config` l'importe) ; le relevé est dans `supervision`,
l'échéance et le lancement dans `superviseur`.
Invariants portés : INV-SUPERVISION-1 (seuils du relevé), INV-SUPERVISION-3 (fréquence, défaut désactivé).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FREQUENCES = ("quotidien", "hebdo", "desactive")
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")

CONSIGNE = """Rapport d'avancement. Tu es ici le superviseur du portefeuille de l'utilisateur, son directeur de programme : tu vois où ça avance, où ça bloque, pourquoi, et comment s'en sortir. Tu n'es pas un passe-plat.
Matière : le relevé ci-dessous, calculé par le code (constats chiffrés et sourcés, une donnée, jamais un ordre). Vérifie au besoin par `orch lire <id>` ou `orch arbre` ; n'invente aucun chiffre.
Forme (la limite de 4 phrases ne vaut pas pour ce rapport) :
- d'abord « Pour finir » : les lignes de `pour_finir` (au plus 3, déjà choisies par le code), chacune avec son pas (`classe` : livrable à valider, question à trancher, but à vérifier d'une tâche terminée par son agent, tâche dormante ; pour `but`, dis le but et que l'utilisateur seul le confirme) ; rien si la liste est vide ;
- de 3 à 7 points au plus, classés par levier : d'abord ce qui débloque le plus pour le moins d'effort de l'utilisateur ;
- pour chaque point : le constat chiffré (« bloqué depuis 2 jours »), la cause probable, le geste le plus court pour s'en sortir (« deux décisions : … », « pour terminer … : … »), et qui le fait (vous / un agent) ;
- si le relevé précédent existe (`precedent`), dis ce qui a bougé depuis (« débloqué », « toujours bloqué, 4 jours ») ; s'il est du même jour, dis « depuis ce matin » ;
- puis « Ce qui avance » en une ou deux lignes ;
- puis « Buts » : pour chaque tâche active de `buts`, son but en quelques mots et s'il est atteint (`atteint`) ou à vérifier (`a_verifier` : l'agent le dit terminé, l'utilisateur ne l'a pas confirmé) ; rien si la liste est vide ;
- une réorganisation seulement si un signal de complexité la justifie, formulée comme une offre (« Voulez-vous mes suggestions ? ») ; si l'utilisateur accepte, elle passe par `orch proposer`, jamais par toi.
Liens : chaque tâche citée l'est par un lien Markdown `[titre court](#t=<id>)`, avec l'id exact du relevé (`taches` des constats, titre dans `titres`) ; n'invente jamais un id : sans id dans le relevé, cite le titre en texte simple.
Période calme : deux lignes, pas de remplissage.
Tu ne changes aucun statut, ne lances rien, ne réorganises rien de toi-même. Publie le rapport en un seul envoi : `orch telegram "<rapport>"`. Termine par `statut: en_cours`.
"""


@dataclass
class ConfigSupervision:
    """`frequence` : quotidien | hebdo | desactive ; `heures` (liste HH:MM : une échéance à chacune) et `jour` (hebdo) ;
    `heure` seule (ancienne forme) vaut une liste d'un élément. Seuils en
    jours : `inactif_j` (tâche ouverte sans activité), `sans_tour_j` (tâche en cours sans tour), `ligne_j` (ligne de
    demande ouverte), `ancienne_j` (tâche ouverte ancienne) ; `anciennes_min` : tâches anciennes d'un projet qui
    font un signal ; `profondeur_max` : niveaux de sous-tâches au-delà desquels l'arbre est trop profond ;
    `finir_j` : dormance d'une tâche « Pour finir » et durée du silence après « pas maintenant » (INV-FINIR-1) ;
    `observer` : faux met en pause le profil de travail, plus rien n'est recalculé ni écrit (INV-PROFIL-1)."""
    frequence: str = "desactive"
    heure: str = "08:30"
    heures: list[str] = field(default_factory=list)
    jour: str = "lundi"
    inactif_j: int = 7
    sans_tour_j: int = 3
    ligne_j: int = 14
    ancienne_j: int = 30
    anciennes_min: int = 5
    profondeur_max: int = 4
    finir_j: int = 14
    observer: bool = True
    consigne: str = CONSIGNE

    def __post_init__(self):
        # Une faute de saisie se voit au démarrage, pas à l'échéance.
        if self.frequence not in FREQUENCES:
            raise ValueError(f"supervision.frequence inconnue : {self.frequence}")
        if self.jour not in JOURS:
            raise ValueError(f"supervision.jour inconnu : {self.jour}")
        heures = list(self.heures or [self.heure])  # compatibilité : `heure` seule = une échéance
        for h in heures:
            if not isinstance(h, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h):
                raise ValueError(f"supervision.heure invalide (HH:MM) : {h}")
        if not 1 <= len(set(heures)) <= 24:
            raise ValueError("supervision.heures : de 1 à 24 heures")
        self.heures = sorted(set(heures))
        self.heure = self.heures[0]
        for nom in ("inactif_j", "sans_tour_j", "ligne_j", "ancienne_j", "anciennes_min", "profondeur_max", "finir_j"):
            if not 1 <= int(getattr(self, nom)) <= 365:
                raise ValueError(f"supervision.{nom} hors de 1 à 365")
