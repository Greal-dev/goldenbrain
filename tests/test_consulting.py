"""Consultant mobilisé sur un projet : équipe de départ, geste, rapport borné à 300 mots (INV-CONSULTING-1)."""

import asyncio
import re
import time
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, api_interface, cli, consulting, fiches, identite_agent
from goldenbrain.config import ConfigRole
from goldenbrain.equipe import CONSULTANT, Equipe, s_applique
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Conflit
from conftest import scenario_ok

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
PROJECT = "Projets/C1-Alpha"
REPORT = ("**Le projet doit choisir.**\n\n## État\nTrop de fronts. Fermez-en deux.\n\n"
          "## Décisions clés\n- Arrêter le lot B.")


@pytest.fixture(autouse=True)
def role_engine(config):
    config.moteurs_par_role[consulting.ROLE] = ConfigRole(harnais="faux", modele="m")


@pytest.fixture
def client(config, vault, faux):
    engine = Moteur(config, vault, {"faux": faux})
    with TestClient(api.creer_app(config, engine), base_url=BASE) as c:
        c.engine = engine
        yield c


def read(client, node=PROJECT):
    return client.get(f"/api/consulting?node={urllib.parse.quote(node)}")


def call(client, node=PROJECT, headers=H):
    return client.post("/api/consulting", headers=headers, json={"node": node})


def wait_end(client, node=PROJECT):
    for _ in range(300):
        if not (state := read(client, node).json())["running"]:
            return state
        time.sleep(0.01)
    raise AssertionError("mission non terminée")


def replies(faux, *texts):
    """Une réponse (ou une panne) par tour : le double relit `scenario` à chaque lancement."""
    queue = list(texts)

    class Sequenced(faux):
        async def lancer(self, message, **kw):
            text = queue.pop(0) if len(queue) > 1 else queue[0]
            type(self).scenario = [text] if isinstance(text, Exception) else scenario_ok(rendu=text)
            async for event in super().lancer(message, **kw):
                yield event
    return Sequenced


def files(racine, node=PROJECT):
    return sorted(p.name for p in (racine / node / "rapports").glob("*.md"))


# --- équipe de départ ------------------------------------------------------------------------
def test_consultant_dans_l_equipe_de_depart_actif_mais_jamais_declenche_seul(tmp_path):
    team = Equipe(tmp_path / "equipe")
    team.amorcer()
    persona = team.lire(consulting.PERSONA)
    assert set(CONSULTANT) == {consulting.PERSONA}
    assert persona["actif"] and persona["nom"] == "Consultant MBB" and not persona["conduct"]
    assert not s_applique(persona, "Préparer", {}, "C1", PROJECT)
    for angle in ("Stratégie", "Marketing", "Efficacité opérationnelle"):
        assert angle in persona["mandat"]


def test_consultant_ajoute_a_une_equipe_existante_puis_jamais_retabli(tmp_path):
    team = Equipe(tmp_path / "equipe")
    team.ecrire("dev", {"nom": "Dev"})
    (tmp_path / "equipe" / ".amorce-conduite").touch()  # poste déjà amorcé avant le consultant
    team.amorcer()
    assert {x["id"] for x in team.lister()} == {"dev", consulting.PERSONA}
    team.retirer(consulting.PERSONA)
    team.amorcer()
    assert {x["id"] for x in team.lister()} == {"dev"}


# --- le geste et le rapport ------------------------------------------------------------------
def test_un_geste_rend_un_rapport_note_dans_le_projet(client, faux, racine):
    faux.scenario = scenario_ok(rendu=REPORT)
    assert read(client).json() == {"node": PROJECT, "running": False, "error": "", "report": None}
    assert not faux.lances and not (racine / PROJECT / "rapports").exists()  # lire ne lance ni ne crée rien
    before = {p: p.read_bytes() for p in (racine / PROJECT).rglob("*.md")}
    r = call(client)
    assert r.status_code == 202, r.text
    state = wait_end(client)
    report = state["report"]
    assert state["error"] == "" and report["path"].startswith(f"{PROJECT}/rapports/")
    assert report["path"].endswith("-consultant-mbb.md") and "Fermez-en deux." in report["text"]
    text = fiches.lire(racine / report["path"])
    fm = fiches.frontmatter(text)
    assert fm["type"] == "note-projet" and str(fm["created"]) == report["date"] and fm["projet"] == "C1-Alpha"
    assert len(faux.lances) == 1  # un seul tour
    assert {p: p.read_bytes() for p in before} == before  # ni la fiche de contexte ni les tâches ne bougent


