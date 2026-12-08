"""Documents liés (INV-DOCS-1), notes du vault : une note écrite par la tâche est un document, une note seulement lue non ;
chemins cités par la fiche (« cité ») ; rattrapage unique depuis la conversation archivée."""

import json
import os

from orchestrateur import documents, fiches
from orchestrateur.harnais import Evenement
from conftest import ecrire
from test_documents import ALPHA, claude, externe, jouer, moteur, par_nom  # noqa: F401  (fixtures)


def cite(racine, texte, ident="enfant", champ="resultat"):
    f = racine / ALPHA / "taches" / f"{ident}.md"
    f.write_text(fiches.ecrire_fiche(f.read_text("utf-8"), {**fiches.fiche_vide(), champ: texte}), encoding="utf-8")


def natures(m, de="enfant"):
    return {k: v["nature"] for k, v in par_nom(documents.releve(m, de)).items()}


def msg(*blocs):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": n, "input": e} for n, e in blocs]}}


def journal(config, ident, lignes, jour="2026-11-01"):
    f = config.donnees / "journal" / jour / f"{ident}-100000.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(x) + "\n" for x in lignes), encoding="utf-8")
    return f


def test_une_note_du_vault_ecrite_par_la_tache_apparait_dans_ses_documents(moteur, faux, racine):
    for nom in ("ancienne.md", "lue.md", "memory.md"):
        ecrire(racine, f"{ALPHA}/{nom}", "x")
    jouer(moteur, faux, [
        claude(("Write", {"file_path": str(racine / ALPHA / "architecture-offre.md")})),  # absente : créée
        claude(("Edit", {"file_path": str(racine / ALPHA / "ancienne.md")})),
        claude(("Edit", {"file_path": str(racine / ALPHA / "contexte.md")})),
        claude(("Grep", {"pattern": "x"}), ("Read", {"file_path": str(racine / ALPHA / "lue.md")})),  # lecture : consultée
        claude(("Edit", {"file_path": str(racine / ALPHA / "taches" / "mere.md")})),  # fiche de la tâche
        claude(("Write", {"file_path": str(racine / ALPHA / "taches" / "neuve.md")})),
        claude(("Edit", {"file_path": str(racine / "Archives" / "vieux.md")})),
        claude(("Edit", {"file_path": str(racine / ALPHA / "memory.md")})),
        claude(("Edit", {"file_path": str(racine / ".obsidian" / "n.md")})),
    ], "mere")
    assert natures(moteur, "mere") == {"architecture-offre.md": "cree", "ancienne.md": "modifie", "contexte.md": "modifie", "lue.md": "consulte"}
    assert "architecture-offre.md" in par_nom(documents.releve(moteur, "Projets/C1-Alpha"))  # agrégat du projet


def test_dossier_exclu_du_vault_et_codex_file_change_sur_une_note(moteur, faux, racine, config):
    config.notes.exclure.append("Prive")
    jouer(moteur, faux, [
        Evenement("outil", texte="file_change", brut={"type": "item.completed", "item": {"id": "i", "type": "file_change", "changes": [
            {"path": str(racine / ALPHA / "etude.md"), "kind": "add"}, {"path": str(racine / ALPHA / "notes.md"), "kind": "update"},
            {"path": str(racine / "Prive" / "x.md"), "kind": "add"}]}}),
    ], "mere")
    assert natures(moteur, "mere") == {"etude.md": "cree", "notes.md": "modifie"}


def test_chemins_cites_dans_le_resultat_absolu_relatif_et_wikilink(moteur, racine, externe):
    ecrire(racine, f"{ALPHA}/etude.md", "x")
    ecrire(racine, f"{ALPHA}/sous/plan.md", "x")
    ecrire(racine, f"{ALPHA}/seul-nom.md", "x")
    (externe / "devis.pdf").write_bytes(b"x")
    dehors = externe.as_posix()  # la fiche cite des chemins en `/` ; sous Windows `C:\...` n'en est pas un
    cite(racine, f"Voir `{ALPHA}/etude.md`, [[{ALPHA}/sous/plan]] et [[seul-nom]], puis {dehors}/devis.pdf ; "
                 f"[[inconnue]], {dehors}/absent.pdf et [[enfant]] n'existent pas ou sont des fiches.")
    assert natures(moteur) == {"etude.md": "cite", "plan.md": "cite", "seul-nom.md": "cite", "devis.pdf": "cite"}


def test_chemin_relatif_au_vault_dans_le_fait(moteur, racine):
    ecrire(racine, f"{ALPHA}/etude.md", "x")
    cite(racine, f"rédigé : {ALPHA}/etude.md.", champ="fait")
    assert natures(moteur) == {"etude.md": "cite"}


