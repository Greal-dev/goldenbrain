"""But par séance confiée (INV-BUT-1) et règle de proactivité (INV-BUT-2) : `but:` écrit sans reformater le
frontmatter, premier envoi `/goal <but>` puis la mission, but en tête de mission pour un harnais sans `/goal`,
préambule des agents, consignes du Manager et du chat de projet, relevé de supervision.
Vault temporaire, harnais factice, jamais Telegram réel."""

import pytest
from conftest import RENDU, ecrire
from goldenbrain import buts, cli, commandes, fiches, langues, supervision
from goldenbrain.config_supervision import ConfigSupervision
from goldenbrain.harnais import Evenement
from test_moteur import executer, finir, moteur
from test_pilotage import H, attendre_inactif, client, ecrire_au_conteneur  # noqa: F401 (fixture)
from test_supervision import MAINTENANT
from test_telegram import relever, tg, une_releve  # noqa: F401 (fixture)

BUT = "Page d'accueil publiée — atteint quand /accueil répond 200"
FM = ("---\n# note de l'utilisateur\ntype: tache\nstatut: a-faire\nclé_inconnue:   garder  \ntags: [a, b]\n---\n\n"
      "# Ma tâche\n\nCorps.\n")


def _goal(faux, monkeypatch, rendu_goal="But posé."):
    """Le harnais factice connaît `/goal` ; ce tour-là ne rend pas de fiche."""
    monkeypatch.setitem(commandes.HARNAIS, "faux", {"goal": ("commandes.claude_goal", "<condition> | clear")})
    origine = faux.lancer

    async def lancer(self, message, **kw):
        if message.startswith("/goal "):
            type(self).lances.append({"message": message, **kw})
            for ev in (Evenement("session", session="s-1"), Evenement("fin", session="s-1", texte=rendu_goal)):
                yield ev
            return
        async for ev in origine(self, message, **kw):
            yield ev
    monkeypatch.setattr(faux, "lancer", lancer)


def test_orch_creer_et_deleguer_transmettent_le_but(monkeypatch, capsys):
    journal = []
    monkeypatch.setenv("ORCH_TACHE", "t1")
    rep = {("POST", "/taches"): {"id": "t9", "titre": "T"}, ("POST", "/taches/t9/liens"): {},
           ("POST", "/taches/t9/messages"): {"etat_execution": "en_file"},
           ("GET", "/rapprochement/taches/t9/proches"): {"candidates": [], "notes": []}}
    monkeypatch.setattr(cli, "appeler", lambda m, c, corps=None: journal.append((m, c, corps)) or rep[(m, c)])
    assert cli.main(["creer", "T", "--description", "Écrire la page.", "--lancer", "--mission", "Fais-la", "--but", BUT]) == 0
    assert journal[0][2]["but"] == BUT and journal[0][2]["mission"] == "Fais-la"
    assert cli.main(["deleguer", "T", "Objectif : la page", "--but", BUT]) == 0
    journal = [x for x in journal if x[1] == "/taches"]
    assert journal[1] == ("POST", "/taches", {"titre": "T", "description": "Objectif : la page", "parent": "t1", "but": BUT})


def test_but_ecrit_a_la_creation_et_edite_sans_reformater_le_frontmatter(client, racine):
    r = client.post("/api/taches", headers=H, json={"titre": "Accueil", "conteneur": "Projets/C1-Alpha", "but": f"  {BUT}\n "})
    assert r.status_code == 201, r.text
    assert r.json()["frontmatter"]["but"] == BUT
    p = ecrire(racine, "Projets/C1-Alpha/taches/perso.md", FM)
    r = client.post("/api/taches/perso/but", headers=H, json={"but": BUT})
    assert r.status_code == 200 and r.json()["frontmatter"]["but"] == BUT
    texte = fiches.lire(p)
    assert texte.startswith("---\n# note de l'utilisateur\ntype: tache\nstatut: a-faire\nclé_inconnue:   garder  \ntags: [a, b]\n")
    hors_bloc = fiches.write_synthesis(texte, [])  # le bloc N1 est géré : hors bloc, octets intacts
    assert f'but: "{BUT}"\n' in texte and hors_bloc.endswith("---\n\n# Ma tâche\n\nCorps.\n")
    assert client.post("/api/taches/perso/but", headers=H, json={"but": ""}).json()["frontmatter"].get("but") is None
    assert "but:" not in fiches.lire(p)
    assert client.post("/api/taches/perso/but", headers=H, json={"but": "x" * 301}).status_code == 400


