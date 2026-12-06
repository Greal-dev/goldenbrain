"""INV-OPENCODE-1 : la copie d'OpenCode gérée par GoldenBrain (épinglage, vérification, extraction, priorité)."""

import gzip
import hashlib
import io
import tarfile
import zipfile

import pytest

from orchestrateur import opencode_gere
from orchestrateur.harnais import processus


@pytest.fixture(autouse=True)
def donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("GB_DONNEES", str(tmp_path / "donnees"))
    return tmp_path / "donnees"


def test_les_cinq_postes_sont_epingles_sur_la_meme_version():
    noms = [opencode_gere.cle(p, m) for p, m in (("linux", "x86_64"), ("linux", "aarch64"), ("darwin", "arm64"),
                                                ("darwin", "x86_64"), ("win32", "AMD64"))]
    assert len(set(noms)) == 5
    for nom in noms:
        url, empreinte = opencode_gere.composant(nom)
        assert url.startswith("https://github.com/anomalyco/opencode/releases/download/v")
        assert f"/v{opencode_gere.version()}/" in url and len(empreinte) == 64
    assert opencode_gere.cle("linux", "riscv64") == "" and opencode_gere.cle("sunos5", "x86_64") == ""


def archive(tmp_path, format_, membres):
    chemin = tmp_path / f"a.{format_}"
    if format_ == "zip":
        with zipfile.ZipFile(chemin, "w") as z:
            for nom, contenu in membres:
                z.writestr(nom, contenu)
    else:
        with gzip.GzipFile(chemin, "wb") as gz, tarfile.TarFile(fileobj=gz, mode="w") as t:
            for nom, contenu in membres:
                info = tarfile.TarInfo(nom)
                info.size = len(contenu)
                t.addfile(info, io.BytesIO(contenu))
    return chemin


def epingler(monkeypatch, chemin, empreinte=""):
    empreinte = empreinte or hashlib.sha256(chemin.read_bytes()).hexdigest()
    monkeypatch.setattr(opencode_gere, "composant", lambda nom="": (chemin.as_uri(), empreinte))
    monkeypatch.setattr(opencode_gere, "version", lambda: "9.9.9")


@pytest.mark.parametrize("format_", ["tar.gz", "zip"])
def test_seul_l_executable_attendu_est_ecrit(tmp_path, monkeypatch, donnees, format_):
    nom = opencode_gere.chemin().name
    epingler(monkeypatch, archive(tmp_path, format_, [("../dehors", b"x"), (nom, b"binaire")]))
    vus = []
    dest = opencode_gere.telecharger(lambda recu, total: vus.append((recu, total)))
    assert dest.read_bytes() == b"binaire" and dest.parent == donnees / "outils" / "opencode-9.9.9"
    assert [p.name for p in dest.parent.iterdir()] == [nom] and not (donnees / "outils" / "dehors").exists()
    assert vus and vus[-1][0] > 0 and opencode_gere.installe() == str(dest)
    assert opencode_gere.est_gere(str(dest)) and not opencode_gere.est_gere("/usr/bin/opencode")


def test_empreinte_differente_rien_n_est_garde(tmp_path, monkeypatch):
    epingler(monkeypatch, archive(tmp_path, "tar.gz", [("opencode", b"autre")]), "0" * 64)
    with pytest.raises(opencode_gere.ErreurOpencode) as e:
        opencode_gere.telecharger()
    assert e.value.motif == "empreinte" and opencode_gere.installe() == ""
    assert list(opencode_gere.chemin().parent.iterdir()) == []


def test_archive_sans_l_executable_refusee(tmp_path, monkeypatch):
    epingler(monkeypatch, archive(tmp_path, "tar.gz", [("sous/opencode", b"x")]))
    with pytest.raises(opencode_gere.ErreurOpencode) as e:
        opencode_gere.telecharger()
    assert e.value.motif == "archive" and list(opencode_gere.chemin().parent.iterdir()) == []


def test_opencode_de_l_utilisateur_prime_la_copie_geree(monkeypatch):
    monkeypatch.setattr(opencode_gere, "installe", lambda: "/donnees/opencode")
    monkeypatch.setattr(processus.shutil, "which", lambda c: None)
    assert processus.resoudre("opencode") == ["/donnees/opencode"]
    with pytest.raises(FileNotFoundError):
        processus.resoudre("codex")
    monkeypatch.setattr(processus.shutil, "which", lambda c: f"/usr/bin/{c}")
    assert processus.resoudre("opencode") == ["/usr/bin/opencode"]
