// Rôle : « Transformer en projet » (une tâche) et « Transformer en tâche » (un projet sans enfant), INV-CONVERSION-1.
// Frontières : API POST /taches/{id}/en-projet et /conteneurs/en-tache, au clic seulement ; l'arbre est relu du serveur,
// puis la vue du projet (ou la tâche) s'ouvre. Aucun agent sollicité (contrairement à « Promouvoir », transfo.js).
import { t } from './langues.js';
import { S, emit, erreur, ouvrir, ouvrirVue } from './store.js';
import { api, post } from './api.js';
import { formulaire } from './dialogue.js';

const enc = encodeURIComponent;

async function relire() {
  S.arbre = (await api(`/arbre?toutes=${S.toutes ? 1 : 0}`)).noeuds;
  emit('arbre');
}

export async function enProjet(n) {
  if (!await formulaire({ titre: t('conversion.en_projet_titre', { titre: n.titre }), texte: t('conversion.en_projet_texte'), valider: t('conversion.en_projet') })) return null;
  try {
    const res = await post(`/taches/${enc(n.id)}/en-projet`);
    await relire();
    ouvrirVue('cascade', `conteneur:${res.conteneur}`);
    return res;
  } catch (e) {
    if (e.statut === 409 && e.corps?.existant && await formulaire({ titre: n.titre, texte: e.message, valider: t('arbre.ouvrir_existant') })) {
      await relire();
      ouvrirVue('cascade', `conteneur:${e.corps.existant}`);
    } else if (!e.annule) erreur(e.message);
    return null;
  }
}

export async function enTache(n) {
  if (!await formulaire({ titre: t('conversion.en_tache_titre', { titre: n.titre }), texte: t('conversion.en_tache_texte'), valider: t('conversion.en_tache') })) return null;
  try {
    const res = await post('/conteneurs/en-tache', { conteneur: n.id });
    await relire();
    ouvrir(res.tache.id);
    return res;
  } catch (e) { if (!e.annule) erreur(e.message); return null; }
}

export const convertir = (n, g) => (g === 'en_projet' ? enProjet(n) : enTache(n));
