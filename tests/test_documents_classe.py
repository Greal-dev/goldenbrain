"""Documents liés — classement « importants » / « autres » (INV-DOCS-1) : règle pure, promotion et rétrogradation
persistées dans le registre de la tâche, compte par section, refus d'un document hors du relevé de la tâche."""

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, documents, documents_classe
from goldenbrain.moteur import Moteur
from conftest import ecrire  # noqa: F401  (fixtures partagées)

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}


@pytest.fixture
def externe(tmp_path):
    d = tmp_path / "bureau"
    d.mkdir()
    return d


@pytest.fixture
def moteur(config, vault, faux):
    config.documents.temporaires = []
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur):
    with TestClient(api.creer_app(config, moteur), base_url=BASE) as c:
        yield c


# --- règle pure : une branche par cas ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "nature, chemin, web, attendu",
    [
        ("manuel", "/x/image.png", False, documents_classe.MAIN),  # lié à la main : toujours importants
        ("consulte", "/x/a.docx", True, documents_classe.OTHER),  # lien web seulement consulté
        ("cite", "https://sharepoint.example/doc", True, documents_classe.MAIN),  # page web de travail
        ("modifie", "/x/journal.log", False, documents_classe.OTHER),  # technique : même modifié, autres
        ("cree", "/x/capture.jpg", False, documents_classe.OTHER),  # image : autres
        ("consulte", "/x/a.docx", False, documents_classe.OTHER),  # consulté seulement
        ("modifie", "/x/note.docx", False, documents_classe.MAIN),  # modifié : importants
        ("cree", "/x/data.xyz", False, documents_classe.MAIN),  # créé : importants
        ("cite", "/x/contrat.pdf", False, documents_classe.MAIN),  # cité bureautique : importants
        ("cite", "/x/sortie.xyz", False, documents_classe.OTHER),  # cité non bureautique : autres
    ],
)
def test_classe_applique_la_regle_dans_l_ordre(nature, chemin, web, attendu):
    assert documents_classe.section_of(nature, chemin, web) == attendu


def test_classe_choix_humain_prime_sur_la_regle():
    assert documents_classe.section_of("consulte", "/x/image.png", False, documents_classe.MAIN) == "importants"
    assert documents_classe.section_of("modifie", "/x/a.docx", False, documents_classe.OTHER) == "autres"


def test_classe_ignore_un_choix_invalide():
    assert documents_classe.section_of("modifie", "/x/a.docx", False, "n-importe-quoi") == documents_classe.MAIN


# --- geste : promotion puis rétrogradation persistées, refus hors relevé --------------------------------------------
def test_classer_promeut_puis_retrograde_et_persiste(client, moteur, externe):
    image = externe / "capture.png"
    image.write_bytes(b"x")
    documents.noter(moteur, "mere", [(str(image), "modifie")])
    assert {x["nom"]: x["classe"] for x in client.get("/api/documents", params={"de": "mere"}).json()["documents"]}[
        "capture.png"
    ] == "autres"

    r = client.post("/api/documents/classer", json={"tache": "mere", "chemin": str(image), "section": "importants"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["compte"]["importants"] == 1
    assert documents.lire(moteur.config, "mere")["classes"][documents.cle(str(image))] == "importants"

    r = client.post("/api/documents/classer", json={"tache": "mere", "chemin": str(image), "section": "autres"}, headers=H)
    assert r.json()["compte"] == {"importants": 0, "autres": 1}


def test_classer_refuse_une_classe_inconnue(client, moteur, externe):
    f = externe / "a.docx"
    f.write_bytes(b"x")
    documents.noter(moteur, "mere", [(str(f), "modifie")])
    r = client.post("/api/documents/classer", json={"tache": "mere", "chemin": str(f), "section": "peut-etre"}, headers=H)
    assert r.status_code == 400


def test_classer_refuse_un_document_hors_du_releve(client, externe):
    f = externe / "etranger.docx"
    f.write_bytes(b"x")
    r = client.post("/api/documents/classer", json={"tache": "mere", "chemin": str(f), "section": "autres"}, headers=H)
    assert r.status_code == 404
