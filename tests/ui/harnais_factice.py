"""Harnais factice des tests d'interface : joue un tour scénarisé, ne lance jamais un vrai agent.

Rôle : se brancher dans le registre `HARNAIS` du VRAI serveur (voir `serveur.py`) sous le nom
« faux ». Le tour émet une session, un texte, un outil, puis une fin portant une fiche. Un message
qui contient « [lent N] » fait durer le tour N secondes (ou jusqu'à son arrêt) avant l'outil ; « [echec] » le fait échouer (quota) ; « [creer <titre> | <conteneur>] » crée cette tâche par la vraie
commande `orch` (chat de projet, INV-PILOTAGE-1) ; « [journaux] » ouvre une session sans transcript lisible
(la conversation se relit aux journaux, comme Codex : « Modifier », INV-RETOUR-1) ; « [bavard] » écrit 64 Ko sur la sortie d'erreur
du serveur (journal abondant, voir `scenario_porte.py`) ; « [aides] » lance deux sous-agents (un fini), une liste
d'étapes et une écriture, avec un processus inerte à mettre en pause (écran « En cours », INV-TRAVAUX-1) ;
« [mots N] » rend un rapport d'environ N mots, même quand on lui demande de condenser (INV-CONSULTING-1).
Démonstration (captures, vidéo) : si `GB_DEMO` nomme un fichier JSON `{message: scène}`, un message qui y figure
joue sa scène (texte, sous-agents, durée, fin) dans la langue de la démonstration, sans directive visible.
Frontières : aucune E/S vault ; seul processus : `orch creer`, comme un agent. Hors de `src/` : n'entre pas dans le produit.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from goldenbrain.harnais import Evenement, Message

RENDU = ("Travail fait.\n<fiche>\nstatut: terminee\nfait: lu le dossier\nsituation: en bonne voie\n"
         "reste: rien\nprochain_pas: relire\nsous_taches:\n- [x] lire\n</fiche>")


# Mode « Apprendre » (INV-APPRENDRE-1) : le harnais obéit à la consigne reçue, comme un vrai agent.
EXPLICATION = "> [!apprendre] Ce que je fais\n> Je lis le dossier pour comprendre où en est le travail avant de le modifier."
RENDU_APPRENDRE = RENDU.replace("prochain_pas: relire\n", "prochain_pas: relire\nretenir: lire avant d'agir ; vérifier ensuite ; noter ce qui reste\n")


def _scenes() -> dict:
    chemin = os.environ.get("GB_DEMO")
    return json.loads(Path(chemin).read_text(encoding="utf-8")) if chemin else {}


# Un vrai transcript garde les messages envoyés ; le factice les retient par session (sinon le message
# n'est visible que le temps — 50 ms — du tour en cours, et un test qui le lit après coup est aléatoire).
ENVOYES: dict[str, list[str]] = {}


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat()


class HarnaisFactice:
    nom = "faux"
    consigne_native = True
    sait_deriver = True

    HISTOIRE: dict[str, list] = {}  # « [fidele] » : transcript fidèle à celui d'un vrai claude (message, étapes, réponse)

    def __init__(self, conf: dict):
        self.stop = asyncio.Event()

    async def lancer(self, message, *, session, deriver, consigne, env, modele=""):
        if scene := _scenes().get(message.strip()):
            async for e in self._jouer(scene, session or "s-demo"):
                yield e
            return
        apprend = "Mode « Apprendre » actif" in (consigne or "")
        sid = session or ("s-journaux" if "[journaux]" in message else f"s-fidele-{env.get('ORCH_TACHE', '')}" if "[fidele]" in message
                          else "s-apprendre" if apprend else "s-faux")
        fidele = sid.startswith("s-fidele")  # une session par tâche : l'histoire d'un scénario ne déborde pas sur un autre
        rendu = RENDU_APPRENDRE if apprend else RENDU
        ENVOYES.setdefault(sid, []).append(message)
        if fidele:  # le transcript d'un vrai claude garde le message dès l'envoi, puis chaque bloc à mesure
            self.HISTOIRE.setdefault(sid, []).append(Message("utilisateur", message.strip(), [], _maintenant()))
        yield Evenement("session", session=sid)
        if fidele:
            self.HISTOIRE[sid].append(Message("assistant", "je lis le dossier", [], _maintenant()))
        yield Evenement("texte", texte="je lis le dossier" + (f"\n\n{EXPLICATION}" if apprend else ""))
        await asyncio.sleep(0.05)
        if "[aides]" in message:  # écran « En cours » : un processus inerte, dans sa propre session (comme un harnais)
            self._proc = await asyncio.create_subprocess_exec(
                sys.executable, "-c", "import time; time.sleep(600)",
                **({} if sys.platform == "win32" else {"start_new_session": True}))
            yield Evenement("suivi", suivi={"sous_agent": {"id": "a1", "description": "Relire le module des factures", "genre": "Explore"}})
            yield Evenement("suivi", suivi={"sous_agent": {"id": "a2", "description": "Chercher les tests existants", "genre": "Explore"}})
            yield Evenement("suivi", suivi={"sous_agent": {"id": "a2", "fin": True, "erreur": False}})
            yield Evenement("suivi", suivi={"avancement": {"fait": 2, "total": 5}})
            yield Evenement("outil", texte="Write: /tmp/projet/factures.py")
            yield Evenement("outil", texte="Bash: pytest -q")
        if m := re.search(r"\[lent (\d+)\]", message):
            try:
                await asyncio.wait_for(self.stop.wait(), int(m[1]))
                return  # arrêté : le moteur marque le tour interrompu
            except TimeoutError:
                pass
        if "[reseau]" in message:  # coupure réseau : le harnais échoue comme un vrai client sans connexion
            yield Evenement("erreur", texte="API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)")
            return
        if "[bavard]" in message:  # assez pour remplir un tuyau non lu (4 Ko sous Windows)
            sys.stderr.write("journal abondant " * 4096)
            sys.stderr.flush()
        if "[echec]" in message:  # scénario d'échec de tour : quota épuisé
            yield Evenement("erreur", texte="You’ve hit your usage limit. Try again in 5 hours.")
            return
        if m := re.search(r"\[creer (.+?) \| (.+?)\]", message):  # le geste d'un agent de pilotage
            orch = Path(__file__).resolve().parents[2] / "orch.py"
            await asyncio.to_thread(subprocess.run, [sys.executable, str(orch), "creer", m[1], "--conteneur", m[2],
                                     "--description", f"Tâche créée par le harnais factice : {m[1]}."],
                                    env={**os.environ, **env}, capture_output=True, timeout=60)
        if "<arborescence>" in message:  # « Ranger avec l'archiviste » : révise sur « plutôt dans <dossier> »
            m = re.findall(r"\[utilisateur\] plutôt dans (\S+)", message)
            dossier = m[-1] if m else "Ressources/Archiviste"
            props = {"emplacement": {"dossier": dossier, "nom": "", "motif": "thème de la note"}}
            yield Evenement("fin", texte=f"<reponse>Je la range dans {dossier}.</reponse>"
                                         f"<propositions>{json.dumps(props, ensure_ascii=False)}</propositions>")
            return
        if m := re.search(r"<texte>\n(.*?)\n</texte>", message, re.S):  # bouton « IA » des notes
            yield Evenement("fin", texte=f"<proposition>## Points clés\n- synthèse de : {m[1]}</proposition>")
            return
        if m := re.search(r"\[mots (\d+)\]", message):  # consultant sourd à la limite : la condensation relit la directive
            yield Evenement("fin", texte=f"## État\n\n{m[0]} " + "Constat du dossier factice. " * (int(m[1]) // 4))
            return
        if (p := getattr(self, "_proc", None)) and p.returncode is None:  # [aides] : fin du tour
            p.kill()
            await p.wait()
        if fidele:
            self.HISTOIRE[sid].append(Message("assistant", "", ["Read"], _maintenant()))
        yield Evenement("outil", texte="Read: dossier")
        if fidele:
            self.HISTOIRE[sid].append(Message("assistant", rendu, [], _maintenant()))
        yield Evenement("fin", session=sid, texte=rendu, mesure={"contexte": 123_456, "cout": 0.02})

    async def _jouer(self, scene: dict, sid: str):
        """Scène de démonstration : le tour se lit comme celui d'un vrai agent, dans la langue choisie."""
        yield Evenement("session", session=sid)
        yield Evenement("texte", texte=scene["texte"])
        for i, aide in enumerate(scene.get("aides", [])):
            yield Evenement("suivi", suivi={"sous_agent": {"id": f"a{i}", "description": aide, "genre": "Explore"}})
        if scene.get("aides"):
            yield Evenement("suivi", suivi={"avancement": {"fait": 2, "total": 5}})
            yield Evenement("outil", texte="Write: factures/export.py")
            yield Evenement("outil", texte="Bash: pytest -q")
        try:
            await asyncio.wait_for(self.stop.wait(), scene.get("duree", 1))
            return
        except TimeoutError:
            pass
        yield Evenement("outil", texte="Read: dossier")
        yield Evenement("fin", session=sid, texte=scene["fin"], mesure={"contexte": 48_000, "cout": 0.03})

    async def arreter(self):
        self.stop.set()
        if (p := getattr(self, "_proc", None)) and p.returncode is None:
            p.kill()
            await p.wait()

    def transcript(self, session, limite):
        if session.startswith("s-journaux"):
            raise NotImplementedError
        if session.startswith("s-fidele"):
            return list(self.HISTOIRE.get(session, []))[-limite:]
        if session == "s-echos":  # fil réel réécrit (scenario_fil.py) : narration, compactage en plein tour, écho d'`orch dire`
            return [Message(r, x, o, f"2026-11-12T10:0{i}:00") for i, (r, x, o) in enumerate([
                ("utilisateur", "[Pilotage de « Fil » — état de la descendance]\n\nDescendance :\n- une tâche\n\n---\n\nTrie les créneaux par jour", []),
                ("assistant", "Je regarde la requête des créneaux.", ["Read"]),
                ("utilisateur", "This session is being continued from a previous conversation that ran out of context.", []),
                ("assistant", "", ["Edit"]),
                ("assistant", "Les créneaux sont triés par jour.", []),
                ("utilisateur", "[Message de la tâche fl-un]\nCréneaux triés (écho)", []),
                ("assistant", "Ce message est l'écho de mon propre envoi.", []),
                ("utilisateur", "[Le contexte de cette conversation vient d'être compacté. Relis ta fiche.]\n\nEt les heures ?", []),
                ("assistant", "Les heures aussi.", [])])]
        if session == "s-long":  # fil de 200 messages (tests/ui/charge.py) : texte markdown, outils, échanges alternés
            return [Message("utilisateur" if i % 2 == 0 else "assistant",
                            f"Message {i}\n\n" + "Un paragraphe de **texte** avec du `code` et une [liste](#) :\n\n- point un\n- point deux\n- point trois\n\n" * 2,
                            [] if i % 2 == 0 else ["Read", "Edit", "Bash"], f"2026-11-12T10:{i % 60:02d}:00") for i in range(200)]
        texte = f"bonjour {session}" + (f"\n\n{EXPLICATION}" if session == "s-apprendre" else "")
        envoyes = [Message("utilisateur", m, [], "2026-11-12T09:59:00") for m in ENVOYES.get(session, [])]
        return envoyes + [Message("assistant", texte, ["Read"], "2026-11-12T10:00:00")]

    def commande_terminal(self, session):
        return f"faux --resume {session}"
