// Rôle : routines programmées dans l'interface — création, bloc du détail (la pastille de l'arbre est dans routine-badge.js)
// (programme, pause / reprise, « Exécuter maintenant », historique des exécutions).
// Frontières : lit le repère `routine` des nœuds (INV-ROUTINE-5) et l'API /api/routines ; aucune échéance
// n'est calculée ici, le serveur la fournit (INV-ROUTINE-2).
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { formulaire } from './dialogue.js';
import { emit, erreur, ouvrir } from './store.js';
import { ISSUES, quand } from './routine-badge.js';

const enc = encodeURIComponent;

const AIDE = t('routines.aide'); // syntaxe lue par le serveur : exemples identiques dans toutes les langues

export async function nouvelleRoutine(conteneur = '') {
  let conteneurs = [];
  try { conteneurs = await api('/conteneurs'); } catch (e) { erreur(e.message); }
  const v = await formulaire({
    titre: t('routines.nouvelle_titre'), valider: t('routines.creer'), texte: t('routines.texte_programme', { aide: AIDE }),
    champs: [
      { nom: 'titre', label: t('routines.champ_titre'), requis: true },
      { nom: 'consigne', label: t('routines.champ_consigne'), type: 'textarea', requis: true },
      { nom: 'programme', label: t('routines.champ_programme'), requis: true, aide: t('routines.programme_exemple') },
      { nom: 'conteneur', label: t('routines.champ_projet'), type: 'select', valeur: conteneur,
        options: [{ valeur: '', libelle: t('routines.arrivee') }, ...conteneurs.map((c) => ({ valeur: c.id, libelle: c.titre, groupe: c.casquette || '' }))] },
      { nom: 'contexte', label: t('routines.champ_conversation'), type: 'select', valeur: 'suite',
        options: [{ valeur: 'suite', libelle: t('routines.conv_suite') }, { valeur: 'neuf', libelle: t('routines.conv_neuf') }] },
      { nom: 'rattrapage', label: t('routines.champ_rattrapage'), type: 'select', valeur: 'une',
        options: [{ valeur: 'une', libelle: t('routines.rattrapage_une') }, { valeur: 'aucune', libelle: t('routines.rattrapage_aucune') }] },
    ],
  });
  if (!v) return;
  try {
    const r = await post('/routines', { titre: v.titre.trim(), consigne: v.consigne.trim(), programme: v.programme.trim(),
      conteneur: v.conteneur || null, contexte: v.contexte, rattrapage: v.rattrapage });
    emit('recharger');
    ouvrir(r.id);
  } catch (e) { erreur(e.message); }
}

// Bouton « Transformer en routine » : la tâche existante devient routine sur place (même note, même session).
export async function convertirEnRoutine(id) {
  const v = await formulaire({
    titre: t('routines.transformer_titre'), valider: t('routines.transformer'), texte: t('routines.transformer_texte', { aide: AIDE }),
    champs: [
      { nom: 'programme', label: t('routines.champ_programme'), requis: true, aide: t('routines.programme_exemple') },
      { nom: 'contexte', label: t('routines.champ_conversation'), type: 'select', valeur: 'suite',
        options: [{ valeur: 'suite', libelle: t('routines.conv_suite') }, { valeur: 'neuf', libelle: t('routines.conv_neuf') }] },
      { nom: 'rattrapage', label: t('routines.champ_rattrapage'), type: 'select', valeur: 'une',
        options: [{ valeur: 'une', libelle: t('routines.rattrapage_une') }, { valeur: 'aucune', libelle: t('routines.rattrapage_aucune') }] },
    ],
  });
  if (!v) return false;
  try { await post(`/routines/${enc(id)}/convertir`, { programme: v.programme.trim(), contexte: v.contexte, rattrapage: v.rattrapage }); return true; }
  catch (e) { erreur(e.message); return false; }
}

// Bloc du détail : rempli après lecture de /api/routines/{id} ; `apres` recharge la tâche et l'arbre.
export function blocRoutine(id, apres) {
  const el = h('section', { class: 'routine-bloc', 'aria-label': t('routines.bloc_aria') });
  const agir = async (f) => { try { await f(); } catch (e) { erreur(e.message); } apres(); }; // apres() redessine le détail, donc ce bloc
  async function dessiner() {
    let r;
    try { r = await api(`/routines/${enc(id)}`); } catch (e) { erreur(e.message); return; }
    const prog = h('input', { type: 'text', value: r.programme, 'aria-label': t('routines.champ_programme'), title: AIDE, class: 'r-prog' });
    const pause = r.etat === 'en-pause';
    const b = (txt, f, cls = '') => h('button', { type: 'button', class: `btn petit ${cls}`, onclick: () => agir(f) }, txt);
    remplacer(el,
      h('div', { class: 'r-tete' }, h('span', { class: 'r-horloge', 'aria-hidden': 'true' }, '⏰'),
        h('strong', null, pause ? t('routines.titre_bloc_pause') : t('routines.titre_prochaine', { quand: quand(r.prochaine) || '—' })),
        r.erreur ? h('span', { class: 'r-erreur', role: 'alert' }, t('routines.titre_illisible', { erreur: r.erreur })) : null),
      h('div', { class: 'r-actions' }, prog,
        b(t('routines.enregistrer'), () => post(`/routines/${enc(id)}/modifier`, { programme: prog.value })),
        b(pause ? t('routines.reprendre') : t('routines.mettre_pause'), () => post(`/routines/${enc(id)}/modifier`, { pause: !pause })),
        b(t('routines.executer'), () => post(`/routines/${enc(id)}/executer`), 'primaire'),
        b(t('routines.retirer'), () => post(`/routines/${enc(id)}/retirer`))),
      h('details', { class: 'r-hist' }, h('summary', null, t('routines.historique', { n: r.historique.length })),
        r.historique.length ? h('ul', null, r.historique.map((x) => h('li', { class: `i-${x.issue}` },
          h('span', { class: `issue i-${x.issue}`, 'aria-hidden': 'true' }),
          (() => { const l = t('routines.ligne_historique', { quand: quand(x.a), origine: x.origine || t('routines.origine_programmee'), issue: ISSUES[x.issue] || x.issue }); return x.motif ? t('routines.ligne_motif', { ligne: l, motif: x.motif }) : l; })(),
          x.session ? h('span', { class: 'session', title: t('routines.session_titre') }, t('routines.session', { id: x.session.slice(0, 8) })) : null)))
          : h('p', { class: 'note' }, t('routines.jamais'))));
  }
  dessiner();
  return el;
}
