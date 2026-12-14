"""INV-CONSULT-1 à INV-CONSULT-3 : une demande d'agent passe d'abord au parent (à défaut au Manager) ; une seule
consultation par question, jamais le grand-parent ; argent, tiers, publication, irréversible, secret et statut
restent à l'utilisateur sans détour ; question, réponse et issue sont tracées ; tout échec laisse la demande à l'humain."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from conftest import FauxHarnais, ecrire, tache_md
from goldenbrain import consultation, decisions, etat_main
from goldenbrain.config import ConfigRole
from goldenbrain.harnais import Evenement
from goldenbrain.moteur import Moteur

QUESTION = "<fiche>\nstatut: en_attente\nfait: x\nprochain_pas: Quel nom donner au fichier de sortie : a) rapport.md b) synthese.md ?\nsous_taches:\n- [x] étape\n</fiche>"
TERMINE = "<fiche>\nstatut: terminee\nfait: tout\nresultat: livré\nprochain_pas:\nsous_taches:\n- [x] étape\n</fiche>"
REPOND = "<consultation>\ndecision: repond\nreponse: Utilise synthese.md, c'est le nom du livrable.\neclaircissement:\n</consultation>"
REMONTE = ("<consultation>\ndecision: remonte\nreponse:\neclaircissement: Le but du projet privilégie le format court ;"
           " le nom reste ton choix.\n</consultation>")


def bloc_question(texte: str) -> str:
    return f"<fiche>\nstatut: en_attente\nfait: x\nprochain_pas: {texte}\nsous_taches:\n- [x] étape\n</fiche>"


def faux_harnais(consult=REPOND, taches=(QUESTION,), sonde=None, erreur=None):
    """Tour de rôle `consultation` : `consult` ; tours de tâche : `taches` dans l'ordre, puis `TERMINE`."""
    rendus = iter(taches)

    class FauxCons(FauxHarnais):
        scenario, lances, arrets, liberer = [], [], [], None

        async def lancer(self, message, *, session, deriver, consigne, env, modele=""):
            type(self).lances.append({"message": message, "session": session, "deriver": deriver,
                                      "consigne": consigne, "env": env, "modele": modele})
            if env.get("ORCH_PERSONA") == consultation.ROLE:
                if sonde:
                    sonde()
                if erreur:
                    raise erreur
                texte = consult
            else:
                texte = next(rendus, TERMINE)
            yield Evenement("session", session="r-1")
            yield Evenement("fin", session="r-1", texte=texte)
    return FauxCons


def moteur(config, vault, faux):
    config.moteurs_par_role[consultation.ROLE] = ConfigRole(harnais="faux", modele="m")
    m = Moteur(config, vault, {"faux": faux})
    m.consultation = consultation.Consultation(m)
    return m


async def finir(m):
    for _ in range(200):
        en_fond = list(m.consultation._fond) + [b for b in m.boucles.values() if not b.done()]
        if not en_fond:
            return
        await asyncio.gather(*en_fond, return_exceptions=True)


def jouer(m, ident="enfant"):
    async def scenario():
        m.soumettre(ident, "go")
        await finir(m)
    asyncio.run(scenario())


def consultations(faux):
    return [x for x in faux.lances if x["env"].get("ORCH_PERSONA") == consultation.ROLE]


def tours(faux):
    return [x for x in faux.lances if x["env"].get("ORCH_PERSONA") != consultation.ROLE]


def corps(vault, ident="enfant"):
    """Fiche et journal compagnon : les traces vivent dans l'un ou l'autre selon la version du vault."""
    fiche = vault.tache(ident).chemin
    journal = fiche.parent.parent / "journal" / fiche.name
    return "".join(x.read_text(encoding="utf-8") for x in (fiche, journal) if x.exists())


