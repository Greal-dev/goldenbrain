"""Interface mobile : fichiers complets, cache sans donnée, aucun script en ligne."""

import json
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).parents[1] / "gb" / "web"
PAGES = ("index.html", "associer.html", "nouvelle.html")
MODULE = re.compile(r"""['"]\.?/([\w-]+\.js)['"]""")
sans_node = pytest.mark.skipif(not shutil.which("node"), reason="node absent")

# Joue sw.js hors navigateur : chaque requête donne la réponse du cache, du réseau, ou « ignorée ».
BANC = """
const fs = require('fs'), vm = require('vm');
const [, , sw, cas] = process.argv;
const ecoutes = {}, gardes = [], notes = [];
let coupe = false;
const memoire = new Map();
const cache = {
  addAll: async (l) => { for (const r of l) memoire.set(new URL(r.url).pathname, new Response('garde')); },
  match: async (c) => memoire.get(c)?.clone(),
  put: async (c, r) => { gardes.push(c); memoire.set(c, r); },
};
const origine = 'https://poste.exemple';
class Requete { constructor(u, o = {}) { this.url = new URL(u, origine).href; this.method = o.method || 'GET'; } }
const self = {
  addEventListener: (n, f) => { ecoutes[n] = f; }, skipWaiting: async () => {},
  registration: { showNotification: async (t, o) => { notes.push([t, o.body]); } },
};
vm.runInNewContext(fs.readFileSync(sw, 'utf8'), {
  self, location: { origin: origine }, caches: { open: async () => cache, delete: async () => true },
  Request: Requete, Response, URL, AbortSignal, Date, Error, console,
  fetch: async (u) => {
    if (coupe) throw new Error('coupé');
    return new Response('reseau', { status: u.includes('core.js') ? 401 : 200 });
  },
});
async function demande(chemin, method) {
  let r = null;
  ecoutes.fetch({ request: new Requete(chemin, { method }), respondWith: (p) => { r = p; } });
  return r ? (await r).text() : 'ignorée';
}
(async () => {
  let fin; ecoutes.install({ waitUntil: (p) => { fin = p; } }); await fin;
  const sortie = { reseau: {}, coupe: {} };
  for (const c of JSON.parse(cas)) sortie.reseau[c] = await demande(c);
  sortie.poste = await demande('/api/taches', 'POST');
  coupe = true;
  for (const c of JSON.parse(cas)) sortie.coupe[c] = await demande(c);
  ecoutes.push({ waitUntil: (p) => { fin = p; } }); await fin;
  console.log(JSON.stringify({ ...sortie, gardes, notes, cache: [...memoire.keys()] }));
})();
"""


def fichiers_du_cache() -> list[str]:
    liste = re.search(r"const FICHIERS = \[(.*?)\];", (WEB / "sw.js").read_text("utf-8"), re.S)
    return re.findall(r"'([^']+)'", liste[1])


def imports(nom: str) -> set[str]:
    return set(MODULE.findall((WEB / nom).read_text("utf-8")))


def chaine(depart: str, sauf: tuple[str, ...] = ()) -> set[str]:
    vus, reste = set(), [depart]
    while reste:
        nom = reste.pop()
        if nom not in vus and nom not in sauf:
            vus.add(nom)
            reste += imports(nom)
    return vus


def test_cache_liste_des_fichiers_existants():
    for chemin in fichiers_du_cache():
        assert (WEB / (chemin.lstrip("/") or "index.html")).is_file(), chemin


def test_cache_contient_tout_ce_que_le_mobile_charge():
    # Un module oublié ici : l'application ne s'ouvre plus quand l'ordinateur est éteint.
    besoin = chaine("demarrage.js", sauf=("app.js", "sw.js"))  # le navigateur garde lui-même sw.js
    assert "mobile.js" in besoin
    assert {f"/{n}" for n in besoin} <= set(fichiers_du_cache())
    assert {"/", "/app.css", "/mobile.css"} <= set(fichiers_du_cache())


def test_modules_importes_existent():
    for js in WEB.glob("*.js"):
        for nom in imports(js.name):
            assert (WEB / nom).is_file(), f"{js.name} importe {nom}"


