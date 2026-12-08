"""Rapport d'avancement du manager (INV-SUPERVISION-1..4) : relevé chiffré et sourcé, échéance, rattrapage unique,
tour du manager (consigne + relevé), « Rapport maintenant » refusé à un agent, comparaison au relevé précédent.
Vault temporaire, harnais factice, horloge injectée."""

import datetime as dt
import json

from fastapi.testclient import TestClient

from conftest import ecrire, tache_md
from goldenbrain import api, config_cles, supervision
from goldenbrain.config import ConfigTelegram
from goldenbrain.config_supervision import ConfigSupervision
from goldenbrain.moteur import Moteur
from goldenbrain.superviseur import Superviseur
from goldenbrain.telegram import Connecteur
from goldenbrain.vigie import Vigie
from test_moteur import executer, finir, moteur

D = dt.datetime
MAINTENANT = D(2026, 12, 5, 10, 0)


class Horloge:
    def __init__(self, t: D):
        self.t = t

    def __call__(self) -> D:
        return self.t


def _fiches(config, racine):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")
    # Fixture : des tâches sans date (aucune preuve d'ancienneté) ; on date celles du scénario.
    return lambda rel, statut="a-faire", extra="", titre="T": ecrire(racine, rel, tache_md(statut, extra, titre))


def _relever(config, vault, faux, cfg=None):
    async def scenario():
        m = moteur(config, vault, faux)
        return supervision.relever(m, MAINTENANT, cfg or ConfigSupervision(frequence="quotidien"))
    return executer(scenario())


def _genres(r):
    return [(c["genre"], c["projet"]) for c in r["constats"]]


def test_periode_calme_aucun_constat(config, vault, faux, racine):
    _fiches(config, racine)("Projets/C1-Alpha/taches/fraiche.md", extra="updated: 2026-12-05\n", titre="Fraîche")
    assert _relever(config, vault, faux)["constats"] == []


def test_projet_bloque_depuis_deux_jours_avec_deux_decisions(config, vault, faux, racine):
    f = _fiches(config, racine)
    f("Projets/C2-Beta/taches/q1.md", "retour-humain", "updated: 2026-12-03\ncommentaire: Quel nom ?\n", "Nom du produit")
    f("Projets/C2-Beta/taches/q2.md", "retour-humain", "updated: 2026-12-03\n", "Choix du prix")
    r = _relever(config, vault, faux)
    d = next(c for c in r["constats"] if c["genre"] == "decisions")
    assert d["projet"] == "C2-Beta" and sorted(d["taches"]) == ["q1", "q2"]
    assert d["chiffres"]["decisions"] == 2 and d["chiffres"]["jours"] == 2 and d["depuis"] == "2026-12-03"
    assert d["chiffres"]["sans_activite_j"] == 2
    assert "Nom du produit" in d["preuve"] and "Choix du prix" in d["preuve"]


def test_tache_bloquee_par_prerequis_et_statut(config, vault, faux, racine):
    f = _fiches(config, racine)
    f("Projets/C1-Alpha/taches/b.md", "bloque", "updated: 2026-12-01\n", "Attend le fournisseur")
    f("Projets/C1-Alpha/taches/p.md", "a-faire", "updated: 2026-12-04\nprerequis: [mere]\n", "Après la mère")
    r = _relever(config, vault, faux)
    bloques = {c["taches"][0]: c for c in r["constats"] if c["genre"] == "bloque"}
    assert bloques["b"]["chiffres"]["jours"] == 4 and "statut bloque" in bloques["b"]["preuve"]
    assert "attend : Mère" in bloques["p"]["preuve"]


def test_tache_en_cours_sans_tour_depuis_n_jours(config, vault, faux, racine):
    _fiches(config, racine)("Projets/C1-Alpha/taches/c.md", "en-cours", "updated: 2026-11-30\n", "Refonte")
    r = _relever(config, vault, faux)
    c = next(c for c in r["constats"] if c["genre"] == "en_cours_sans_tour")
    assert c["taches"] == ["c"] and c["chiffres"]["jours"] == 5 and c["depuis"] == "2026-11-30"


