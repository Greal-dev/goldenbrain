"""Scénario de l'encart « Mémoire des agents » (INV-HYGIENE-5) : état du dossier temporaire du système, disque d'une
tâche, « Nettoyer maintenant » qui déplace une entrée inactive vers la corbeille. Poste factice : le serveur lit
`ORCH_HYGIENE_RACINE` (conftest), jamais le vrai /tmp ni /proc ; aucun processus, donc aucun « Fermer »."""

import os
import time

from playwright.sync_api import expect


def test_encart_memoire_des_agents_et_nettoyer_maintenant(page, serveur):
    donnees = serveur.config.parent
    systeme = donnees / "systeme"
    (systeme / "proc").mkdir(parents=True, exist_ok=True)
    (systeme / "proc" / "mounts").write_text(f"tmpfs {systeme / 'tmp'} tmpfs rw 0 0\n", encoding="utf-8")
    (systeme / "proc" / "meminfo").write_text("SwapTotal: 1000 kB\nSwapFree: 900 kB\n", encoding="utf-8")
    vieux = systeme / "tmp" / "clone-oublie"
    vieux.mkdir(parents=True, exist_ok=True)
    (vieux / "gros").write_bytes(b"x" * 4096)
    jadis = time.time() - 48 * 3600
    for p in (vieux / "gros", vieux):
        os.utime(p, (jadis, jadis))
    (donnees / "tmp" / "hy-tache").mkdir(parents=True, exist_ok=True)
    (donnees / "tmp" / "hy-tache" / "f").write_bytes(b"y" * 2048)

    page.goto(page.url_serveur + "/#reglages/hygiene")
    expect(page.locator("[data-id=hy-etat]")).to_contain_text("Dossier temporaire du système (tmpfs)")
    expect(page.locator("[data-id=hy-etat]")).to_contain_text("échange 10 %")
    expect(page.locator("[data-id=hy-hy-tache]")).to_be_visible()
    with page.expect_response(lambda r: r.url.endswith("/api/hygiene/nettoyer") and r.request.method == "POST") as rep:
        page.click("[data-id=hy-nettoyer]")
    r = rep.value.json()
    # La veille du serveur (même logique) a pu déplacer l'entrée avant le clic : seul l'état final fait foi.
    assert r["entrees"] in (0, 1) and set(r) >= {"octets", "dossiers", "orphelins"}, r
    assert not vieux.exists() and any((donnees / "corbeille-tmp").glob("*/clone-oublie"))
    expect(page.locator("[data-id=hygiene]")).to_contain_text("Dernier nettoyage")
    assert not page.erreurs, page.erreurs
