"""Notification à l'écran : une par demande, jusqu'au clic, sans doublon ni rafale."""
import queue
import sys
import threading
import time

import pytest

from gb import bureau
from test_executions import GRENIER

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="notify-send et xdotool n'existent que sous "
                           "Linux ; les notifications de Windows et de macOS sont dans test_plateforme.py")
TAILLER = "Maison/Jardin/taches/tailler.md"
FAUX = """#!/bin/sh
n=$(ls "{d}" | grep -c '^vue-')
f="{d}/vue-$n"
for a in "$@"; do printf '%s\\n' "$a"; done > "$f.tmp"; mv "$f.tmp" "$f"
echo $((40 + n))
while [ ! -e "{d}/clic-$n" ]; do sleep 0.02; done
cat "{d}/clic-$n"
"""


@pytest.fixture
def ecran(app, monkeypatch, tmp_path):
    d = tmp_path / "ecran"
    d.mkdir()
    bac = tmp_path / "bac"
    bac.mkdir()
    (bac / "notify-send").write_text(FAUX.format(d=d), "utf-8")
    (bac / "notify-send").chmod(0o755)
    for absent in ("xdg-open", "xdotool"):          # rien n'atteint le vrai bureau
        (bac / absent).write_text("#!/bin/sh\nexit 1\n", "utf-8")
        (bac / absent).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bac}:/usr/bin:/bin")
    app.cfg["bureau"].update(simultanees=1, repos_minutes=0)

    class Ecran:
        vues = staticmethod(lambda: [f.read_text("utf-8") for f in sorted(d.glob("vue-?"))])

        @staticmethod
        def attendre(n):
            fin = time.monotonic() + 10
            while len(Ecran.vues()) < n:
                assert time.monotonic() < fin, Ecran.vues()
                time.sleep(0.02)
            time.sleep(0.15)
            assert len(Ecran.vues()) == n
            return Ecran.vues()[-1]

        @staticmethod
        def cliquer(n, action=""):
            (d / "tmp").write_text(action + "\n", "utf-8")
            (d / "tmp").rename(d / f"clic-{n}")
    return Ecran


def neuf(app, monkeypatch):
    b = bureau.Bureau(app)
    b.ouverts = []
    b.ouvrir = b.ouverts.append     # à demeure : un fil qui survit au test ouvrirait un vrai navigateur
    return b


def jusqua(condition):
    fin = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < fin
        time.sleep(0.02)


def attend(app, ident, oui=True):
    app.cerveau.modifier_tache(ident, {"statut": "attente" if oui else "en-cours"})


@linux
def test_une_notification_par_demande_jusqu_au_clic(app, ecran, monkeypatch):
    b = neuf(app, monkeypatch)
    b.passer()
    assert ecran.vues() == []
    app.cerveau.ecrire_zone(GRENIER, "etat", "Garder les **livres** de [[Maison/note|la note]] & <b>jouets</b> ?")
    attend(app, GRENIER)
    b.passer()
    vue = ecran.attendre(1)
    assert "--urgency=critical\n--expire-time=0\n" in vue and "--wait\n" in vue       # aucune disparition seule
    assert "\n--\nRanger le grenier\nMaison · attend votre réponse\n" in vue
    assert "Garder les livres de la note &amp; &lt;b&gt;jouets&lt;/b&gt; ?" in vue
    b.passer()
    ecran.attendre(1)                                                                # toujours là, pas doublée
    ecran.cliquer(0, "default")
    jusqua(lambda: b.ouverts == [GRENIER] and not b.ouvertes)
    b.passer()
    ecran.attendre(1)                                                                # cliquée : ne revient pas
    attend(app, GRENIER, False)
    b.passer()
    attend(app, GRENIER)                                                             # nouvelle demande
    b.passer()
    ecran.attendre(2)
    ecran.cliquer(1, "fermer")
    jusqua(lambda: not b.ouvertes)
    assert b.ouverts == [GRENIER]
    attend(app, GRENIER, False)
    b.passer()
    attend(app, GRENIER)
    b.passer()
    ecran.attendre(3)
    ecran.cliquer(2)                                                                 # clic sur le corps, sous XFCE
    jusqua(lambda: b.ouverts == [GRENIER] * 2)


@linux
def test_arriere_muet_et_file_au_dela_du_nombre_admis(app, ecran, monkeypatch):
    attend(app, "pilotage")
    b = neuf(app, monkeypatch)
    b.passer()
    assert ecran.vues() == []                                                        # l'arriéré ne s'affiche pas
    attend(app, GRENIER)
    attend(app, TAILLER)
    b.passer()
    ecran.attendre(1)
    ecran.cliquer(0)
    jusqua(lambda: not b.ouvertes)
    b.passer()
    assert "Ranger le grenier" in ecran.attendre(2)
    ecran.cliquer(1)


@linux
def test_attend_la_fin_de_l_agent_et_tait_ce_que_l_on_regarde(app, ecran, monkeypatch):
    b = neuf(app, monkeypatch)
    b.passer()
    app.executions._actives["t:" + GRENIER] = {"proc": None}
    attend(app, GRENIER)
    b.passer()
    assert ecran.vues() == [] and b.file == [GRENIER]
    app.executions._actives.clear()
    app.executions.abonner("t:" + GRENIER)
    monkeypatch.setattr(b, "_xdotool", lambda *a: "Test · GoldenBrain Zéro - Navigateur")
    b.passer()
    assert ecran.vues() == [] and b.file == []
    attend(app, TAILLER)
    monkeypatch.setattr(b, "_xdotool", lambda *a: "Autre fenêtre")
    b.passer()
    assert "Tailler la haie" in ecran.attendre(1)
    ecran.cliquer(0)