def test_la_mission_porte_le_contexte_les_taches_et_le_mandat(client, faux):
    faux.scenario = scenario_ok(rendu=REPORT)
    call(client)
    wait_end(client)
    launch = faux.lances[-1]
    assert "nom: Alpha" in launch["message"]  # fiche de contexte
    for title in ("Mère", "Enfant", "Petit"):
        assert title in launch["message"]
    assert "Doublon Beta" not in launch["message"]  # rien d'un autre projet
    headings = ("État", "Opportunités", "Faiblesses", "Points en suspens qui coûtent", "Décisions clés")
    places = [launch["message"].index(f"« ## {h} »") for h in headings]
    assert places == sorted(places)  # la trame demandée, dans son ordre
    assert "stratégie, marketing, efficacité opérationnelle" in launch["message"]
    assert "McKinsey" in launch["consigne"] and "lecture seule" in launch["consigne"]
    assert launch["session"] is None  # tour éphémère


def test_second_rapport_du_jour_n_ecrase_pas_le_premier(client, faux, racine):
    for text in ("**Premier.**", "**Second.**"):
        faux.scenario = scenario_ok(rendu=text)
        call(client)
        state = wait_end(client)
    assert len(files(racine)) == 2 and "Second." in state["report"]["text"]  # INV-VAULT-2 ; le plus récent s'affiche


# --- 300 mots au plus ------------------------------------------------------------------------
def test_rapport_trop_long_condense_une_fois(config, vault, faux, racine):
    double = replies(faux, "mot " * 800, REPORT)
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": double})), base_url=BASE) as c:
        call(c)
        state = wait_end(c)
    assert "Fermez-en deux." in state["report"]["text"] and state["report"]["words"] <= 300
    assert len(double.lances) == 2 and "800 mots" in double.lances[1]["message"]


def test_rapport_toujours_trop_long_est_coupe_a_300_mots(client, faux, racine):
    faux.scenario = scenario_ok(rendu="## Stratégie\n" + "Une phrase de six mots ici. " * 200 + "\n\n## Marketing\nFin.")
    call(client)
    state = wait_end(client)
    body = fiches.decouper(fiches.lire(racine / state["report"]["path"]))[3]
    assert len(faux.lances) == 2  # une condensation demandée, pas davantage
    assert 250 < consulting.count_words(body) <= 300 and state["report"]["words"] <= 300  # titre compris
    assert body.rstrip().endswith("ici.\n\n## Marketing\nFin.")  # phrase entière, rubrique suivante gardée


def test_condensation_en_echec_garde_le_premier_texte_coupe(config, vault, faux):
    double = replies(faux, "Une phrase de six mots ici. " * 100, RuntimeError("panne"))
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": double})), base_url=BASE) as c:
        call(c)
        state = wait_end(c)
    assert len(double.lances) == 2 and state["error"] == ""
    assert "Une phrase de six mots ici." in state["report"]["text"] and 250 < state["report"]["words"] <= 300


@pytest.mark.parametrize("before", ["Je vérifie un dernier point, puis je rends le rapport.\n\n", "# Rapport\n\n", ""])
def test_phrase_de_travail_avant_la_conclusion_n_entre_pas_dans_la_note(client, faux, before):
    """Essai réel du 12/12 : l'assistant annonçait sa dernière vérification avant la conclusion."""
    faux.scenario = scenario_ok(rendu=before + REPORT)
    call(client)
    body = wait_end(client)["report"]["text"].split("\n\n", 1)[1]
    assert body == REPORT


@pytest.mark.parametrize("text", ["Conclusion sans gras.\n\n## État\n**Vert.**", "Avis sans rubrique ni gras.", ""])
def test_rapport_hors_trame_est_garde_entier(text):
    assert consulting.drop_preamble(text) == text


