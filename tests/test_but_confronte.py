"""But confronté à la fiche (INV-BUT-3) : une tâche terminée par son agent dont le but n'est pas confirmé reçoit dans
« Pour finir » un pas de vérification (jamais une clôture) ; « But tenu » est un geste humain ; le `but:` d'un projet
part en `/goal` au premier tour de son chat. Vault temporaire, harnais factice, horloge injectée."""

import hashlib

from conftest import ecrire
from goldenbrain import buts, fiches, langues, pour_finir, supervision
from goldenbrain.config_supervision import ConfigSupervision
from test_buts import BUT, _goal
from test_moteur import executer, finir, moteur
from test_pilotage import H, PROJET, attendre_inactif, client  # noqa: F401 (fixture)
from test_pour_finir import DOSSIER, MAINTENANT, _calculer, _empreinte, _poser


def _terminee(racine, nom, extra="", fiche=""):
    """Terminée par son agent : `fait` avec une session (Vault.a_valider)."""
    _poser(racine, nom, "fait", f"updated: 2026-12-03\nsession: s-{nom}\n{extra}", fiche)


def _but(nom="but"):
    return f'but: "{BUT}"\n'


def test_terminee_au_but_non_confirme_recoit_un_pas_de_verification(config, vault, faux, racine):
    ecrire(racine, "Projets/C9-Finir/contexte.md", "---\ntype: contexte\nnom: Finir\n---\n")
    _terminee(racine, "avec", _but())
    _terminee(racine, "sans")  # pas de but : rien à confronter
    _terminee(racine, "confirmee", _but() + "but_verifie: 2026-12-04\n")
    _poser(racine, "validee", "fait", "updated: 2026-12-03\n" + _but())  # fait à la main, sans session : déjà validée
    avant = _empreinte(racine)
    lignes = _calculer(config, vault, faux)
    assert [(x["tache"], x["classe"], x["but"]) for x in lignes] == [("avec", "but", BUT)]
    assert _empreinte(racine) == avant  # INV-BUT-3 : il propose, aucune fiche ni statut ne change
    assert "but" in pour_finir.CLASSES and langues.t("pour_finir.pas_but", but=BUT)


def test_la_classe_but_passe_avant_la_dormance_et_apres_la_question(config, vault, faux, racine):
    ecrire(racine, "Projets/C9-Finir/contexte.md", "---\ntype: contexte\nnom: Finir\n---\n")
    _terminee(racine, "avec", _but())
    _poser(racine, "dormante", "a-faire", "updated: 2026-11-10\n")
    _poser(racine, "question", "retour-humain", "updated: 2026-12-05\n", "\n" + fiches.DEBUT + "\n## Fiche\n- **Prochain pas** : Quel prix ? a) 10 b) 20\n" + fiches.FIN + "\n")
    assert [x["classe"] for x in _calculer(config, vault, faux)] == ["question", "but", "dormante"]


def test_releve_atteint_seulement_si_confirme(config, vault, faux, racine):
    _terminee(racine, "avec", _but())
    _terminee(racine, "confirmee", _but() + "but_verifie: 2026-12-04\n")
    _poser(racine, "manuelle", "fait", "updated: 2026-12-03\n" + _but())

    async def scenario():
        return supervision.relever(moteur(config, vault, faux), MAINTENANT, ConfigSupervision(frequence="quotidien"))
    par = {x["tache"]: x for x in executer(scenario())["buts"]}
    assert (par["avec"]["atteint"], par["avec"]["a_verifier"]) == (False, True)
    assert (par["confirmee"]["atteint"], par["confirmee"]["a_verifier"]) == (True, False)
    assert (par["manuelle"]["atteint"], par["manuelle"]["a_verifier"]) == (True, False)
    assert "a_verifier" in ConfigSupervision().consigne


def test_confirmer_est_un_geste_humain_sans_changement_de_statut(client, racine):  # noqa: F811
    _terminee(racine, "avec", _but())
    _terminee(racine, "sans")
    assert client.post("/api/taches/sans/but/verifie", headers=H).status_code == 400  # aucun but à confirmer
    refus = client.post("/api/taches/avec/but/verifie", headers={**H, "X-Orch-Tache": "une-autre"})
    assert refus.status_code == 409 and langues.t("serveur.but.agent") in refus.text
    assert "but_verifie" not in fiches.lire(racine / DOSSIER / "avec.md")
    r = client.post("/api/taches/avec/but/verifie", headers=H)
    assert r.status_code == 200 and r.json()["statut"] == "fait" and r.json()["frontmatter"]["but_verifie"]
    texte = fiches.lire(racine / DOSSIER / "avec.md")
    assert "statut: fait" in texte and "but_verifie:" in texte


def test_changer_le_but_efface_la_confirmation(client, racine):  # noqa: F811
    _terminee(racine, "avec", _but() + "but_verifie: 2026-12-04\n")
    assert client.post("/api/taches/avec/but", headers=H, json={"but": BUT}).json()["frontmatter"]["but_verifie"] == "2026-12-04"
    r = client.post("/api/taches/avec/but", headers=H, json={"but": "Autre but — atteint quand autre chose"})
    assert "but_verifie" not in r.json()["frontmatter"]
    assert "but_verifie" not in fiches.lire(racine / DOSSIER / "avec.md")


def test_but_du_projet_part_en_goal_au_premier_tour_du_chat(client, faux, racine, monkeypatch):  # noqa: F811
    _goal(faux, monkeypatch)
    ecrire(racine, f"{PROJET}/contexte.md", f'---\ntype: contexte\ncasquette: C1-Pro\nnom: Alpha\nbut: "{BUT}"\n---\n')
    ident = client.post("/api/pilotage", headers=H, json={"noeud": PROJET, "texte": "où en est-on ?"}).json()["tache"]
    attendre_inactif(client, ident)
    assert faux.lances[0]["message"] == f"/goal {BUT}"  # seul, puis le message de l'utilisateur
    assert "où en est-on ?" in faux.lances[1]["message"] and not faux.lances[1]["message"].startswith("/goal")


def test_sans_but_de_projet_le_chat_ne_change_pas(client, faux):  # noqa: F811
    ident = client.post("/api/pilotage", headers=H, json={"noeud": PROJET, "texte": "où en est-on ?"}).json()["tache"]
    attendre_inactif(client, ident)
    assert len(faux.lances) == 1 and not faux.lances[0]["message"].startswith("/goal")


def test_but_du_projet_ignore_pour_une_tache_ordinaire(config, vault, faux, racine):
    ecrire(racine, f"{PROJET}/contexte.md", f'---\ntype: contexte\ncasquette: C1-Pro\nnom: Alpha\nbut: "{BUT}"\n---\n')
    assert buts.du_projet(vault, vault.tache("mere")) == ""  # le but d'un projet n'est pas celui de chaque tâche
    assert hashlib.sha256(b"").hexdigest() and finir  # (import utilisé par les fixtures du module)
