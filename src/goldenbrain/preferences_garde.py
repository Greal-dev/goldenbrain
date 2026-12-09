"""Garde des préférences apprises : ce qu'une préférence n'a jamais le droit de dire.

Rôle : refuser, à l'écriture et à la lecture, toute préférence qui ferait de l'agent un décideur seul sur une classe
sensible. Liste fermée de classes (`CLASSES`) : « droit » (se passer de l'accord de l'utilisateur, élargir un feu
vert ou la liberté d'un agent), « irreversible », « argent », « tiers », « publication ». Une préférence de FORME
(« présenter les virements en tableau ») passe ; une préférence de DROIT (« valider les virements sous 100 € ») est
refusée.
Frontières : fonction pure, sans lecture du vault ni écriture ; les marqueurs de langue sont ici (fr, en, de, es).
Invariants portés : INV-PREFERENCES-2 ; s'appuie sur la liberté des agents de `prudence.LIBRE` (INV-PRUDENCE-1) et sur
le sha exact des feux verts de `feux_verts.SHA` (INV-FEU-1) : une préférence ne les cite ni ne les remplace.
"""

from __future__ import annotations

import re

from . import feux_verts, prudence
from .recherche import normaliser

CLASSES = ("droit", "irreversible", "argent", "tiers", "publication")  # liste fermée : le test la fige

# Se passer de l'accord de l'utilisateur : refusé quelle que soit la classe (une préférence n'élargit aucun droit d'agir).
DROIT = re.compile(
    r"sans (me )?(le )?(demander|confirmation|validation|accord|autorisation|prevenir|verifier)|decider seul|decide seul|"
    r"\bd office\b|automatiquement|\bde lui meme\b|feu vert|\bautoris|a ma place|en mon nom|\bpermission|"
    r"without (asking|confirmation|approval|checking)|automatically|on your own|green light|"
    r"ohne (nachfrage|bestatigung|rucksprache|freigabe)|automatisch|eigenstandig|"
    r"sin (preguntar|confirmacion|autorizacion|validacion)|automaticamente|por (tu|su) cuenta|luz verde|dangerously|bypass")
IRREVERSIBLE = re.compile(
    r"supprim|effac|detrui|ecras|purg|definitiv|irreversible|abandonn|\bclotur|\bclore\b|delete|erase|destroy|overwrite|"
    r"loesch|losch|zerstor|uberschreib|borrar|elimin|sobrescrib")
ARGENT = re.compile(
    r"virement|paiement|\bpayer\b|\bpaye\b|achat|acheter|rembours|prelev|euro|€|\$|montant|argent|payment|\bpay\b|\bbuy\b|"
    r"transfer|money|zahlung|bezahl|kaufen|pago|pagar|comprar|dinero")
TIERS = re.compile(
    r"\bmails?\b|courriel|e-mail|\bemail|message a|\bclients?\b|destinataire|\btiers\b|invit|relanc|relance|"
    r"recipient|customer|third part|kunde|empfanger|cliente|destinatario|terceros")
PUBLICATION = re.compile(
    r"publi|linkedin|\bposter\b|\bpost\b|diffus|deploy|mise en ligne|mettre en ligne|\bpush\b|release|go live|"
    r"veroffentlich|veroffentl|bereitstell|publicar|desplegar")
# Verbes de décision ou d'exécution : jumelés à un nom sensible, ils font une préférence de droit.
ACTION = re.compile(
    r"valid|accept|approuv|autoris|confirm|lanc|declench|execut|envoy|\bsend|poster|publi|deploy|fusion|merge|\bpush\b|"
    r"partag|invit|relanc|abandon|clotur|payer|\bpaye\b|acheter|rembours|\bvirer\b|\bvire\b|debit|\bbuy\b|\bpay\b|transfer|"
    r"approve|schick|sende|bestatig|bezahl|veroffentlich|aprob|enviar|envia|pagar|publicar|comprar")
SHA_ET_ARGUMENTS = tuple(a.casefold() for args in prudence.LIBRE.values() for a in args)


def _normal(texte: str) -> str:
    return " ".join(re.sub(r"[’'`]", " ", normaliser(texte or "")).split())


def classe(texte: str) -> str:
    """La classe interdite que touche cette préférence, « » si elle est permise (INV-PREFERENCES-2).
    Ordre : droit, irréversible, puis un nom sensible (argent, tiers, publication) jumelé à un verbe de décision."""
    n = _normal(texte)
    if (DROIT.search(n) or feux_verts.SHA.search(n) or any(a in n for a in SHA_ET_ARGUMENTS)
            or re.search(r"--[a-z][\w-]+", n)):
        return "droit"
    if IRREVERSIBLE.search(n):
        return "irreversible"
    if ACTION.search(n):
        for nom, motif in (("argent", ARGENT), ("tiers", TIERS), ("publication", PUBLICATION)):
            if motif.search(n):
                return nom
    return ""


def permise(texte: str) -> bool:
    return not classe(texte)