@pytest.mark.parametrize("text, limit, expected", [
    ("Court.", 5, "Court."),
    ("Un deux. Trois quatre. Cinq six.", 4, "Un deux. Trois quatre."),
    ("1. Un deux. Trois quatre.", 3, "1. Un deux."),  # le numéro d'une puce n'est pas une phrase
    ("Un deux.\n\n## Titre\nTrois quatre cinq six.", 4, "Un deux.\n\n## Titre\nTrois …"),  # pas de titre orphelin
    ("un deux trois quatre", 2, "un deux …"),  # aucune phrase entière ne tient : la coupe se voit
])
def test_coupe(text, limit, expected):
    assert consulting.shorten(text, limit) == expected


HEADINGS = ["## État", "## Opportunités", "## Faiblesses", "## Points en suspens qui coûtent", "## Décisions clés"]


def long_report(*counts, words=22, headings=HEADINGS):
    """Un rapport dans la trame ; la puce n de chaque rubrique finit par « fin-n. »."""
    return "**Conclusion nette du projet.**\n\n" + "\n\n".join(
        "\n".join([h, *("- " + "mot " * words + f"fin-{i}." for i in range(1, n + 1))])
        for h, n in zip(headings, counts, strict=True))


def ends(text):
    """Par rubrique, les puces gardées."""
    return {part.split("\n")[0]: re.findall(r"fin-\d+\.", part) for part in re.split(r"(?m)^(?=## )", text)[1:]}


def test_decisions_cles_ne_disparaissent_plus_d_un_rapport_trop_long(client, faux, racine):
    """Relecture du 12/12 : 359 mots en cinq rubriques égales, coupés à 288, perdaient « Décisions clés » en entier."""
    faux.scenario = scenario_ok(rendu=long_report(3, 3, 3, 3, 3))
    call(client)
    body = fiches.decouper(fiches.lire(racine / wait_end(client)["report"]["path"]))[3]
    kept = ends(body)
    assert list(kept) == HEADINGS and "**Conclusion nette du projet.**" in body
    assert kept["## Décisions clés"] == ["fin-1.", "fin-2.", "fin-3."]
    assert all(bullets and bullets[0] == "fin-1." for bullets in kept.values())  # la plus lourde est la première
    assert 250 < consulting.count_words(body) <= 300  # titre compris


def test_coupe_commence_par_la_rubrique_la_plus_longue():
    kept = ends(consulting.shorten(long_report(6, 2, 1, 2, 3), 295))
    assert [len(b) for b in kept.values()] == [4, 2, 1, 2, 3]
    assert kept["## État"] == ["fin-1.", "fin-2.", "fin-3.", "fin-4."]  # ses dernières puces


def test_decisions_cles_coupees_en_dernier():
    kept = ends(consulting.shorten(long_report(2, 2, 2, 2, 12), 295))
    assert [len(b) for b in kept.values()] == [1, 1, 1, 1, 8]


def test_decisions_cles_protegees_meme_rendues_en_tete():
    headings = [HEADINGS[-1], *HEADINGS[:-1]]
    kept = ends(consulting.shorten(long_report(3, 3, 3, 3, 3, headings=headings), 295))
    assert list(kept) == headings and len(kept["## Décisions clés"]) == 3


@pytest.mark.parametrize("words", [60, 400])
def test_phrases_interminables_gardent_les_rubriques_sous_la_limite(words):
    text = consulting.shorten(long_report(1, 1, 1, 1, 1, words=words), 295)
    assert list(ends(text)) == HEADINGS and 280 < consulting.count_words(text) <= 295
    assert bool(ends(text)["## Décisions clés"]) == (words == 60)  # intacte tant que les autres peuvent céder


def test_compte_des_mots_ignore_la_ponctuation_isolee():
    assert consulting.count_words("## Stratégie — l'essentiel : 3 « lots »") == 4


# --- mobilisé depuis une tâche, l'issue y revient ----------------------------------------------
@pytest.fixture
def answers(client, monkeypatch):
    """Messages envoyés aux tâches par la mission, sans lancer leur conversation."""
    sent = []
    monkeypatch.setattr(client.engine, "soumettre", lambda ident, text, **kw: sent.append((ident, text, kw)))
    return sent


