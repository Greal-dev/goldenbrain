"""Fil d'une tâche : ce que montre « Échanges » par défaut, ce qui ne paraît que sous « Étapes ».

Rôle : classer chaque message de la conversation (clé `etape`) au seul point qui construit le fil
(`api_retour`) ; l'interface, le compagnon et la console ne font qu'appliquer ce classement.
Frontières : fonction pure sur les messages déjà lus ; aucune E/S, rien n'est écrit (INV-VAULT-1) :
un préambule technique est détaché en message d'étape, jamais retiré.
Invariants portés : INV-FIL-1, INV-ENVOI-1.
"""

from __future__ import annotations

from . import langues

# INV-FIL-1 : messages que le harnais ou GoldenBrain envoient pour que le MÊME travail continue
# (résumé de compactage, relance automatique, corps d'un skill, légende d'image) : masqués, et le
# tour se poursuit au-delà, sa réponse finale est la dernière.
SUITE = ("This session is being continued from a previous conversation", "Your response above was cut off mid-stream",
         "[GoldenBrain — conclus]", "[GoldenBrain — fiche manquante]", "[GoldenBrain — reprise",
         "Base directory for this skill:", "[Image: ")

# INV-FIL-1 : en-têtes techniques collés devant un message (pilotage, notes et registre, rappel après compactage,
# exécuteur distant, contexte de l'assistant Telegram) : (début, fin incluse) ; détachés en étape,
# le reste du message reste visible.
PREAMBULES = (("[Pilotage de « ", "\n\n---\n\n"),
              ("[Notes de travail de l'utilisateur sur « ", "puis seulement agis.\n\n---\n\n"),  # INV-EXECUTANT-2, INV-REGISTRE-1
              ("[Le contexte de cette conversation vient d'être compacté.", "]\n\n"),
              ("[GoldenBrain — tu travailles sur l'exécuteur", "]\n\n"),
              *((x, "[Instruction Telegram]\n") for x in (
                  "[Résumé du fil précédent]", "[Dernière tâche évoquée]", "[Tâches proches de l'instruction]")))

# INV-FIL-1, INV-ENVOI-1 : mention que « Envoyer maintenant » colle devant le message (au modèle, pas à
# l'écran) ; écrite dans la langue d'alors, donc reconnue dans les quatre. Le message reste visible, marqué `interrompu`.
def _mentions() -> tuple[str, ...]:
    return tuple(langues.dictionnaire(c)["serveur.envoi_immediat.mention"] for c in langues.LANGUES)


ORDRES_COMPACTAGE = ("/compact",)
# INV-FIL-1 : réponse du harnais à un message vide ou à un hook : jamais une réponse finale.
REPONSES_VIDES = ("No response requested.",)
PROPAGATION = ("[La tâche « ", "qui t'alimente, vient d'avancer")


def _aparte(sortie: list[dict], i: int, ident: str) -> bool:
    """Message dont la réponse n'intéresse pas l'humain : écho d'un `orch dire` de la tâche vers
    elle-même, ordre de compactage, propagation (INV-LIEN-1) dont la réponse n'emploie aucun outil
    (simple accusé « rien à faire »). Masqué, et sa réponse ne remplace pas la réponse finale."""
    t = (sortie[i].get("texte") or "").strip()
    if t in ORDRES_COMPACTAGE or bool(ident) and t.startswith(f"[Message de la tâche {ident}]"):
        return True
    if not (t.startswith(PROPAGATION[0]) and PROPAGATION[1] in t[:600]):
        return False
    suite = []
    for m in sortie[i + 1:]:
        if m.get("role") != "assistant":
            break
        suite.append(m)
    return bool(suite) and not any(m.get("outils") for m in suite)  # un outil : du vrai travail, visible


def _detacher(m: dict) -> list[dict]:
    """Sépare les préambules techniques en tête d'un message de l'utilisateur (étape) du reste."""
    texte, tete, interrompu = m.get("texte") or "", "", False
    retire = True
    while retire:
        retire = False
        for debut, fin in (*PREAMBULES, *((x, "\n") for x in _mentions())):
            if texte.startswith(debut) and (i := texte.find(fin, len(debut))) >= 0:
                tete, texte, retire = tete + texte[:i + len(fin)], texte[i + len(fin):], True
                interrompu = interrompu or fin == "\n"
    if not tete:
        return [m]
    pre = {"role": m["role"], "texte": tete.strip(), "outils": [], "horodatage": m.get("horodatage", ""),
           "secondaire": False, "technique": True}
    return [pre, {**m, "texte": texte, **({"interrompu": True} if interrompu else {})}] if texte.strip() else [{**m, **pre}]


def classer(messages: list[dict], ident: str) -> list[dict]:
    """INV-FIL-1 : pose `etape` sur chaque message. Visibles par défaut : les messages de l'humain,
    ceux d'autres tâches et du système, et la réponse finale de chaque tour ; tout le reste est une
    étape. Un tour = les messages de l'agent (et les messages masqués) entre deux messages visibles."""
    sortie: list[dict] = []
    for m in messages:
        sortie.extend(_detacher(m) if m.get("role") == "utilisateur" else [m])
    tour: list[tuple[dict, bool]] = []  # (message de l'agent, réponse à un aparté)
    aparte = False

    def conclure() -> None:
        textes = [(m, a) for m, a in tour if (m.get("texte") or "").strip() not in ("", *REPONSES_VIDES)]
        final = next((m for m, a in reversed(textes) if not a and not m.get("secondaire")), None) \
            or next((m for m, a in reversed(textes) if not a), None) \
            or (textes[-1][0] if textes else None)  # tour sans texte final : repli sur le dernier texte
        for m, _ in tour:
            m["etape"] = m is not final
        tour.clear()

    for i, m in enumerate(sortie):
        texte = m.get("texte") or ""
        if m.get("role") == "assistant":
            tour.append((m, aparte))
        elif m.get("role") == "utilisateur" and (m.get("technique") or texte.lstrip().startswith(SUITE)):
            m["etape"] = True
        elif m.get("role") == "utilisateur" and _aparte(sortie, i, ident):
            m["etape"], aparte = True, True
        else:
            conclure()
            m["etape"], aparte = False, False
    conclure()
    return sortie
