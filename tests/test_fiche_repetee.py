"""Fin de tour sans texte et fiche répétée (INV-EXEC-12, INV-BUT-4) : la fiche reste entière, et un but hors de
portée, que le harnais relance sans fin, ne retient plus le tour."""

import asyncio

from goldenbrain.harnais import Evenement
from conftest import scenario_ok
from test_moteur import executer, finir, moteur
from test_revues import lancer_tache, multi, persona, rendu

LONG = "La branche est poussée, les essais ciblés sont verts. " * 12  # la fiche dépasse l'aperçu de 300 caractères


def fiche(situation: str = LONG) -> str:
    # INV-CASES-1 : une case cochée, sinon la fiche est renvoyée une fois et masque la boucle éprouvée ici.
    return (f"<fiche>\nstatut: terminee\nfait: livré\nsituation: {situation}\nreste: rien\n"
            "prochain_pas: aucun\nsous_taches:\n- [x] livrer\n</fiche>")


def texte(t: str) -> Evenement:
    return Evenement("texte", texte=t)


def jouer(config, vault, faux, evenements):
    faux.scenario = [Evenement("session", session="s-1"), *evenements]

    async def scenario():
        m = moteur(config, vault, faux)
        m.soumettre("mere", "travaille")
        await asyncio.wait_for(finir(m), 10)
        return m

    return executer(scenario())


def test_fin_sans_texte_garde_la_fiche_entiere(config, vault, faux):
    jouer(config, vault, faux, [texte("Livré.\n" + fiche()), Evenement("fin", session="s-1", texte="")])
    t = vault.tache("mere")
    assert len(faux.lances) == 1  # aucune relance « fiche manquante »
    assert t.statut == "fait"
    assert t.fiche["situation"].strip() == LONG.strip()


def test_fin_sans_texte_un_mot_apres_la_fiche_ne_l_efface_pas(config, vault, faux):
    jouer(config, vault, faux, [texte(fiche()), texte("Rien de plus."), Evenement("fin", session="s-1", texte="")])
    assert len(faux.lances) == 1 and vault.tache("mere").statut == "fait"


def test_fin_sans_texte_garde_l_avis_entier(config, vault, faux):
    avis = "Lu.\n<avis>\nverdict: ok\npoints:\n" + "".join(f"- point {i} relu et conforme\n" for i in range(30)) + "</avis>"
    multi(faux, {"": scenario_ok(rendu=rendu()),
                 "relecteur": [Evenement("session", session="p-1"), texte(avis), Evenement("fin", session="p-1", texte="")]})
    m = lancer_tache(config, vault, faux, lambda m: persona(m, "relecteur", "Relecteur"))
    avis_rendus = m.revues.avis_de("mere")
    assert [a["verdict"] for a in avis_rendus] == ["ok"] and len(avis_rendus[0]["points"]) == 30


def test_meme_fiche_repetee_clot_le_tour_et_signale_le_but(config, vault, faux):
    m = jouer(config, vault, faux, [texte(f"Tentative {i}, rien de neuf.\n{fiche()}") for i in range(3)] + ["attendre"])
    t, incident = vault.tache("mere"), m.incidents.dernier("mere")
    assert len(faux.lances) == 1 and faux.arrets  # harnais arrêté, aucune relance
    assert t.statut == "fait" and not t.fm.get("echec_tour")
    assert "mere" not in m.interrompus  # ni arrêt demandé, ni échec : une fin de tour ordinaire
    assert incident["cause"] == "repetition"


def test_un_outil_entre_deux_fiches_vaut_un_progres(config, vault, faux):
    boucle = [ev for _ in range(4) for ev in (texte(fiche()), Evenement("outil", texte="Read: x"))]
    m = jouer(config, vault, faux, [*boucle, Evenement("fin", session="s-1", texte=fiche("finie"))])
    assert "finie" in vault.tache("mere").fiche["situation"]
    assert m.incidents.dernier("mere") is None


def test_des_fiches_differentes_ne_sont_pas_une_boucle(config, vault, faux):
    m = jouer(config, vault, faux, [*(texte(fiche(f"étape {i}")) for i in range(4)),
                                    Evenement("fin", session="s-1", texte=fiche("finie"))])
    assert "finie" in vault.tache("mere").fiche["situation"]
    assert m.incidents.dernier("mere") is None