def agent(config, task="mere", hops=0):
    return {**H, "X-Orch-Cle": identite_agent.emettre(config.donnees, task, hops)}


def wait_answer(answers):
    for _ in range(300):
        if answers:
            return answers[0]
        time.sleep(0.01)
    raise AssertionError("aucune réponse à la tâche qui a mobilisé")


def test_rapport_renvoye_a_la_tache_qui_mobilise(client, config, faux, answers):
    faux.scenario = scenario_ok(rendu=REPORT)
    assert call(client, headers=agent(config, hops=2)).status_code == 202
    ident, text, kw = wait_answer(answers)
    report = wait_end(client)["report"]
    assert ident == "mere" and kw == {"sauts": 3}  # INV-MSG-1 : la profondeur vient de la clé
    assert text.startswith("[Consultant MBB — Alpha] rapport rendu") and report["path"] in text
    assert "Fermez-en deux." in text and len(answers) == 1


def test_echec_renvoye_a_la_tache_qui_mobilise(client, config, faux, answers):
    faux.scenario = [RuntimeError("panne")]
    call(client, headers=agent(config))
    ident, text, _ = wait_answer(answers)
    assert ident == "mere" and "échec, aucun rapport" in text


def test_aucun_message_quand_l_utilisateur_mobilise(client, faux, answers):
    faux.scenario = scenario_ok(rendu=REPORT)
    assert call(client).status_code == 202
    assert wait_end(client)["report"] and answers == []


@pytest.mark.parametrize("who", ["role", "declared", "forged"])
def test_agent_sans_tache_etablie_ne_mobilise_pas(client, config, faux, who):
    """Relecture du 12/12 : une consigne glissée dans une fiche lue aurait fait lancer une mission au consultant même."""
    headers = {"role": agent(config, ""), "declared": {**H, "X-Orch-Tache": "mere"},
               "forged": {**H, "X-Orch-Tache": "mere", "X-Orch-Cle": "v1.0.bWVyZQ==.faux"}}[who]
    assert call(client, headers=headers).status_code == 403
    assert not read(client).json()["running"] and not faux.lances


def test_plafond_de_sauts_refuse_avant_la_depense(client, config, faux, answers):
    """INV-MSG-1 : au plafond, le message de retour serait refusé ; la mission ne part pas."""
    top = config.moteur.sauts_max
    r = call(client, headers=agent(config, hops=top))
    assert r.status_code == 409 and str(top) in r.text
    assert not read(client).json()["running"] and not faux.lances
    faux.scenario = scenario_ok(rendu=REPORT)
    assert call(client, headers=agent(config, hops=top - 1)).status_code == 202
    assert wait_answer(answers)[2] == {"sauts": top}


def test_message_refuse_laisse_le_rapport(client, config, faux, monkeypatch):
    def refuse(*a, **kw):
        raise Conflit("plafond")
    monkeypatch.setattr(client.engine, "soumettre", refuse)
    faux.scenario = scenario_ok(rendu=REPORT)
    call(client, headers=agent(config))
    state = wait_end(client)
    assert state["report"] and state["error"] == ""


# --- orch mobiliser ------------------------------------------------------------------------------
PROJECTS = [{"id": "Projets/C1-Alpha", "titre": "Alpha"}, {"id": "Projets/C1-Alpha-Bis", "titre": "Alpha bis"},
            {"id": "Projets/C2-Beta", "titre": "Refonte du site"}]


@pytest.fixture
def orch(monkeypatch):
    """`orch` contre une API factice ; rend les missions demandées."""
    posted = []

    def fake(method, path, body=None):
        if (method, path) == ("GET", "/conteneurs"):
            return PROJECTS
        posted.append((method, path, body))
        return {}
    monkeypatch.setattr(cli, "appeler", fake)
    monkeypatch.setenv("ORCH_TACHE", "mere")
    monkeypatch.delenv("ORCH_PERSONA", raising=False)
    return posted


