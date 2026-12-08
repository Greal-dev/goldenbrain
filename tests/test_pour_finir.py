"""« Pour finir » (INV-FINIR-1) : au plus 3 tâches proches de la fin, une classe par fiche, une exclusion par règle,
ordre et plafond, « pas maintenant » = silence `finir_j` jours, aucune fiche modifiée, ligne dans le rapport conservé.
Vault temporaire, harnais factice, horloge injectée."""

import datetime as dt
import hashlib
import json

from fastapi.testclient import TestClient

from conftest import ecrire, tache_md
from orchestrateur import api, fiches, pour_finir
from orchestrateur.config import ConfigTelegram
from orchestrateur.config_supervision import ConfigSupervision
from orchestrateur.moteur import Moteur
from orchestrateur.superviseur import Superviseur
from orchestrateur.telegram import Connecteur
from test_moteur import executer, moteur

D = dt.datetime
MAINTENANT = D(2026, 12, 7, 10, 0)
DOSSIER = "Projets/C9-Finir/taches/"


def _fiche(resultat="", pas=""):
    lignes = [f"- **Résultat** : {resultat}" if resultat else "", f"- **Prochain pas** : {pas}" if pas else ""]
    return f"\n{fiches.DEBUT}\n## Fiche\n" + "\n".join(x for x in lignes if x) + f"\n{fiches.FIN}\n"


def _poser(racine, nom, statut="a-faire", extra="", fiche=""):
    ecrire(racine, f"{DOSSIER}{nom}.md", tache_md(statut, extra, nom.capitalize()) + fiche)


def _six(racine):
    """Un cas par classe, plus les exclusions : agent en cours (testé à part), échéance future, sous-tâche ouverte."""
    ecrire(racine, "Projets/C9-Finir/contexte.md", "---\ntype: contexte\nnom: Finir\n---\n")
    _poser(racine, "livrable", "retour-humain", "updated: 2026-12-02\n", _fiche(resultat="Rapport écrit"))
    _poser(racine, "question", "retour-humain", "updated: 2026-12-05\n", _fiche(pas="Quel prix ? a) 10 b) 20"))
    _poser(racine, "dormante", "a-faire", "updated: 2026-11-10\n")
    _poser(racine, "recente", "a-faire", "updated: 2026-12-03\n")  # active il y a 4 j : pas dormante
    _poser(racine, "future", "a-faire", "updated: 2026-11-01\necheance: 2026-12-20\n")
    _poser(racine, "parente", "a-faire", "updated: 2026-11-01\n")
    _poser(racine, "fille", "a-faire", "updated: 2026-12-06\nparent: parente\n")


def _calculer(config, vault, faux, exclure=(), instant=MAINTENANT):
    async def scenario():
        return pour_finir.calculer(moteur(config, vault, faux), instant, exclure)
    return executer(scenario())


def _empreinte(racine):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(racine.rglob("*.md"))}


def test_une_ligne_par_classe_ordonnee_et_sans_les_exclues(config, vault, faux, racine):
    _six(racine)
    avant = _empreinte(racine)
    lignes = _calculer(config, vault, faux)
    assert [(x["tache"], x["classe"]) for x in lignes] == [("livrable", "livrable"), ("question", "question"),
                                                           ("dormante", "dormante")]
    assert lignes[0]["jours"] == 5 and lignes[0]["depuis"] == "2026-12-02" and lignes[0]["projet"] == "Finir"
    assert _empreinte(racine) == avant  # INV-FINIR-1 : aucune fiche touchée
    assert not (config.donnees / "etat" / "pour_finir.json").exists()  # ni état écrit par un simple calcul


def test_agent_au_travail_et_manager_exclus(config, vault, faux, racine):
    _six(racine)
    assert [x["tache"] for x in _calculer(config, vault, faux, exclure=("livrable",))] == ["question", "dormante"]

    async def scenario():
        m = moteur(config, vault, faux)
        m.etat_de = lambda k: "en_cours" if k == "dormante" else "repos"
        return pour_finir.calculer(m, MAINTENANT)
    assert "dormante" not in [x["tache"] for x in executer(scenario())]


