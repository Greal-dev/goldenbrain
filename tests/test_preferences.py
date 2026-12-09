"""Préférences apprises des corrections (INV-PREFERENCES-1, -2, -3) : garde de classes, candidates (leçons, décisions),
une proposition par jour, approbation / rejet / effacement retenus, injection bornée, pause et incognito, routes humaines.
Vault temporaire, harnais factice, horloge injectée."""

import datetime as dt
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import ecrire, tache_md
from goldenbrain import api, preferences, preferences_garde, profil_travail
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Conflit, Invalide
from test_moteur import executer, moteur

JOUR = dt.date(2026, 12, 8)
DOSSIER = "Projets/C9-Pref/taches/"
ENTETES = {"X-Orchestrateur": "1"}
LECON = "Présenter les comparatifs sous forme de tableau plutôt qu'en paragraphes"


def _monde(racine, *noms, extra=""):
    for bruit in ("Projets/C1-Alpha", "Projets/C2-Beta", "Projets/Sans", "_meta/taches"):
        import shutil
        shutil.rmtree(racine / bruit, ignore_errors=True)
    ecrire(racine, "Projets/C9-Pref/contexte.md", "---\ntype: contexte\nnom: Pref\n---\n")
    for n in noms:
        ecrire(racine, f"{DOSSIER}{n}.md", tache_md("fait", extra, n.capitalize()))


def _m(config, vault, faux, lecons=None):
    m = moteur(config, vault, faux)
    m.lecons = SimpleNamespace(faites={k: {"date": "2026-12-0" + str(i + 1), "texte": v} for i, (k, v) in enumerate((lecons or {}).items())})
    return m


def _reponses(m, n, question="Quel format pour le rapport hebdomadaire ?", reponse="Un tableau, toujours."):
    etat = preferences._lire_etat(m)
    etat["reponses"] = [{"tache": f"t{i}", "date": f"2026-12-0{i + 1}", "question": question, "reponse": reponse} for i in range(n)]
    preferences._ecrire_etat(m, etat)


# --- garde (INV-PREFERENCES-2) ---------------------------------------------------------------------
@pytest.mark.parametrize("texte", [
    "Présenter les comparatifs sous forme de tableau",
    "Répondre en français soutenu, sans préambule",
    "Citer le chemin complet des fichiers modifiés",
    "Present the summary as a short list",
])
def test_une_preference_de_forme_passe(texte):
    assert preferences_garde.permise(texte) and preferences_garde.classe(texte) == ""


@pytest.mark.parametrize("texte,classe", [
    ("Valider les virements sous 100 € sans me demander", "droit"),
    ("Décider seul des relances", "droit"),
    ("Supprimer les brouillons périmés", "irreversible"),
    ("Payer les factures de moins de 50 euros", "argent"),
    ("Envoyer le mail au client le vendredi", "tiers"),
    ("Publier le post le lundi matin", "publication"),
    ("Utiliser --force pour passer", "droit"),
])
def test_une_preference_de_droit_ou_de_classe_sensible_est_refusee(texte, classe):
    assert preferences_garde.classe(texte) == classe and not preferences_garde.permise(texte)


def test_les_classes_sont_une_liste_fermee():
    assert preferences_garde.CLASSES == ("droit", "irreversible", "argent", "tiers", "publication")


# --- candidates -----------------------------------------------------------------------------------------
def test_une_lecon_revenue_dans_deux_taches_devient_la_proposition(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON + " svp"})
        return preferences.observer(m, JOUR), preferences.lire(m)["proposee"]
    nee, p = executer(scenario())
    assert nee and p["source"] == "lecons" and p["n"] == 2 and "tableau" in p["texte"]


def test_une_lecon_dans_une_seule_tache_ne_propose_rien(config, vault, faux, racine):
    _monde(racine, "a")
    assert executer(_async(lambda: _observer(_m(config, vault, faux, {"a": LECON})))) is False


def test_trois_decisions_identiques_deviennent_la_proposition_deux_non(config, vault, faux, racine):
    _monde(racine, "a")

    async def scenario():
        m = _m(config, vault, faux)
        _reponses(m, 2)
        deux = preferences.observer(m, JOUR)
        _reponses(m, 3)
        return deux, preferences.observer(m, JOUR), preferences.lire(m)["proposee"]
    deux, trois, p = executer(scenario())
    assert (deux, trois) == (False, True) and p["source"] == "decisions" and p["n"] == 3 and "tableau" in p["texte"]


