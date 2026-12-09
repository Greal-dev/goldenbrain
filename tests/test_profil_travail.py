"""Profil de travail observé (INV-PROFIL-1, INV-PROFIL-2) : chiffres déterministes sans IA, pause, incognito, texte de
l'utilisateur conservé hors du bloc géré, effacement, aucune fiche touchée, rapport qui actualise, routes humaines.
Vault temporaire, harnais factice, horloge injectée."""

import datetime as dt
import hashlib
import shutil
from dataclasses import replace

from fastapi.testclient import TestClient

from conftest import ecrire, tache_md
from goldenbrain import api, profil_travail
from goldenbrain.config import ConfigTelegram
from goldenbrain.config_supervision import ConfigSupervision
from goldenbrain.moteur import Moteur
from goldenbrain.superviseur import Superviseur
from goldenbrain.telegram import Connecteur
from test_moteur import executer, moteur

D = dt.datetime
MAINTENANT = D(2026, 12, 7, 10, 0)
JOUR = MAINTENANT.date()
DOSSIER = "Projets/C9-Profil/taches/"
ENTETES = {"X-Orchestrateur": "1"}


def _poser(racine, nom, statut="a-faire", extra=""):
    ecrire(racine, f"{DOSSIER}{nom}.md", tache_md(statut, extra, nom.capitalize()))


def _six(racine):
    for bruit in ("Projets/C1-Alpha", "Projets/C2-Beta", "Projets/Sans", "_meta/taches"):  # les chiffres ne portent que sur nos fiches
        shutil.rmtree(racine / bruit)
    ecrire(racine, "Projets/C9-Profil/contexte.md", "---\ntype: contexte\nnom: Profil\n---\n")
    _poser(racine, "close-recente", "fait", "updated: 2026-12-05\n")        # période 0
    _poser(racine, "close-ancienne", "fait", "updated: 2026-11-25\n")       # période 1 (12 jours)
    _poser(racine, "abandonnee", "abandonne", "updated: 2026-12-01\n")      # période 0, abandon
    _poser(racine, "dormante", "a-faire", "updated: 2026-11-10\n")          # 27 jours : dormante
    _poser(racine, "attend", "retour-humain", "updated: 2026-12-05\n")      # attend l'utilisateur
    _poser(racine, "secrete", "a-faire", "updated: 2026-11-01\nobserver: non\n")  # incognito


def _empreinte(racine):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(racine.rglob("*.md"))}


def _calculer(config, vault, faux, exclure=()):
    async def scenario():
        return profil_travail.calculer(moteur(config, vault, faux), JOUR, exclure)
    return executer(scenario())


def _actualiser(config, vault, faux, jour=JOUR):
    async def scenario():
        m = moteur(config, vault, faux)
        profil_travail.actualiser(m, jour)
        return profil_travail.lire(m)
    return executer(scenario())


def test_rythme_traine_et_incognito_chiffres(config, vault, faux, racine):
    _six(racine)
    d = _calculer(config, vault, faux)
    assert d["rythme"][0]["clotures"] == 1 and d["rythme"][0]["abandons"] == 1
    assert d["rythme"][1]["clotures"] == 1 and d["rythme"][2]["clotures"] == 0
    assert d["traine"]["ouvertes"] == 2 and d["traine"]["attendent"] == 1 and d["traine"]["dormantes"] == 1
    assert d["traine"]["anciennes"][0]["tache"] == "dormante" and d["traine"]["anciennes"][0]["jours"] == 27
    assert d["incognito"] == 1  # comptée, jamais détaillée


def test_incognito_n_apparait_dans_aucun_chiffre_ni_dans_le_texte(config, vault, faux, racine):
    _six(racine)
    texte = _actualiser(config, vault, faux)["contenu"]
    assert "secrete" not in texte.lower() and "dormante" in texte.lower()


def test_meme_entree_memes_octets_et_aucune_fiche_touchee(config, vault, faux, racine):
    _six(racine)
    avant = _empreinte(racine)
    premier = _actualiser(config, vault, faux)["contenu"]
    assert _actualiser(config, vault, faux)["contenu"] == premier  # INV-PROFIL-1 : déterministe
    hors_profil = {k: v for k, v in _empreinte(racine).items() if "goldenbrain" not in k}
    assert hors_profil == avant  # aucune fiche de tâche modifiée


def test_le_profil_est_dans_le_vault_et_porte_les_trois_sections(config, vault, faux, racine):
    _six(racine)
    p = _actualiser(config, vault, faux)
    assert p["existe"] and p["chemin"] == "_meta/goldenbrain/profil-travail.md"
    assert (racine / p["chemin"]).is_file()
    assert p["contenu"].count(profil_travail.DEBUT) == 1 and p["contenu"].count(profil_travail.FIN) == 1
    assert p["contenu"].count("\n## ") == 3


