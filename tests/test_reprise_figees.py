"""Reprise des tâches figées (INV-REPRISE-3) : en-cours sans agent, interrompue sans reprise, en erreur.

Harnais factice ; horloge injectée ; vault temporaire. La relance passe par `Moteur.soumettre`.
"""

import asyncio
import os
import time

import pytest

from goldenbrain import etat_main, vigie
from goldenbrain import logbook_files
from goldenbrain.moteur import Envoi, Moteur
from goldenbrain.reprise_figees import JOUR_S, RepriseFigees
from conftest import ecrire, scenario_ok, tache_md

FIN = "<fiche>\nstatut: terminee\nfait: repris\nresultat: livré\nprochain_pas:\nsous_taches:\n- [x] étape\n</fiche>"
CHEMIN = "Projets/C1-Alpha/taches/figee.md"


class Horloge:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t

    def avancer(self, minutes):
        self.t += minutes * 60


def preparer(config, vault, faux, extra="session: s-1\n", statut="en-cours"):
    ecrire(config.vault.racine, CHEMIN, tache_md(statut=statut, extra=extra, titre="Figée"))
    faux.scenario = scenario_ok(rendu=FIN)
    m = Moteur(config, vault, {"faux": faux})
    m.vigie = vigie.Vigie(m)
    h = Horloge()
    m.vigie.figees = f = RepriseFigees(m, horloge=h)
    return m, f, h


async def passe(m, f):
    relancees = await f.examiner()
    while any(not b.done() for b in m.boucles.values()):
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
    return relancees


def enregistrer(m):
    """Frontière : la relance est un `soumettre` ; ici seulement comptée, sans tour."""
    appels = []
    m.soumettre = lambda ident, texte, **k: appels.append((ident, texte)) or "en_file"
    return appels


def test_tache_en_cours_figee_est_relancee_une_fois_apres_le_delai(config, vault, faux):
    async def scenario():
        m, f, h = preparer(config, vault, faux)
        assert etat_main.lire(m, vault.tache("figee"))["motif"] == "muette"
        assert await passe(m, f) == []  # pas avant le délai
        h.avancer(11)
        assert await passe(m, f) == ["figee"]
        assert len(faux.lances) == 1 and faux.lances[0]["session"] == "s-1"
        message = faux.lances[0]["message"]
        assert "[GoldenBrain — reprise automatique]" in message and "contournement" in message
        assert vault.tache("figee").statut == "fait"
        assert await passe(m, f) == []
    asyncio.run(scenario())


def test_plafond_par_24h_puis_reprise_abandonnee_visible_et_consignee(config, vault, faux):
    async def scenario():
        config.reprise.max_par_jour = 2
        m, f, h = preparer(config, vault, faux)
        appels = enregistrer(m)
        for _ in range(2):
            h.avancer(11)
            assert await f.examiner() == ["figee"]
        h.avancer(11)
        assert await f.examiner() == []
        assert len(appels) == 2
        assert "reprise automatique abandonnée après 2 relances" in logbook_files.read_with_log(config.vault.racine / CHEMIN)
        lu = etat_main.lire(m, vault.tache("figee"))
        assert lu["cle"] == "humain" and lu["motif"] == "abandon" and lu["geste"] == "renvoyer"
        h.avancer(JOUR_S / 60 + 1)
        assert await f.examiner() == [] and len(appels) == 2  # plus de relance, même le lendemain
    asyncio.run(scenario())


def test_abandon_leve_par_une_activite_sur_la_fiche(config, vault, faux):
    async def scenario():
        config.reprise.max_par_jour = 1
        m, f, h = preparer(config, vault, faux)
        enregistrer(m)
        h.avancer(11)
        await f.examiner()
        h.avancer(11)
        await f.examiner()
        assert f.abandonnee(vault.tache("figee"))
        p = config.vault.racine / CHEMIN
        os.utime(p, (p.stat().st_mtime + 60, p.stat().st_mtime + 60))  # geste humain ou tour : la fiche bouge
        assert not f.abandonnee(vault.tache("figee"))
    asyncio.run(scenario())