def test_le_parent_debloque_l_agent_sans_deranger_l_utilisateur(config, vault, racine):
    vus = {}
    faux = faux_harnais(sonde=lambda: vus.update(
        etat=etat_main.lire(vus["m"], vault.tache("enfant")), decisions=[x["tache"] for x in decisions.lignes(vus["m"]) if x["genre"] == "reponse"]))
    m = vus["m"] = moteur(config, vault, faux)
    jouer(m)
    assert len(consultations(faux)) == 1 and len(tours(faux)) == 2
    assert tours(faux)[1]["message"].startswith("[GoldenBrain — réponse consultée]") and "synthese.md" in tours(faux)[1]["message"]
    assert "la tâche parente « Mère »" in tours(faux)[1]["message"]
    assert "ne vaut ni autorisation" in tours(faux)[1]["message"]
    assert vault.tache("enfant").statut != vault.retour
    assert vus["etat"]["cle"] == "file" and vus["etat"]["motif"] == "consultation"   # pendant le tour : pas « À moi »
    assert "enfant" not in vus["decisions"]   # aucune ligne « réponse » pendant la consultation
    assert "enfant" not in [x["tache"] for x in decisions.lignes(m) if x["genre"] == "reponse"]
    assert "Traces" in corps(vault) and "synthese.md" in corps(vault) and "Mère" in corps(vault)   # INV-CONSULT-3
    assert m.consultation.done["enfant"]["issue"] == "repond" and m.consultation.in_progress("enfant") == ""


def test_le_parent_ne_sait_pas_la_demande_remonte_avec_ce_qui_est_eclairci(config, vault, racine):
    faux = faux_harnais(consult=REMONTE)
    m = moteur(config, vault, faux)
    jouer(m)
    assert len(consultations(faux)) == 1 and len(tours(faux)) == 1   # l'agent n'est pas relancé
    assert vault.tache("enfant").statut == vault.retour
    lu = etat_main.lire(m, vault.tache("enfant"))
    assert lu["cle"] == "humain" and lu["geste"] == "repondre"
    assert "format court" in lu["phrase"] and "rapport.md" in lu["phrase"]   # éclairage avant la demande
    ligne = next(x for x in decisions.rassembler(m)["decisions"] if x["tache"] == "enfant")
    assert "format court" in ligne["question"] and "a) rapport.md" in ligne["question"]
    assert "Traces" in corps(vault) and "format court" in corps(vault)


@pytest.mark.parametrize("question", [
    "Puis-je payer la facture de 40 euros ?", "Dois-je envoyer le mail au client ?", "Je publie la version en production ?",
    "Je supprime définitivement l'ancien dossier ?", "Où trouver le mot de passe du compte ?", "Je marque la tâche comme terminée ?",
    "Can I send the report to the client?", "Darf ich die Rechnung bezahlen?", "¿Puedo borrar la carpeta?", "Coût : 30 € ?"])
def test_question_reservee_va_directement_a_l_utilisateur(config, vault, racine, question):
    faux = faux_harnais(taches=(bloc_question(question),))
    m = moteur(config, vault, faux)
    jouer(m)
    assert consultations(faux) == [] and vault.tache("enfant").statut == vault.retour   # INV-CONSULT-2
    assert etat_main.lire(m, vault.tache("enfant"))["cle"] == "humain"
    assert "enfant" not in m.consultation.done


def test_une_livraison_a_valider_n_est_pas_une_question(config, vault, racine):
    t = vault.tache("enfant")
    t.fiche = {"prochain_pas": "Valide la livraison", "essai": "Ouvre la page, le bouton répond"}
    assert m_refus(config, vault, t, {}) == "livraison"


def m_refus(config, vault, t, fiche):
    return moteur(config, vault, faux_harnais()).consultation.refusal(t.id, t, fiche)


