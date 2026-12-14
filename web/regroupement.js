// Rôle : regrouper des notes d'un dossier en un document — choix des sources, brouillon à relire, validation ou annulation.
// Frontières : API /vault/dossier et /note/regroupement/* ; ouvre le document créé par store.ouvrirNote.
// INV-REGRDOC-1 : aucune écriture avant validation ; refuser ou fermer le brouillon l'annule côté serveur.
import { erreur, ouvrirNote } from './store.js';
import { api, post } from './api.js';
import { formulaire } from './dialogue.js';
import { h } from './dom.js';
import { t } from './langues.js';

// Renvoie le chemin du document créé, ou null (annulé, refusé, ou échec affiché).
export async function regrouper(dossier, depart) {
  let contenu;
  try { contenu = await api(`/vault/dossier?chemin=${encodeURIComponent(dossier)}`); } catch (e) { erreur(e.message); return null; }
  const notes = contenu.notes;
  const choix = await formulaire({
    titre: t('regroupement.titre'), valider: t('regroupement.brouillon'), texte: t('regroupement.texte'), large: true,
    champs: [{ nom: 'titre', label: t('regroupement.titre_label'), requis: true, valeur: '' },
      ...notes.map((n, i) => ({ nom: `n${i}`, type: 'checkbox', label: n.titre || n.nom, valeur: n.chemin === depart }))],
  });
  if (!choix) return null;
  const chemins = notes.filter((_, i) => choix[`n${i}`]).map((n) => n.chemin);
  let brouillon;
  try { brouillon = await post('/note/regroupement/brouillon', { paths: chemins, title: choix.titre }); } catch (e) { erreur(e.message); return null; }
  const valide = await formulaire({
    titre: t('regroupement.apercu_titre'), texte: t('regroupement.apercu_texte'), large: true,
    valider: t('regroupement.valider'), annuler: t('regroupement.annuler'),
    corps: h('pre', { class: 'regroupement-apercu', style: 'max-height:55vh;overflow:auto;white-space:pre-wrap' }, brouillon.texte),
  });
  if (!valide) {
    try { await post('/note/regroupement/annuler', { id: brouillon.id }); } catch (e) { erreur(e.message); }
    return null;
  }
  try {
    const fait = await post('/note/regroupement/valider', { id: brouillon.id });
    ouvrirNote(fait.chemin);
    return fait.chemin;
  } catch (e) { erreur(e.message); return null; }
}
