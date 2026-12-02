// Rôle : panneau « Synchroniser ma configuration entre mes ordinateurs » (écran Consignes et skills, et étape facultative de
//        l'accueil) : adresse du dépôt, vérification d'accès, connexion (GitHub CLI ou jeton remis au gestionnaire d'identifiants),
//        brancher / débrancher ce poste, état, conflits (garder ce poste / garder l'autre / voir les deux), envois bloqués,
//        liens de skills, exécuteurs ; bouton « Versions » d'un fichier (historique, « Revenir à cette version »).
// Frontières : /api/consignes/synchro* seulement (poste seulement, INV-CONSIGNES-1, INV-SYNCCFG-1) ; le jeton n'est gardé
//        nulle part ici : le champ est vidé dès l'envoi (INV-SYNCCFG-2).
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

const enc = encodeURIComponent;
const R = '/consignes/synchro';

function etatLisible(d) {
  return h('p', { class: 'sy-etat', 'data-id': 'sy-etat', 'data-etat': d.etat },
    h('b', null, t(`synchro.etat_${d.etat}`)),
    d.derniere ? ` — ${t('synchro.derniere', { date: d.derniere.replace('T', ' ') })}` : null,
    d.erreur ? h('span', { class: 'note' }, ` (${d.erreur})`) : null);
}

function conflit(c, ctx) {
  const voir = h('div', { class: 'sy-deux', hidden: true });
  const choisir = async (choix) => {
    try { ctx.redessiner(await post(`${R}/conflit`, { chemin: c.chemin, choix })); } catch (e) { erreur(e.message); }
  };
  const montrer = async () => {
    try {
      const d = await api(`${R}/conflit?chemin=${enc(c.chemin)}`);
      remplacer(voir, h('h5', null, t('synchro.ce_poste')), h('pre', { 'data-id': 'sy-version-poste' }, d.poste ?? t('synchro.absent')),
        h('h5', null, t('synchro.l_autre')), h('pre', { 'data-id': 'sy-version-autre' }, d.autre ?? t('synchro.absent')));
      voir.hidden = false;
    } catch (e) { erreur(e.message); }
  };
  return h('li', { class: 'sy-conflit', 'data-id': 'sy-conflit', 'data-chemin': c.chemin },
    h('code', null, c.chemin), ' ', h('span', { class: 'note' }, t(`synchro.genre_${c.genre}`)),
    c.choix ? h('span', { class: 'note' }, ` — ${t('synchro.choix_attente')}`) : [' ',
      h('button', { class: 'btn petit', type: 'button', 'data-id': 'sy-garder-poste', onclick: () => choisir('poste') }, t('synchro.garder_poste')), ' ',
      h('button', { class: 'btn petit', type: 'button', 'data-id': 'sy-garder-autre', onclick: () => choisir('autre') }, t('synchro.garder_autre')), ' ',
      h('button', { class: 'btn petit', type: 'button', 'data-id': 'sy-voir', onclick: montrer }, t('synchro.voir_deux'))],
    voir);
}

function connexion(acces, ctx) {
  if (!['connexion_requise', 'introuvable'].includes(acces.acces)) return null;
  const code = h('p', { 'data-id': 'sy-code', hidden: true });
  const gh = async () => {
    try {
      const r = await post(`${R}/connexion-gh`, {});
      remplacer(code, r.code ? t('synchro.gh_code', { code: r.code }) : t('synchro.gh_attente'));
      code.hidden = false;
    } catch (e) { erreur(e.message); }
  };
  const champ = h('input', { type: 'password', 'data-id': 'sy-jeton', autocomplete: 'off', 'aria-label': t('synchro.jeton') });
  const envoyer = async () => {
    const jeton = champ.value; champ.value = '';
    try { ctx.acces(await post(`${R}/jeton`, { depot: ctx.depot(), jeton })); } catch (e) { erreur(e.message); }
  };
  return h('div', { class: 'sy-connexion' },
    acces.gh ? h('p', null, h('button', { class: 'btn', type: 'button', 'data-id': 'sy-gh', onclick: gh }, t('synchro.gh')), ' ',
      h('button', { class: 'btn', type: 'button', 'data-id': 'sy-reverifier', onclick: ctx.verifier }, t('synchro.reverifier')), code) : null,
    h('details', { 'data-id': 'sy-jeton-bloc', open: acces.gh ? null : true },
      h('summary', null, t('synchro.jeton_titre')),
      h('p', { class: 'note' }, t('synchro.jeton_aide'), ' ',
        acces.page_jeton ? h('a', { href: acces.page_jeton, target: '_blank', rel: 'noopener' }, t('synchro.jeton_page')) : null),
      h('label', null, t('synchro.jeton'), ' ', champ), ' ',
      h('button', { class: 'btn', type: 'button', 'data-id': 'sy-jeton-envoyer', onclick: envoyer }, t('synchro.jeton_envoyer'))));
}

