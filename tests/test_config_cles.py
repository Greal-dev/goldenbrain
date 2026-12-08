"""Nommage anglais de `config.toml` : lecture des deux nommages, migration, écritures (INV-CONFIG-1)."""
import tomllib
from pathlib import Path

import pytest

from goldenbrain import config_cles
from goldenbrain.api_interface import remplacer_section
from goldenbrain.api_simultanes import ecrire_cles
from goldenbrain.cerveau import poser_racine
from goldenbrain.config import RACINE_DEPOT, charger

ANCIEN = '''# réglages
[serveur]
port = 8123

[vault]
racine = "~/Vault"
taches = ["Projets/*/taches"]

[moteur]
simultanes_max = 3
harnais_defaut = "claude"

[harnais.claude]
commande = "claude"
modele_defaut = "sonnet"

[[harnais.claude.pools]]
nom = "p1"
familles = ["sonnet"]

[moteurs_par_role.rapide]
harnais = "claude"
modele = "haiku"
repli_modele = "sonnet"

[telegram]
actif = true
jeton_variable = "SECRET-NE-PAS-AFFICHER"
'''

NOUVEAU = '''[server]
port = 8123

[vault]
root = "~/Vault"
tasks = ["Projets/*/taches"]

[engine]
max_concurrent = 3
default_harness = "claude"

[harness.claude]
command = "claude"
default_model = "sonnet"

[[harness.claude.pools]]
name = "p1"
families = ["sonnet"]

[engines_by_role.rapide]
harness = "claude"
model = "haiku"
fallback_model = "sonnet"

[telegram]
active = true
token_variable = "SECRET-NE-PAS-AFFICHER"
'''


def _ecrire(dossier: Path, texte: str) -> Path:
    chemin = dossier / "config.toml"
    chemin.write_bytes(texte.encode("utf-8"))
    return chemin


def test_anciennes_et_nouvelles_cles_se_lisent_pareil(tmp_path):
    a = config_cles.lire(_ecrire(tmp_path, ANCIEN))
    b = config_cles.lire(_ecrire(tmp_path, NOUVEAU))
    assert a == b
    assert a["moteur"]["simultanes_max"] == 3
    assert a["harnais"]["claude"]["pools"][0]["nom"] == "p1"
    assert a["moteurs_par_role"]["rapide"]["repli_modele"] == "sonnet"


@pytest.mark.parametrize("ordre", [("ancien", "nouveau"), ("nouveau", "ancien")])
def test_la_cle_anglaise_l_emporte_sur_l_ancienne_quelle_que_soit_la_place(tmp_path, ordre):
    lignes = {"ancien": "simultanes_max = 1", "nouveau": "max_concurrent = 7"}
    texte = "[engine]\n" + "\n".join(lignes[o] for o in ordre) + "\n"
    assert config_cles.lire(_ecrire(tmp_path, texte))["moteur"] == {"simultanes_max": 7}


def test_section_anglaise_et_section_francaise_se_completent_la_nouvelle_gagne(tmp_path):
    texte = '[moteur]\nsimultanes_max = 1\nsauts_max = 5\n\n[engine]\nmax_concurrent = 9\n'
    assert config_cles.lire(_ecrire(tmp_path, texte))["moteur"] == {"simultanes_max": 9, "sauts_max": 5}


def test_la_table_n_a_ni_collision_ni_double_traduction():
    sections_en = [en for en, _ in config_cles.TABLE.values()]
    assert len(sections_en) == len(set(sections_en))
    for fr, (_en, cles) in config_cles.TABLE.items():
        assert len(set(cles.values())) == len(cles), fr  # un nom anglais = un nom français
        assert not set(cles.values()) & set(cles) - {c for c, v in cles.items() if c == v}, fr


def test_l_exemple_du_depot_charge_et_porte_des_noms_anglais():
    exemple = RACINE_DEPOT / "config.exemple.toml"
    brut = tomllib.loads(exemple.read_text(encoding="utf-8"))
    assert "server" in brut and "serveur" not in brut
    assert charger(exemple).port == 8300


