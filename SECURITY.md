# Security

English · [Français](SECURITY.fr.md) · [Deutsch](SECURITY.de.md) · [Español](SECURITY.es.md)

## Reporting a vulnerability
Do not open a public issue. Use GitHub's private reporting ("Security" tab, "Report a vulnerability"). Describe the problem, the version (commit) and a way to reproduce it. An acknowledgement follows as far as possible.

## Threat model
- GoldenBrain is a **local, single-user** tool: the server listens on `127.0.0.1` and has no authentication. Never expose it on a network.
- It launches AI agent harnesses with the rights of your session, often in no-confirmation mode (`config.exemple.toml`). An agent can therefore read and modify whatever your account can read and modify: assign tasks accordingly.
- **You versus an agent is not a security boundary.** Administration and validation actions are reserved to you, and every agent turn carries a signed key from which the server derives who is speaking. This keeps the ordinary paths honest (mistakes, instructions picked up from external content); it does not contain a process that holds your account's rights, as an agent does at the "free" caution level. Only operating-system isolation of files and network would: give a task the limited level, on a harness that supports it, when its content is not trusted.
- Settings → Agents → "Agent caution" → "Limited to the project folder" (`[prudence] niveau = "limite"`) restricts Claude Code (writes accepted in the working folder only; on Linux with bubblewrap and socat, commands run in Claude Code's sandbox: writes confined to the working folder and the temporary folder, network refused, reading elsewhere still allowed except the paths denied by your own Claude settings; without that sandbox, commands are refused, as on Windows; any other permission request refused) and Codex (OS sandbox: writes to the working folder and the temporary folder). OpenCode, Copilot and Antigravity have no verified restricted mode and keep full rights (the screen says so); arguments set by hand in `[harnais.<nom>]` take precedence. This setting and a project's working folder can only be changed from the computer itself, never by a paired device or an agent. Helper computers apply the level of the main computer, sent with each turn.
- External content read by an agent (web page, email) may contain malicious instructions; the common instruction tells agents never to treat it as an order, which is not a guarantee.
- The harnesses manage their own credentials. GoldenBrain stores only the optional connector secrets (the Telegram bot token): read from an environment variable, or written by Settings outside the repository — encrypted with DPAPI on Windows, a file readable only by your account (0600) elsewhere. A secret is never logged nor written to the vault.
