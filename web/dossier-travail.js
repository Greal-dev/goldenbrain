// Rôle : « Dossier de travail » d'un projet, dans l'en-tête de la vue en cascade : dossier du poste où s'exécutent ses
//        tâches, héritage affiché, « Retirer » ; confirmation explicite pour la racine du disque ou le dossier personnel.
// Frontières : GET/PUT /api/dossier-travail (poste seulement) ; le serveur valide le chemin et écrit `depot:` du contexte.md.
// Invariant : INV-DEPOT-3 (INV-DEPOT-1 pour l'effet sur les tours).
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';
import { formulaire } from './dialogue.js';

const effectif = (v) => (v.valide ? v.depot : v.herite) || t('dossier.aucun');

async function enregistrer(v, dossier, confirmer = false) {
  const r = await api('/dossier-travail', { methode: 'PUT', corps: { conteneur: v.conteneur, dossier, confirmer } });
  if (!r.confirmer) return r;
  const ok = await formulaire({ titre: t('dossier.large_titre'), texte: r.confirmer, valider: t('dossier.confirmer'), focus: 'annuler', danger: true });
  return ok ? enregistrer(v, dossier, true) : null;
}

async function ouvrirDialogue(v, apres) {
  let retirer = false;
  const herite = h('p', { class: 'note', 'data-id': 'dossier-herite' },
    v.herite ? t('dossier.herite', { de: v.herite_de, dossier: v.herite }) : t('dossier.sans_herite'));
  const corps = h('div', null, herite,
    v.depot && !v.valide ? h('p', { class: 'avertissement', 'data-id': 'dossier-invalide' }, t('dossier.invalide')) : null,
    v.depot ? h('button', { class: 'btn', type: 'button', 'data-id': 'dossier-retirer',
      onclick: (e) => { retirer = true; e.target.closest('dialog').querySelector('form').requestSubmit(); } }, t('dossier.retirer')) : null);
  const r = await formulaire({ titre: t('dossier.titre'), texte: t('dossier.texte'), corps, valider: t('dossier.enregistrer'),
    champs: [{ nom: 'dossier', label: t('dossier.champ'), valeur: v.depot, aide: t('dossier.exemple') }] });
  if (!r) return;
  try {
    const n = await enregistrer(v, retirer ? '' : r.dossier.trim());
    if (n) apres(n);
  } catch (e) { erreur(e.message); }
}

let vu = null;
export async function majDossierConteneur(zone, cont) {
  const cible = cont?.type === 'conteneur' ? cont.id : null;
  if (cible === vu) return;
  vu = cible; remplacer(zone);
  if (!cible) return;
  const poser = (v) => {
    if (vu !== cible) return;
    remplacer(zone, h('button', { class: 'btn petit', 'data-propre': v.depot ? '1' : null, type: 'button', 'data-id': 'dossier-travail', 'data-conteneur': cible,
      title: t('dossier.btn_titre', { dossier: effectif(v) }), onclick: () => ouvrirDialogue(v, poser) }, t('dossier.btn')));
  };
  try { poser(await api(`/dossier-travail?conteneur=${encodeURIComponent(cible)}`)); } catch { /* appareil distant : réglage du poste seulement */ }
}