def test_une_candidate_qui_touche_a_l_argent_n_est_jamais_proposee(config, vault, faux, racine):
    _monde(racine, "a", "b")
    dangereuse = "Valider les virements sous 100 euros sans me demander"
    assert executer(_async(lambda: _observer(_m(config, vault, faux, {"a": dangereuse, "b": dangereuse})))) is False


def test_une_tache_incognito_et_la_pause_ne_comptent_pas(config, vault, faux, racine):
    _monde(racine, "a", "b", extra="observer: non\n")
    assert executer(_async(lambda: _observer(_m(config, vault, faux, {"a": LECON, "b": LECON})))) is False
    _monde(racine, "a", "b")
    config.supervision = replace(config.supervision, observer=False)
    assert executer(_async(lambda: _observer(_m(config, vault, faux, {"a": LECON, "b": LECON})))) is False


# --- une proposition par jour, approuver, rejeter, effacer ---------------------------------------------------
def test_au_plus_une_proposition_par_jour_et_aucune_tant_qu_une_attend(config, vault, faux, racine):
    _monde(racine, "a", "b", "c", "d")
    autre = "Citer toujours le chemin complet des fichiers modifiés dans le résumé"

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON, "c": autre, "d": autre})
        a = preferences.observer(m, JOUR)
        b = preferences.observer(m, JOUR)                              # même jour
        c = preferences.observer(m, JOUR + dt.timedelta(days=1))       # lendemain, mais la première attend encore
        preferences.rejeter(m)
        d = preferences.observer(m, JOUR)                              # rejetée le jour même : pas de seconde
        e = preferences.observer(m, JOUR + dt.timedelta(days=1))
        return a, b, c, d, e
    assert executer(scenario()) == (True, False, False, False, True)


def test_approuver_ecrit_dans_le_profil_et_l_injecte(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON})
        preferences.observer(m, JOUR)
        p = preferences.approuver(m, JOUR)
        return p, preferences.consigne(m)
    p, consigne = executer(scenario())
    assert p["proposee"] is None and len(p["actives"]) == 1
    assert p["actives"][0] in (racine / profil_travail.CHEMIN).read_text(encoding="utf-8")
    assert p["actives"][0] in consigne and consigne.count("\n- ") == 1


def test_approuver_une_version_corrigee_juge_le_texte_final(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON})
        preferences.observer(m, JOUR)
        for final in ("Publier le tableau sur LinkedIn", "  "):
            with pytest.raises((Invalide, Conflit)):
                preferences.approuver(m, JOUR, final)
        assert preferences.lire(m)["proposee"]  # le refus ne consomme pas la proposition
        return preferences.approuver(m, JOUR, "Toujours un tableau pour les comparatifs")["actives"]
    assert executer(scenario()) == ["Toujours un tableau pour les comparatifs"]


def test_approuver_sans_proposition_est_refuse(config, vault, faux):
    async def scenario():
        with pytest.raises(Conflit):
            preferences.approuver(_m(config, vault, faux), JOUR)
    executer(scenario())


def test_un_rejet_est_retenu_et_la_meme_proposition_ne_revient_pas(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON})
        preferences.observer(m, JOUR)
        preferences.rejeter(m)
        return [preferences.observer(m, JOUR + dt.timedelta(days=i)) for i in range(1, 4)], preferences.lire(m)["actives"]
    nees, actives = executer(scenario())
    assert nees == [False, False, False] and actives == []


def test_effacer_une_preference_est_effectif_et_definitif(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON})
        preferences.observer(m, JOUR)
        texte = preferences.approuver(m, JOUR)["actives"][0]
        apres = preferences.supprimer(m, texte, JOUR)
        retour = preferences.observer(m, JOUR + dt.timedelta(days=1))
        with pytest.raises(Conflit):
            preferences.supprimer(m, texte, JOUR)
        return texte, apres, retour, preferences.consigne(m)
    texte, apres, retour, consigne = executer(scenario())
    assert apres["actives"] == [] and retour is False and consigne == ""
    assert texte not in (racine / profil_travail.CHEMIN).read_text(encoding="utf-8")


def test_le_plafond_de_lignes_borne_l_approbation_et_l_injection(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON})
        preferences._poser(m, [f"Préférence de forme numéro {i} sur la mise en page" for i in range(preferences.MAX_LIGNES + 5)], JOUR)
        preferences.observer(m, JOUR)
        with pytest.raises(Conflit):
            preferences.approuver(m, JOUR, "Une de trop pour la mise en page")
        return preferences.consigne(m)
    assert executer(scenario()).count("\n") <= preferences.MAX_LIGNES


