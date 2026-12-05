"""Scénario « Lancés à la main » (INV-MANUELS-1, INV-MANUELS-3) : une session Claude Code simulée dans le faux /proc du
serveur (`ORCH_MANUELS_PROC`) apparaît dans l'écran « En cours » ; on la rattache à une tâche, qui la rappelle ensuite."""

import os
import shutil

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

PID = 4242


def simuler(racine):
    d = racine / str(PID)
    d.mkdir(parents=True)
    (racine / "stat").write_text("cpu 0\nbtime 1764900000\n", encoding="utf-8")
    (d / "stat").write_text(f"{PID} (claude) S 1 {PID} {PID} 34816 {PID} 0 0 0 0 0 0 0 0 0 20 0 1 0 100 0 25600\n", encoding="utf-8")
    (d / "cmdline").write_bytes(b"claude\0")
    (d / "environ").write_bytes(b"HOME=/h\0")
    os.symlink("/projets/manuel", d / "cwd")


def test_lances_a_la_main_visibles_et_rattaches_a_une_tache(page, serveur):
    projet(serveur, "C1-Manuels", {"am-cible": ("Tâche du terminal", "")})
    racine = serveur.dossier / "proc"
    simuler(racine)
    try:
        charger(page)
        page.goto(page.url_serveur + "/#en-cours")
        section = page.locator("[data-id=tr-manuels]")
        expect(section).to_be_visible(timeout=10000)
        session = section.locator(f"[data-id=am-session][data-pid='{PID}']")
        expect(session).to_contain_text("Claude Code")
        expect(session).to_contain_text("/projets/manuel")
        expect(session.locator("[data-id=am-etat]")).to_have_text("En attente")
        expect(session).to_contain_text("non rattachée")
        expect(section.locator("[data-id=am-memoire]")).to_contain_text("1 session")
        expect(session.locator("button", has_text="Arrêter")).to_have_count(0)  # aucun geste sur le processus

        session.locator("[data-id=am-rattacher]").click()
        dlg = page.locator("dialog.dlg")
        dlg.locator("select").select_option(label="Tâche du terminal")
        dlg.locator("button.primaire").click()
        expect(session.locator("[data-id=am-tache]")).to_have_text("Tâche du terminal")

        session.locator("[data-id=am-tache]").click()
        expect(page.locator("[data-id=am-dans-tache]")).to_contain_text("Claude Code")
        assert (serveur.dossier / "etat" / "sessions_manuelles.json").is_file()
    finally:  # le serveur est partagé : les scénarios suivants ne voient aucune session
        shutil.rmtree(racine, ignore_errors=True)
    assert not page.erreurs, page.erreurs