def test_le_manager_est_consulte_a_defaut_de_parent(config, vault, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/manager.md", tache_md(titre="Manager"))
    faux = faux_harnais()
    m = moteur(config, vault, faux)
    m.superviseur = SimpleNamespace(conn=SimpleNamespace(etat={"tache_tri": "manager"}))
    jouer(m, "mere")   # `mere` n'a pas de parent
    assert len(consultations(faux)) == 1 and "Manager" in consultations(faux)[0]["message"]
    assert "poursuivi : le Manager." in tours(faux)[1]["message"]
    assert "Manager" in corps(vault, "mere")


def test_aucune_consultation_sans_parent_ni_manager(config, vault, racine):
    faux = faux_harnais()
    m = moteur(config, vault, faux)
    jouer(m, "mere")
    assert consultations(faux) == [] and vault.tache("mere").statut == vault.retour
    assert m.consultation.refusal("mere", vault.tache("mere"), {"prochain_pas": "Quel nom ?"}) == "sans_interlocuteur"


def test_un_seul_saut_jamais_le_grand_parent(config, vault, racine):
    m = moteur(config, vault, faux_harnais())
    assert m.consultation.interlocuteur(vault.tache("petit"))[0].id == "enfant"
    ecrire(racine, "Projets/C1-Alpha/taches/enfant.md", tache_md(statut="fait", extra='parent: "[[mere]]"\n', titre="Enfant"))
    assert m.consultation.interlocuteur(vault.tache("petit")) is None   # « mere » n'est pas consultée à sa place


def test_une_seule_consultation_par_question_puis_plafond(config, vault, racine):
    m = moteur(config, vault, faux_harnais(consult=REMONTE))
    c, t = m.consultation, vault.tache("enfant")

    async def scenario():
        for i in range(consultation.MAX):
            assert c.trigger("enfant", t, {"prochain_pas": f"Question numéro {i} sur le format ?"}) == ""
            await finir(m)
        assert c.trigger("enfant", t, {"prochain_pas": "Question numéro 0 sur le format ?"}) == "deja_vue"
        assert c.trigger("enfant", t, {"prochain_pas": "Une quatrième question sur le plan ?"}) == "plafond"
    asyncio.run(scenario())
    assert c.done["enfant"]["nombre"] == consultation.MAX


def test_un_message_humain_remet_la_consultation_a_zero(config, vault, racine):
    faux = faux_harnais(consult=REMONTE)
    m = moteur(config, vault, faux)
    jouer(m)
    assert m.consultation.done["enfant"]["issue"] == "remonte"

    async def humain():
        m.soumettre("enfant", "Garde rapport.md", humain=True)
        await finir(m)
    asyncio.run(humain())
    assert "enfant" not in m.consultation.done and not json.loads(m.consultation.path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("extra,motif", [("consultation: non\n", "derogation"), ("executant: humain\n", "sans_question")])
def test_exclusions_derogation_et_tache_tenue_par_l_humain(config, vault, racine, extra, motif):
    ecrire(racine, "Projets/C1-Alpha/taches/enfant.md", tache_md(extra=f'parent: "[[mere]]"\n{extra}', titre="Enfant"))
    m = moteur(config, vault, faux_harnais())
    assert m.consultation.refusal("enfant", vault.tache("enfant"), {"prochain_pas": "Quel nom ?"}) == motif


def test_une_tache_permanente_n_est_jamais_consultee(config, vault, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/enfant.md", tache_md(extra='parent: "[[mere]]"\nnature: permanente\n', titre="Enfant"))
    faux = faux_harnais()
    jouer(moteur(config, vault, faux))
    assert consultations(faux) == []


def test_une_reponse_qui_touche_a_un_droit_d_agir_remonte(config, vault, racine):
    reponse = "<consultation>\ndecision: repond\nreponse: Envoie le mail au client et paie la facture.\neclaircissement:\n</consultation>"
    faux = faux_harnais(consult=reponse)
    m = moteur(config, vault, faux)
    jouer(m)
    assert len(tours(faux)) == 1 and vault.tache("enfant").statut == vault.retour   # le parent n'accorde rien (INV-CONSULT-2)
    assert m.consultation.done["enfant"]["issue"] == "remonte"


@pytest.mark.parametrize("consult,erreur", [("pas de bloc", None), ("", None), (REPOND, RuntimeError("panne du moteur"))])
def test_toute_defaillance_laisse_la_demande_a_l_utilisateur(config, vault, racine, consult, erreur):
    faux = faux_harnais(consult=consult, erreur=erreur)
    m = moteur(config, vault, faux)
    jouer(m)
    assert len(tours(faux)) == 1 and vault.tache("enfant").statut == vault.retour
    assert m.consultation.done["enfant"]["issue"] == "echec" and m.consultation.in_progress("enfant") == ""
    assert etat_main.lire(m, vault.tache("enfant"))["cle"] == "humain" and m.incidents.liste


def test_sans_moteur_pour_le_role_la_demande_va_a_l_utilisateur(config, vault, racine):
    faux = faux_harnais()
    m = moteur(config, vault, faux)
    del config.moteurs_par_role[consultation.ROLE]
    choisir = m.roles.choisir
    m.roles.choisir = lambda role, *a, **k: None if role == consultation.ROLE else choisir(role, *a, **k)
    jouer(m)
    assert consultations(faux) == [] and vault.tache("enfant").statut == vault.retour


def test_une_tache_modifiee_pendant_la_consultation_ne_recoit_rien(config, vault, racine):
    faux = faux_harnais(sonde=lambda: vault.poser_statut("enfant", "a-faire"))
    m = moteur(config, vault, faux)
    jouer(m)
    assert len(tours(faux)) == 1 and m.consultation.done["enfant"]["issue"] == "obsolete"
    assert vault.tache("enfant").statut == "a-faire"


def test_un_redemarrage_pendant_la_consultation_laisse_la_demande_a_l_utilisateur(config, vault, racine):
    m = moteur(config, vault, faux_harnais())
    m.consultation.path.parent.mkdir(parents=True, exist_ok=True)
    m.consultation.path.write_text(json.dumps({"enfant": {"nombre": 1, "vues": ["x"], "issue": "en_cours"}}), encoding="utf-8")
    assert consultation.Consultation(m).done["enfant"]["issue"] == "echec"


def test_analyser_lit_le_bloc_et_retombe_sur_remonte():
    ok = consultation.analyze("Voici.\n<consultation>\nDécision : repond\nreponse: Oui,\nutilise a.\neclaircissement: b) sait\n</consultation>")
    assert ok["decision"] == "repond" and ok["reponse"] == "Oui,\nutilise a." and "b)" not in ok["eclaircissement"]
    assert consultation.analyze("<consultation>\ndecision: repond\nreponse:\n</consultation>")["decision"] == "remonte"
    illisible = consultation.analyze("rien")
    assert illisible["decision"] == "remonte" and not illisible["lisible"]


def test_reservee_quatre_langues_et_faux_positifs():
    assert consultation.reservee("Quel nom pour le fichier ?") == "" and consultation.reservee("Which colour for the chart?") == ""
    for texte, genre in (("Puis-je payer ?", "argent"), ("Coût 30 €", "argent"), ("Please send it", "tiers"),
                         ("Soll ich veröffentlichen?", "publication"), ("¿Puedo desplegar?", "publication"),
                         ("Can I delete it permanently?", "irreversible"), ("le jeton d'accès", "secret"),
                         ("Ich brauche das Passwort", "secret"), ("marquer comme terminée", "statut")):
        assert consultation.reservee(texte) == genre, texte


def test_l_eclaircissement_ne_vaut_que_pour_la_meme_question(config, vault, racine):
    m = moteur(config, vault, faux_harnais(consult=REMONTE))
    jouer(m)
    q = "Quel nom donner au fichier de sortie : a) rapport.md b) synthese.md ?"
    assert "format court" in m.consultation.eclaircir("enfant", q)
    assert m.consultation.eclaircir("enfant", "Tout autre sujet ?") == "Tout autre sujet ?"
    assert m.consultation.eclaircir("mere", q) == q
