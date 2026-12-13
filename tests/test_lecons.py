"""INV-LECON-1 : leçon à chaud — déclencheurs (correction, « Envoyer maintenant », renvoi, abandon), attente de la
fin du tour, regroupement à une leçon par heure, interrupteur et dérogation, ciblage des skills employés, pas de
boucle avec le REX."""

import asyncio
from types import SimpleNamespace

from conftest import FauxHarnais, ecrire, tache_md
from goldenbrain import envoi_immediat, lecons
from goldenbrain import logbook_files
from goldenbrain.config import ConfigRole
from goldenbrain.harnais import Evenement, Message
from goldenbrain.moteur import Moteur

SESSION = "session: s-1\nharnais: faux\n"
BLOC = "Vu.\n<rex>\nbilan: étape oubliée\nmodifie:\n- SKILL.md — étape ajoutée\npropose:\n- aucun\n</rex>"


def faux_harnais(maison):
    corps = f"Base directory for this skill: {maison}/.claude/skills/rapport\n\n# Rapport"
    msgs = [Message("utilisateur", corps), Message("assistant", "fait", ["Bash"]),
            Message("utilisateur", "<command-name>/plugin:autre</command-name>"),
            Message("utilisateur", "Non, pas ça"), Message("assistant", "je reprends", ["Read"])]
    return type("FauxLecon", (FauxHarnais,), {
        "scenario": [Evenement("session", session="r-1"), Evenement("fin", session="r-1", texte=BLOC)],
        "lances": [], "arrets": [], "liberer": None, "transcript": lambda self, session, limite: msgs})


def preparer(racine, config, tmp_path, monkeypatch, statut="en-cours", extra=SESSION):
    maison = tmp_path / "maison"
    ecrire(maison, ".claude/skills/rapport/SKILL.md", "---\nname: rapport\ndescription: rapport\n---\n")
    monkeypatch.setenv("ORCH_ACCUEIL_HOME", str(maison))
    ecrire(racine, "Projets/C1-Alpha/taches/t.md", tache_md(statut=statut, extra=extra, titre="T"))
    config.moteurs_par_role["rex"] = ConfigRole(harnais="faux", modele="m")
    return faux_harnais(maison)


async def finir(m, lec, veille=False):
    """Attend les tours en fond ; `veille` : attend aussi que la veille ait lancé les leçons en attente."""
    for _ in range(200):
        en_fond = list(lec._fond) + list(m.rex._fond) + [b for b in m.boucles.values() if not b.done()]
        if en_fond:
            await asyncio.gather(*en_fond, return_exceptions=True)
        elif veille and lec.attente:
            await asyncio.sleep(0.02)
        else:
            return


def lecons_de(faux):
    return [x for x in faux.lances if x["env"].get("ORCH_PERSONA") == "rex"]


def test_correctifs_quatre_langues():
    for texte in ("Non, pas ça", "Je t'avais dit de lire d'abord", "recommence", "c'est faux", "No, that's wrong",
                  "I told you", "Nein, falsch", "Ich hatte dir gesagt", "Eso no", "te dije que no"):
        assert lecons.correctif(texte), texte
    for texte in ("Merci, parfait", "Ajoute aussi le total", "nonobstant la suite", "Danke"):
        assert not lecons.correctif(texte), texte


def test_message_correctif_lecon_apres_le_tour_pas_pendant(racine, config, vault, tmp_path, monkeypatch):
    faux = preparer(racine, config, tmp_path, monkeypatch)
    monkeypatch.setattr(lecons, "VEILLE_S", 0.02)

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        lec = m.lecons = lecons.Lecons(m)
        veille = asyncio.create_task(lec.boucle())
        c = SimpleNamespace(texte="Non, pas ça", de=None, sauts=0, harnais=None, modele=None, maintenant=False)
        await envoi_immediat.recevoir(m, "t", c, SimpleNamespace(headers={}))
        assert "t" in lec.attente and lecons_de(faux) == []  # le tour de la tâche part d'abord
        await finir(m, lec, veille=True)
        veille.cancel()
        return m, lec

    m, lec = asyncio.run(scenario())
    personas = [x["env"].get("ORCH_PERSONA") for x in faux.lances]
    assert personas[0] is None and personas[-1] == "rex" and personas.count("rex") == 1  # tours de la tâche, puis la leçon
    message = lecons_de(faux)[0]["message"]
    assert "- rapport : " in message and "- plugin:autre : " not in message and "Non, pas ça" in message
    assert lec.faites["t"]["issue"] == "fait" and lec.faites["t"]["motif"] == "correction"
    assert "Leçon à chaud (correction) : étape oubliée" in logbook_files.read_with_log(vault.tache("t").chemin)
    assert m.rex.faits == {}  # pas de REX : la leçon ne pose aucun statut