@sans_node
def test_service_worker_ne_touche_jamais_aux_donnees(tmp_path):
    banc = tmp_path / "banc.cjs"
    banc.write_text(BANC, "utf-8")
    cas = ["/", "/app.css", "/core.js", "/api/etat", "/api/pages?chemin=a.pdf", "/inconnu"]
    r = subprocess.run(["node", str(banc), str(WEB / "sw.js"), json.dumps(cas)],
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    vu = json.loads(r.stdout)
    for reponses in (vu["reseau"], vu["coupe"]):
        assert reponses["/api/etat"] == reponses["/api/pages?chemin=a.pdf"] == "ignorée"
        assert reponses["/inconnu"] == "ignorée"
    assert vu["poste"] == "ignorée"
    assert not [c for c in vu["cache"] + vu["gardes"] if c.startswith("/api/")]
    assert vu["reseau"]["/"] == "reseau"
    assert vu["coupe"]["/"] == vu["coupe"]["/app.css"] == "reseau"  # dernière version reçue
    assert "/core.js" not in vu["gardes"]  # un refus (401) ne remplace pas la version gardée
    assert vu["coupe"]["/core.js"] == "garde"
    assert vu["notes"] == [["GoldenBrain", "Une tâche vous attend"]]


def test_manifeste_valide():
    m = json.loads((WEB / "manifest.webmanifest").read_text("utf-8"))
    assert m["name"] and m["start_url"] == m["scope"] == "/" and m["display"] == "standalone"
    assert {(i["sizes"], i["purpose"]) for i in m["icons"]} >= {
        ("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")}
    for i in m["icons"]:
        octets = (WEB / i["src"].lstrip("/")).read_bytes()
        assert octets[:8] == b"\x89PNG\r\n\x1a\n"
        assert "{}x{}".format(*struct.unpack(">II", octets[16:24])) == i["sizes"]
    partage = m["share_target"]
    assert (partage["method"], partage["enctype"]) == ("POST", "multipart/form-data")
    assert f"'{partage['action']}'" in (WEB / "sw.js").read_text("utf-8")


@pytest.mark.parametrize("page", PAGES)
def test_page_sans_script_en_ligne_ni_adresse_exterieure(page):
    html = (WEB / page).read_text("utf-8")
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S)
    assert scripts
    for attributs, corps in scripts:
        assert "src=" in attributs and not corps.strip()
    assert not re.search(r"<[^>]+\son\w+\s*=", html)
    for lien in re.findall(r"""(?:src|href)="([^"]+)\"""", html):
        if not lien.startswith(("data:", "#", "/api/")):
            assert "//" not in lien, lien
            assert (WEB / lien.lstrip("/")).is_file(), lien


def test_aucune_evaluation_ni_ressource_exterieure():
    for f in [*WEB.glob("*.js"), *WEB.glob("*.css")]:
        texte = f.read_text("utf-8")
        assert not re.search(r"\beval\(|new Function\(|document\.write\(", texte), f.name
        # L'éditeur compilé connaît le mot « @import » pour colorer du CSS : seul son emploi compte dans un script.
        importe = "@import" if f.suffix == ".css" else r"""@import\s+(?:url|['"])"""
        assert not re.search(r"""(?:fetch|import)\(\s*['"`]https?:|url\(\s*['"]?https?:|""" + importe, texte), f.name


@sans_node
@pytest.mark.parametrize("nom", sorted(p.name for p in WEB.glob("*.js")))
def test_syntaxe(nom):
    r = subprocess.run(["node", "--input-type=module", "--check"], input=(WEB / nom).read_text("utf-8"),
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr


def test_arret_volontaire_affiche_comme_un_echec():
    # Régression : le serveur écrit « Arrêté. » avec un point ; l'écran disait « échec (code -15) ».
    motif = re.search(r"/(\^arrêtée[^/]*)/i", (WEB / "mobile-saisie.js").read_text("utf-8"))[1]
    serveur = (WEB.parent / "executions.py").read_text("utf-8")
    assert '"Arrêté."' in serveur
    assert re.search(motif, "Arrêté.", re.I)


def test_nouvelle_interface_complete():
    """Les fichiers compilés vont ensemble : page, scripts, style, polices, morceaux chargés à la demande."""
    scripts = {f.name: f.read_text("utf-8") for f in WEB.glob("nouvelle*.js")}
    style = (WEB / "nouvelle.css").read_text("utf-8")
    cites = {n for s in scripts.values() for n in re.findall(r"\./(nouvelle[\w-]*\.js)", s)} | set(re.findall(r"url\(/?\.?/?([\w-]+\.woff2)", style))
    for nom in cites:
        assert (WEB / nom).is_file(), nom
    assert {"nouvelle-Volets.js", "nouvelle-Atelier.js", "nouvelle-Editeur.js", "nouvelle-police.woff2"} <= cites
    assert set(scripts) - {"nouvelle.js"} <= cites, "fichier compilé orphelin"
    assert {f.name for f in WEB.glob("nouvelle*.woff2")} <= cites, "police orpheline"


def test_trois_interfaces_aux_deux_parametres():
    """Le même choix à trois entrées dans l'ancienne interface et dans les nouvelles."""
    ancienne = (WEB / "app.js").read_text("utf-8")
    socle = (WEB.parents[1] / "interface" / "src" / "socle.ts").read_text("utf-8")
    for cle in ("Ancienne", "Volets", "Atelier"):
        assert f"'{cle}'" in ancienne and f"nom: '{cle}'" in socle, cle
    assert "gb0.interface" in (WEB / "demarrage.js").read_text("utf-8")
