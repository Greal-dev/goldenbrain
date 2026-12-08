// Rôle : le but d'une tâche sur sa fiche — une ligne discrète, éditable en place (Entrée valide, Échap annule, vide = retirer).
// Frontières : lit `frontmatter.but` servi par GET /taches/{id} ; n'écrit que par POST /taches/{id}/but (INV-BUT-1) et /but/verifie (INV-BUT-3).
// INV-WEB-1 : tout texte passe par h() (jamais d'innerHTML).
import { h } from './dom.js';
import { post } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

export const butDe = (tk) => String(tk.frontmatter?.but || '').trim();

// `appliquer(tache)` reçoit la tâche renvoyée par le serveur.
export function ligneBut(tk, appliquer) {
  const actuel = butDe(tk);
  const vue = h('button', { type: 'button', class: `d-but${actuel ? '' : ' vide'}`, 'data-id': 'but', title: actuel ? `${actuel}\n${t('but.aide')}` : t('but.aide') },
    actuel ? [h('span', { class: 'd-but-l' }, t('but.libelle')), ' ', actuel] : t('but.ajouter'));
  vue.addEventListener('click', () => {
    const champ = h('input', { class: 'd-but-champ', type: 'text', value: actuel, maxlength: 300, 'aria-label': t('but.champ'),
      placeholder: t('but.champ'), autocomplete: 'off', enterkeyhint: 'done', 'data-id': 'but-champ' });
    let fini = false;
    const fermer = () => { fini = true; champ.replaceWith(vue); vue.focus(); };
    const valider = async () => {
      if (fini) return;
      const nouveau = champ.value.trim();
      if (nouveau === actuel) return fermer();
      fini = true;
      try { appliquer(await post(`/taches/${encodeURIComponent(tk.id)}/but`, { but: nouveau })); } catch (e) { fini = false; erreur(e.message); }
    };
    champ.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); valider(); } else if (e.key === 'Escape') { e.preventDefault(); fermer(); }
    });
    // Au téléphone, « OK » du clavier ou un toucher ailleurs ferme le champ : le but tapé est gardé (seul Échap annule).
    champ.addEventListener('blur', () => { if (!fini) valider(); });
    vue.replaceWith(champ);
    champ.focus();
  });
  return vue;
}

// INV-BUT-3 : tâche terminée par son agent (`fait` + session) au but non confirmé : « But tenu » est un geste de l'utilisateur,
// il ne change aucun statut.
export function boutonTenu(tk, appliquer) {
  if (!butDe(tk) || tk.frontmatter?.but_verifie || tk.statut !== 'fait' || !tk.session) return null;
  return h('button', { type: 'button', class: 'btn petit d-but-tenu', 'data-id': 'but-tenu', title: t('but.tenu_titre'),
    onclick: async () => { try { appliquer(await post(`/taches/${encodeURIComponent(tk.id)}/but/verifie`)); } catch (e) { erreur(e.message); } } }, t('but.tenu'));
}
