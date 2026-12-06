// Rôle : boîte de décision fixée sous le fil d'une tâche, au-dessus de la saisie — « Attendu de vous », « Livré — à valider »
// ou « Bloqué » —, absente si rien n'est attendu de l'utilisateur.
// Frontières : lit seulement `tache.attendu` servi par GET /taches/{id} (attendu.py) ; ne calcule ni n'infère aucune attente
// (INV-ATTENDU-1, source unique côté serveur), n'écrit rien ; un choix pré-remplit la saisie, l'envoi reste le geste de l'utilisateur.
// Hors du défilement du fil : un message postérieur s'affiche au-dessus, atténué (classe `a-boite`), sans la déplacer.
import { t } from './langues.js';
import { h } from './dom.js';
import { mentions } from './md.js';

const titre = (a) => t(`boite.${a.genre}`) + (a.echeance ? ` · ${t('boite.echeance', { date: a.echeance })}` : '');

function contenu(a, tache, saisie) {
  const md = (v) => mentions(h('div', { class: 'md' }), v || t('detail.non_indique'), tache, true);
  return [
    h('div', { class: 'boite-texte' }, md(a.texte)),
    a.choix?.length ? h('div', { class: 'boite-choix', role: 'group', 'aria-label': t('boite.choix') },
      a.choix.map((c, i) => h('button', { type: 'button', class: 'btn petit', title: t('boite.choisir_titre'),
        onclick: () => { if (saisie) { saisie.value = c; saisie.focus(); } } }, `${'abcdef'[i]}) ${c}`))) : null,
    a.genre === 'livre' ? h('div', { class: 'boite-essai' }, h('b', null, t('boite.essai')), ' ', md(a.essai)) : null,
    a.livrables?.length ? h('ul', { class: 'boite-livrables', 'aria-label': t('boite.livrables') },
      a.livrables.map((l) => mentions(h('li'), l.lien ? `${l.texte} — ${l.lien}` : l.texte, tache, true))) : null,
  ];
}

// INV-ATTENDU-1 : « Détails » épinglé, la boîte est compacte (une ligne) pour que le fil garde sa place ; « Voir » la déplie en
// superposition au-dessus du fil, sans pousser la saisie. Sinon, « Replier » la réduit à cette même ligne.
// Au téléphone (même seuil que lot7.css), elle est toujours compacte.
const compacte = (el) => matchMedia('(max-width: 480px)').matches || !!el.closest('.detail')?.querySelector('.d-details.epingle:not([hidden])');
function basculer(b, bouton) {
  const cls = compacte(b) ? 'deployee' : 'repliee';
  const actif = b.classList.toggle(cls);
  bouton.setAttribute('aria-expanded', String(cls === 'deployee' ? actif : !actif));
}

// INV-ATTENDU-1 : une boîte au plus, posée en tête de la zone de saisie, sous le fil ; retirée dès que le serveur n'en sert plus (INV-ATTENDU-2).
export function placerBoite(detail, tache) {
  const form = detail?.querySelector('form.composer');
  if (!form) return;
  const a = tache?.attendu, avant = detail.querySelector('.boite-decision');
  const cle = a ? `${a.genre}\n${a.texte}` : '';
  avant?.remove();
  form.closest('.p-corps')?.classList.toggle('a-boite', !!a);
  if (!a) return;
  const bouton = h('button', { type: 'button', class: 'btn petit boite-voir', 'data-id': 'boite-voir', 'aria-expanded': String(!compacte(form)) },
    h('span', { class: 'l-voir' }, t('boite.voir')), h('span', { class: 'l-replier' }, t('boite.replier')));
  const boite = h('section', { class: `boite-decision boite-${a.genre}`, 'data-id': 'boite-decision', 'data-genre': a.genre,
    role: 'region', 'aria-live': 'polite', 'aria-label': t('boite.region') },
  h('div', { class: 'boite-ligne' }, h('b', { class: 'boite-titre' }, titre(a)),
    h('span', { class: 'boite-extrait', title: a.texte }, a.texte), bouton),
  h('div', { class: 'boite-corps' }, ...contenu(a, tache?.id, form.querySelector('textarea'))));
  if (avant?.dataset.cle === cle) boite.className = avant.className; // même décision redessinée : repli ou dépli gardé
  boite.dataset.cle = cle;
  bouton.addEventListener('click', () => basculer(boite, bouton));
  form.prepend(boite); // tête de la zone de réponse : la question se lit là où l'on y répond
}