def test_migration_sauvegarde_ne_perd_aucune_cle_et_est_idempotente(tmp_path):
    chemin = _ecrire(tmp_path, ANCIEN)
    avant = config_cles.lire(chemin)
    n = config_cles.migrer_fichier(chemin)
    assert n > 0
    assert (tmp_path / "config.toml.bak").read_bytes() == ANCIEN.encode("utf-8")  # copie intacte, secret compris
    assert config_cles.lire(chemin) == avant  # aucune clé perdue
    assert "[server]" in chemin.read_text(encoding="utf-8") and "[serveur]" not in chemin.read_text(encoding="utf-8")
    assert "# réglages" in chemin.read_text(encoding="utf-8")  # les commentaires de l'utilisateur restent
    assert config_cles.migrer_fichier(chemin) == 0  # deuxième passe : rien à faire
    assert not (tmp_path / "config.toml.bak2").exists()


def test_la_migration_n_ecrase_jamais_une_sauvegarde_plus_ancienne(tmp_path):
    chemin = _ecrire(tmp_path, ANCIEN)
    (tmp_path / "config.toml.bak").write_text("ancienne sauvegarde", encoding="utf-8")
    assert config_cles.migrer_fichier(chemin) > 0
    assert (tmp_path / "config.toml.bak").read_text(encoding="utf-8") == "ancienne sauvegarde"
    assert (tmp_path / "config.toml.bak2").read_bytes() == ANCIEN.encode("utf-8")


def test_la_migration_n_affiche_aucune_valeur(tmp_path, capsys, caplog):
    chemin = _ecrire(tmp_path, ANCIEN)
    retour = config_cles.migrer_fichier(chemin)
    sortie = capsys.readouterr()
    assert isinstance(retour, int)  # un compte de lignes, jamais un contenu
    assert "SECRET-NE-PAS-AFFICHER" not in sortie.out + sortie.err + caplog.text


def test_la_migration_garde_les_chaines_multilignes_et_les_valeurs_intactes(tmp_path):
    texte = '[consigne]\ngabarit = """\nligne avec port = 1 et racine = 2\n[serveur]\n"""\n\n[serveur]\nport = 8200\n'
    chemin = _ecrire(tmp_path, texte)
    avant = config_cles.lire(chemin)
    assert config_cles.migrer_fichier(chemin) > 0
    apres = config_cles.lire(chemin)
    assert apres == avant and apres["consigne"]["gabarit"].count("[serveur]") == 1
    assert "[server]\nport = 8200" in chemin.read_text(encoding="utf-8")


def test_la_migration_refuse_un_resultat_qui_changerait_le_contenu(tmp_path, monkeypatch):
    chemin = _ecrire(tmp_path, ANCIEN)
    monkeypatch.setattr(config_cles, "migrer_texte", lambda t: t.replace("port = 8123", "port = 1"))
    assert config_cles.migrer_fichier(chemin) == 0
    assert chemin.read_bytes() == ANCIEN.encode("utf-8")
    assert not (tmp_path / "config.toml.bak").exists()


def test_la_migration_laisse_un_fichier_illisible_ou_absent_tel_quel(tmp_path):
    chemin = _ecrire(tmp_path, "[serveur\nport = ")
    assert config_cles.migrer_fichier(chemin) == 0
    assert chemin.read_text(encoding="utf-8") == "[serveur\nport = "
    assert config_cles.migrer_fichier(tmp_path / "absent.toml") == 0


def test_ecrire_cles_suit_le_nommage_du_fichier(tmp_path):
    ancien = _ecrire(tmp_path, '[simultanes]\nmode = "auto"\ngarde_max = 2\n')
    ecrire_cles(ancien, "simultanes", {"garde_max": 5, "marge_pct": 10.0})
    brut = tomllib.loads(ancien.read_text(encoding="utf-8"))
    assert brut["simultanes"]["garde_max"] == 5  # la clé déjà écrite en français est remplacée, pas doublée
    assert config_cles.lire(ancien)["simultanes"]["garde_max"] == 5
    assert config_cles.lire(ancien)["simultanes"]["marge_pct"] == 10.0

    neuf = tmp_path / "neuf.toml"
    ecrire_cles(neuf, "simultanes", {"garde_max": 4})
    ecrire_cles(neuf, "moteur", {"simultanes_max": 6})
    texte = neuf.read_text(encoding="utf-8")
    assert "[concurrency]" in texte and "[engine]" in texte and "max_concurrent = 6" in texte
    assert config_cles.lire(neuf)["moteur"] == {"simultanes_max": 6}

    anglais = _ecrire(tmp_path, "[engine]\nmax_concurrent = 2\n")
    ecrire_cles(anglais, "moteur", {"simultanes_max": 8})
    assert anglais.read_text(encoding="utf-8") == "[engine]\nmax_concurrent = 8\n"  # jamais d'ancien nom à côté