def test_deux_corrections_dans_l_heure_une_seule_lecon(racine, config, vault, tmp_path, monkeypatch):
    faux = preparer(racine, config, tmp_path, monkeypatch)

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        lec = lecons.Lecons(m)
        m.etats["t"] = "en_cours"  # un tour tourne : rien ne part
        assert lec.message_humain("t", "Non, pas ça", False, "en-cours") == ""
        assert lec.message_humain("t", "Faux, recommence", False, "en-cours") == "regroupee"
        assert lecons_de(faux) == []
        m.etats.pop("t")
        assert lec.tenter("t")
        await finir(m, lec)
        assert lec.message_humain("t", "je t'avais dit", False, "en-cours") == "regroupee"  # moins d'une heure
        return lec

    asyncio.run(scenario())
    assert len(lecons_de(faux)) == 1


def test_interrupteur_derogation_et_message_neutre(racine, config, vault, tmp_path, monkeypatch):
    preparer(racine, config, tmp_path, monkeypatch)
    ecrire(racine, "Projets/C1-Alpha/taches/d.md", tache_md(statut="en-cours", extra=SESSION + "lecons: non\n"))
    m = Moteur(config, vault, {"faux": FauxHarnais})
    lec = lecons.Lecons(m)
    assert lec.message_humain("t", "Merci, continue", False, "en-cours") == "neutre"
    assert lec.signaler("d", "correction") == "derogation"
    config.validation.lecons = False
    assert lec.signaler("t", "correction") == "interrupteur" and lec.attente == {}


def test_envoyer_maintenant_renvoi_et_abandon_declenchent(racine, config, vault, tmp_path, monkeypatch):
    faux = preparer(racine, config, tmp_path, monkeypatch, statut="fait")
    ecrire(racine, "Projets/C1-Alpha/taches/a.md", tache_md(statut="en-cours", extra=SESSION))
    ecrire(racine, "Projets/C1-Alpha/taches/e.md", tache_md(statut="en-cours", extra=SESSION))

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        lec = lecons.Lecons(m)
        m.etats.update(t="en_cours", e="en_cours")
        lec.message_humain("e", "Ajoute le total", True, "en-cours")  # « Envoyer maintenant » a coupé un tour
        lec.message_humain("t", "Ajoute le total", False, "fait")      # renvoi d'une tâche que l'agent disait finie
        m.vault.poser_statut("a", "abandonne", humain=True)            # abandon : tâche libre, la leçon part
        await finir(m, lec)
        return lec

    lec = asyncio.run(scenario())
    assert lec.attente["e"]["motif"] == "envoi_immediat" and lec.attente["t"]["motif"] == "renvoi"
    assert lec.faites["a"]["motif"] == "abandon" and len(lecons_de(faux)) == 1


def test_pas_de_boucle_avec_le_rex(racine, config, vault, tmp_path, monkeypatch):
    faux = preparer(racine, config, tmp_path, monkeypatch)
    msgs = faux.transcript(None, "", 0)
    faux.transcript = lambda self, session, limite: msgs * 2  # conversation non triviale pour le REX

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        lec = lecons.Lecons(m)
        m.vault.poser_statut("t", "fait", humain=True)  # validation : REX, aucune leçon
        assert lec.attente == {} and lec.signaler("t", "correction") == ""  # REX en cours : la leçon attend
        assert "t" in lec.attente
        await finir(m, lec)
        lec.tenter("t")
        await finir(m, lec)
        return m, lec

    m, lec = asyncio.run(scenario())
    assert m.rex.faits["t"]["issue"] == "fait" and lec.faites["t"]["issue"] == "fait"
    assert len(lecons_de(faux)) == 2  # un REX, une leçon : ni l'un ni l'autre n'en relance un autre


def test_sans_skill_perso_employe_aucun_tour(racine, config, vault, tmp_path, monkeypatch):
    preparer(racine, config, tmp_path, monkeypatch)
    faux = type("Nu", (FauxHarnais,), {"lances": [], "arrets": [], "scenario": []})

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        lec = lecons.Lecons(m)
        lec.signaler("t", "abandon")
        await finir(m, lec)
        return lec

    assert asyncio.run(scenario()).faites["t"]["issue"] == "sans_skill" and faux.lances == []