def test_parent_au_dela_de_dix_taches_ouvertes_signal_de_complexite(config, vault, faux, racine):
    f = _fiches(config, racine)
    for i in range(11):
        f(f"Projets/C1-Alpha/taches/f{i}.md", extra='updated: 2026-12-05\nparent: "[[mere]]"\n', titre=f"Fille {i}")
    r = _relever(config, vault, faux)
    c = next(c for c in r["constats"] if c["genre"] == "complexite")
    assert c["chiffres"]["signal"] == "plafond" and c["chiffres"]["ouvertes"] >= 11 and c["taches"] == ["mere"]


def test_avancee_et_lignes_anciennes(config, vault, faux, racine):
    f = _fiches(config, racine)
    f("Projets/C1-Alpha/taches/close.md", "cloture", "updated: 2026-12-05\n", "Livrée")
    p = f("Projets/C1-Alpha/taches/l.md", "a-faire", "updated: 2026-12-05\n", "Avec lignes")
    p.write_text(p.read_text("utf-8") + "\n<!-- orchestrateur:lignes -->\n## Lignes\n- [ ] relancer · 2026-11-01 · Moi\n"
                 "<!-- orchestrateur:lignes-fin -->\n", encoding="utf-8")
    r = _relever(config, vault, faux)
    a = next(c for c in r["constats"] if c["genre"] == "avancee")
    assert a["taches"] == ["close"] and a["chiffres"]["closes"] == 1
    lg = [c for c in r["constats"] if c["genre"] == "lignes_anciennes"]
    assert lg and lg[0]["taches"] == ["l"] and lg[0]["chiffres"]["lignes"] == 1


def test_comparaison_avec_le_releve_precedent():
    bloque = {"genre": "bloque", "projet": "P", "taches": ["b"], "depuis": "2026-12-03", "chiffres": {"jours": 2}, "preuve": "x"}
    autre = {"genre": "bloque", "projet": "P", "taches": ["c"], "depuis": "2026-12-01", "chiffres": {"jours": 4}, "preuve": "y"}
    avant = {"date": "2026-12-04T08:30:00", "constats": [bloque, autre]}
    toujours = {**bloque, "chiffres": {"jours": 4}}
    nouveau = {**bloque, "taches": ["d"]}
    r = supervision.comparer(avant, {"date": "2026-12-06T08:30:00", "constats": [toujours, nouveau]})
    assert [c["evolution"] for c in r["constats"]] == ["toujours", "nouveau"]
    assert [x["taches"] for x in r["leves"]] == [["c"]] and r["precedent"] == "2026-12-04T08:30:00"


# --- échéance, rattrapage, tour du manager ------------------------------------------------
def _superviser(config, vault, faux, frequence, instants, jour="lundi", etat=None, heures=None):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")
    config.supervision = ConfigSupervision(frequence=frequence, jour=jour, consigne="CONSIGNE-DG", heures=heures or [])
    if etat is not None:
        (config.donnees / "etat").mkdir(parents=True, exist_ok=True)
        (config.donnees / "etat" / "supervision.json").write_text(json.dumps(etat), encoding="utf-8")
    h = Horloge(instants[0])

    async def scenario():
        m = moteur(config, vault, faux)
        s = Superviseur(Connecteur(m), horloge=h)
        sortie = []
        for t in instants:
            h.t = t
            sortie.append(await s.examiner_si_du())
            await finir(m)
        return sortie, s
    return executer(scenario())


def test_echeance_quotidienne(config, vault, faux):
    r, _ = _superviser(config, vault, faux, "quotidien",
                       [D(2026, 12, 5, 8, 0), D(2026, 12, 5, 8, 31), D(2026, 12, 5, 12, 0), D(2026, 12, 6, 8, 30)],
                       etat={"derniere": "2026-12-04T08:30:00"})
    assert [x is not None for x in r] == [False, True, False, True]


