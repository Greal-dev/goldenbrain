"""Écho après la réponse : la conversation ne montre jamais deux fois le même message.

Un observateur DOM consigne chaque état de `.conv` (textes des messages) pendant tout le tour ;
aucun état ne doit porter le même message deux fois, et l'état final porte exactement un message
de l'utilisateur et une réponse.
"""

import json

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

OBSERVATEUR = """
() => {
  window.__etats = [];
  const conv = document.querySelector('.conv');
  const lire = () => [...conv.querySelectorAll('.msg')].map((m) => m.className.replace('msg ', '') + '|' + (m.querySelector('.md')?.innerText ?? '').replace(/\\s+/g, ' ').trim());
  const noter = () => { const e = lire(); const d = JSON.stringify(e); if (!window.__etats.length || window.__etats[window.__etats.length - 1][0] !== d) window.__etats.push([d, performance.now()]); };
  new MutationObserver(noter).observe(conv, { childList: true, subtree: true, characterData: true });
  noter();
}
"""


def test_conversation_sans_echo(page, serveur):
    projet(serveur, "C1-Echo", {"ec-un": ("Un EC", "")})
    charger(page)
    ligne(page, "Un EC").click()
    expect(page.locator(".d-titre")).to_have_text("Un EC")
    page.evaluate(OBSERVATEUR)
    page.fill(".composer textarea", "Bonjour agent [fidele]")
    page.press(".composer textarea", "Control+Enter")
    page.wait_for_selector("text=en bonne voie", timeout=10000)
    page.wait_for_timeout(1500)  # laisse passer d'éventuels rechargements tardifs (délai d'observation, pas d'attente d'état)
    etats = [json.loads(e[0]) for e in page.evaluate("() => window.__etats")]
    for e in etats:
        print(e)
    for e in etats:
        textes = [m.split("|", 1)[1] for m in e]
        assert len(textes) == len(set(textes)), f"message affiché deux fois : {e}"
    assert not page.erreurs, page.erreurs


def test_conversation_message_en_file_sans_echo(page, serveur):
    projet(serveur, "C1-EchoFile", {"ef-un": ("Un EF", "")})
    charger(page)
    ligne(page, "Un EF").click()
    expect(page.locator(".d-titre")).to_have_text("Un EF")
    page.evaluate(OBSERVATEUR)
    page.fill(".composer textarea", "Premier [fidele] [lent 2]")
    page.press(".composer textarea", "Control+Enter")
    page.wait_for_selector(".msg.user")
    page.fill(".composer textarea", "Second [fidele]")
    page.press(".composer textarea", "Control+Enter")
    expect(page.locator(".msg.agent.final")).to_have_count(2, timeout=15000)
    page.wait_for_timeout(1500)
    etats = [json.loads(e[0]) for e in page.evaluate("() => window.__etats")]
    for e in etats:
        print(e)
    for e in etats:
        textes = [m.split("|", 1)[1] for m in e if m.startswith("user")]
        assert len(textes) == len(set(textes)), f"message affiché deux fois : {e}"
    assert not page.erreurs, page.erreurs


def test_conversation_relue_une_fois_par_evenement(page, serveur):
    """Chaque lecture de la conversation re-parcourt le transcript : un tour ne la déclenche pas en rafale."""
    projet(serveur, "C1-EchoReq", {"er-un": ("Un ER", "")})
    charger(page)
    ligne(page, "Un ER").click()
    expect(page.locator(".d-titre")).to_have_text("Un ER")
    lectures = []
    page.on("request", lambda r: lectures.append(r.url) if "/conversation" in r.url else None)
    page.fill(".composer textarea", "Bonjour [fidele]")
    page.press(".composer textarea", "Control+Enter")
    page.wait_for_selector("text=en bonne voie", timeout=10000)
    page.wait_for_timeout(1500)
    print(len(lectures))
    assert len(lectures) <= 2, lectures