@pytest.mark.parametrize("wanted, node", [
    ("Projets/C1-Alpha", "Projets/C1-Alpha"), ("c2-beta", "Projets/C2-Beta"),
    ("alpha", "Projets/C1-Alpha"),  # un titre exact l'emporte sur « Alpha bis »
    ("refonte", "Projets/C2-Beta"),
])
def test_orch_mobiliser_retrouve_le_projet(orch, capsys, wanted, node):
    assert cli.main(["mobiliser", wanted]) == 0
    assert orch == [("POST", "/consulting", {"node": node})]
    out = capsys.readouterr().out
    assert f"{node}/rapports/" in out and "en message" in out


@pytest.mark.parametrize("wanted, said", [("alph", "plusieurs projets"), ("gamma", "projet inconnu"), (" ", "projet inconnu")])
def test_orch_mobiliser_ne_choisit_pas_au_hasard(orch, capsys, wanted, said):
    assert cli.main(["mobiliser", wanted]) == 1
    assert orch == [] and said in capsys.readouterr().err


def test_orch_mobiliser_hors_tache_puis_refuse_a_un_persona(orch, monkeypatch, capsys):
    monkeypatch.delenv("ORCH_TACHE")
    assert cli.main(["mobiliser", "refonte"]) == 0
    assert "en message" not in capsys.readouterr().out
    monkeypatch.setenv("ORCH_PERSONA", consulting.PERSONA)  # INV-EQUIPE-1
    assert cli.main(["mobiliser", "refonte"]) == 1
    assert len(orch) == 1 and "persona" in capsys.readouterr().err


# --- refus et échecs -------------------------------------------------------------------------
@pytest.mark.parametrize("node", ["Projets/Inconnu", "casquette:C1", "../dehors", ""])
def test_projet_inconnu_refuse(client, node):
    assert call(client, node).status_code == 400 and read(client, node).status_code == 400


def test_une_seule_mission_a_la_fois_par_projet(client, faux):
    faux.liberer, faux.scenario = asyncio.Event(), ["attendre", *scenario_ok(rendu=REPORT)]
    assert call(client).json()["running"]
    assert call(client).status_code == 409
    client.portal.call(faux.liberer.set)
    assert wait_end(client)["report"] and len(faux.lances) == 1


def test_aucun_assistant_disponible(client, config, faux):
    config.moteurs_par_role[consulting.ROLE] = ConfigRole(famille="opus")  # aucun harnais de cette famille ici
    assert call(client).status_code == 409 and not read(client).json()["running"]


def test_expert_desactive_ou_retire(client, faux):
    team = client.engine.revues.equipe
    team.ecrire(consulting.PERSONA, {**team.lire(consulting.PERSONA), "actif": False})
    r = call(client)
    assert r.status_code == 409 and "Consultant MBB" in r.text
    team.retirer(consulting.PERSONA)
    assert call(client).status_code == 404
    assert not faux.lances


def test_echec_dit_et_note_sans_rapport(client, faux, racine):
    faux.scenario = [RuntimeError("panne")]
    call(client)
    state = wait_end(client)
    assert state["error"] and state["report"] is None and not (racine / PROJECT / "rapports").exists()
    faux.scenario = scenario_ok(rendu=REPORT)
    call(client)
    assert wait_end(client)["error"] == ""  # un nouveau geste efface l'échec


def test_rapport_impossible_a_ecrire_est_dit(client, faux, racine):
    (racine / PROJECT / "rapports").write_text("un fichier tient la place du dossier", encoding="utf-8")
    faux.scenario = scenario_ok(rendu=REPORT)
    call(client)
    state = wait_end(client)
    assert state["error"] and state["report"] is None


def test_fin_annoncee_meme_si_l_incident_ne_s_ecrit_pas(client, faux, monkeypatch):
    def full_disk(*a, **kw):
        raise OSError("disque plein")
    events, publish = [], client.engine.publier
    monkeypatch.setattr(client.engine.incidents, "noter", full_disk)
    monkeypatch.setattr(client.engine, "publier", lambda kind, **kw: (events.append((kind, kw)), publish(kind, **kw)))
    faux.scenario = [RuntimeError("panne")]
    call(client)
    assert wait_end(client)["error"]
    assert events.count(("consulting", {"node": PROJECT})) == 2  # le départ, puis la fin


def test_famille_equipe_debrayee_ferme_le_geste():
    assert any(family == "equipe" and pattern.match("/api/consulting") for family, pattern, _ in api_interface.FERMEES)