function dessiner(zone, d, acces) {
  const champ = h('input', { type: 'text', 'data-id': 'sy-depot', value: d.depot || '', placeholder: 'https://github.com/…', size: 50, 'aria-label': t('synchro.adresse') });
  const ctx = {
    depot: () => champ.value.trim(),
    redessiner: (n) => dessiner(zone, n, acces),
    acces: (a) => dessiner(zone, { ...d, depot: champ.value.trim() }, a),
    verifier: async () => {
      try { ctx.acces(await post(`${R}/acces`, { depot: ctx.depot() })); } catch (e) { erreur(e.message); }
    },
  };
  const brancher = async () => {
    if (!confirm(t('synchro.brancher_confirmer'))) return;
    try { ctx.redessiner(await post(`${R}/brancher`, { depot: ctx.depot() })); erreur(t('synchro.branche'), 'info'); } catch (e) { erreur(e.message); }
  };
  const debrancher = async () => {
    if (!confirm(t('synchro.debrancher_confirmer'))) return;
    try { ctx.redessiner(await post(`${R}/debrancher`, {})); } catch (e) { erreur(e.message); }
  };
  const synchroniser = async () => { try { ctx.redessiner(await post(R, {})); } catch (e) { erreur(e.message); } };
  const accessible = acces && ['accessible', 'vide'].includes(acces.acces);
  const liste = (cle, items, f) => (items.length ? [h('h4', null, t(`synchro.${cle}`)), h('ul', { class: 'cs-liste', 'data-id': `sy-${cle}` }, items.map(f))] : null);
  remplacer(zone,
    h('p', { class: 'note' }, t('synchro.aide')),
    etatLisible(d),
    h('p', null, h('label', null, t('synchro.adresse'), ' ', champ), ' ',
      h('button', { class: 'btn', type: 'button', 'data-id': 'sy-verifier', onclick: ctx.verifier }, t('synchro.verifier'))),
    acces ? h('p', { 'data-id': 'sy-acces', 'data-acces': acces.acces }, t(`synchro.acces_${acces.acces}`)) : null,
    acces ? connexion(acces, ctx) : null,
    h('p', { class: 'ac-actions' },
      !d.branche && (accessible || d.actif) ? h('button', { class: 'btn primaire', type: 'button', 'data-id': 'sy-brancher', onclick: brancher }, t('synchro.brancher')) : null,
      d.branche ? h('button', { class: 'btn primaire', type: 'button', 'data-id': 'sy-synchroniser', onclick: synchroniser }, t('synchro.synchroniser')) : null,
      d.branche ? h('button', { class: 'btn', type: 'button', 'data-id': 'sy-debrancher', onclick: debrancher }, t('synchro.debrancher')) : null),
    liste('conflits', d.conflits || [], (c) => conflit(c, ctx)),
    liste('bloques', d.bloques || [], (b) => h('li', { class: 'avertissement' }, h('code', null, b.chemin), ` — ${t('synchro.motif', { motif: b.motif })}`)),
    liste('liens', d.liens || [], (l) => h('li', null, h('code', null, l.chemin), ` → ${l.cible} `, l.depot ? h('span', { class: 'note' }, `(${l.depot}) `) : null,
      h('b', null, l.present ? t('synchro.lien_present') : t('synchro.lien_a_installer')))),
    liste('executeurs', (d.executeurs || []).filter((x) => x.synchro?.etat), (x) => h('li', null, `${x.nom} — ${t(`synchro.etat_${x.synchro.etat}`)}`)));
}

export async function dessinerSynchro(zone) {
  try { dessiner(zone, await api(R), null); } catch (e) { remplacer(zone, h('p', { class: 'note' }, e.message)); }
}

export async function montrerVersions(chemin, cadre) {
  let d;
  try { d = await api(`${R}/versions?chemin=${enc(chemin)}`); } catch (e) { erreur(e.message); return; }
  const revenir = async (sha) => {
    if (!confirm(t('synchro.revenir_confirmer'))) return;
    try { await post(`${R}/revenir`, { chemin, sha }); erreur(t('synchro.revenu'), 'info'); montrerVersions(chemin, cadre); } catch (e) { erreur(e.message); }
  };
  remplacer(cadre, h('h4', null, t('synchro.versions_de', { fichier: d.chemin })),
    d.versions.length ? h('ul', { class: 'cs-liste', 'data-id': 'sy-versions' }, d.versions.map((v, i) => h('li', { 'data-id': 'sy-version' },
      `${v.date.replace('T', ' ')} — ${v.poste || '?'} — ${v.message} `,
      i ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'sy-revenir', onclick: () => revenir(v.sha) }, t('synchro.revenir')) : h('span', { class: 'note' }, t('synchro.actuelle')))))
      : h('p', { class: 'note' }, t('synchro.aucune_version')));
  cadre.hidden = false;
}