def test_echeance_hebdomadaire(config, vault, faux):
    # 2026-12-07 est un lundi.
    r, _ = _superviser(config, vault, faux, "hebdo",
                       [D(2026, 12, 6, 9, 0), D(2026, 12, 7, 8, 29), D(2026, 12, 7, 8, 30), D(2026, 12, 9, 9, 0)],
                       etat={"derniere": "2026-11-30T08:30:00"})
    assert [x is not None for x in r] == [False, False, True, False]


def test_deux_echeances_le_meme_jour(config, vault, faux):
    r, _ = _superviser(config, vault, faux, "quotidien",
                       [D(2026, 12, 5, 8, 0), D(2026, 12, 5, 8, 31), D(2026, 12, 5, 12, 0), D(2026, 12, 5, 20, 0),
                        D(2026, 12, 5, 21, 0)], etat={"derniere": "2026-12-04T20:00:00"}, heures=["08:30", "20:00"])
    assert [x is not None for x in r] == [False, True, False, True, False]


def test_rattrapage_unique_apres_deux_echeances_manquees(config, vault, faux):
    # Matin et soir du 5 manqués (poste éteint) : un seul rapport le 6 à 7 h.
    r, s = _superviser(config, vault, faux, "quotidien", [D(2026, 12, 6, 7, 0), D(2026, 12, 6, 7, 1)],
                       etat={"derniere": "2026-12-04T20:00:00"}, heures=["08:30", "20:00"])
    assert [x is not None for x in r] == [True, False] and len(faux.lances) == 1
    assert s.prochaine() == D(2026, 12, 6, 8, 30)