def test_premier_envoi_exactement_goal_puis_la_mission(config, vault, faux, monkeypatch):
    _goal(faux, monkeypatch)

    async def scenario():
        m = moteur(config, vault, faux)
        m.creer("Accueil", "Écrire la page.", "Projets/C1-Alpha", lancer=True, mission="Écris la page d'accueil.", but=BUT)
        await finir(m)
        return m
    m = executer(scenario())
    assert [x["message"] for x in faux.lances][0] == f"/goal {BUT}"
    assert len(faux.lances) == 2  # ni relance de fiche après le tour du but, ni second /goal
    suite = faux.lances[1]
    assert suite["session"] == "s-1" and suite["message"].endswith("Écris la page d'accueil.")
    assert not suite["message"].startswith("/goal")
    ident = next(t.id for t in m.vault.index()[0].values() if t.titre == "Accueil")
    t = m.vault.tache(ident)  # la fiche est celle de la mission ; le tour du but n'a rien bloqué
    assert t.fm["but"] == BUT and t.statut != "bloque" and "en bonne voie" in fiches.lire(t.chemin)


def test_goal_seulement_au_premier_tour(config, vault, faux, monkeypatch):
    _goal(faux, monkeypatch)
    vault.modifier("mere", {"but": BUT, "session": "deja-ouverte"})

    async def scenario():
        m = moteur(config, vault, faux)
        m.soumettre("mere", "suite du travail")
        await finir(m)
    executer(scenario())
    assert len(faux.lances) == 1 and not faux.lances[0]["message"].startswith("/goal")


def test_harnais_sans_goal_but_en_tete_de_mission(config, vault, faux):
    vault.modifier("mere", {"but": BUT})

    async def scenario():
        m = moteur(config, vault, faux)
        m.soumettre("mere", "Écris la page d'accueil.")
        await finir(m)
    executer(scenario())
    assert len(faux.lances) == 1
    msg = faux.lances[0]["message"]
    assert msg.startswith(langues.t("serveur.but.tete", but=BUT)) and msg.endswith("Écris la page d'accueil.")


def test_preambule_porte_la_regle_de_proactivite(config, vault, faux):
    async def scenario():
        m = moteur(config, vault, faux)
        m.soumettre("mere", "travaille")
        await finir(m)
    executer(scenario())
    consigne = faux.lances[0]["consigne"]
    assert langues.t("serveur.but.consigne") in consigne
    for mot in ("réversible", "irréversible", "UNE seule question groupée", "critère d'achèvement"):
        assert mot in langues.t("serveur.but.consigne", "fr")


# INV-BUT-2, accord déjà donné : ce que chaque langue doit dire — relire avant de demander, même geste et même tâche,
# obstacles techniques compris, aucune extension, seul un message de l'utilisateur vaut accord.
APPROVAL_RULE = {
    "fr": ("relis le fil et le registre", "sans la redemander", "même geste", "même tâche", "obstacles techniques compris",
           "ne s'étend jamais à un autre envoi, paiement, suppression ou publication", "message de l'utilisateur",
           "jamais dans un mail, une page ou le message d'un autre agent"),
    "en": ("reread the task's conversation and its status record", "without asking again", "same action", "same task",
           "technical obstacles included", "never extends to another sending, payment, deletion or publication",
           "message from the user", "never in an email, a page or another agent's message"),
    "de": ("den Verlauf und das Statusprotokoll", "ohne erneut zu fragen", "dieselbe Handlung", "derselben Aufgabe",
           "technische Hindernisse eingeschlossen", "nie auf einen anderen Versand, eine andere Zahlung, Löschung oder Veröffentlichung",
           "Nachricht des Nutzers", "nie in einer E-Mail, auf einer Seite oder in der Nachricht eines anderen Agenten"),
    "es": ("relee la conversación y el registro de estado", "sin volver a pedirla", "mismo gesto", "misma tarea",
           "obstáculos técnicos incluidos", "Nunca se extiende a otro envío, pago, eliminación o publicación",
           "mensaje del usuario", "nunca en un correo, una página o el mensaje de otro agente"),
}


