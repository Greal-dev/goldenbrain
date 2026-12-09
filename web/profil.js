// Rôle : « Profil de travail » — section des Réglages (voir, corriger, effacer, mettre en pause) et réglage « incognito » d'une tâche.
// Frontières : GET/PUT/DELETE /api/manager/supervision/profil, PUT .../profil/pause, PUT .../profil/taches/<id> ; les chiffres sont
//        calculés par le serveur (profil_travail.py), ici seulement l'affichage et les gestes. INV-PROFIL-1, INV-PROFIL-2.
// INV-WEB-1 : tout texte passe par h() ; INV-LANGUE-1 : libellés aux dictionnaires (préfixe profil.).
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur, emit } from './store.js';
import { t } from './langues.js';

const BASE = '/manager/supervision/profil';

export function sectionProfil() {
  const zone = h('div', { class: 'rg-profil', 'data-id': 'profil' }, h('p', { class: 'note' }, t('profil.lecture')));
  const geste = async (chemin, methode, corps) => {
    try { dessiner(await api(chemin, { methode, corps })); } catch (e) { erreur(e.message); }
  };
  const dessiner = (p) => {
    emit('resume', ['profil', t(p.observer ? 'profil.resume_actif' : 'profil.resume_pause')]);
    const champ = h('textarea', { 'data-id': 'profil-texte', rows: 16, spellcheck: 'false', 'aria-label': t('profil.titre') });
    champ.value = p.contenu;
    remplacer(zone,
      h('label', { class: 'case' },
        h('input', { type: 'checkbox', 'data-id': 'profil-observer', checked: p.observer ? true : null,
          onchange: (e) => geste(`${BASE}/pause`, 'PUT', { observer: e.target.checked }) }),
        h('b', null, t('profil.observer'))),
      h('p', { class: 'note', 'data-id': 'profil-aide' }, t('profil.dormance', { n: p.dormance_j })),
      p.existe ? [champ,
        h('p', { class: 'note' }, t('profil.fichier', { chemin: p.chemin })),
        h('button', { class: 'btn', type: 'button', 'data-id': 'profil-enregistrer',
          onclick: () => geste(BASE, 'PUT', { contenu: champ.value }) }, t('profil.enregistrer')), ' ',
        h('button', { class: 'btn', type: 'button', 'data-id': 'profil-effacer', onclick: () => {
          if (confirm(t('profil.confirmer_effacer'))) geste(BASE, 'DELETE');
        } }, t('profil.effacer'))]
        : h('p', { class: 'note', 'data-id': 'profil-vide' }, t(p.observer ? 'profil.vide' : 'profil.vide_pause')));
  };
  api(BASE).then(dessiner).catch((e) => erreur(e.message));
  return zone;
}

// Réglage d'une tâche : `observer: non` dans son frontmatter la retire du profil (incognito) ; rien = observée.
export function selecteurIncognito(tk, surTache) {
  const incognito = ['non', 'no', 'false', '0', 'off'].includes(String(tk.frontmatter?.observer ?? '').trim().toLowerCase());
  return h('label', { class: 'ap-tache', title: t('profil.incognito_titre') },
    h('input', { type: 'checkbox', 'data-id': 'profil-incognito', checked: incognito ? true : null,
      onchange: async (e) => {
        const valeur = e.target.checked;
        try {
          await api(`${BASE}/taches/${encodeURIComponent(tk.id)}`, { methode: 'PUT', corps: { incognito: valeur } });
          surTache({ ...tk, frontmatter: { ...tk.frontmatter, observer: valeur ? 'non' : undefined } });
        } catch (x) { erreur(x.message); e.target.checked = !valeur; }
      } }), ` ${t('profil.incognito')}`);
}
