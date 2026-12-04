#!/usr/bin/env bash
# Rôle : installer whisper.cpp et un modèle pour la dictée vocale locale de GoldenBrain (INV-DICTEE-1), Linux Debian/Ubuntu.
# Frontières : installe dans un dossier de l'utilisateur (défaut ~/.local/share/whisper.cpp) ; seul `apt-get` demande les droits
# administrateur, et seulement s'il manque un outil de compilation ; idempotent (relancé, il met à jour et recompile) ;
# n'écrit pas config.toml : il affiche la commande à coller dans Réglages → Connexions → Dictée vocale.
# Usage : scripts/installer_whisper.sh [modèle]   (tiny, base, small, medium ; défaut : base)
set -euo pipefail

MODELE="${1:-base}"
DOSSIER="${WHISPER_DOSSIER:-$HOME/.local/share/whisper.cpp}"

case "$MODELE" in tiny|base|small|medium) ;; *) echo "Modèle inconnu : $MODELE (tiny, base, small, medium)" >&2; exit 2 ;; esac

manque=()
for outil in git cmake g++ make curl; do command -v "$outil" >/dev/null || manque+=("$outil"); done
if ((${#manque[@]})); then
  echo "Outils absents : ${manque[*]} — installation (droits administrateur demandés)."
  sudo apt-get update
  sudo apt-get install -y build-essential cmake git curl
fi

if [[ -d "$DOSSIER/.git" ]]; then
  git -C "$DOSSIER" pull --ff-only
else
  git clone --depth 1 https://github.com/ggml-org/whisper.cpp "$DOSSIER"
fi

cmake -S "$DOSSIER" -B "$DOSSIER/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$DOSSIER/build" -j --config Release --target whisper-cli

FICHIER="$DOSSIER/models/ggml-$MODELE.bin"
if [[ ! -s "$FICHIER" ]]; then
  bash "$DOSSIER/models/download-ggml-model.sh" "$MODELE"
fi

echo
echo "Commande à coller dans GoldenBrain (Réglages → Connexions → Dictée vocale), puis « Tester » :"
echo "'$DOSSIER/build/bin/whisper-cli' -m '$FICHIER' -l {langue} -nt -f {fichier}"
