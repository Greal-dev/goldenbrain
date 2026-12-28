"""Liens cités par un agent : résolution, confinement, ouverture, rendu."""
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from gb import liens
from gb.cerveau import Introuvable
from outils import WINDOWS, chez, noter_chemin
from test_executions import appel, miroir_indexe

RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture
def maison(app, monkeypatch):
    """Dossier personnel fictif ; l'ouverture écrit le chemin reçu au lieu de lancer une application."""
    perso = app.tmp / "perso"
    (perso / "Projets/Un dossier").mkdir(parents=True)
    (perso / "Projets/Un dossier/maquette.html").write_text("<p>", "utf-8")
    (perso / "Projets/outil.py").write_text("print()", "utf-8")
    chez(monkeypatch, perso)
    app.cfg["cerveau"]["ouvrir"] = noter_chemin(app.tmp / "ouvert")
    return perso


def ouvert(app, attendu):
    f = app.tmp / "ouvert"
    fin = time.time() + 5
    while time.time() < fin and not (f.exists() and f.read_text("utf-8") == str(attendu)):
        time.sleep(0.02)
    assert f.read_text("utf-8") == str(attendu)
    f.unlink()


def un(app, ref, base="Maison/taches/grenier.md"):
    r = liens.resoudre(app.cerveau, [ref], base).get(ref)
    return r and (r["type"], r.get("chemin"))


def test_reference_du_cerveau_selon_le_dossier_de_la_conversation(app, maison):
    racine = app.cerveau.racine
    (racine / "Maison/Pièces").mkdir()
    (racine / "Maison/Pièces/plan d'étage.txt").write_text("x", "utf-8")
    assert un(app, "taches/grenier.md") == ("tache", "Maison/taches/grenier.md")
    assert un(app, "grenier.md") == ("tache", "Maison/taches/grenier.md")        # à côté de la tâche
    assert un(app, "Jardin/plan.md") == ("note", "Maison/Jardin/plan.md")
    assert un(app, "Jardin/") == ("niveau", "Maison/Jardin")
    assert un(app, "comptes.csv:12") == ("document", "Maison/comptes.csv")
    assert un(app, "Travail/note.md#titre") == ("note", "Travail/note.md")        # depuis la racine
    assert un(app, str(racine / "Travail/note.md")) == ("note", "Travail/note.md")
    assert un(app, "file://" + "/" * WINDOWS + racine.as_posix() + "/Maison/Pi%C3%A8ces/plan%20d'%C3%A9tage.txt") \
        == ("document", "Maison/Pièces/plan d'étage.txt")
    assert un(app, "tailler") == ("tache", "Maison/Jardin/taches/tailler.md")     # nom unique
    for absent in ("absent.md", "/niveau .", "git status", "a/b", "\x00", "~inconnu/x", "x" * 5000):
        assert un(app, absent) is None


def test_reference_d_un_miroir_par_l_index_puis_sur_place(app, maison):
    miroir = miroir_indexe(app)
    app.cerveau.index.relever(0)
    lien = liens.resoudre(app.cerveau, ["Documents/bail.pdf"], "Maison")["Documents/bail.pdf"]
    assert (lien["type"], lien["chemin"], lien["source"]) == ("document", "Maison/Documents/bail.pdf", "miroir:0")
    assert un(app, "Documents/Photos/") == ("dossier", None)
    # rangé après le relevé : trouvé par son chemin complet
    (miroir / "Maison/Documents/nouveau.pdf").write_text("x", "utf-8")
    assert un(app, "Documents/nouveau.pdf") is None
    assert un(app, str(miroir / "Maison/Documents/nouveau.pdf")) == ("document", "Maison/Documents/nouveau.pdf")


def test_miroir_fige_ne_bloque_pas_les_autres_liens(app, maison, monkeypatch):
    miroir = miroir_indexe(app)
    libre = __import__("threading").Event()
    vrai = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda p, *a, **k: (str(p).endswith("fige.pdf") and libre.wait(20), vrai(p, *a, **k))[1])
    (miroir / "Maison/fige.pdf").write_text("x", "utf-8")
    fige, attente, debut = str(miroir / "Maison/fige.pdf"), [], time.monotonic()
    r = liens.resoudre(app.cerveau, [fige, "Jardin/plan.md"], "Maison", attente, delai=0.2)
    assert list(r) == ["Jardin/plan.md"] and attente == [fige] and time.monotonic() - debut < 2
    libre.set()                                         # le montage répond : le nouvel essai aboutit
    attente = []
    assert liens.resoudre(app.cerveau, [fige], "Maison", attente, delai=5)[fige]["type"] == "document" and not attente


