"""INV-URGENT-1 : tâche urgente — marque `urgent:` seule dans le frontmatter, liste du bandeau, geste humain, SSE."""

import datetime as dt

import pytest
from conftest import ecrire, tache_md
from fastapi.testclient import TestClient

from goldenbrain import api, fiches, urgence
from goldenbrain.moteur import Moteur

ALPHA = "Projets/C1-Alpha/taches/"
H = {"X-Orchestrateur": "1"}
# Frontmatter « sauvage » : commentaire, clé inconnue, fins de ligne CRLF — rien de tout cela ne doit bouger (INV-VAULT-1).
SAUVAGE = ("---\r\ntype: tache\r\n# note perso\r\nstatut: a-faire\r\ninconnue:   [a,  b]\r\nupdated: 2026-01-02\r\n"
           "tags: []\r\n---\r\n\r\n# Sauvage\r\n\r\nCorps.\r\n")


@pytest.fixture
def moteur(config, vault, faux, racine):
    ecrire(racine, ALPHA + "sauvage.md", SAUVAGE)
    for n in ("a", "b", "c", "d", "e"):
        ecrire(racine, f"{ALPHA}{n}.md", tache_md(titre=n.upper()))
    vault._index = None
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur):
    with TestClient(api.creer_app(config, moteur), base_url="http://127.0.0.1:8399") as c:
        yield c


def _octets(moteur, ident):
    return moteur.vault.tache(ident).chemin.read_bytes()


def test_marquer_puis_detacher_rend_le_frontmatter_octet_pour_octet(moteur):
    avant = _octets(moteur, "sauvage")
    urgence.marquer(moteur.vault, "sauvage", maintenant=lambda: dt.datetime(2026, 12, 3, 9, 30, 5))
    marque = _octets(moteur, "sauvage")
    assert marque.decode().replace('urgent: "2026-12-03T09:30:05"\r\n', "") == avant.decode()  # une ligne ajoutée, rien d'autre
    assert b"updated: 2026-01-02" in marque  # une marque d'attention ne rafraîchit pas `updated`
    assert moteur.vault.tache("sauvage").fm["urgent"] == "2026-12-03T09:30:05"
    urgence.detacher(moteur.vault, "sauvage")
    assert _octets(moteur, "sauvage") == avant


def test_marquer_deux_fois_garde_la_date_d_origine(moteur):
    urgence.marquer(moteur.vault, "a", maintenant=lambda: dt.datetime(2026, 1, 1))
    urgence.marquer(moteur.vault, "a")
    assert moteur.vault.tache("a").fm["urgent"] == "2026-01-01T00:00:00"


def test_urgent_est_une_cle_geree():
    assert "urgent" in fiches.CLES_GEREES


def test_liste_la_plus_ancienne_d_abord_et_seulement_les_ouvertes(moteur):
    d = dt.datetime
    urgence.marquer(moteur.vault, "b", maintenant=lambda: d(2026, 3, 1))
    urgence.marquer(moteur.vault, "a", maintenant=lambda: d(2026, 2, 1))
    urgence.marquer(moteur.vault, "c", maintenant=lambda: d(2026, 4, 1))
    assert [u["id"] for u in urgence.liste(moteur.vault)] == ["a", "b", "c"]
    moteur.vault.poser_statut("c", "fait", humain=True)  # close par ailleurs : quitte le bandeau
    assert [u["id"] for u in urgence.liste(moteur.vault)] == ["a", "b"]


def test_liste_porte_statut_et_etat_d_execution(moteur):
    urgence.marquer(moteur.vault, "a", maintenant=lambda: dt.datetime(2026, 2, 1))
    (u,) = urgence.liste(moteur.vault, moteur.etat_de)
    assert u["statut"] == moteur.vault.index()[0]["a"].statut
    assert u["statut8"] and u["etat_execution"] == moteur.etat_de("a")
    (brut,) = urgence.liste(moteur.vault)
    assert brut["etat_execution"] == "inactif"


def test_route_marquer_detacher_publie_et_alimente_l_etat(client, moteur):
    q = moteur.abonner()
    assert client.get("/api/etat").json()["urgentes"] == []
    r = client.post("/api/taches/a/urgente", headers=H)
    assert r.status_code == 200 and r.json()["frontmatter"]["urgent"]
    assert q.get_nowait()["type"] == "arbre"  # SSE : le bandeau relit l'état
    assert [u["id"] for u in client.get("/api/etat").json()["urgentes"]] == ["a"]
    assert client.get("/api/etat").json()["urgentes"][0]["titre"] == "A"
    assert client.post("/api/taches/a/urgente/detacher", headers=H).status_code == 200
    assert q.get_nowait()["type"] == "arbre"
    assert client.get("/api/etat").json()["urgentes"] == [] and "urgent" not in moteur.vault.tache("a").fm
    assert moteur.vault.tache("a").statut == "a-faire"  # « Détacher » : la tâche reste telle quelle


def test_termine_passe_la_tache_a_fait_et_retire_la_marque(client, moteur):
    client.post("/api/taches/b/urgente", headers=H)
    assert client.post("/api/taches/b/statut", headers=H, json={"statut": "fait"}).status_code == 200  # geste humain existant
    assert client.get("/api/etat").json()["urgentes"] == []  # déjà close : hors bandeau
    assert client.post("/api/taches/b/urgente/detacher", headers=H).status_code == 200
    t = moteur.vault.tache("b")
    assert t.statut == "fait" and "urgent" not in t.fm


@pytest.mark.parametrize("entete", [{"X-Orch-Tache": "a"}, {"X-Orch-Jeton": "n-importe-lequel"}])
def test_un_agent_ne_declare_ni_ne_retire_une_urgence(client, moteur, entete):
    avant = _octets(moteur, "d")
    assert client.post("/api/taches/d/urgente", headers={**H, **entete}).status_code == 403
    assert _octets(moteur, "d") == avant
    client.post("/api/taches/d/urgente", headers=H)
    marque = _octets(moteur, "d")
    assert client.post("/api/taches/d/urgente/detacher", headers={**H, **entete}).status_code == 403
    assert _octets(moteur, "d") == marque


def test_tache_supprimee_quitte_le_bandeau(client, moteur):
    client.post("/api/taches/e/urgente", headers=H)
    assert [u["id"] for u in client.get("/api/etat").json()["urgentes"]] == ["e"]
    moteur.vault.tache("e").chemin.unlink()
    moteur.vault._index = None
    assert client.get("/api/etat").json()["urgentes"] == []


def test_un_agent_ne_cree_pas_de_tache_urgente(client, moteur):
    # INV-URGENT-1 : seule la route humaine pose la marque ; un champ `urgent` glissé dans la création est sans effet.
    r = client.post("/api/taches", headers={**H, "X-Orch-Tache": "a"}, json={"titre": "Créée par un agent zz", "description": "Vérifier que la marque reste humaine, prouvé par le test", "urgent": True, "urgente": True})
    assert r.status_code in (200, 201), r.text
    assert "urgent" not in moteur.vault.tache(r.json()["id"]).fm
    assert client.post(f"/api/taches/{r.json()['id']}/urgente", headers={**H, "X-Orch-Tache": "a"}).status_code == 403
