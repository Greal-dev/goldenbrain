"""Synchronisation de la configuration (INV-SYNCCFG-1) : deux postes simulés branchés sur un dépôt nu local —
aller-retour, conflit sans écrasement, mémoires traduites d'un OS à l'autre, exclusions et anti-secret bloquant,
skills exposés à plat (un lien par skill), lien de skill consigné et non copié, retour à une version, réseau
absent, jonction Windows simulée, débrancher."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import ecrire
from goldenbrain import synchro_branchement as br
from goldenbrain import synchro_config as sc
from goldenbrain import synchro_registre as reg
from goldenbrain.config_synchro import ConfigSynchro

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
    assert not (ma / ".claude/skills").is_symlink() and reg.est_lien(ma / ".claude/skills/alpha")  # jonction sous Windows
    assert os.path.realpath(ma / ".claude/skills/alpha") == str((a.dossier / "skills/alpha").resolve())
    assert "consignes/AGENTS.md" in (ma / ".claude/CLAUDE.md").read_text(encoding="utf-8")
    assert "# Global" in (ma / ".claude/CLAUDE.md").read_text(encoding="utf-8")
    assert "# Global" not in (a.dossier / "consignes/claude.md").read_text(encoding="utf-8")
    assert (reg.est_lien(ma / ".codex/AGENTS.md") or os.name == "nt") and "# Codex" in (ma / ".codex/AGENTS.md").read_text(encoding="utf-8")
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
    assert (vu["poste"].replace("\r\n", "\n"), vu["autre"].replace("\r\n", "\n")) == ("Version B\n", "Version A\n")  # CRLF écrit par Windows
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
    assert reg.est_lien(lien)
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


LIGNES = "".join(f"Règle {i} : un texte assez long pour que git voie un renommage.\n" for i in range(12))


def test_anti_secret_sur_un_fichier_renomme(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    ecrire(ma, ".claude/rules/long.md", LIGNES)
    a.brancher()
    (ma / ".claude/rules/long.md").unlink()
    ecrire(ma, ".claude/rules/renomme.md", LIGNES + f"jeton {JETON}\n")  # git y voit un renommage (statut R)
    etat = a.passe(True)
    assert etat["etat"] == "en_retard" and etat["bloques"][0]["chemin"] == "claude/rules/renomme.md"
    assert "claude/rules/renomme.md" not in suivis(distant)


def test_garder_ce_poste_face_a_un_renommage_distant(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    ecrire(ma, ".claude/rules/long.md", LIGNES)
    a.brancher()
    b, mb = poste(tmp_path, "B", distant, skill="autre")
    b.brancher()
    (ma / ".claude/rules/long.md").unlink()
    ecrire(ma, ".claude/rules/renomme.md", LIGNES.replace("Règle 3 ", "Règle 3 de A "))
    ecrire(mb, ".claude/rules/long.md", LIGNES.replace("Règle 3 ", "Règle 3 de B "))
    a.passe(True)
    etat = b.passe(True)
    assert etat["etat"] == "conflit"
    for c in etat["conflits"]:
        b.resoudre(c["chemin"], "poste")
    assert b.etat()["conflits"] == {}
    assert "Règle 3 de B" in (mb / ".claude/rules/long.md").read_text(encoding="utf-8")  # la version de ce poste
    assert "Règle 3 de B" in git("--git-dir", str(distant), "show", "main:claude/rules/long.md")
    assert "claude/rules/renomme.md" not in suivis(distant)  # le renommage de l'autre poste est écarté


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
    assert os.path.realpath(ma / ".claude/skills/ext") == str((externe / "ext").resolve())
    liens = reg.lire_liens(git("--git-dir", str(distant), "show", "main:liens.toml").encode("utf-8"))
    assert liens == [{"chemin": "skills/ext", "cible": str(externe / "ext"), "depot": "https://example.org/skills.git"}]
    b, _ = poste(tmp_path, "B", distant, skill="b")
    assert b.brancher()["liens"] == [{**liens[0], "present": False}]  # « à installer » sur B


def ranger(tmp_path, distant, fichiers):
    """Un autre poste écrit dans le dépôt des skills rangés en `skills/<dossier>/<nom>` (None : retiré)."""
    t = tmp_path / "auteur"
    if not t.exists():
        git("clone", "--quiet", str(distant), str(t))
    else:
        git("pull", "--quiet", cwd=t)
    for rel, texte in fichiers.items():
        if texte is None:
            shutil.move(t / rel, tmp_path / f"retire-{Path(rel).name}")
        else:
            ecrire(t, rel, texte)
    git("add", "-A", cwd=t)
    git("commit", "--quiet", "-m", "rangement", cwd=t)
    git("push", "--quiet", "origin", "HEAD:main", cwd=t)


def liens_de(dossier):
    return {x.name for x in dossier.iterdir() if reg.est_lien(x)}


RANGE = {"skills/general/alpha/SKILL.md": "Alpha\n", "skills/metier/beta/SKILL.md": "Beta\n",
         "skills/CATALOGUE.md": "Carte\n", "skills/synced/distant/SKILL.md": "Jamais relié\n"}


def test_un_lien_par_skill_range_en_dossiers(tmp_path, distant):
    ranger(tmp_path, distant, RANGE)
    a, ma = poste(tmp_path, "A", distant, skill="local")
    ecrire(ma, ".claude/skills/synced/web/SKILL.md", "claude.ai\n")
    ecrire(ma, ".claude/skills/alpha/SKILL.md", "Alpha du poste\n")
    ecrire(ma, ".codex/skills/.system/x/SKILL.md", "livré par Codex\n")
    ecrire(ma, ".codex/skills/de-codex/SKILL.md", "Codex\n")
    etat = a.brancher()
    attendus = {"alpha", "beta", "local", "de-codex"}
    for dossier in (ma / ".claude/skills", ma / ".codex/skills"):
        assert not dossier.is_symlink() and liens_de(dossier) == attendus
    assert os.path.realpath(ma / ".claude/skills/beta") == str((a.dossier / "skills/metier/beta").resolve())
    # Absent du dépôt : intégré (dans general/) avant son lien ; différent : conflit, l'original en sauvegarde.
    assert {"skills/general/local/SKILL.md", "skills/general/de-codex/SKILL.md"} <= suivis(distant)
    assert [c["chemin"] for c in etat["conflits"]] == ["skills/general/alpha/SKILL.md"]
    assert a.voir("skills/general/alpha/SKILL.md")["poste"] == "Alpha du poste\n"
    # `synced/` et `.system` restent des dossiers réels du poste, absents du dépôt.
    assert not (ma / ".claude/skills/synced").is_symlink() and (ma / ".claude/skills/synced/web/SKILL.md").is_file()
    assert (ma / ".codex/skills/.system/x/SKILL.md").is_file()
    assert not [x for x in suivis(distant) if x.startswith("skills/synced/web") or ".system" in x]
    # Le chemin à plat du poste se traduit vers le rangement du dépôt (historique d'un fichier).
    assert reg.vers_depot(ma / ".claude/skills/beta/SKILL.md", ma, a.dossier) == "skills/metier/beta/SKILL.md"


def test_skill_ajoute_retire_ou_deplace_dans_le_depot(tmp_path, distant):
    ranger(tmp_path, distant, RANGE)
    a, ma = poste(tmp_path, "A", distant, skill="local")
    a.brancher()
    skills = ma / ".claude/skills"
    ranger(tmp_path, distant, {"skills/metier/gamma/SKILL.md": "Gamma\n", "skills/metier/beta": None})
    a.passe(True)
    assert liens_de(skills) == {"alpha", "gamma", "local"} and not os.path.lexists(skills / "beta")
    ranger(tmp_path, distant, {"skills/metier/alpha/SKILL.md": "Alpha\n", "skills/general/alpha": None})
    a.passe(True)
    assert os.path.realpath(skills / "alpha") == str((a.dossier / "skills/metier/alpha").resolve())
    # Créé sur le poste après le branchement : intégré puis relié à la passe suivante, fichiers d'abord.
    ecrire(ma, ".claude/skills/neuf/SKILL.md", "Neuf\n")
    ecrire(ma, ".claude/skills/brouillon/notes.md", "pas encore un skill\n")
    a.passe()
    assert reg.est_lien(skills / "neuf") and "skills/general/neuf/SKILL.md" in suivis(distant)
    assert (ma / ".codex/skills/neuf/SKILL.md").is_file() and not (skills / "brouillon").is_symlink()
    # Un lien remplacé par un dossier réel : repris, et la sauvegarde ne s'écrase pas.
    for tour in ("un", "deux"):
        br.retirer_lien(skills / "neuf")
        ecrire(ma, ".claude/skills/neuf/SKILL.md", f"{tour}\n")
        a.passe()
        a.resoudre("skills/general/neuf/SKILL.md", "poste")
        assert reg.est_lien(skills / "neuf") and (skills / "neuf/SKILL.md").read_text(encoding="utf-8") == f"{tour}\n"
    assert len(list(Path(a.etat()["sauvegarde"]).glob(".claude/skills/neuf*"))) == 3  # première intégration et les deux reprises


def test_ancien_lien_du_dossier_entier_remplace(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    skills = ma / ".claude/skills"
    br.retirer_lien(skills / "commun")
    skills.rmdir()
    os.symlink(a.dossier / "skills", skills, target_is_directory=True)
    ecrire(skills, "synced/x/SKILL.md", "claude.ai\n")  # écrit sous l'ancien lien, donc dans le clone
    a.passe()
    assert not skills.is_symlink() and liens_de(skills) == {"commun"}
    assert not (skills / "synced").is_symlink() and (skills / "synced/x/SKILL.md").read_text("utf-8") == "claude.ai\n"


def test_skill_installe_par_lien_deja_dans_le_depot(tmp_path, distant):
    ranger(tmp_path, distant, {"skills/metier/lot/SKILL.md": "Dépôt\n"})
    externe = ecrire(tmp_path / "lot-externe", "lot/SKILL.md", "Ancien lot\n").parent
    a, ma = poste(tmp_path, "A", distant)
    os.symlink(externe, ma / ".claude/skills/lot", target_is_directory=True)
    a.brancher()
    assert (ma / ".claude/skills/lot/SKILL.md").read_text(encoding="utf-8") == "Dépôt\n"
    assert (externe / "SKILL.md").read_text(encoding="utf-8") == "Ancien lot\n"  # l'autre dépôt reste intact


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


def test_ligne_ajoutee_au_fichier_global_survit_a_la_passe(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    f.write_text(f.read_text(encoding="utf-8") + "Nouvelle règle\n", encoding="utf-8")
    a.passe()
    assert "Nouvelle règle" in f.read_text(encoding="utf-8")
    assert "Nouvelle règle" not in (a.dossier / "consignes/claude.md").read_text(encoding="utf-8")


def test_passe_sans_changement_ne_reecrit_pas_le_fichier_global(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    f.write_text(f.read_text(encoding="utf-8") + "Autre règle\n", encoding="utf-8")
    avant = f.stat().st_mtime_ns
    a.passe()
    assert f.stat().st_mtime_ns == avant


def test_import_manquant_est_rajoute_a_la_fin_sans_toucher_au_reste(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    attendu = f.read_text(encoding="utf-8")
    lignes = attendu.splitlines()
    del lignes[[i for i, x in enumerate(lignes) if x.startswith("@")][-1]]  # le dernier import disparaît
    f.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    a.passe()
    assert f.read_text(encoding="utf-8") == attendu


def test_import_manquant_seul_est_ajoute_et_ligne_utilisateur_gardee(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    f.write_text("Ma règle\n", encoding="utf-8")
    a.passe()
    lignes = f.read_text(encoding="utf-8").splitlines()
    assert lignes[0] == "Ma règle"
    assert sum(x.startswith("@") for x in lignes) == 2


def test_brancher_garde_le_fichier_global_existant(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant, texte="Ma règle\n")
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    assert f.read_text(encoding="utf-8").startswith("Ma règle\n")
    assert "Ma règle" not in (a.dossier / "consignes/claude.md").read_text(encoding="utf-8")


def test_import_echappe_les_espaces_du_chemin(tmp_path, distant):
    a, ma = poste(tmp_path, "Poste avec espace", distant)
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    lignes = [x for x in f.read_text(encoding="utf-8").splitlines() if x.startswith("@")]
    assert len(lignes) == 2 and all("\\ " in x and " " not in x.replace("\\ ", "") for x in lignes)
    # Lecture de Claude Code : l'import s'arrête au premier espace non échappé.
    lus = [re.match(r"@((?:[^\s\\]|\\ )+)", x)[1].replace("\\ ", " ") for x in lignes]
    assert all(Path(x).is_file() for x in lus)
    # Une ligne d'import écrite sans échappement compte comme présente : le fichier reste intouché.
    attendu = f.read_bytes()
    f.write_bytes(attendu.replace(b"\\ ", b" "))
    donnees = f.read_bytes()
    a.passe()
    assert f.read_bytes() == donnees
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
    assert (reg.est_lien(f) or os.name == "nt") and "Réécrit par Codex" in f.read_text(encoding="utf-8")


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


def test_une_jonction_par_skill_sous_windows_simule(tmp_path, distant, monkeypatch):
    jonctions, vrai_run = [], subprocess.run

    def faux_run(cmd, *args, **kw):
        if cmd[0] != "cmd":
            return vrai_run(cmd, *args, **kw)
        jonctions.append(Path(cmd[-2]))
        os.symlink(cmd[-1], cmd[-2], target_is_directory=True)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    ranger(tmp_path, distant, RANGE)
    a, ma = poste(tmp_path, "A", distant, skill="local")
    monkeypatch.setattr(br, "SYSTEME", "nt")
    monkeypatch.setattr(br.subprocess, "run", faux_run)
    a.brancher()
    skills = ma / ".claude/skills"
    assert {p.name for p in jonctions if p.parent == skills} == {"alpha", "beta", "local"}
    assert skills not in jonctions and not skills.is_symlink()
    jonctions.clear()
    a.passe()
    assert not jonctions  # une passe sans changement ne refait rien


@pytest.mark.skipif(os.name != "nt", reason="jonction réelle : Windows seulement")
def test_jonction_windows_reelle(tmp_path):
    cible = tmp_path / "c"
    cible.mkdir()
    br.lier_dossier(tmp_path / "l", cible)
    assert br.pointe(tmp_path / "l", cible)


def test_debrancher_ne_retire_que_les_imports(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant, texte="Ma règle\n")
    a.brancher()
    f = ma / ".claude/CLAUDE.md"
    f.write_text(f.read_text(encoding="utf-8") + "Autre règle\n", encoding="utf-8")
    a.debrancher()
    assert f.read_text(encoding="utf-8") == "Ma règle\nAutre règle\n"


def test_debrancher_rend_des_copies_independantes(tmp_path, distant):
    a, ma = poste(tmp_path, "A", distant)
    a.brancher()
    assert a.debrancher()["branche"] is False
    assert not (ma / ".claude/skills").is_symlink() and not (ma / ".claude/skills/commun").is_symlink()
    assert (ma / ".claude/skills/commun/SKILL.md").is_file()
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


def test_noms_jamais_relies(tmp_path):
    for rel in ("skills/general/a&b/SKILL.md", "skills/general/todos/SKILL.md", "skills/general/sain/SKILL.md"):
        (tmp_path / rel).parent.mkdir(parents=True)
        (tmp_path / rel).write_text("x", encoding="utf-8")
    assert list(reg.skills_clone(tmp_path)) == ["sain"]


def test_nouveau_skill_homonyme_d_un_dossier_de_rangement(tmp_path):
    (tmp_path / "skills" / "dev" / "beta").mkdir(parents=True)
    (tmp_path / "skills" / "dev" / "beta" / "SKILL.md").write_text("x", encoding="utf-8")
    assert reg.nouveau_skill(tmp_path, "dev") == "skills/general/dev"
    assert reg.nouveau_skill(tmp_path, "seul") == "skills/seul"


def seme_ancien_nom(tmp_path, distant):
    """Dépôt distant dans son état d'avant : le commun s'appelle encore `consignes/communes.md`."""
    w = tmp_path / "semis"
    git("init", "--quiet", "-b", "main", str(w))
    ecrire(w, "consignes/communes.md", "# Commun\n")
    ecrire(w, "consignes/claude.md", "# Spécifique\n")
    git("-C", str(w), "add", "-A")
    git("-C", str(w), "commit", "--quiet", "-m", "ancien nom")
    git("-C", str(w), "push", "--quiet", str(distant), "HEAD:main")


def test_migration_renomme_le_commun_et_remplace_l_import(tmp_path, distant):
    seme_ancien_nom(tmp_path, distant)
    a, ma = poste(tmp_path, "A", distant, texte="Ma règle\n")
    f = ma / ".claude/CLAUDE.md"
    f.write_text("Ma règle\n@" + str(tmp_path / "A" / "clone" / "consignes/communes.md") + "\n", encoding="utf-8")
    assert a.brancher()["etat"] == "a_jour"
    assert (a.dossier / "consignes/AGENTS.md").read_text(encoding="utf-8") == "# Commun\n"
    assert not (a.dossier / "consignes/communes.md").exists()
    assert "consignes/AGENTS.md" in suivis(distant) and "consignes/communes.md" not in suivis(distant)
    texte = f.read_text(encoding="utf-8")
    assert texte.startswith("Ma règle\n") and "communes.md" not in texte and "consignes/AGENTS.md" in texte
    assert texte.count("@") == 2  # le commun (remplacé au même rang) et le spécifique
    a.debrancher()
    assert f.read_text(encoding="utf-8") == "Ma règle\n"  # l'import renommé se retire comme les autres


def test_migration_sans_perte_quand_le_nouveau_nom_existe(tmp_path, distant):
    seme_ancien_nom(tmp_path, distant)
    a, ma = poste(tmp_path, "A", distant)
    a.cloner()
    ecrire(a.dossier, "consignes/AGENTS.md", "# Déjà là\n")
    a._migrate_shared()
    assert (a.dossier / "consignes/communes.md").read_text(encoding="utf-8") == "# Commun\n"
    assert (a.dossier / "consignes/AGENTS.md").read_text(encoding="utf-8") == "# Déjà là\n"
