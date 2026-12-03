"""Synchronisation de la configuration (INV-SYNCCFG-1) : deux postes simulés branchés sur un dépôt nu local —
aller-retour, conflit sans écrasement, mémoires traduites d'un OS à l'autre, exclusions et anti-secret bloquant,
lien de skill consigné et non copié, retour à une version, réseau absent, jonction Windows simulée, débrancher."""

import os
import re
import subprocess
from pathlib import Path

import pytest

from conftest import ecrire
from orchestrateur import synchro_branchement as br
from orchestrateur import synchro_config as sc
from orchestrateur import synchro_registre as reg
from orchestrateur.config_synchro import ConfigSynchro

JETON = "ghp_" + "A1b2C3d4" * 5  # construit : jamais un motif de jeton en clair dans le dépôt (INV-PUB-1)


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout


@pytest.fixture(autouse=True)
def git_isole(tmp_path, monkeypatch):
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = Essai\n\temail = essai@example.org\n[init]\n\tdefaultBranch = main\n",
                   encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def distant(tmp_path):
    d = tmp_path / "distant.git"
    git("init", "--quiet", "--bare", "-b", "main", str(d))
    return d


def poste(tmp_path, nom, distant, skill="commun", texte="# Global\n"):
    m = tmp_path / nom / "maison"
    ecrire(m, ".claude/CLAUDE.md", texte)
    ecrire(m, f".claude/skills/{skill}/SKILL.md", f"---\nname: {skill}\n---\nCorps {nom}\n")
    ecrire(m, ".claude/rules/style.md", "Style.\n")
    ecrire(m, f".claude/projects/{reg.slug(str(m))}-Documents-Vault/memory/MEMORY.md", "Mémoire\n")
    ecrire(m, ".codex/AGENTS.md", "# Codex\n")
    ecrire(m, ".claude/hooks/garde.sh", "exit 0\n").chmod(0o755)
    s = sc.Synchro(ConfigSynchro(depot=str(distant), actif=True), tmp_path / nom / "clone",
                   tmp_path / nom / "etat" / "synchro-config.json", maison=m, poste=nom)
    return s, m


def suivis(distant):
    return set(git("--git-dir", str(distant), "ls-tree", "-r", "--name-only", "main").split())


def test_aller_retour_sans_conflit(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant, skill="alpha")
    assert a.brancher()["etat"] == "a_jour"
    assert (ma / ".claude/skills").is_symlink() and os.path.realpath(ma / ".claude/skills") == str((a.dossier / "skills").resolve())
    assert br.ENTETE_IMPORT in (ma / ".claude/CLAUDE.md").read_text(encoding="utf-8")
    assert "# Global" in (a.dossier / "consignes/claude.md").read_text(encoding="utf-8")
    assert (ma / ".codex/AGENTS.md").is_symlink() and "# Codex" in (ma / ".codex/AGENTS.md").read_text(encoding="utf-8")
    assert {"skills/alpha/SKILL.md", "consignes/claude.md", "claude/rules/style.md",
            "claude/memoires/Documents-Vault/MEMORY.md"} <= suivis(distant)
    assert list(Path(a.etat()["sauvegarde"]).rglob("SKILL.md"))  # l'existant est gardé, horodaté
    assert os.access(a.dossier / "claude/hooks/garde.sh", os.X_OK)  # un hook reste exécutable

    b, mb = poste(tmp_path, "B", distant, skill="beta")
    assert b.brancher()["etat"] == "a_jour"
    assert (mb / ".claude/skills/alpha/SKILL.md").read_text(encoding="utf-8").endswith("Corps A\n")
    a.passe(True)
    assert (ma / ".claude/skills/beta/SKILL.md").is_file()
    # Une écriture par n'importe quel outil tombe dans le clone : la passe l'envoie, l'autre poste la reçoit.
    (ma / ".claude/skills/alpha/SKILL.md").write_text("Modifié sur A\n", encoding="utf-8")
    a.passe()
    b.passe(True)
    assert (mb / ".claude/skills/alpha/SKILL.md").read_text(encoding="utf-8") == "Modifié sur A\n"


