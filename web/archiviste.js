// « Ranger avec l'archiviste » : discussion à plusieurs échanges, dans la barre IA de la note ouverte, pour la ranger et la relier.
// Rôle : envoyer chaque échange avec tout l'historique (POST /vault/note/archiviste), afficher la réponse et ses propositions,
// chacune avec son geste : « Déplacer ici » (POST /vault/note/deplacer, liens entrants réécrits, INV-NOTE-3), « Appliquer »
// pour le frontmatter ou les liens (texte calculé par /vault/note/archiviste/rediger puis PUT /vault/note, INV-NOTE-2,
// annulable), « Créer la tâche… » (formulaire « Nouvelle tâche » prérempli).
// Frontières : rien n'est écrit sans geste ; l'historique vit dans cette discussion seulement (INV-ARCHIVISTE-1).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { rendreMd } from './md.js';
import { emit, ouvrirNote } from './store.js';
import { t, tn } from './langues.js';

const bouton = (txt, f, cls = '') => h('button', { class: `btn petit ${cls}`.trim(), type: 'button', onclick: f }, txt);
const valeur = (v) => (v == null ? '∅' : Array.isArray(v) ? `[${v.join(', ')}]` : String(v));

// `etat()` : la note affichée ; `surNote(n)` : réécrite ; `surDeplacee(n)` : déplacée ; `erreur(msg, type)` ; `fermer()`.
export function ouvrirArchiviste(zone, etat, surNote, surDeplacee, erreur, fermer) {
  const historique = [];
  const fil = h('div', { class: 'arch-fil' });
  const champ = h('input', { type: 'text', class: 'chat-champ', 'data-archiviste': 'champ', maxlength: 2000,
    placeholder: t('archiviste.placeholder'), 'aria-label': t('archiviste.placeholder') });
  const envoyerB = bouton(t('archiviste.envoyer'), () => envoyer(champ.value.trim()), 'primaire');
  champ.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing && champ.value.trim()) { e.preventDefault(); envoyer(champ.value.trim()); } });
  const boite = h('div', { class: 'ia-prop arch', 'data-archiviste': 'discussion', role: 'log', 'aria-label': t('archiviste.titre') },
    h('div', { class: 'ia-tete' }, h('b', null, t('archiviste.titre')), bouton(t('archiviste.fermer'), fermer)),
    fil, h('div', { class: 'chat-saisie' }, champ, envoyerB));
  remplacer(zone, boite);
  const montrer = (el) => { fil.append(el); el.scrollIntoView({ block: 'nearest' }); };

  async function envoyer(message) {
    if (envoyerB.disabled || !etat()) return;
    if (message) montrer(h('p', { class: 'arch-moi' }, message));
    const attente = h('p', { class: 'vide' }, t('archiviste.en_cours'));
    montrer(attente);
    champ.value = ''; envoyerB.disabled = true;
    try {
      const r = await post('/vault/note/archiviste', { chemin: etat().chemin, message, historique });
      if (!boite.isConnected) return;
      if (r.erreur) { montrer(h('p', { class: 'erreur' }, r.erreur)); return; }
      historique.push({ role: 'utilisateur', texte: r.demande }, { role: 'archiviste', texte: r.tour });
      montrer(reponse(r));
    } catch (e) { erreur(e.message); } finally { attente.remove(); envoyerB.disabled = false; }
  }

  async function deplacer(e, b) {
    b.disabled = true;
    const ancien = etat().chemin;
    try {
      const r = await post('/vault/note/deplacer', { chemin: ancien, vers: e.chemin, creer_dossier: true });
      emit('note-ecrite', ancien); emit('note-ecrite', r.note.chemin);
      if (r.fichiers_reecrits) erreur(tn('note_gestes.reecrits', r.fichiers_reecrits), 'info');
      b.replaceWith(h('span', { class: 'arch-fait', 'data-archiviste': 'deplacee' }, t('archiviste.deplacee')));
      surDeplacee(r.note);
    } catch (x) { erreur(x.message); b.disabled = false; }
  }

  // Le texte est recalculé sur la note telle qu'elle est (une autre proposition a pu s'appliquer entre-temps).
  async function appliquer(corps, b) {
    b.disabled = true;
    const avant = etat();
    try {
      const r = await post('/vault/note/archiviste/rediger', { chemin: avant.chemin, ...corps });
      surNote(await api('/vault/note', { methode: 'PUT', corps: { chemin: r.chemin, contenu: r.contenu, mtime_ns: r.mtime_ns } }));
      const annuler = bouton(t('archiviste.annuler'), async () => {
        annuler.disabled = true;
        try {
          surNote(await api('/vault/note', { methode: 'PUT', corps: { chemin: etat().chemin, contenu: avant.contenu, mtime_ns: etat().mtime_ns } }));
          annuler.replaceWith(h('span', { class: 'arch-fait' }, t('archiviste.annulee')));
        } catch (x) { erreur(x.message); annuler.disabled = false; }
      });
      b.replaceWith(h('span', { class: 'arch-fait', 'data-archiviste': 'appliquee' }, t('archiviste.appliquee')), annuler);
    } catch (x) { erreur(x.message); b.disabled = false; }
  }

  const creerTache = async (tache) => (await import('./bandeau.js')).nouvelleTache(tache);
  const motif = (m) => (m ? h('span', { class: 'arch-motif' }, m) : null);
  const carte = (genre, titre, corps, geste) => h('div', { class: 'arch-carte', 'data-proposition': genre },
    h('b', null, titre), corps, geste ? h('div', { class: 'note-gestes' }, geste) : null);
  const notes = (l) => h('ul', null, l.map((x) => h('li', null,
    h('button', { class: 'lien-titre', type: 'button', onclick: () => ouvrirNote(x.chemin) }, x.chemin), ' ', motif(x.motif))));

  function reponse(r) {
    const p = r.propositions || {};
    const cartes = [];
    if (p.emplacement) {
      const e = p.emplacement;
      const b = bouton(e.nouveau_dossier ? t('archiviste.deplacer_nouveau') : t('archiviste.deplacer'), () => deplacer(e, b), 'primaire');
      cartes.push(carte('emplacement', t('archiviste.emplacement'), h('p', null, h('code', null, e.chemin), ' ', motif(e.motif)), b));
    }
    if (p.frontmatter) {
      const b = bouton(t('archiviste.appliquer'), () => appliquer({ frontmatter: p.frontmatter.cles }, b));
      cartes.push(carte('frontmatter', t('archiviste.frontmatter'), h('div', { class: 'ia-diff' }, Object.entries(p.frontmatter.cles).map(([k, v]) =>
        h('div', null, h('code', null, `${k}: `), h('del', null, valeur(p.frontmatter.avant[k])), ' → ', h('ins', null, valeur(v))))), b));
    }
    for (const [genre, liste, geste, titre] of [['liens', p.liens, t('archiviste.appliquer'), t('archiviste.liens')],
      ['voisines', p.voisines, t('archiviste.relier'), t('archiviste.voisines')]]) {
      if (!liste?.length) continue;
      const b = bouton(geste, () => appliquer({ liens: liste.map((x) => x.chemin) }, b));
      cartes.push(carte(genre, titre, notes(liste), b));
    }
    for (const s of p.suggestions || []) {
      cartes.push(carte('suggestion', t('archiviste.suggestion'), rendreMd(h('div', { class: 'md' }), s.texte),
        s.tache ? bouton(t('archiviste.creer_tache'), () => creerTache(s.tache)) : null));
    }
    const cout = r.cout == null ? t('notes_chat.cout_inconnu') : t('notes_chat.cout', { cout: r.cout.toFixed(4) });
    return h('div', { class: 'arch-reponse', 'data-archiviste': 'reponse' },
      r.reponse ? rendreMd(h('div', { class: 'md' }), r.reponse) : null,
      cartes.length ? cartes : h('p', { class: 'vide' }, t('archiviste.rien')),
      h('span', { class: 'ia-cout' }, `${cout} · ${r.harnais}${r.modele ? ' / ' + r.modele : ''}`));
  }

  envoyer('');
  champ.focus();
}
