# GoldenBrain Zéro

GoldenBrain runs on your computer and puts AI coding agents to work on your second brain: a plain folder of Markdown notes. You talk to a folder or a task, an agent does the work, and what matters is written back into your files.

This is a rewrite from scratch of GoldenBrain. It shares no code with the previous version, reads a different configuration, and has no automatic migration.

> **En français.** GoldenBrain Zéro orchestre plusieurs assistants (Claude Code, Codex, OpenCode, Antigravity…) sur un dossier de notes Markdown. L'interface, la commande `gb` et la documentation interne sont en français. Pour commencer : `bin/gb init <dossier>`, puis `bin/gb servir`.

The interface, the `gb` command and the internal documents are in French only.

## How it works

- **Your folder is the only source.** There is no database. Conversations and drafts live outside your notes and are purged.
- **The folder tree is the hierarchy.** Talk to the root as to management, to an intermediate folder as to a supervisor, to a task as to the person doing it. A parent delegates to child tasks and does not execute.
- **A task is a Markdown file** in a `taches/` folder, with a definition of done, steps, a state and a short log. It cannot be marked done while a criterion is unchecked. Once you validate it, its log goes to the folder's history and the file can be archived.
- **Any harness.** Choose the assistant and the model per conversation; when a subscription runs out, GoldenBrain can switch to the next profile.
- **Routines** run a task on a schedule, in place or as a dated subtask.
- **Documents** (txt, md, docx, pptx) open and can be edited beside the conversation. PDFs open there too, and are edited in an external application.
- **Telegram** (optional): steer everything from your own bot.

## Status

| Harness | State |
|---|---|
| Claude Code, Codex, OpenCode, Antigravity (`agy`) | tried with real runs and resumed conversations |
| Grok, Pi, Hermes, OpenClaw | declared, not verified |

Developed and used on Debian only. Windows and macOS have not been tried.

## Getting started

Requirements: Linux, Python 3.11 or later, and at least one harness installed and logged in. There is nothing else to install; LibreOffice is only needed to preview office documents and edit PDFs.

```bash
bin/gb init ~/path/to/your/notes   # detects your conventions, writes the configuration
bin/gb servir                      # then open http://127.0.0.1:8400
bin/gb aide                        # every command
```

The configuration is `~/.config/goldenbrain-zero/config.toml`; the reference for its keys is `DEFAUTS` in `gb/config.py`. A systemd user service is provided in `systemd/`; it expects the repository in `~/.local/share/goldenbrain-zero`.

## Security

- Local, single-user tool: it listens on `127.0.0.1` and has no authentication. Do not expose it to a network.
- Phone access is off by default. When enabled, it uses a second port, also on `127.0.0.1`, meant to be published on a private network (`tailscale serve`, never `funnel`). Every request there needs a paired, revocable device. A paired phone can write to agents, so it has the same power as your session.
- Agents run with the rights of your session, often without asking for confirmation. They can read and change whatever your account can.
- Report a vulnerability privately, through the repository's "Security" tab.

## Development

Read `AGENTS.md` first. The rules the application must keep are in `openspec/specs/`, each covered by tests:

```bash
python3 -m pytest -q
```

The new desktop interface lives in `interface/` (React, TypeScript, Vite). Its compiled files are committed in `gb/web/`, so Node (20 or later) is only needed to change it: `npm --prefix interface ci`, then `npm --prefix interface run construire`. Users pick one of three interfaces in the settings: the old one (default), Volets (list and sheet) or Atelier (dense, keyboard-driven, tabs and a filterable table).

Apache License 2.0. See `LICENSE` and `NOTICE`.
