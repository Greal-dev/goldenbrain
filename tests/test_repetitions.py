"""INV-SKILLAUTO-1 : repérage des répétitions — groupe de 3 tâches semblables sur 3 jours → une proposition `skill` ;
2 tâches, même jour, routine ou groupe couvert par un skill → rien ; refus mémorisé ; acceptation humaine seule
écrit le SKILL.md ; un agent ne crée jamais seul."""

import asyncio

import pytest

from conftest import FauxHarnais, ecrire, tache_md
from goldenbrain import repetitions
from goldenbrain import logbook_files
from goldenbrain.config import ConfigRole
from goldenbrain.harnais import Evenement, Message
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Invalide

REDIGE = ("Voici.\n<skill>\nnom: rapport-ventes\ndescription: Produire le rapport hebdomadaire des ventes\n"
          "contenu:\n---\nname: rapport-ventes\ndescription: Produire le rapport hebdomadaire des ventes\n---\n\n"
          "# Rapport des ventes\n1. Exporter le tableau.\n</skill>")


def faux_skill(texte=REDIGE):
    msgs = [Message("utilisateur", "Fais le rapport des ventes"), Message("assistant", "Rapport prêt", ["Bash", "Read"])]
    return type("FauxSkill", (FauxHarnais,), {
        "scenario": [Evenement("session", session="k-1"), Evenement("fin", session="k-1", texte=texte)],
        "lances": [], "arrets": [], "liberer": None, "transcript": lambda self, session, limite: msgs})


@pytest.fixture
def maison(tmp_path, monkeypatch):
    m = tmp_path / "maison"
    (m / ".claude" / "skills").mkdir(parents=True)
    monkeypatch.setenv("ORCH_ACCUEIL_HOME", str(m))
    return m


def taches(racine, n=3, jours=None, extra=""):
    for i in range(n):
        jour = (jours or [f"2026-11-{10 + i:02d}" for i in range(n)])[i]
        ecrire(racine, f"Projets/C1-Alpha/taches/r{i}.md", tache_md(
            statut="fait", titre=f"Rapport des ventes semaine {i + 40}",
            extra=f"session: s-{i}\nharnais: faux\ncreated: {jour}\nupdated: 2026-11-30\n" + (extra if i == 0 else "")))


def passe(config, vault, faux, horloge="2026-12-02T09:00:00"):
    config.moteurs_par_role["skill"] = ConfigRole(harnais="faux", modele="m")

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        rep = repetitions.Repetitions(m, horloge=lambda: __import__("datetime").datetime.fromisoformat(horloge))
        return m, rep, await rep.passe()

    return asyncio.run(scenario())


def proposees(m):
    return [p for p in m.propositions.liste if p["type"] == "skill"]


def test_trois_taches_semblables_une_proposition_en_attente(racine, config, vault, maison):
    taches(racine)
    faux = faux_skill()
    m, _, issues = passe(config, vault, faux)
    (p,) = proposees(m)
    assert p["etat"] == "en_attente" and p["valeur"] == "rapport-ventes" and sorted(p["taches"]) == ["r0", "r1", "r2"]
    assert "# Rapport des ventes" in p["contenu"] and issues[0]["issue"] == "proposee"
    assert faux.lances[0]["env"]["ORCH_PERSONA"] == "skill" and "ORCH_TACHE" not in faux.lances[0]["env"]
    assert not (maison / ".claude" / "skills" / "rapport-ventes").exists()  # rien d'écrit sans geste humain


def test_politique_accepter_ne_cree_jamais_d_office(racine, config, vault, maison):
    taches(racine)
    config.interface.propositions = "accepter"
    m, _, _ = passe(config, vault, faux_skill())
    assert proposees(m)[0]["etat"] == "en_attente"


@pytest.mark.parametrize("cas", ["deux", "meme_jour", "routine"])
def test_deux_taches_meme_jour_ou_routine_rien(racine, config, vault, maison, cas):
    if cas == "deux":
        taches(racine, n=2)
    elif cas == "meme_jour":
        taches(racine, jours=["2026-11-10"] * 3)
    else:
        taches(racine, extra="nature: routine\n")
    faux = faux_skill()
    m, _, issues = passe(config, vault, faux)
    assert proposees(m) == [] and issues == [] and faux.lances == []


def test_groupe_couvert_par_un_skill_existant_rien(racine, config, vault, maison):
    ecrire(maison, ".claude/skills/ventes/SKILL.md", "---\nname: ventes\ndescription: Rapport des ventes de la semaine\n---\n")
    taches(racine)
    faux = faux_skill()
    m, _, issues = passe(config, vault, faux)
    assert proposees(m) == [] and issues == [] and faux.lances == []


def test_refus_memorise_jamais_repropose(racine, config, vault, maison):
    taches(racine)
    faux = faux_skill()
    m, _, _ = passe(config, vault, faux)
    m.trancher(proposees(m)[0]["n"], False)
    m2, _, issues = passe(config, vault, faux)
    assert issues == [] and len(faux.lances) == 1 and proposees(m2)[0]["etat"] == "refusee"


def test_acceptation_ecrit_le_skill_et_trace(racine, config, vault, maison):
    taches(racine)
    m, _, _ = passe(config, vault, faux_skill())
    p = m.trancher(proposees(m)[0]["n"], True)
    skill = maison / ".claude" / "skills" / "rapport-ventes" / "SKILL.md"
    assert p["etat"] == "acceptee" and "1. Exporter le tableau." in skill.read_text(encoding="utf-8")
    assert "Skill « rapport-ventes » créé" in logbook_files.read_with_log(vault.tache(p["tache"]).chemin)


def test_redaction_ecartee_memorisee(racine, config, vault, maison):
    taches(racine)
    faux = faux_skill("Rien de réutilisable.\n<skill>\nnom: aucun\n</skill>")
    m, rep, issues = passe(config, vault, faux)
    assert issues[0]["issue"] == "ecarte" and proposees(m) == [] and rep.deja(["r0", "r1", "r2"])


def test_un_agent_ne_propose_pas_de_skill_sans_contenu(racine, config, vault):
    m = Moteur(config, vault, {"faux": FauxHarnais})
    with pytest.raises(Invalide):
        m.proposer("skill", "mere", "mon-skill", de="mere")


def test_echeance_hebdomadaire(racine, config, vault):
    m = Moteur(config, vault, {"faux": FauxHarnais})
    import datetime as dt
    t = {"now": dt.datetime(2026, 12, 2, 9)}
    rep = repetitions.Repetitions(m, horloge=lambda: t["now"])
    assert not rep.echue()  # premier démarrage : le compte part
    t["now"] += dt.timedelta(days=6)
    assert not rep.echue()
    t["now"] += dt.timedelta(days=1)
    assert rep.echue()


def test_analyser_bloc():
    s = repetitions.analyser("<skill>\nnom: Mon-Skill\ndescription: x\ncontenu:\nCorps\n</skill>")
    assert s["nom"] == "mon-skill" and s["contenu"].startswith("---\nname: mon-skill\n")
    assert repetitions.analyser("<skill>\nnom: ../evil\ncontenu:\nx\n</skill>") is None
    assert repetitions.analyser("sans bloc") is None
