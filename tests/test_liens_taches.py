"""Liens `[titre](#t=<id>)` du manager (INV-MANAGER-3) : id inconnu dégradé en texte avant inscription au fil,
titre seul sur Telegram, consigne et relevé qui portent la règle. Faux bot local, vault temporaire."""

from orchestrateur import liens_taches
from orchestrateur.config_supervision import CONSIGNE
from test_supervision import _relever
from test_telegram import tg, relever  # noqa: F401 (fixture)


class _Vault:
    def index(self):
        return ({"mere": object()}, {})


def test_lien_vers_id_inexistant_degrade_en_texte():
    texte = "Voir [Mère](#t=mere) et [Fantôme](#t=inventee) puis [site](https://x.fr)."
    assert liens_taches.degrader(texte, _Vault()) == "Voir [Mère](#t=mere) et Fantôme puis [site](https://x.fr)."


def test_sans_liens_garde_le_titre_seul():
    assert liens_taches.sans_liens("[Mère](#t=mere) bloquée, [x](https://x.fr)") == "Mère bloquée, [x](https://x.fr)"


def test_consigne_impose_le_lien_de_tache():
    assert "[titre court](#t=<id>)" in CONSIGNE and "n'invente jamais un id" in CONSIGNE


def test_releve_fournit_le_titre_de_chaque_tache_citee(config, vault, faux, racine):
    from test_supervision import _fiches
    _fiches(config, racine)("Projets/C2-Beta/taches/q1.md", "retour-humain", "updated: 2026-12-03\n", "Nom du produit")
    r = _relever(config, vault, faux)
    assert r["titres"]["q1"] == "Nom du produit"
    assert all(k in r["titres"] for c in r["constats"] for k in c["taches"])


def test_manager_lien_inconnu_degrade_au_fil_et_telegram_sans_lien(config, vault, faux, tg):  # noqa: F811
    async def scenario(c):
        await c.question(c.tache_tri(), "Point : [Mère](#t=mere) attend ; [Fantôme](#t=inventee) aussi.")

    c, _ = relever(config, vault, faux, scenario)
    assert c.fil.etat["messages"][-1]["texte"] == "Point : [Mère](#t=mere) attend ; Fantôme aussi."
    assert tg.envoyes[-1]["text"] == "Point : Mère attend ; Fantôme aussi."