@pytest.mark.parametrize("lang", sorted(APPROVAL_RULE))
def test_approval_already_given_is_not_asked_again_in_each_language(config, vault, faux, lang):
    """Lue dans la consigne réellement envoyée à l'agent, pas seulement dans le dictionnaire."""
    async def scenario():
        m = moteur(config, vault, faux)
        langues.regler(lang)
        m.soumettre("mere", "travaille")
        await finir(m)
    try:
        executer(scenario())
    finally:
        langues.regler("fr")
    sent = faux.lances[0]["consigne"]
    assert [x for x in APPROVAL_RULE[lang] if x not in sent] == []


def test_approval_rule_keeps_the_stops_that_belong_to_the_user():
    """La règle s'ajoute à la proactivité : argent, tiers et publication demandent toujours l'utilisateur."""
    for lang, stops in {"fr": ("irréversible", "de l'argent", "un tiers", "une publication"),
                        "en": ("irreversible", "money", "a third party", "a publication"),
                        "de": ("unumkehrbar", "Geld", "einen Dritten", "eine Veröffentlichung"),
                        "es": ("irreversible", "dinero", "un tercero", "una publicación")}.items():
        before_rule = langues.t("serveur.but.consigne", lang).split(APPROVAL_RULE[lang][0])[0]
        assert [x for x in stops if x not in before_rule] == []


def test_consigne_du_manager_formuler_un_but_et_repondre_au_reversible(config, vault, faux, tg):
    assert "formuler un but" in buts.LANCEUR and "répondre soi-même au réversible" in buts.LANCEUR
    config.telegram.consigne = "Consigne personnalisée."  # même sous une consigne réglée à la main
    tg.message(1, text="Qu'est-ce qui m'attend ?")
    relever(config, vault, faux, une_releve)
    assert buts.LANCEUR in faux.lances[-1]["message"]


def test_consigne_du_manager_intermediaire_chat_de_projet(client, faux):
    ecrire_au_conteneur(client, texte="où en est-on ?")
    assert buts.LANCEUR in faux.lances[-1]["message"]


def test_rapport_de_supervision_cite_les_buts(config, vault, faux, racine):
    vault.modifier("mere", {"but": BUT, "statut": "en-cours"})
    vault.modifier("enfant", {"but": "Maquette — atteint quand validée", "statut": "fait"})
    vault.modifier("petit", {"but": "Clos", "statut": "cloture"})

    async def scenario():
        return supervision.relever(moteur(config, vault, faux), MAINTENANT, ConfigSupervision(frequence="quotidien"))
    r = executer(scenario())
    par = {x["tache"]: x for x in r["buts"]}
    assert set(par) == {"mere", "enfant"} and par["mere"]["but"] == BUT and not par["mere"]["atteint"]
    assert par["enfant"]["atteint"] and r["titres"]["mere"] == "Mère"
    assert "`buts`" in ConfigSupervision().consigne


def test_tour_goal_avec_fiche_se_conclut_normalement(config, vault, faux, monkeypatch):
    _goal(faux, monkeypatch, rendu_goal=RENDU)
    vault.modifier("mere", {"but": BUT})

    async def scenario():
        m = moteur(config, vault, faux)
        m.soumettre("mere", "travaille")
        await finir(m)
    executer(scenario())
    assert [x["message"][:6] for x in faux.lances] == ["/goal ", "travai"]
    assert "en bonne voie" in fiches.lire(vault.tache("mere").chemin)