def test_ecrire_cles_harnais_dynamique(tmp_path):
    chemin = _ecrire(tmp_path, '[harnais.opencode]\ncommande = "opencode"\n')
    ecrire_cles(chemin, "harnais.opencode", {"modele_defaut": "m1"})
    assert config_cles.lire(chemin)["harnais"]["opencode"] == {"commande": "opencode", "modele_defaut": "m1"}


def test_remplacer_section_suit_le_nommage_et_garde_les_cles_posees_a_la_main(tmp_path):
    chemin = _ecrire(tmp_path, '[synchro_config]\ndepot = "a"\napi = "x"\n')
    remplacer_section(chemin, "synchro_config", [("depot", '"b"')], garder=("api",))
    brut = config_cles.lire(chemin)["synchro_config"]
    assert brut["depot"] == "b" and brut["api"] == "x"
    neuf = tmp_path / "neuf.toml"
    remplacer_section(neuf, "telegram", [("actif", "true")])
    assert config_cles.lire(neuf)["telegram"] == {"actif": True}
    assert "active = true" in neuf.read_text(encoding="utf-8")


@pytest.mark.parametrize(("depart", "attendu"), [
    ('[vault]\nracine = "/a"\ntaches = []\n', 'racine = "/b"'),
    ('[vault]\nroot = "/a"\ntasks = []\n', 'root = "/b"'),
    ("", 'root = "/b"'),
])
def test_poser_racine_garde_le_nommage_du_fichier(tmp_path, depart, attendu):
    chemin = _ecrire(tmp_path, depart)
    poser_racine(chemin, "/b")
    texte = chemin.read_text(encoding="utf-8")
    assert attendu in texte and texte.count("= \"/") == 1
    assert config_cles.lire(chemin)["vault"]["racine"] == "/b"


def test_le_lanceur_windows_lit_le_port_sous_les_deux_nommages(tmp_path, monkeypatch):
    import sys
    monkeypatch.syspath_prepend(str(RACINE_DEPOT / "installation"))
    sys.modules.pop("deja_lance", None)
    import deja_lance
    monkeypatch.delenv("ORCH_CONFIG", raising=False)
    _ecrire(tmp_path, "[server]\nport = 8411\n")
    assert deja_lance.port(tmp_path) == 8411
    _ecrire(tmp_path, "[serveur]\nport = 8412\n")
    assert deja_lance.port(tmp_path) == 8412


def test_le_palier_et_la_dormance_de_pour_finir_ont_leur_nom_anglais(tmp_path):
    """`[interface] palier` → `tier`, `[supervision] finir_j` → `wrap_up_days` : lus sous les deux noms, écrits en anglais."""
    ancien = config_cles.lire(_ecrire(tmp_path, '[interface]\npalier = "kanban"\n[supervision]\nfinir_j = 9\n'))
    nouveau = config_cles.lire(_ecrire(tmp_path, '[interface]\ntier = "kanban"\n[supervision]\nwrap_up_days = 9\n'))
    assert ancien == nouveau == {"interface": {"palier": "kanban"}, "supervision": {"finir_j": 9}}
    lu = charger(_ecrire(tmp_path, f'[vault]\nroot = "{tmp_path.as_posix()}"\ntasks = ["*/taches"]\n[interface]\ntier = "chat"\n[supervision]\nwrap_up_days = 3\n'))
    assert (lu.interface.palier, lu.supervision.finir_j) == ("chat", 3)
    neuf = tmp_path / "neuf.toml"
    remplacer_section(neuf, "interface", [("mode", '"avance"'), ("palier", '"kanban"')])
    assert "tier = \"kanban\"" in neuf.read_text(encoding="utf-8") and "palier" not in neuf.read_text(encoding="utf-8")