def test_pause_ne_calcule_ni_n_ecrit_rien(config, vault, faux, racine):
    _six(racine)
    config.supervision = replace(config.supervision, observer=False)
    p = _actualiser(config, vault, faux)
    assert not p["existe"] and p["observer"] is False
    assert not (config.donnees / "etat" / "profil-travail.json").exists()


def test_texte_de_l_utilisateur_hors_du_bloc_est_conserve(config, vault, faux, racine):
    _six(racine)
    _actualiser(config, vault, faux)
    cible = racine / profil_travail.CHEMIN
    courant = cible.read_text(encoding="utf-8").replace(profil_travail.DEBUT, "Ma note du matin.\n\n" + profil_travail.DEBUT)
    cible.write_text(courant + "\nMa note de fin.\n", encoding="utf-8")
    texte = _actualiser(config, vault, faux, JOUR + dt.timedelta(days=1))["contenu"]
    assert "Ma note du matin." in texte and "Ma note de fin." in texte
    assert texte.count(profil_travail.DEBUT) == 1
    assert "updated: 2026-12-08" in texte  # seule la ligne updated: du frontmatter est recalée


def test_evolution_compare_la_photo_de_sept_jours(config, vault, faux, racine):
    _six(racine)
    _actualiser(config, vault, faux, JOUR - dt.timedelta(days=7))
    _poser(racine, "nouvelle", "a-faire", "updated: 2026-12-07\n")
    d = _calculer(config, vault, faux)
    assert d["photo"]["ouvertes"] == 3
    texte = _actualiser(config, vault, faux)["contenu"]
    assert "+1" in texte  # une tâche ouverte de plus qu'il y a 7 jours


def test_effacer_supprime_le_fichier_et_les_photos(config, vault, faux, racine):
    _six(racine)
    _actualiser(config, vault, faux)

    async def scenario():
        m = moteur(config, vault, faux)
        return profil_travail.effacer(m), profil_travail.effacer(m)
    premier, second = executer(scenario())
    assert premier is True and second is False
    assert not (racine / profil_travail.CHEMIN).exists()
    assert not (config.donnees / "etat" / "profil-travail.json").exists()


def test_profil_trop_long_refuse(config, vault, faux):
    async def scenario():
        try:
            profil_travail.ecrire(moteur(config, vault, faux), "x" * (profil_travail.TAILLE_MAX + 1))
        except Exception as e:
            return type(e).__name__
    assert executer(scenario()) == "Invalide"


def test_le_rapport_actualise_le_profil_et_un_echec_n_empeche_pas_le_rapport(config, vault, faux, racine, monkeypatch):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C9-Profil")
    config.supervision = ConfigSupervision(frequence="quotidien")
    _six(racine)

    async def scenario():
        s = Superviseur(Connecteur(moteur(config, vault, faux)), horloge=lambda: MAINTENANT)
        s.relever()  # sans observer : n'écrit rien
        a = (racine / profil_travail.CHEMIN).exists()
        s.relever(True)
        b = (racine / profil_travail.CHEMIN).exists()
        monkeypatch.setattr(profil_travail, "actualiser", lambda *a, **k: 1 / 0)
        return a, b, s.relever(True)
    avant, apres, releve = executer(scenario())
    assert (avant, apres) == (False, True) and releve  # le relevé survit à l'échec d'observation


def test_routes_lecture_pause_incognito_et_refus_a_un_agent(config, vault, faux, racine):
    _six(racine)
    agent = {**ENTETES, "X-Orch-Tache": "attend"}
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url=f"http://127.0.0.1:{config.port}") as c:
        base = "/api/manager/supervision/profil"
        assert c.get(base).json()["existe"] is False
        assert c.put(base, json={"contenu": "mon texte"}, headers=agent).status_code == 409
        assert c.put(base, json={"contenu": "mon texte"}, headers=ENTETES).json()["contenu"] == "mon texte"
        assert c.put(f"{base}/pause", json={"observer": False}, headers=agent).status_code == 409
        assert c.put(f"{base}/pause", json={"observer": False}, headers=ENTETES).json()["observer"] is False
        assert config.supervision.observer is False
        assert c.put(f"{base}/taches/dormante", json={"incognito": True}, headers=agent).status_code == 409
        assert c.put(f"{base}/taches/dormante", json={"incognito": True}, headers=ENTETES).status_code == 200
        assert "observer: non" in (racine / f"{DOSSIER}dormante.md").read_text(encoding="utf-8")
        assert c.put(f"{base}/taches/dormante", json={"incognito": False}, headers=ENTETES).status_code == 200
        assert "observer" not in (racine / f"{DOSSIER}dormante.md").read_text(encoding="utf-8")
        assert c.delete(base, headers=agent).status_code == 409
        assert c.delete(base, headers=ENTETES).json() == {"efface": True}
