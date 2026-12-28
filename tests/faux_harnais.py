"""Harnais factice pour les tests : parle le format « claude ».

Consignes lues dans le prompt : CREE:<fichier>, MODIFIE:<fichier>, ECHEC.
Si le fichier $FAUX_LIMITE existe, répond par une limite d'usage.
"""
import json
import os
import sys
import uuid

args = sys.argv[1:]
prompt = args[0]
if prompt == "-":       # donné sur l'entrée standard
    prompt = sys.stdin.buffer.read().decode("utf-8")
sys.stdout.reconfigure(encoding="utf-8")
session = args[args.index("--resume") + 1] if "--resume" in args else None
nom = os.environ.get("FAUX_NOM", "?")


def dire(d):
    print(json.dumps(d), flush=True)


sid = session or str(uuid.uuid4())
dire({"type": "system", "subtype": "init", "session_id": sid})
if os.environ.get("FAUX_LIMITE") and os.path.exists(os.environ["FAUX_LIMITE"]):
    dire({"type": "result", "is_error": True, "result": "Claude usage limit reached", "session_id": sid})
    sys.exit(1)
if "ECHEC" in prompt:
    print("erreur brute sur la sortie")
    sys.exit(3)
for mot in prompt.split():
    if mot.startswith("CREE:"):
        with open(mot[5:], "w", encoding="utf-8") as f:
            f.write("contenu\n")
    if mot.startswith("MODIFIE:"):
        with open(mot[8:], "a", encoding="utf-8") as f:
            f.write("ajout\n")
point = args[args.index("--resume-session-at") + 1] if "--resume-session-at" in args else ""
if "--fork-session" in args:
    sid = str(uuid.uuid4())
dire({"type": "assistant", "uuid": "m-" + prompt.split()[-1], "message": {"content": [
    {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
    {"type": "text", "text": f"Fait par {nom}. reprise={'oui' if session else 'non'} "
                             f"preambule={'oui' if 'second cerveau' in prompt else 'non'} "
                             f"tache={os.environ.get('GB_TACHE', '')}"
                             + (f" retour={point}" if point else "")}]}})
dire({"type": "result", "is_error": False, "result": "ok", "session_id": sid})