def test_conflit_detecte_rien_ecrase_puis_choix(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    b, mb = poste(tmp_path, "B", distant)
    etat = b.brancher()
    assert [c["genre"] for c in etat["conflits"]] == ["integration"]  # même skill, corps différents : rien perdu
    assert b.voir("skills/commun/SKILL.md")["poste"].endswith("Corps B\n")
    b.resoudre("skills/commun/SKILL.md", "poste")
    a.passe(True)
    (ma / ".claude/skills/commun/SKILL.md").write_text("Version A\n", encoding="utf-8")
    (mb / ".claude/skills/commun/SKILL.md").write_text("Version B\n", encoding="utf-8")
    a.passe(True)
    etat = b.passe(True)
    assert etat["etat"] == "conflit" and etat["conflits"][0]["chemin"] == "skills/commun/SKILL.md"
    assert (mb / ".claude/skills/commun/SKILL.md").read_text(encoding="utf-8") == "Version B\n"
    vu = b.voir("skills/commun/SKILL.md")
    assert (vu["poste"], vu["autre"]) == ("Version B\n", "Version A\n")
    assert b.resoudre("skills/commun/SKILL.md", "autre")["etat"] == "a_jour"
    assert (mb / ".claude/skills/commun/SKILL.md").read_text(encoding="utf-8") == "Version A\n"


def test_conflit_garder_ce_poste_pousse_sa_version(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    b, mb = poste(tmp_path, "B", distant, skill="autre")
    b.brancher()
    (ma / ".claude/rules/style.md").write_text("A\n", encoding="utf-8")
    (mb / ".claude/rules/style.md").write_text("B\n", encoding="utf-8")
    a.passe(True)
    assert b.passe(True)["etat"] == "conflit"
    assert b.resoudre("claude/rules/style.md", "poste")["etat"] == "a_jour"
    a.passe(True)
    assert (ma / ".claude/rules/style.md").read_text(encoding="utf-8") == "B\n"


def test_slug_memoire_traduit_linux_windows():
    lin, win = Path("/home/utilisateur"), Path("C:\\Users\\utilisateur")
    assert reg.cle_memoire("-home-utilisateur-Documents-Vault", lin) == "Documents-Vault"
    assert reg.slug_poste("Documents-Vault", win) == "C--Users-utilisateur-Documents-Vault"
    assert reg.cle_memoire("C--Users-utilisateur-Documents-Vault", win) == "Documents-Vault"
    assert reg.cle_memoire("-home-utilisateur", lin) == reg.MAISON_CLE
    assert reg.cle_memoire("-home-utilisateur-proj--claude-worktrees-agent-1", lin) is None
    assert reg.cle_memoire("-home-utilisateur--claude-jobs-abc", lin) is None
    assert reg.cle_memoire("-tmp-ailleurs", lin) is None


def test_memoire_branchee_sous_le_slug_de_l_autre_poste(tmp_path, distant):
    a, _ = poste(tmp_path, "A", distant)
    a.brancher()
    b, mb = poste(tmp_path, "B", distant, skill="b")
    b.brancher()
    lien = mb / ".claude/projects" / f"{reg.slug(str(mb))}-Documents-Vault" / "memory"
    assert lien.is_symlink()
    assert os.path.realpath(lien) == str((b.dossier / "claude/memoires/Documents-Vault").resolve())


def test_exclusions_et_anti_secret_bloquant(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    ecrire(ma, ".claude/skills/commun/.env", "CLE=1\n")
    ecrire(ma, ".claude/skills/commun/journal.jsonl", "{}\n")
    ecrire(ma, ".claude/skills/commun/__pycache__/x.pyc", "x")
    a.brancher()
    assert not {x for x in suivis(distant) if x.endswith((".env", ".jsonl", ".pyc"))}
    ecrire(ma, ".claude/skills/commun/notes.md", f"jeton {JETON}\n")
    etat = a.passe(True)
    assert etat["etat"] == "en_retard" and etat["bloques"][0]["chemin"] == "skills/commun/notes.md"
    assert JETON not in str(etat) and "skills/commun/notes.md" not in suivis(distant)
    (ma / ".claude/skills/commun/notes.md").write_text("propre\n", encoding="utf-8")
    assert a.passe(True)["etat"] == "a_jour" and "skills/commun/notes.md" in suivis(distant)


def test_lien_de_skill_consigne_et_non_copie(tmp_path, distant):
    externe = tmp_path / "skills-externes"
    ecrire(externe, "ext/SKILL.md", "---\nname: ext\n---\n")
    git("init", "--quiet", str(externe))
    git("remote", "add", "origin", "https://example.org/skills.git", cwd=externe)
    a, ma = poste(tmp_path, "A", distant)
    os.symlink(externe / "ext", ma / ".claude/skills/ext", target_is_directory=True)
    a.brancher()
    assert (ma / ".claude/skills/ext/SKILL.md").is_file()  # toujours installé sur A, par le clone
    assert not [x for x in suivis(distant) if x.startswith("skills/ext/")]
    liens = reg.lire_liens(git("--git-dir", str(distant), "show", "main:liens.toml").encode("utf-8"))
    assert liens == [{"chemin": "skills/ext", "cible": str(externe / "ext"), "depot": "https://example.org/skills.git"}]
    b, _ = poste(tmp_path, "B", distant, skill="b")
    assert b.brancher()["liens"] == [{**liens[0], "present": False}]  # « à installer » sur B


def test_retour_a_une_version(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    regle = ma / ".claude/rules/style.md"
    regle.write_text("v2\n", encoding="utf-8")
    a.passe(raison="REX de la tâche t-1")
    v = a.versions("claude/rules/style.md")
    assert [x["message"] for x in v][:1] == ["REX de la tâche t-1"] and v[0]["poste"] == "A"
    a.revenir("claude/rules/style.md", v[-1]["sha"])
    assert regle.read_text(encoding="utf-8") == "Style.\n"
    assert len(a.versions("claude/rules/style.md")) == len(v) + 1  # nouvel enregistrement, rien de réécrit


def test_echec_reseau_en_retard_sans_perte(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    cache = distant.with_name("ailleurs.git")
    distant.rename(cache)
    (ma / ".claude/rules/style.md").write_text("hors ligne\n", encoding="utf-8")
    assert a.passe(True)["etat"] == "en_retard"
    assert (ma / ".claude/rules/style.md").read_text(encoding="utf-8") == "hors ligne\n"
    cache.rename(distant)
    assert a.passe(True)["etat"] == "a_jour"
    assert git("--git-dir", str(distant), "show", "main:claude/rules/style.md") == "hors ligne\n"


def test_import_reprend_les_lignes_ajoutees(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    f.write_text(f.read_text(encoding="utf-8") + "Nouvelle règle\n", encoding="utf-8")
    a.passe()
    assert "Nouvelle règle" in (a.dossier / "consignes/claude.md").read_text(encoding="utf-8")
    assert "Nouvelle règle" not in f.read_text(encoding="utf-8")


def test_import_echappe_les_espaces_du_chemin(tmp_path, distant):
    a, ma = poste(tmp_path, "Poste avec espace", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    lignes = [x for x in f.read_text(encoding="utf-8").splitlines() if x.startswith("@")]
    assert len(lignes) == 2 and all("\\ " in x and " " not in x.replace("\\ ", "") for x in lignes)
    # Lecture de Claude Code : l'import s'arrête au premier espace non échappé.
    lus = [re.match(r"@((?:[^\s\\]|\\ )+)", x)[1].replace("\\ ", " ") for x in lignes]
    assert all(Path(x).is_file() for x in lus)
    # Un fichier écrit avant l'échappement est réécrit, sans reprendre ses imports dans le spécifique.
    attendu = f.read_bytes()
    f.write_bytes(attendu.replace(b"\\ ", b" "))
    a.passe()
    assert f.read_bytes() == attendu
    assert "@" not in (a.dossier / "consignes/claude.md").read_text(encoding="utf-8")


def test_agregat_modifie_sur_place_est_un_conflit(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    f = ma / ".codex/AGENTS.md"
    f.unlink()
    f.write_text("Réécrit par Codex\n", encoding="utf-8")  # écriture atomique d'un outil : le lien est remplacé
    etat = a.passe()
    assert etat["conflits"][0]["genre"] == "agrege" and f.read_text(encoding="utf-8") == "Réécrit par Codex\n"
    a.resoudre(etat["conflits"][0]["chemin"], "poste")
    assert (a.dossier / "consignes/codex.md").read_text(encoding="utf-8") == "Réécrit par Codex\n"
    assert f.is_symlink() and "Réécrit par Codex" in f.read_text(encoding="utf-8")


def test_jonction_windows_simulee(tmp_path, monkeypatch):
    appels = []

    def faux_run(cmd, **_):
        appels.append(cmd)
        os.symlink(cmd[-1], cmd[-2], target_is_directory=True)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr(br, "SYSTEME", "nt")
    monkeypatch.setattr(br.subprocess, "run", faux_run)
    lien, cible = tmp_path / "p" / "skills", tmp_path / "clone" / "skills"
    cible.mkdir(parents=True)
    br.lier_dossier(lien, cible)
    assert appels == [["cmd", "/c", "mklink", "/J", str(lien), str(cible)]]


@pytest.mark.skipif(os.name != "nt", reason="jonction réelle : Windows seulement")
def test_jonction_windows_reelle(tmp_path):
    cible = tmp_path / "c"
    cible.mkdir()
    br.lier_dossier(tmp_path / "l", cible)
    assert br.pointe(tmp_path / "l", cible)


def test_debrancher_rend_des_copies_independantes(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    assert a.debrancher()["branche"] is False
    assert not (ma / ".claude/skills").is_symlink() and (ma / ".claude/skills/commun/SKILL.md").is_file()
    assert (ma / ".claude/CLAUDE.md").read_text(encoding="utf-8") == "# Global\n"
    assert not (ma / ".codex/AGENTS.md").is_symlink()


def test_apres_ecriture_envoie(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    (ma / ".claude/rules/style.md").write_text("par l'écran\n", encoding="utf-8")
    sc.installer(a)
    try:
        sc.apres_ecriture("Consignes : style.md").join(30)
    finally:
        sc.installer(None)
    assert git("--git-dir", str(distant), "log", "-1", "--format=%s", "main").strip() == "Consignes : style.md"
    assert sc.apres_ecriture("rien") is None


def test_adresse_changee_sous_un_poste_branche_ne_deplace_rien(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    a.reglage.depot = str(tmp_path / "autre.git")
    etat = a.passe(True)
    assert etat["etat"] == "en_retard" and "débranchez" in etat["erreur"]
    assert (ma / ".claude/skills/commun/SKILL.md").is_file()  # les liens visent toujours le même clone