def test_plafond_de_trois_et_tri_par_anciennete(config, vault, faux, racine):
    _six(racine)
    _poser(racine, "vieux", "retour-humain", "updated: 2026-11-20\n", _fiche(resultat="Vieux livrable"))
    _poser(racine, "autre", "retour-humain", "updated: 2026-12-04\n", _fiche(resultat="Autre livrable"))
    lignes = _calculer(config, vault, faux)
    assert [x["tache"] for x in lignes] == ["vieux", "livrable", "autre"]  # trois livrables, le plus ancien d'abord


def test_pas_maintenant_fait_taire_n_jours_puis_revient(config, vault, faux, racine):
    _six(racine)
    avant = _empreinte(racine)

    async def scenario():
        m = moteur(config, vault, faux)
        retour = pour_finir.pas_maintenant(m, "livrable", MAINTENANT.date())
        return retour, [x["tache"] for x in pour_finir.calculer(m, MAINTENANT)], \
            [x["tache"] for x in pour_finir.calculer(m, MAINTENANT + dt.timedelta(days=14))]
    retour, tout_de_suite, apres = executer(scenario())
    assert retour == "2026-12-21" and "livrable" not in tout_de_suite and tout_de_suite[0] == "question"
    assert "livrable" in apres  # silence échu (finir_j = 14)
    assert json.loads((config.donnees / "etat" / "pour_finir.json").read_text("utf-8")) == {"silence": {"livrable": "2026-12-21"}}
    assert _empreinte(racine) == avant


def test_pas_maintenant_tache_inconnue_n_ecrit_rien(config, vault, faux):
    async def scenario():
        m = moteur(config, vault, faux)
        try:
            pour_finir.pas_maintenant(m, "fantome", MAINTENANT.date())
        except Exception as e:
            return type(e).__name__
    assert executer(scenario()) == "NonTrouve"
    assert not (config.donnees / "etat" / "pour_finir.json").exists()


def test_le_rapport_conserve_porte_pour_finir_et_le_silence_s_y_voit(config, vault, faux, racine):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C9-Finir")
    config.supervision = ConfigSupervision(frequence="quotidien")
    _six(racine)

    async def scenario():
        m = moteur(config, vault, faux)
        s = Superviseur(Connecteur(m), horloge=lambda: MAINTENANT)
        premier = s.relever()["pour_finir"]
        pour_finir.pas_maintenant(m, "livrable", MAINTENANT.date())
        return premier, s.relever()["pour_finir"]
    premier, second = executer(scenario())
    assert [x["tache"] for x in premier] == ["livrable", "question", "dormante"]
    assert [x["tache"] for x in second] == ["question", "dormante"]


def test_routes_lecture_et_pas_maintenant_refuse_a_un_agent(config, vault, faux, racine):
    _six(racine)
    entetes = {"X-Orchestrateur": "1"}
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url=f"http://127.0.0.1:{config.port}") as client:
        assert [x["tache"] for x in client.get("/api/manager/supervision/pour-finir").json()["lignes"]][:1] != []
        r = client.post("/api/manager/supervision/pour-finir/livrable/pas-maintenant", headers={**entetes, "X-Orch-Tache": "parente"})
        assert r.status_code == 409
        r = client.post("/api/manager/supervision/pour-finir/livrable/pas-maintenant", headers=entetes)
        assert r.status_code == 200 and r.json()["retour"]
        assert client.post("/api/manager/supervision/pour-finir/fantome/pas-maintenant", headers=entetes).status_code == 404
        assert "livrable" not in [x["tache"] for x in client.get("/api/manager/supervision/pour-finir").json()["lignes"]]


def test_tache_en_attente_jamais_proposee_bloquee_oui(config, vault, faux, racine):
    """Règle « En attente » du 07/12 : `bloque` (ou `en-attente`) sans tour en échec = En attente, écartée ; avec `echec_tour` = Bloqué, éligible."""
    ecrire(racine, "Projets/C9-Finir/contexte.md", "---\ntype: contexte\nnom: Finir\n---\n")
    _poser(racine, "attente", "bloque", "updated: 2026-11-01\n")
    _poser(racine, "attente-nom", "en-attente", "updated: 2026-11-01\n")
    _poser(racine, "attente-qui", "bloque", "updated: 2026-11-01\nwaiting-for: Jean\nechec_tour: boum\n")
    _poser(racine, "bloquee", "bloque", "updated: 2026-11-01\nechec_tour: boum\n")
    assert [x["tache"] for x in _calculer(config, vault, faux)] == ["bloquee"]
