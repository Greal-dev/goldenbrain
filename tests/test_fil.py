"""Fil d'une tâche : seuls l'instruction et le résultat paraissent par défaut, le reste sous « Étapes » (INV-FIL-1).

Exemples tirés de fils réels, réécrits en texte fictif (INV-PUB-1).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from orchestrateur import api, fil
from orchestrateur.harnais import Message
from orchestrateur.moteur import Moteur

ID = "2026-01-01-ma-tache"


def _u(texte, **k):
    return {"role": "utilisateur", "texte": texte, "outils": [], "horodatage": "", **k}


def _a(texte="", outils=(), **k):
    return {"role": "assistant", "texte": texte, "outils": list(outils), "horodatage": "", **k}


def _visibles(msgs):
    return [m["texte"] for m in fil.classer(msgs, ID) if not m["etape"]]


def _textes(msgs):
    return [m["texte"] for m in fil.classer(msgs, ID)]


def test_instruction_et_resultat_visibles_narration_intermediaire_en_etape():
    msgs = [_u("Corrige le tri"), _a("Je regarde le fichier.", ["Read"]), _a("", ["Edit"]),
            _a("Le tri est corrigé.")]
    out = fil.classer(msgs, ID)
    assert [m["etape"] for m in out] == [False, True, True, False]
    assert _visibles(msgs) == ["Corrige le tri", "Le tri est corrigé."]


def test_echo_orch_dire_vers_soi_masque_et_sa_reponse_aussi():
    msgs = [_u("Fais l'audit"), _a("Rapport livré.", ["Bash"]),
            _u(f"[Message de la tâche {ID}]\nRapport livré : note.md"),
            _a("Ce message est l'écho de mon propre envoi ; rien à ajouter.")]
    assert _visibles(msgs) == ["Fais l'audit", "Rapport livré."]
    assert len(_textes(msgs)) == 4  # rien n'est supprimé : tout reste sous Étapes


def test_message_d_une_autre_tache_reste_visible_avec_sa_reponse():
    msgs = [_u("[Message de la tâche autre-tache]\nVérifie la fusion."), _a("", ["Bash"]),
            _a("Vérifié : aucun conflit.")]
    assert _visibles(msgs) == ["[Message de la tâche autre-tache]\nVérifie la fusion.", "Vérifié : aucun conflit."]


def test_compactage_au_milieu_d_un_tour_ne_coupe_pas_l_instruction_du_resultat():
    msgs = [_u("Trie les créneaux"), _a("", ["Bash"]), _a("J'attends la fin des tests.", ["Monitor"]),
            _u("This session is being continued from a previous conversation that ran out of context. "
               "The summary below covers the earlier portion."),
            _a("", ["Bash"]), _a("Créneaux triés, correctif poussé.")]
    out = fil.classer(msgs, ID)
    assert _visibles(msgs) == ["Trie les créneaux", "Créneaux triés, correctif poussé."]
    assert out[3]["etape"] and "This session" in out[3]["texte"]


def test_relances_de_goldenbrain_masquees_le_tour_continue():
    for relance in ("[GoldenBrain — reprise après interruption] Ton tour précédent a été interrompu.",
                    "[GoldenBrain — conclus] Ton dernier tour ne conclut pas.",
                    "[GoldenBrain — fiche manquante] Ton dernier message ne se termine pas par le bloc."):
        msgs = [_u("Ajoute le bouton"), _a("No response requested."), _u(relance),
                _a("", ["Edit"]), _a("Le bouton est ajouté.")]
        assert _visibles(msgs) == ["Ajoute le bouton", "Le bouton est ajouté."], relance


def test_corps_de_skill_et_legende_d_image_masques():
    msgs = [_u("Crée le compte"), _a("", ["Skill"]),
            _u("Base directory for this skill: /chemin/skill\n# Mode d'emploi"),
            _a("", ["Read"]), _u("[Image: original 1280x3000, displayed at 853x2000.]"),
            _a("Compte créé.")]
    assert _visibles(msgs) == ["Crée le compte", "Compte créé."]


def test_ordre_de_compactage_et_son_resume_masques():
    msgs = [_u("Rédige la page"), _a("Page rédigée."), _u("/compact"), _a("Résumé de la conversation : …")]
    assert _visibles(msgs) == ["Rédige la page", "Page rédigée."]


def test_preambule_de_pilotage_detache_en_etape_le_message_humain_visible():
    texte = ("[Pilotage de « Projet » — état de la descendance au 2026-01-01 10:00, rafraîchi à chaque tour]\n\n"
             "Descendance :\n- une tâche\n\n---\n\nOù en est la vente ?")
    msgs = [_u(texte, tour="t1"), _a("La vente avance.")]
    out = fil.classer(msgs, ID)
    assert [(m["texte"], m["etape"]) for m in out][1:] == [("Où en est la vente ?", False), ("La vente avance.", False)]
    assert out[0]["etape"] and out[0]["texte"].startswith("[Pilotage de") and "tour" not in out[0]
    assert out[1]["tour"] == "t1"  # « Modifier » reste sur le message de l'humain


def test_rappel_apres_compactage_detache():
    msgs = [_u("[Le contexte de cette conversation vient d'être compacté. Avant de poursuivre, relis ta fiche.]\n\n"
               "Continue la page.")]
    out = fil.classer(msgs, ID)
    assert [(m["texte"], m["etape"]) for m in out] == [(out[0]["texte"], True), ("Continue la page.", False)]


def test_contexte_de_l_assistant_telegram_detache():
    msgs = [_u("[Dernière tâche évoquée] t-1 — Une tâche\n[Tâches proches de l'instruction]\n- t-2\n"
               "[Instruction Telegram]\n[instruction] Crée l'évènement")]
    assert _visibles(msgs) == ["[instruction] Crée l'évènement"]


def test_tour_sans_texte_final_repli_sur_le_dernier_texte():
    msgs = [_u("Lance les tests"), _a("Je lance la suite.", ["Bash"]), _a("", ["Bash"])]
    assert _visibles(msgs) == ["Lance les tests", "Je lance la suite."]


def test_reponse_apres_hook_secondaire_reste_en_etape():
    msgs = [_u("Fais-le"), _a("C'est fait."), _a("Rétroaction notée.", secondaire=True)]
    assert _visibles(msgs) == ["Fais-le", "C'est fait."]


def test_messages_du_systeme_toujours_visibles():
    msgs = [_u("Fais-le"), _a("C'est fait."), {"role": "systeme", "texte": "Le tour a échoué.", "outils": [],
                                                "genre": "echec"}]
    assert _visibles(msgs) == ["Fais-le", "C'est fait.", "Le tour a échoué."]


def test_route_conversation_classe_le_fil(config, vault, faux, monkeypatch):
    """Le classement est fait au point unique qui construit le fil : la route `/conversation`."""
    monkeypatch.setattr(faux, "transcript", lambda self, s, n: [
        Message("utilisateur", "Corrige", [], "2026-01-01T10:00:00"),
        Message("assistant", "Je lis.", ["Read"], "2026-01-01T10:00:01"),
        Message("utilisateur", "[Message de la tâche mere]\nécho", [], "2026-01-01T10:00:02"),
        Message("assistant", "Écho reçu.", [], "2026-01-01T10:00:03")])
    m = Moteur(config, vault, {"faux": faux})
    with TestClient(api.creer_app(config, m), base_url="http://127.0.0.1:8399",
                    headers={"X-Orchestrateur": "1"}) as c:
        c.post("/api/taches/mere/session", json={"session": "s-x"})
        conv = c.get("/api/taches/mere/conversation").json()
    assert [(x["texte"], x["etape"]) for x in conv] == [
        ("Corrige", False), ("Je lis.", False), ("[Message de la tâche mere]\nécho", True), ("Écho reçu.", True)]


PROPAGATION = "[La tâche « Sœur » (soeur), qui t'alimente, vient d'avancer. Fait : livré. Situation : ok.]"


def test_propagation_sans_outil_masquee_avec_sa_reponse():
    msgs = [_u("Livre la page"), _a("Page livrée."), _u(PROPAGATION), _a("Rien à mettre à jour.")]
    assert _visibles(msgs) == ["Livre la page", "Page livrée."]


def test_propagation_suivie_de_travail_reste_visible():
    msgs = [_u("Intègre"), _a("Fait."), _u(PROPAGATION), _a("", ["Bash"]), _a("Branche intégrée.")]
    assert _visibles(msgs) == ["Intègre", "Fait.", PROPAGATION, "Branche intégrée."]


def test_reprise_apres_reponse_coupee_masquee():
    msgs = [_u("Rédige"), _a("Début…"), _u("Your response above was cut off mid-stream. Resume directly."),
            _a("Texte complet.")]
    assert _visibles(msgs) == ["Rédige", "Texte complet."]


def test_no_response_requested_jamais_reponse_finale():
    msgs = [_u("Fais-le"), _a("C'est fait."), _a("No response requested.")]
    assert _visibles(msgs) == ["Fais-le", "C'est fait."]
    assert _visibles([_u("Fais-le"), _a("No response requested.")]) == ["Fais-le"]


def test_mention_d_interruption_absente_de_l_affichage_dans_les_quatre_langues():
    for mention in fil._mentions():
        sortie = fil.classer([_u(f"{mention}\nChange de cap"), _a("Reçu.")], ID)
        visibles = [m for m in sortie if not m["etape"]]
        assert [m["texte"] for m in visibles] == ["Change de cap", "Reçu."]
        assert visibles[0]["interrompu"] is True
        assert any(m.get("technique") and mention in m["texte"] for m in sortie)  # rien n'est supprimé (INV-VAULT-1)