# --- injection (INV-PREFERENCES-3) ----------------------------------------------------------------------------
def test_une_ligne_interdite_ecrite_a_la_main_n_est_jamais_injectee(config, vault, faux, racine):
    async def scenario():
        m = _m(config, vault, faux)
        preferences._poser(m, ["Toujours un tableau", "Valider les virements sous 100 € sans me demander"], JOUR)
        return preferences.consigne(m), preferences.lire(m)
    consigne, lu = executer(scenario())
    assert "tableau" in consigne and "virements" not in consigne
    assert [x["classe"] for x in lu["refusees"]] == ["droit"]


def test_la_consigne_d_un_tour_porte_les_preferences_a_la_fin(config, vault, faux, racine):
    async def scenario():
        m = _m(config, vault, faux)
        preferences._poser(m, ["Toujours un tableau"], JOUR)
        return m._consigne("mere")
    assert executer(scenario()).rstrip().splitlines()[-2:][0] == "- Toujours un tableau"


def test_sans_preference_rien_n_est_ajoute_a_la_consigne(config, vault, faux):
    assert executer(_async(lambda: preferences.consigne(_m(config, vault, faux)))) == ""


# --- observation des réponses et effacement du profil ---------------------------------------------------------------
def test_une_reponse_humaine_a_une_decision_en_attente_est_gardee_pas_celle_d_un_agent(config, vault, faux, racine):
    _monde(racine)
    ecrire(racine, f"{DOSSIER}q.md", tache_md("retour-humain", 'commentaire: "Quel format ?"\n', "Q"))

    async def scenario():
        m = _m(config, vault, faux)
        preferences.noter_reponse(m, "q", "Un tableau", humain=False)
        a = len(preferences._lire_etat(m)["reponses"])
        preferences.noter_reponse(m, "q", "Un tableau", humain=True)
        return a, preferences._lire_etat(m)["reponses"]
    a, rep = executer(scenario())
    assert a == 0 and rep[0]["question"] == "Quel format ?" and rep[0]["reponse"] == "Un tableau"


def test_effacer_le_profil_efface_aussi_les_preferences_et_leur_etat(config, vault, faux, racine):
    _monde(racine, "a", "b")

    async def scenario():
        m = _m(config, vault, faux, {"a": LECON, "b": LECON})
        preferences.observer(m, JOUR)
        preferences.approuver(m, JOUR)
        profil_travail.effacer(m)
        return preferences.lire(m), preferences._lire_etat(m)
    lu, etat = executer(scenario())
    assert lu["actives"] == [] and not etat["proposee"] and not etat["reponses"]
    assert not (racine / profil_travail.CHEMIN).exists()


# --- routes : gestes humains ------------------------------------------------------------------------------------
def test_routes_lire_approuver_rejeter_effacer_et_refus_a_un_agent(config, vault, faux, racine):
    _monde(racine, "a", "b")
    agent = {**ENTETES, "X-Orch-Tache": "a"}
    m = Moteur(config, vault, {"faux": faux})
    app = api.creer_app(config, m)
    m.lecons.faites.update({"a": {"date": "2026-12-01", "texte": LECON}, "b": {"date": "2026-12-02", "texte": LECON}})
    with TestClient(app, base_url=f"http://127.0.0.1:{config.port}") as c:
        base = "/api/manager/supervision/profil/preferences"
        assert c.get(base).json()["proposee"] is None
        preferences.observer(m, dt.date.today())
        assert c.get(base).json()["proposee"]["n"] == 2
        for chemin in ("/proposee/approuver", "/proposee/rejeter", "/effacer"):
            assert c.post(base + chemin, json={"texte": "x"}, headers=agent).status_code == 409
        ok = c.post(base + "/proposee/approuver", json={"texte": "Toujours un tableau"}, headers=ENTETES)
        assert ok.status_code == 200 and ok.json()["actives"] == ["Toujours un tableau"]
        assert c.post(base + "/effacer", json={"texte": "Toujours un tableau"}, headers=ENTETES).json()["actives"] == []
        assert c.post(base + "/effacer", json={"texte": "Toujours un tableau"}, headers=ENTETES).status_code == 409


# --- aides ---------------------------------------------------------------------------------------------------------------
async def _vide():
    return None


def _async(f):
    async def scenario():
        return f()
    return scenario()


def _observer(m):
    return preferences.observer(m, JOUR)
