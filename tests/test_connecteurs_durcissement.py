"""Durcissement des connecteurs (commit 0 du lot 3) : dossier des secrets en 0700, écriture durable, lecture unique.

Couvre INV-CONN-2 (tout ou rien après une panne, dossier privé) et INV-CONN-3 (la commande lancée et les
secrets viennent d'une même version du registre). Secrets synthétiques : rien de réel n'est écrit.
"""

from __future__ import annotations

import os
import stat
import threading

import pytest

from orchestrateur import coffre
from orchestrateur import connecteurs_registre as registre

SECRET_V1 = "jeton-FACTICE-lot3-v1"
SECRET_V2 = "jeton-FACTICE-lot3-v2"


def entree(**plus) -> registre.Entree:
    base = {"nom": "mon-outil", "transport": "stdio", "commande": "python3", "arguments": ["-m", "x"],
            "secrets": ["API_TOKEN"]}
    return registre.valider({**base, **plus})


@pytest.mark.skipif(os.name == "nt", reason="droits POSIX")
def test_dossier_des_secrets_cree_en_0700_et_repris_s_il_etait_plus_ouvert(tmp_path):
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": SECRET_V1}, creation=True)
    dossier = tmp_path / "etat" / "connecteurs-secrets"
    assert stat.S_IMODE(dossier.stat().st_mode) == 0o700
    dossier.chmod(0o755)  # un dossier ouvert par un ancien geste ou une copie maladroite
    assert registre.dossier_prive(tmp_path) is True  # corrigé et signalé
    assert stat.S_IMODE(dossier.stat().st_mode) == 0o700
    assert registre.dossier_prive(tmp_path) is False  # déjà conforme : rien à signaler
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET_V1  # le secret reste lisible


def test_panne_d_ecriture_du_registre_garde_l_ancien_etat_entier(tmp_path, monkeypatch):
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": SECRET_V1}, creation=True)
    fichier = tmp_path / "etat" / "connecteurs.toml"
    avant = fichier.read_text(encoding="utf-8")
    vrai_replace = os.replace

    def panne(src, dst, *a, **k):  # arrêt avant le point de validation (le registre n'est pas remplacé)
        if str(dst).endswith("connecteurs.toml"):
            raise OSError("panne simulée")
        return vrai_replace(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", panne)
    with pytest.raises(OSError):
        registre.enregistrer(tmp_path, entree(arguments=["autre"]), {"API_TOKEN": SECRET_V2}, creation=False)
    monkeypatch.setattr(os, "replace", vrai_replace)
    assert fichier.read_text(encoding="utf-8") == avant
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET_V1
    dossier = tmp_path / "etat" / "connecteurs-secrets"
    assert not list(dossier.glob("*.neuf")) and not list(dossier.glob("*.tmp"))  # rien de demi-fait


def test_arret_apres_validation_annonce_absent_puis_reprise_achève(tmp_path, monkeypatch):
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": SECRET_V1}, creation=True)
    dossier = tmp_path / "etat" / "connecteurs-secrets"
    vraie_reprise = registre.reprise

    def arret(donnees):  # la reprise qui suit le point de validation ne peut pas finir
        if list(dossier.glob("*.neuf")):
            raise OSError("arrêt simulé")
        return vraie_reprise(donnees)

    monkeypatch.setattr(registre, "reprise", arret)
    with pytest.raises(OSError):
        registre.enregistrer(tmp_path, entree(arguments=["autre"]), {"API_TOKEN": SECRET_V2}, creation=False)
    monkeypatch.setattr(registre, "reprise", vraie_reprise)
    assert registre.lire(tmp_path)[0].arguments == ["autre"]  # le registre a validé le nouvel état
    assert registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN")["secret_present"] is False  # pas encore achevé
    registre.reprise(tmp_path)
    assert registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN")["secret_present"] is True
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET_V2
    assert not list(dossier.glob("*.neuf"))


def test_course_modification_concurrente_pendant_la_lecture_de_la_cible(tmp_path, monkeypatch):
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": SECRET_V1}, creation=True)
    vraie_valeur = registre.valeur_secret
    ecriture = []

    def ecrire_pendant_la_lecture(donnees, nom, cle):
        # Une autre écriture tente de changer la commande et le secret pendant la lecture du lancement.
        def autre():
            try:
                registre.enregistrer(tmp_path, entree(commande="autre-programme"), {"API_TOKEN": SECRET_V2},
                                     creation=False)
            except Exception as err:  # noqa: BLE001 — le test veut voir l'échec, pas le masquer
                ecriture.append(err)
        fil = threading.Thread(target=autre)
        fil.start()
        fil.join(timeout=0.3)  # l'écriture attend le verrou : elle ne passe pas au milieu de la lecture
        assert fil.is_alive()
        valeur = vraie_valeur(donnees, nom, cle)
        ecriture.append(fil)
        return valeur

    monkeypatch.setattr(registre, "valeur_secret", ecrire_pendant_la_lecture)
    e, env = registre.instantane(tmp_path, "mon-outil")
    monkeypatch.setattr(registre, "valeur_secret", vraie_valeur)
    assert e.commande == "python3"  # la cible lancée est celle lue avant l'écriture
    assert env["API_TOKEN"] == env[registre.variable("mon-outil", "API_TOKEN")] == SECRET_V1
    fil = next(x for x in ecriture if isinstance(x, threading.Thread))
    fil.join(timeout=5)
    assert not fil.is_alive() and not [x for x in ecriture if isinstance(x, Exception)]
    assert registre.lire(tmp_path)[0].commande == "autre-programme"  # l'écriture a bien eu lieu, après


def test_instantane_d_une_entree_absente_ne_lance_rien(tmp_path):
    assert registre.instantane(tmp_path, "inconnu") is None
    if os.name != "nt":
        assert coffre.dossier_prive(tmp_path / "etat" / "connecteurs-secrets") is False