def test_rapport_du_soir_compare_au_matin(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/b.md", tache_md("bloque", "updated: 2026-12-01\n", "Attend le fournisseur"))
    _superviser(config, vault, faux, "quotidien", [D(2026, 12, 5, 8, 30), D(2026, 12, 5, 20, 0)],
                etat={"derniere": "2026-12-04T20:00:00"}, heures=["08:30", "20:00"])
    dossier = config.donnees / "etat" / "supervision"
    soir = json.loads((dossier / "2026-12-05-2000.json").read_text("utf-8"))
    assert (dossier / "2026-12-05-0830.json").is_file()
    assert soir["precedent"] == "2026-12-05T08:30:00" and soir["constats"][0]["evolution"] == "toujours"


def test_heure_seule_vaut_une_liste_d_un_element():
    assert ConfigSupervision(heure="07:00").heures == ["07:00"]
    assert ConfigSupervision(heure="07:00", heures=["20:00", "08:30"]).heures == ["08:30", "20:00"]


def test_desactive_aucun_rapport(config, vault, faux):
    r, s = _superviser(config, vault, faux, "desactive", [D(2026, 12, 5, 9, 0), D(2026, 12, 8, 9, 0)])
    assert r == [None, None] and not faux.lances and s.prochaine() is None


def test_rapport_non_parti_quand_des_taches_sont_inactives_ou_anciennes(config, vault, faux, racine):
    # Régression du 06/12 : `_constat() got multiple values for argument 'taches'` sur le relevé réel, le rapport de
    # 08:30 n'était pas parti (chiffre `taches` homonyme du paramètre).
    f = _fiches(config, racine)
    for i in range(5):
        f(f"Projets/C1-Alpha/taches/v{i}.md", extra="created: 2026-09-01\nupdated: 2026-10-01\n", titre=f"Vieille {i}")
    r = _relever(config, vault, faux)
    inactif = next(c for c in r["constats"] if c["genre"] == "inactif")
    assert inactif["chiffres"]["nombre"] == 5 and len(inactif["taches"]) == 5
    assert any(c["chiffres"].get("signal") == "anciennes" and c["chiffres"]["nombre"] == 5 for c in r["constats"])


def test_premier_demarrage_avant_une_echeance_du_jour_rapport_a_cette_echeance(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/v.md", tache_md(extra="created: 2026-09-01\nupdated: 2026-10-01\n", titre="Vieille"))
    # Démarrage à 07:15 sans état : rattrapage de la veille au soir, puis le rapport de 08:30 part à 08:30.
    r, s = _superviser(config, vault, faux, "quotidien", [D(2026, 12, 6, 7, 15), D(2026, 12, 6, 8, 0), D(2026, 12, 6, 8, 30)],
                       heures=["08:30", "20:00"])
    assert [x is not None for x in r] == [True, False, True] and len(faux.lances) == 2
    assert s.etat["dernier_rapport"].startswith("2026-12-06T08:30") and s.prochaine() == D(2026, 12, 6, 20, 0)


def _releve_en_echec(monkeypatch, echecs: int):
    """Le relevé lève `echecs` fois, puis réussit ; rend le compteur d'appels."""
    appels = []
    vrai = supervision.relever

    def relever(*a, **k):
        appels.append(1)
        if len(appels) <= echecs:
            raise TypeError("relevé cassé")
        return vrai(*a, **k)
    monkeypatch.setattr(supervision, "relever", relever)
    return appels


def test_echec_puis_succes_a_la_reprise_un_rapport(config, vault, faux, monkeypatch):
    appels = _releve_en_echec(monkeypatch, 1)
    r, s = _superviser(config, vault, faux, "quotidien",
                       [D(2026, 12, 6, 8, 30), D(2026, 12, 6, 8, 40), D(2026, 12, 6, 8, 45), D(2026, 12, 6, 9, 0)],
                       etat={"derniere": "2026-12-05T20:00:00"}, heures=["08:30", "20:00"])
    assert [x is not None for x in r] == [False, False, True, False] and len(appels) == 2 and len(faux.lances) == 1
    inc = [i for i in s.m.incidents.liste if i["role"] == "supervision"]
    assert len(inc) == 1 and "relevé cassé" in inc[0]["motif"] and "15 min" in inc[0]["action"]
    assert "echec" not in s.etat and s.etat["derniere"].startswith("2026-12-06T08:45")


def test_deux_echecs_abandon_et_incident_sans_boucle(config, vault, faux, monkeypatch):
    appels = _releve_en_echec(monkeypatch, 99)
    r, s = _superviser(config, vault, faux, "quotidien",
                       [D(2026, 12, 6, 8, 30), D(2026, 12, 6, 8, 45), D(2026, 12, 6, 9, 0), D(2026, 12, 6, 12, 0)],
                       etat={"derniere": "2026-12-05T20:00:00"}, heures=["08:30", "20:00"])
    assert r == [None] * 4 and len(appels) == 2 and not faux.lances
    inc = [i for i in s.m.incidents.liste if i["role"] == "supervision"]
    assert len(inc) == 2 and "abandonné" in inc[1]["action"]
    assert s.prochaine() == D(2026, 12, 6, 20, 0)  # l'échéance suivante part normalement


def test_rattrapage_unique_apres_absence(config, vault, faux):
    # Poste éteint du 1er au 5 : quatre échéances manquées, un seul rapport à la reprise.
    r, _ = _superviser(config, vault, faux, "quotidien", [D(2026, 12, 5, 14, 0), D(2026, 12, 5, 14, 1)],
                       etat={"derniere": "2026-12-01T08:30:00"})
    assert [x is not None for x in r] == [True, False] and len(faux.lances) == 1


def test_le_tour_du_manager_recoit_releve_et_consigne(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/b.md", tache_md("bloque", "updated: 2026-12-01\n", "Attend le fournisseur"))
    r, s = _superviser(config, vault, faux, "quotidien", [D(2026, 12, 5, 9, 0)], etat={"derniere": "2026-12-04T08:30:00"})
    ident = r[0]
    assert ident == s.conn.etat["tache_tri"] and len(faux.lances) == 1
    message = faux.lances[0]["message"]
    assert faux.lances[0]["env"]["ORCH_TACHE"] == ident
    assert "CONSIGNE-DG" in message and "[Relevé de supervision" in message and "Attend le fournisseur" in message
    conserve = json.loads((config.donnees / "etat" / "supervision" / "2026-12-05-0900.json").read_text("utf-8"))
    assert conserve["constats"][0]["evolution"] == "nouveau" and conserve["constats"][0]["genre"] == "bloque"


def test_rapport_suivant_dit_ce_qui_a_bouge(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/b.md", tache_md("bloque", "updated: 2026-12-01\n", "Attend le fournisseur"))
    precedent = {"date": "2026-12-04T08:30:00", "constats": [
        {"genre": "bloque", "projet": "Alpha", "taches": ["b"], "depuis": "2026-12-01", "chiffres": {"jours": 3}, "preuve": "b"},
        {"genre": "bloque", "projet": "Alpha", "taches": ["levee"], "depuis": "2026-12-01", "chiffres": {"jours": 3}, "preuve": "levée"}]}
    dossier = config.donnees / "etat" / "supervision"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "2026-12-04.json").write_text(json.dumps(precedent), encoding="utf-8")
    _superviser(config, vault, faux, "quotidien", [D(2026, 12, 5, 9, 0)], etat={"derniere": "2026-12-04T08:30:00"})
    conserve = json.loads((dossier / "2026-12-05-0900.json").read_text("utf-8"))
    assert conserve["constats"][0]["evolution"] == "toujours" and conserve["constats"][0]["chiffres"]["jours"] == 4
    assert [x["taches"] for x in conserve["leves"]] == [["levee"]]


# --- routes ----------------------------------------------------------------------------------
def test_rapport_maintenant_refuse_a_un_agent_et_reglage_ecrit(config, vault, faux, tmp_path):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text("[serveur]\nport = 8399\n", encoding="utf-8")
    entetes = {"X-Orchestrateur": "1"}
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url="http://127.0.0.1:8399") as client:
        r = client.post("/api/manager/supervision/maintenant", headers={**entetes, "X-Orch-Tache": "mere"})
        assert r.status_code == 409 and not faux.lances
        r = client.put("/api/manager/supervision", headers={**entetes, "X-Orch-Tache": "mere"}, json={"frequence": "quotidien"})
        assert r.status_code == 409
        r = client.put("/api/manager/supervision", headers=entetes, json={"frequence": "hebdo", "heures": ["20:00", "07:15"], "jour": "mardi"})
        assert r.status_code == 200 and r.json()["frequence"] == "hebdo" and r.json()["prochaine"]
        ecrit = config_cles.lire(config.chemin)["supervision"]  # nommage interne : la section neuve s'écrit en anglais (INV-CONFIG-1)
        assert ecrit["frequence"] == "hebdo" and ecrit["heures"] == ["07:15", "20:00"]
        assert client.put("/api/manager/supervision", headers=entetes, json={"frequence": "hebdo", "heures": ["25:00"]}).status_code == 400
        assert client.put("/api/manager/supervision", headers=entetes, json={"frequence": "souvent"}).status_code == 400
        r = client.post("/api/manager/supervision/maintenant", headers=entetes)
        assert r.status_code == 202 and r.json()["tache"]
        assert "constats" in client.get("/api/manager/supervision?releve=true").json()["releve"]


def test_consigne_de_l_exemple_identique_au_defaut():
    from pathlib import Path
    from goldenbrain.config_supervision import CONSIGNE
    exemple = config_cles.lire(Path(__file__).parents[1] / "config.exemple.toml")["supervision"]
    assert ConfigSupervision(**exemple).consigne == CONSIGNE and exemple["frequence"] == "desactive"


def test_la_veille_de_la_vigie_examine_l_echeance(config, vault, faux):
    appels = []

    class FauxSuperviseur:
        async def examiner_si_du(self):
            appels.append(1)

    async def scenario():
        m = moteur(config, vault, faux)
        m.superviseur = FauxSuperviseur()
        await Vigie(m).veiller_une_fois()
    executer(scenario())
    assert appels == [1]
