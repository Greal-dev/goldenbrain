"""Bloc N1 « synthèse » d'une tâche : pose, régénération, retrait exact, exclusion du corps."""

from goldenbrain import fiches, niveaux

ENTETE = "---\ntype: tache\nstatut: en-cours\nupdated: 2026-12-10\nalimente:\n  - \"[[integration]]\"\n---\n"
CORPS = (
    "\n# Ma tâche\n\n"
    f"{fiches.DEBUT}\n## Fiche\n- **Situation** : en route\n- **Reste à faire** : écrire\n"
    f"- **Prochain pas** : tester\n{fiches.FIN}\n\n"
    f"{fiches.LIGNES_DEBUT}\n- [ ] ouverte un · 2026-12-10 · Moi\n- [x] faite deux · 2026-12-10 · IA\n"
    f"{fiches.LIGNES_FIN}\n\n## Corps\nTexte libre.\n"
)


def test_appliquer_pose_le_bloc_apres_le_h1_et_laisse_le_reste_intact():
    texte = ENTETE + CORPS
    sortie = niveaux.apply(texte)
    assert sortie.count(fiches.SYNTHESIS_START) == 1
    assert sortie.index(fiches.SYNTHESIS_START) > sortie.index("# Ma tâche")
    assert sortie.index(fiches.SYNTHESIS_START) < sortie.index("## Fiche")
    assert "- Situation : en route" in sortie
    assert "- Lignes : 1 ouvertes ; 1 faites" in sortie
    assert "- Liens : alimente [[integration]]" in sortie


def test_appliquer_regenere_le_bloc_sans_le_dupliquer():
    une_fois = niveaux.apply(ENTETE + CORPS)
    modifie = une_fois.replace("en route", "terminé le lot")
    sortie = niveaux.apply(modifie)
    assert sortie.count(fiches.SYNTHESIS_START) == 1
    assert "- Situation : terminé le lot" in sortie
    assert "en route" not in sortie


def test_retirer_restaure_le_texte_d_origine_octet_pour_octet():
    texte = ENTETE + CORPS
    assert niveaux.remove(niveaux.apply(texte)) == texte


def test_corps_sans_fiche_exclut_le_bloc_synthese():
    corps = fiches.corps_sans_fiche(niveaux.apply(ENTETE + CORPS))
    assert fiches.SYNTHESIS_START not in corps
    assert "Texte libre." in corps


def test_texte_sans_h1_reste_inchange():
    texte = "---\ntype: tache\n---\npas de titre\n"
    assert niveaux.apply(texte) == texte


def test_vault_reecrire_pose_le_n1(config, vault):
    chemin = config.vault.racine / "Projets" / "C1-Alpha" / "taches" / "mere.md"
    chemin.write_text(ENTETE + CORPS.replace("Ma tâche", "Mère"), encoding="utf-8")
    vault._index = None
    vault.reecrire("mere", lambda texte: texte.replace("Texte libre.", "Texte modifié."))
    lu = chemin.read_text(encoding="utf-8")
    assert lu.count(fiches.SYNTHESIS_START) == 1
    assert "Texte modifié." in lu


def test_commentaire_yaml_du_frontmatter_n_est_pas_un_h1_crlf():
    # Régression : « # commentaire » dans le frontmatter a reçu le bloc N1 (INV-VAULT-1) ; fins de ligne CRLF.
    texte = "---\r\ntype: tache\r\n# commentaire\r\nstatut: a-faire\r\n---\r\n\r\n# Brut\r\n\r\nCorps\r\n"
    avec = niveaux.apply(texte)
    assert avec.startswith("---\r\ntype: tache\r\n# commentaire\r\nstatut: a-faire\r\n---\r\n\r\n# Brut\r\n\r\n")
    assert "\r\r" not in avec and niveaux.remove(avec) == texte