@linux
def test_non_cliquee_revient_apres_un_redemarrage_sans_doublon(app, ecran, monkeypatch):
    b = neuf(app, monkeypatch)
    b.passer()
    attend(app, GRENIER)
    b.passer()
    ecran.attendre(1)
    jusqua(lambda: b.ouvertes.get(GRENIER) == 40)
    c = neuf(app, monkeypatch)
    c.passer()
    assert "--replace-id=40\n" in ecran.attendre(2)
    # rangée dans un autre projet : ni nouvelle demande, ni adresse morte
    nouveau = app.executions.deplacer_tache(GRENIER, "Travail")["id"]
    c.passer()
    ecran.attendre(2)
    ecran.cliquer(0)
    ecran.cliquer(1)
    jusqua(lambda: b.ouverts and c.ouverts)
    lances = []
    monkeypatch.setattr(c, "_xdotool", lambda *a: "")
    monkeypatch.setattr(bureau, "environnement", lambda: {})      # sans écran, il interrogerait systemd par ce même Popen
    monkeypatch.setattr(bureau.subprocess, "Popen", lambda cmd, **k: lances.append(cmd))
    bureau.Bureau.ouvrir(c, GRENIER)
    assert lances[0][0] == "xdg-open" and lances[0][1].endswith("/#/tache/" + nouveau)


@linux
def test_page_ouverte_suit_le_clic_sans_nouvel_onglet(app, monkeypatch):
    b = bureau.Bureau(app)
    gestes = []
    monkeypatch.setattr(b, "_xdotool", lambda *a: gestes.append(a) or "77")
    monkeypatch.setattr(bureau.subprocess, "Popen", lambda *a, **k: pytest.fail("nouvel onglet"))
    distante, page = app.executions.abonner("*"), app.executions.abonner("*")
    distante.page, page.page = False, True
    neuve = queue.Queue()
    neuve.page = True

    def navigateur():
        aller = {"t": "aller", "cible": "t:" + GRENIER}
        assert page.get(timeout=5) == aller             # flux d'une page couverte : déjà fermé côté page
        app.executions._abonnes["*"].add(neuve)         # revenue au premier plan, elle en ouvre un autre
        assert neuve.get(timeout=5) == aller
        app.executions.abonner("t:" + GRENIER)
        arrivees.append(1)
    arrivees = []
    fil = threading.Thread(target=navigateur, daemon=True)
    fil.start()
    b.ouvrir(GRENIER)
    fil.join(5)
    assert arrivees and gestes[-1] == ("windowactivate", "77") and distante.empty()


@linux
def test_page_qui_ne_repond_pas_ouvre_le_navigateur(app, monkeypatch):
    b, lances = bureau.Bureau(app), []
    monkeypatch.setattr(bureau, "PAGE_S", 0.3)
    monkeypatch.setattr(b, "_xdotool", lambda *a: "77")
    monkeypatch.setattr(bureau, "environnement", lambda: {})      # sans écran, il interrogerait systemd par ce même Popen
    monkeypatch.setattr(bureau.subprocess, "Popen", lambda cmd, **k: lances.append(cmd))
    app.executions.abonner("*").page = True
    b.ouvrir(GRENIER)
    assert len(lances) == 1


@linux
def test_echec_d_affichage_rend_la_demande_a_la_file(app, ecran, monkeypatch, tmp_path):
    (tmp_path / "bac/notify-send").write_text("#!/bin/sh\nexit 1\n", "utf-8")
    monkeypatch.setattr(bureau, "ESSAI_S", 0.05)
    b = neuf(app, monkeypatch)
    b.passer()
    attend(app, GRENIER)
    b.passer()
    jusqua(lambda: b.file == [GRENIER] and not b.ouvertes)
    assert b.ouverts == []


@linux
def test_dans_15_minutes_puis_elle_revient(app, ecran, monkeypatch):
    b = neuf(app, monkeypatch)
    app.cfg["bureau"]["repos_minutes"] = 15
    b.passer()
    attend(app, GRENIER)
    attend(app, TAILLER)
    b.passer()
    assert "--action=pause=Dans 15 min\n" in ecran.attendre(1) and "1 autre en attente" in ecran.vues()[-1]
    ecran.cliquer(0, "pause")
    jusqua(lambda: not b.ouvertes)
    b.passer()
    ecran.attendre(1)                                        # silence : ni elle, ni la suivante
    assert b.ouverts == [] and neuf(app, monkeypatch).silence > time.time()     # y compris après redémarrage
    b.silence = 0
    monkeypatch.setattr(b, "_xdotool", lambda *a: "Test · GoldenBrain Zéro")
    b.passer()
    ecran.attendre(1)                                        # application au premier plan : rien
    monkeypatch.setattr(b, "_xdotool", lambda *a: "")
    b.passer()
    assert "Tailler la haie" in ecran.attendre(2) or "Ranger le grenier" in ecran.attendre(2)
    ecran.cliquer(1, "fermer")
    jusqua(lambda: not b.ouvertes)

