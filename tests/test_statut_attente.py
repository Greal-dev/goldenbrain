"""INV-STATUT-2 : une tâche « En attente » n'est jamais prise par une IA ; une tâche « Bloquée » reprend sur réponse.

Un test par chemin par lequel une IA pourrait la prendre : soumission directe (et ses variantes : reprise d'office,
supervision, rôle, mandat, message d'une autre tâche), reprise des tâches figées, renvoi après silence, demande de
fiche, propagation, reprise d'office après interruption, file retenue, lecture de la main. Vault temporaire, adaptateur
factice, aucun vrai harnais.
"""

import asyncio
import time

import pytest

from conftest import ecrire, scenario_ok, tache_md
from orchestrateur import etat_main, vigie
from orchestrateur.moteur import Envoi, Moteur
from orchestrateur.reprise_figees import RepriseFigees
from orchestrateur.vault import Conflit

CH = "Projets/C1-Alpha/taches/{}.md"
FIN = "<fiche>\nstatut: terminee\nfait: repris\nresultat: livré\nprochain_pas:\n</fiche>"


def preparer(config, vault, faux):
    r = config.vault.racine
    ecrire(r, CH.format("attend"), tache_md("bloque", extra="session: s-1\n", titre="Attend"))
    ecrire(r, CH.format("nommee"), tache_md("bloque", extra="session: s-1\nwaiting-for: le notaire\necho: x\n", titre="Nommée"))
    ecrire(r, CH.format("echec"), tache_md("bloque", extra="session: s-1\nechec_tour: \"API Error: 529 overloaded\"\n", titre="En échec"))
    ecrire(r, CH.format("seule"), tache_md("bloque", extra="session: s-1\nechec_tour: \"API Error: 529 overloaded\"\n", titre="Seule"))
    ecrire(r, CH.format("question"), tache_md("retour-humain", extra="session: s-1\n", titre="Question"))
    ecrire(r, CH.format("source"), tache_md("en-cours", extra='alimente: ["[[attend]]", "[[echec]]"]\n', titre="Source"))
    faux.scenario = scenario_ok(rendu=FIN)
    return Moteur(config, vault, {"faux": faux})


@pytest.mark.parametrize("k", [{}, {"direct": True}, {"direct": True, "source": "supervision"}, {"role": "jardinage"},
                               {"mandat": True}, {"de": "autre"}, {"sauts": 1, "source": "autre"}])
def test_aucune_soumission_automatique_sur_en_attente(config, vault, faux, k):
    m = preparer(config, vault, faux)
    for ident in ("attend", "nommee"):
        with pytest.raises(Conflit):
            m.soumettre(ident, "relance", **k)
        assert not m.files[ident]  # rien en file, aucun tour


def test_le_geste_humain_remet_en_mouvement(config, vault, faux):
    async def scenario():
        m = preparer(config, vault, faux)
        m.soumettre("attend", "reprends", humain=True)
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        assert vault.tache("attend").statut == "fait"  # le tour l'a prise « En cours » puis conclue
    asyncio.run(scenario())


def test_bloquee_n_est_pas_en_attente(config, vault, faux):
    """Question de l'agent (statut de retour) et tour en échec : l'IA peut reprendre ; la réponse de l'utilisateur lance le tour."""
    async def scenario():
        m = preparer(config, vault, faux)
        m.soumettre("echec", "nouvelle tentative", direct=True)  # reprise d'office d'un tour en échec : permise
        m.soumettre("question", "voici ma réponse", humain=True)
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        assert vault.tache("question").statut == "fait"  # reprise d'elle-même sur la réponse
    asyncio.run(scenario())


def test_taches_figees_en_attente_jamais_relancees(config, vault, faux):
    async def scenario():
        m = preparer(config, vault, faux)
        m.vigie = vigie.Vigie(m)
        horloge = [time.time()]
        m.vigie.figees = f = RepriseFigees(m, horloge=lambda: horloge[0])
        appels = []
        m.soumettre = lambda ident, texte, **k: appels.append(ident) or "en_file"
        assert await f.examiner() == []
        horloge[0] += 100 * 3600
        await f.examiner()
        assert "attend" not in appels and "nommee" not in appels
        assert "seule" in appels  # témoin : un tour en échec (Bloqué) est bien relancé
    asyncio.run(scenario())


def test_renvoi_apres_silence_et_demande_de_fiche_ne_prennent_pas_en_attente(config, vault, faux):
    m = preparer(config, vault, faux)
    m.attente_muette.renvoyer("attend")
    from orchestrateur.relance_fiche import redemander
    redemander(m, "attend")
    assert not m.files["attend"]


def test_propagation_n_atteint_pas_en_attente(config, vault, faux):
    async def scenario():
        m = preparer(config, vault, faux)
        m._propager("source", {"fait": "x", "situation": "y"}, 0)
        assert not m.files["attend"] and m.files["echec"]  # témoin : la tâche Bloquée reçoit
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
    asyncio.run(scenario())


def test_reprise_d_office_apres_interruption_ne_prend_pas_en_attente(config, vault, faux):
    m = preparer(config, vault, faux)
    m.interrompus["attend"] = m.actifs["attend"] = {"tache": "attend", "texte": "x"}
    assert m.reprise_auto.reprendre("attend", "serveur redémarré") is False
    assert not m.files["attend"] and "attend" not in m.interrompus


def test_file_retenue_tombe_quand_l_utilisateur_met_en_attente(config, vault, faux):
    m = preparer(config, vault, faux)
    m.files["attend"].append(Envoi("en file"))
    m.retenus.add("attend")
    m.liberer("attend")
    assert not m.files["attend"]


def test_en_attente_se_lit_a_lever_par_l_utilisateur(config, vault, faux):
    m = preparer(config, vault, faux)
    for ident in ("attend", "nommee"):
        e = etat_main.lire(m, vault.tache(ident))
        assert e["cle"] == "humain" and e["geste"] == "lever"  # seul l'utilisateur la remet en mouvement