def test_hors_du_cerveau_confine_au_dossier_personnel(app, maison):
    assert un(app, "~/Projets/Un dossier/maquette.html") == ("poste", None)
    assert un(app, "~/Projets") == ("dossier", None)
    assert un(app, "/etc/passwd") is None and un(app, "~/../../../../etc/passwd") is None
    dehors = app.tmp / "dehors.txt"
    dehors.write_text("x", "utf-8")
    assert un(app, str(dehors)) is None and un(app, "~/../dehors.txt") is None
    (maison / "sortie").symlink_to(dehors)
    assert un(app, "~/sortie") is None
    (app.cerveau.racine / "Maison/sortie.txt").symlink_to(dehors)
    assert un(app, "sortie.txt", "Maison") is None and un(app, "../../../etc/passwd") is None


def test_ouvrir_un_lien_jamais_un_executable(app, maison):
    liens.ouvrir(app.cerveau, "~/Projets/Un dossier/maquette.html")
    ouvert(app, maison / "Projets/Un dossier/maquette.html")
    r = liens.ouvrir(app.cerveau, "~/Projets/outil.py")
    ouvert(app, maison / "Projets")
    assert "exécutable" in r["message"]
    with pytest.raises(Introuvable):
        liens.ouvrir(app.cerveau, "/etc/passwd")
    assert not (app.tmp / "ouvert").exists()


def test_routes_des_liens(app, serveur, maison):
    x = {"X-GB": "1"}
    corps = {"refs": ["Jardin/plan.md", "absent.md", 3], "base": "Maison/taches/grenier.md"}
    assert appel(serveur, "POST", "liens", corps)[0] == 403
    code, r = appel(serveur, "POST", "liens", corps, x)
    assert code == 200 and list(r["liens"]) == ["Jardin/plan.md"]
    assert appel(serveur, "POST", "lien", {"ref": "~/Projets"})[0] == 403
    assert appel(serveur, "POST", "lien", {"ref": "~/Projets"}, x)[0] == 200
    ouvert(app, maison / "Projets")
    assert appel(serveur, "POST", "lien", {"ref": "/etc/passwd"}, x)[0] == 404


RENDU = [
    ("`https://ex.fr/a?b=1&c=2`", 'href="https://ex.fr/a?b=1&amp;c=2"'),
    ("voir **https://ex.fr/a_b_c**.", 'href="https://ex.fr/a_b_c"'),
    ("(https://fr.wikipedia.org/wiki/X_(y)).", 'href="https://fr.wikipedia.org/wiki/X_(y)"'),
    ("[X](https://fr.wikipedia.org/wiki/X_(y))", 'href="https://fr.wikipedia.org/wiki/X_(y)"'),
    ("www.ex.fr/page", 'href="https://www.ex.fr/page"'),
    ("[n](taches/a b.md)", 'data-ref="taches/a b.md"'),
    ('[n](a.md "titre")', 'data-ref="a.md"'),
    ("`~/Un dossier/x`", 'data-ref="~/Un dossier/x"'),
    ("dans ~/Drive/a.pdf, puis", 'data-ref="~/Drive/a.pdf"'),
    ("voir Maison/Été/plan.md.", 'data-ref="Maison/Été/plan.md"'),
    ("file:///home/x/a%20b.html", 'data-ref="file:///home/x/a%20b.html"'),
    ("[[note|alias]]", 'data-ref="note"'),
    ("[x](javascript:alert(1))", None),
    ('`"><img src=x onerror=1>/`', None),
    ("et/ou 1/2 km/h", None),
]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_rendu_des_liens():
    script = f"import {{ md }} from {json.dumps((RACINE / 'gb/web/core.js').as_uri())};" \
             f"console.log(JSON.stringify({json.dumps([c[0] for c in RENDU])}.map(md)))"
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    for (source, attendu), html in zip(RENDU, json.loads(r.stdout)):
        if attendu:
            assert attendu in html, source
        else:
            assert "href=" not in html and "<img" not in html, source


PIEGES = ["[[`https://a/onmouseover=alert(1)//`]]", "[[`https://a/x=` `https://b/onfocus=alert(1)//`]]",
          "[a`https://x/onclick=1//`](chemin/x.md)", '[x](a"onclick=1)', "[[x|`https://a/onclick=1//`]]",
          "[`https://a/onclick=1//`](https://b.fr)", "**`https://a/onclick=1//`** ~/x/[[`https://a/onclick=1//`]].md"]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_aucun_texte_ne_sort_d_un_attribut():
    """Un segment protégé restauré dans un attribut en fermait les guillemets et posait un gestionnaire."""
    from html.parser import HTMLParser
    script = f"import {{ md }} from {json.dumps((RACINE / 'gb/web/core.js').as_uri())};" \
             f"console.log(JSON.stringify({json.dumps(PIEGES)}.map(md)))"
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    admis = {"href", "target", "rel", "class", "data-ref", "title"}

    class Lecteur(HTMLParser):
        def handle_starttag(self, tag, attrs):
            assert {k for k, _ in attrs} <= admis, (tag, attrs)
    for html in json.loads(r.stdout):
        Lecteur().feed(html)
