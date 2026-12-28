"""Déchiffre un document bureautique : mot de passe sur l'entrée standard, contenu clair sur la sortie.

Lancé par l'interpréteur de l'environnement de déchiffrement, qui seul porte `msoffcrypto-tool` :
le reste de GoldenBrain ne dépend que de la bibliothèque standard.
Codes : 3 = mot de passe refusé, 1 = autre échec.
"""
import io
import sys

import msoffcrypto
from msoffcrypto.exceptions import InvalidKeyError


def main(chemin: str) -> int:
    secret = sys.stdin.buffer.read().decode("utf-8")
    clair = io.BytesIO()
    try:
        with open(chemin, "rb") as f:
            fichier = msoffcrypto.OfficeFile(f)
            fichier.load_key(password=secret, verify_password=True)
            fichier.decrypt(clair)
    except InvalidKeyError:
        return 3
    except Exception:           # fichier abîmé, format non pris en charge : pas de trace avec le contenu
        return 1
    sys.stdout.buffer.write(clair.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