@pytest.mark.parametrize("extra,statut", [
    ("session: s-1\nexecutant: humain\n", "en-cours"),             # INV-EXECUTANT-1
    ("session: s-1\nreporte_jusqu_au: 2999-01-01\n", "en-cours"),  # attente nommée
    ("session: s-1\nnature: routine\n", "en-cours"),               # routine hors de son passage
    ("session: s-1\nnature: permanente\n", "en-cours"),
    ("session: s-1\nvalidation: a-valider\n", "fait"),             # à valider
    ("session: s-1\nwaiting-for: réponse du notaire\n", "bloque"),
    ("", "en-cours"),                                              # jamais lancée : « Confier » reste humain
])
def test_tache_humaine_en_attente_routine_ou_a_valider_jamais_relancee(config, vault, faux, extra, statut):
    async def scenario():
        m, f, h = preparer(config, vault, faux, extra=extra, statut=statut)
        appels = enregistrer(m)
        h.avancer(60)
        assert await f.examiner() == [] and appels == []
    asyncio.run(scenario())


def test_tache_occupee_par_un_agent_jamais_relancee(config, vault, faux):
    from test_demi_verrou import occuper_moteur

    async def scenario():
        m, f, h = preparer(config, vault, faux)
        appels = enregistrer(m)
        occuper_moteur(m, "figee")
        h.avancer(60)
        assert await f.examiner() == [] and appels == []
    asyncio.run(scenario())


@pytest.mark.parametrize("echec", ["API Error: 529 overloaded", "le modèle a refusé : contenu jugé non conforme"])
def test_erreur_transitoire_ou_de_contenu_relancee_avec_son_motif(config, vault, faux, echec):
    async def scenario():
        m, f, h = preparer(config, vault, faux, extra=f"session: s-1\nechec_tour: \"{echec}\"\n", statut="bloque")
        m.retenus.add("figee")
        m.files["figee"].append(Envoi("message échoué"))
        appels = enregistrer(m)
        h.avancer(11)
        assert await f.examiner() == ["figee"]
        assert echec in appels[0][1] and "contournement" in appels[0][1]
        assert "figee" not in m.retenus and not m.files["figee"]  # la consigne remplace le message échoué
    asyncio.run(scenario())


def test_erreur_reseau_attend_le_retour_du_reseau_sans_consommer_le_plafond(config, vault, faux):
    async def scenario():
        m, f, h = preparer(config, vault, faux, extra="session: s-1\nechec_tour: \"getaddrinfo EAI_AGAIN api\"\n", statut="bloque")
        config.reseau.hotes = {"faux": ["api.exemple:443"]}
        joignable = [False]

        async def sonde(hote, delai):
            return joignable[0]
        m.reseau.sonde = sonde
        appels = enregistrer(m)
        h.avancer(11)
        assert await f.examiner() == [] and appels == []
        assert not f.etat.get("figee", {}).get("t")  # rien de consommé
        joignable[0] = True
        assert await f.examiner() == ["figee"] and "EAI_AGAIN" in appels[0][1]
    asyncio.run(scenario())


def test_tour_interrompu_dont_la_reprise_s_est_perdue_est_relance(config, vault, faux):
    """Redémarrage du serveur : un tour resté « interrompu » sans reprise attendue repart."""
    async def scenario():
        m, f, h = preparer(config, vault, faux)
        m.interrompus["figee"] = {"tache": "figee", "texte": "go"}
        m.etats["figee"] = "interrompu"
        h.avancer(11)
        assert await passe(m, f) == ["figee"]
        assert "figee" not in m.interrompus and faux.lances[0]["session"] == "s-1"
    asyncio.run(scenario())


def test_arret_volontaire_jamais_relance(config, vault, faux):
    async def scenario():
        m, f, h = preparer(config, vault, faux, statut=vault.retour)
        m.interrompus["figee"] = {"tache": "figee", "texte": "go"}
        m.etats["figee"] = "interrompu"  # arrêt humain : statut de retour (INV-REPRISE-1)
        appels = enregistrer(m)
        h.avancer(60)
        assert await f.examiner() == [] and appels == []
    asyncio.run(scenario())


def test_reglage_auto_faux_ne_relance_rien(config, vault, faux):
    async def scenario():
        config.reprise.auto = False
        m, f, h = preparer(config, vault, faux)
        appels = enregistrer(m)
        h.avancer(60)
        assert await f.examiner_si_du() == [] and await f.examiner() == [] and appels == []
    asyncio.run(scenario())
