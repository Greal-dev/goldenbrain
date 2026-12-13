"""Suivi structuré d'un tour : sous-agents lancés par l'agent et avancement de sa liste d'étapes.

Rôle : lire, dans le flux brut d'un harnais, les appels qui lancent un sous-agent (Claude Code :
outil `Task`/`Agent` ; OpenCode : outil `task`) et ceux qui tiennent une liste d'étapes
(`TodoWrite`, `todowrite`, item Codex `todo_list`), et les traduire en événements `suivi`.
Frontières : aucune E/S, aucun état hors du dictionnaire `ouverts` fourni par l'adaptateur.
Invariants portés : INV-TRAVAUX-1 (le suivi est lu dans le flux existant, jamais sondé).
"""

from __future__ import annotations

from . import Evenement

SUB_AGENT_TOOLS = {"task", "agent"}
LIST_TOOLS = {"todowrite"}


def _shorten(text, n: int = 120) -> str:
    return " ".join(str(text or "").split())[:n]


def _sub_agent(ident: str, entry: dict, **plus) -> Evenement:
    return Evenement("suivi", suivi={"sous_agent": {
        "id": ident, "description": _shorten(entry.get("description") or entry.get("prompt")),
        "genre": _shorten(entry.get("subagent_type") or entry.get("agent"), 40), **plus}})


def progress(steps, is_done=lambda e: e.get("status") == "completed") -> Evenement | None:
    """Liste d'étapes -> {"fait", "total"} ; None si la liste est vide ou illisible."""
    steps = [e for e in steps or [] if isinstance(e, dict)] if isinstance(steps, list) else []
    if not steps:
        return None
    return Evenement("suivi", suivi={"avancement": {"fait": sum(1 for e in steps if is_done(e)),
                                                    "total": len(steps)}})


def claude(brut: dict, opened: set) -> list[Evenement]:
    """Ligne `stream-json` de Claude Code -> événements `suivi`. Un message émis à l'intérieur
    d'un sous-agent (`parent_tool_use_id`) ne change pas l'avancement de l'agent principal."""
    message = brut.get("message") if isinstance(brut.get("message"), dict) else {}
    content = message.get("content") if isinstance(message.get("content"), list) else []
    blocs = [b for b in content if isinstance(b, dict)]
    out: list[Evenement] = []
    if brut.get("type") == "assistant":
        for b in blocs:
            name, entry = str(b.get("name") or "").lower(), b.get("input") or {}
            if b.get("type") != "tool_use" or not isinstance(entry, dict):
                continue
            if name in SUB_AGENT_TOOLS and b.get("id"):
                opened.add(str(b["id"]))
                out.append(_sub_agent(str(b["id"]), entry))
            elif name in LIST_TOOLS and not brut.get("parent_tool_use_id"):
                if ev := progress(entry.get("todos")):
                    out.append(ev)
    elif brut.get("type") == "user":
        for b in blocs:
            ident = str(b.get("tool_use_id") or "")
            if b.get("type") == "tool_result" and ident in opened:
                opened.discard(ident)
                out.append(Evenement("suivi", suivi={"sous_agent": {
                    "id": ident, "fin": True, "erreur": bool(b.get("is_error"))}}))
    return out


def opencode(part: dict) -> list[Evenement]:
    """Partie `tool_use` d'OpenCode -> événements `suivi` (sous-agent `task`, liste `todowrite`)."""
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    entry = state.get("input") if isinstance(state.get("input"), dict) else {}
    name = str(part.get("tool") or "").lower()
    if name == "task":
        ident = str(part.get("callID") or part.get("id") or "")
        if not ident:
            return []
        finished = state.get("status") in ("completed", "error")
        out = [_sub_agent(ident, entry)]
        if finished:
            out.append(Evenement("suivi", suivi={"sous_agent": {
                "id": ident, "fin": True, "erreur": state.get("status") == "error"}}))
        return out
    if name in LIST_TOOLS and (ev := progress(entry.get("todos"))):
        return [ev]
    return []


def codex(item: dict) -> list[Evenement]:
    """Item Codex `todo_list` -> avancement."""
    if item.get("type") != "todo_list":
        return []
    ev = progress(item.get("items"), is_done=lambda e: bool(e.get("completed")))
    return [ev] if ev else []