def test_une_nature_ecrite_prime_sur_cite_et_un_lien_retire_n_est_pas_ramene(moteur, racine):
    ecrire(racine, f"{ALPHA}/etude.md", "x")
    cite(racine, f"[[{ALPHA}/etude]]")
    documents.noter(moteur, "enfant", [(str(racine / ALPHA / "etude.md"), "modifie")])
    assert natures(moteur) == {"etude.md": "modifie"}
    documents.retirer(moteur, "enfant", str(racine / ALPHA / "etude.md"))
    assert natures(moteur) == {}


def test_rattrapage_une_seule_fois_depuis_le_journal_archive(moteur, config, racine):
    for nom in ("etude.md", "lue.md", "autre.md"):
        ecrire(racine, f"{ALPHA}/{nom}", "x")
    journal(config, "enfant", [
        {"type": "orch_message", "texte": "go", "date": "2026-11-01T10:00:00"},
        msg(("Write", {"file_path": str(racine / ALPHA / "etude.md")})),
        msg(("Read", {"file_path": str(racine / ALPHA / "lue.md")})),
        msg(("Edit", {"file_path": str(racine / ALPHA / "taches" / "enfant.md")}))])
    assert natures(moteur) == {"etude.md": "cree", "lue.md": "consulte"}
    assert documents.lire(config, "enfant")["rattrape"] is True
    journal(config, "enfant", [msg(("Edit", {"file_path": str(racine / ALPHA / "autre.md")}))], "2026-11-02")
    assert natures(moteur) == {"etude.md": "cree", "lue.md": "consulte"}  # le journal a changé : pas de second rattrapage


def test_pas_de_rattrapage_sans_journal_ni_apres_une_detection(moteur, config, racine):
    assert natures(moteur) == {} and not documents.lire(config, "enfant").get("rattrape")
    ecrire(racine, f"{ALPHA}/etude.md", "x")
    ecrire(racine, f"{ALPHA}/autre.md", "x")
    documents.noter(moteur, "petit", [(str(racine / ALPHA / "etude.md"), "modifie")], detecte=True)
    journal(config, "petit", [msg(("Write", {"file_path": str(racine / ALPHA / "autre.md")}))])
    assert natures(moteur, "petit") == {"etude.md": "modifie"}


def test_lecture_directe_d_un_pdf_est_consultee_mais_pas_le_pilotage(moteur, faux, racine, externe):
    (externe / "devis.pdf").write_bytes(b"x")
    (externe / "CLAUDE.md").write_text("x", encoding="utf-8")
    (externe / "AGENTS.md").write_text("x", encoding="utf-8")
    (externe / "skills" / "s").mkdir(parents=True)
    (externe / "skills" / "s" / "SKILL.md").write_text("x", encoding="utf-8")
    for rel in ("_meta/regle.md", "memory.md", "taches/x.md"):
        ecrire(racine, rel, "x")
    lus = [externe / "devis.pdf", externe / "CLAUDE.md", externe / "AGENTS.md", externe / "skills" / "s" / "SKILL.md",
           racine / ALPHA / "contexte.md", racine / "_meta" / "regle.md", racine / "memory.md", racine / "taches" / "x.md"]
    jouer(moteur, faux, [claude(("Read", {"file_path": str(p)})) for p in lus], "mere")
    assert natures(moteur, "mere") == {"devis.pdf": "consulte"}  # contexte.md lu : pilotage


def test_orch_documents_liste_nature_chemin_et_date(moteur, racine):
    from types import SimpleNamespace
    from orchestrateur import cli_documents
    ecrire(racine, f"{ALPHA}/etude.md", "x")
    documents.noter(moteur, "enfant", [(str(racine / ALPHA / "etude.md"), "cree")])
    appels = []

    def appeler(m, chemin, corps=None):
        appels.append((m, chemin))
        return documents.releve(moteur, "enfant")
    sortie = cli_documents.executer(SimpleNamespace(id="enfant"), appeler, str)
    assert appels == [("GET", "/documents?de=enfant")]
    assert sortie[0] == "enfant : 1 document(s)" and sortie[1].startswith(f"- cree · {racine / ALPHA / 'etude.md'} · ")
    assert cli_documents.executer(SimpleNamespace(id="x"), lambda *a: {"documents": [], "total": 0}, str) == ["x : aucun document lié"]


def test_la_consigne_du_tour_mentionne_les_documents_seulement_s_il_y_en_a(moteur, racine):
    assert "Documents liés" not in moteur._consigne("enfant")
    for i in range(17):
        ecrire(racine, f"{ALPHA}/d{i:02}.md", "x")
    documents.noter(moteur, "enfant", [(str(racine / ALPHA / f"d{i:02}.md"), "cree") for i in range(17)])
    c = moteur._consigne("enfant")
    assert "Documents liés à cette tâche (17)" in c and "`orch documents enfant`" in c
    assert c.count(f"{racine / ALPHA}{os.sep}d") == 15  # 15 chemins au plus (séparateur du système : la consigne cite le chemin normalisé)
