// Rôle : premiers pas — proposer OpenCode à qui n'a aucun assistant IA : télécharger la copie vérifiée, lire où partent les
// données, choisir soi-même un modèle et l'accepter. Rien n'est coché ni choisi d'avance.
// Frontières : GET/POST /api/accueil/premiers-pas/opencode (poste seulement) ; ne connecte aucun compte (commande à copier).
// INV-OPENCODE-1, INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { t, LOCALE } from './langues.js';

const BASE = '/accueil/premiers-pas/opencode';
const MO = 1e6;
// Clés écrites en entier : la porte vérifie que chaque libellé employé existe dans les quatre langues.
const MENTIONS = {
  entrainement: () => t('opencode.mention_entrainement'), journalise: () => t('opencode.mention_journalise'),
  conserve: () => t('opencode.mention_conserve'), sans_conservation: () => t('opencode.mention_sans_conservation'),
  non_precise: () => t('opencode.mention_non_precise'), fournisseur: () => t('opencode.mention_fournisseur'),
};
const ERREURS = {
  reseau: () => t('opencode.erreur_reseau'), empreinte: () => t('opencode.erreur_empreinte'),
  archive: () => t('opencode.erreur_archive'), systeme: () => t('opencode.erreur_systeme'),
};

/**
 * Bloc persistant des premiers pas. `autre()` : un assistant est-il déjà prêt ? `surPret()` : la liste des assistants a
 * pu changer. `copiable(texte, cle)` : commande à copier de l'écran hôte.
 */
export function sectionOpencode({ autre, surPret, copiable }) {
  const element = h('section', { class: 'pp-opencode', 'data-id': 'pp-oc', hidden: true });
  let oc = null, modeles = null, modele = '', accepte = false, changer = false, suivi = null;

  async function charger() {
    try { oc = await api(BASE); } catch { oc = null; } // poste distant : rien à proposer
    dessiner();
    if (oc?.telechargement.etat === 'en_cours') suivre();
    else if (oc?.gere && (!oc.modele || changer) && !modeles) lireModeles();
  }

  function suivre() {
    clearTimeout(suivi);
    suivi = setTimeout(async () => {
      if (!element.isConnected) return;
      await charger();
      if (oc?.gere) surPret();
    }, 700);
  }

  async function telecharger() {
    try { oc = await post(`${BASE}/telecharger`, {}); dessiner(); suivre(); } catch (e) { erreur(e.message); }
  }

  async function lireModeles() {
    modeles = 'lecture'; modele = ''; accepte = false; dessiner();
    try { modeles = (await api(`${BASE}/modeles`)).modeles; } catch (e) { erreur(e.message); modeles = []; }
    dessiner();
  }

  async function choisir(bouton) {
    bouton.disabled = true;
    try { oc = await post(`${BASE}/choisir`, { modele, accepte }); changer = false; modeles = null; dessiner(); surPret(); }
    catch (e) { erreur(e.message); bouton.disabled = false; }
  }

  function aTelecharger() {
    const { etat, recu, total, motif } = oc.telechargement;
    return [
      h('p', null, t('opencode.explication', { version: oc.version })),
      etat === 'erreur' ? h('p', { class: 'avertissement', role: 'alert', 'data-id': 'pp-oc-erreur' }, (ERREURS[motif] || ERREURS.reseau)()) : null,
      etat === 'en_cours'
        ? h('p', { class: 'note', role: 'status', 'data-id': 'pp-oc-progres' }, h('progress', { max: total || null, value: total ? recu : null }),
          ' ', t('opencode.progression', { recu: Math.round(recu / MO), total: total ? Math.round(total / MO) : '?' }))
        : h('button', { class: 'btn primaire', type: 'button', 'data-id': 'pp-oc-telecharger', onclick: telecharger }, t('opencode.telecharger')),
    ];
  }

  function donnees() {
    const lien = (url, libelle) => h('a', { href: url, target: '_blank', rel: 'noopener' }, libelle);
    return h('div', { class: 'avertissement', role: 'note', 'data-id': 'pp-oc-donnees' },
      h('p', null, h('b', null, t('opencode.donnees'))),
      h('p', null, t('opencode.cgu')),
      h('p', null, t('opencode.releve', { date: new Date(`${oc.releve}T12:00:00`).toLocaleDateString(LOCALE) }), ' ',
        lien(oc.liens.modeles, t('opencode.lien_modeles')), ' · ', lien(oc.liens.cgu, t('opencode.lien_cgu')), ' · ',
        lien(oc.liens.confidentialite, t('opencode.lien_confidentialite'))));
  }

  function choix() {
    if (!Array.isArray(modeles)) return [donnees(), h('p', { class: 'note', role: 'status' }, t('opencode.lecture_modeles'))];
    const valider = h('button', { class: 'btn primaire', type: 'button', 'data-id': 'pp-oc-choisir', onclick: (e) => choisir(e.target) }, t('opencode.choisir'));
    const regler = () => { valider.disabled = !modele || !accepte; };
    regler();
    return [
      donnees(),
      h('fieldset', { class: 'pp-modeles', 'data-id': 'pp-oc-modeles' }, h('legend', null, t('opencode.modele')),
        modeles.length ? modeles.map((m) => h('label', null,
          h('input', { type: 'radio', name: 'pp-oc-modele', value: m.id, checked: m.id === modele, onchange: () => { modele = m.id; regler(); } }),
          h('span', null, h('code', null, m.id), ` — ${(MENTIONS[m.mention] || MENTIONS.non_precise)()}`)))
          : h('p', { class: 'note' }, t('opencode.aucun_modele'))),
      h('label', { class: 'pp-accord' }, h('input', { type: 'checkbox', checked: accepte, 'data-id': 'pp-oc-accepte', onchange: (e) => { accepte = e.target.checked; regler(); } }),
        h('span', null, t('opencode.accepte'))),
      valider,
      h('details', { 'data-id': 'pp-oc-autres' }, h('summary', null, t('opencode.autres_titre')),
        h('p', null, t('opencode.autres')), copiable(oc.connexion, 'opencode-cle'),
        h('button', { class: 'btn', type: 'button', onclick: lireModeles }, t('opencode.relire'))),
    ];
  }

  function choisi() {
    return [h('p', { 'data-id': 'pp-oc-choisi' }, t('opencode.choisi', { modele: oc.modele })),
      h('button', { class: 'btn', type: 'button', 'data-id': 'pp-oc-changer', onclick: () => { changer = true; lireModeles(); } }, t('opencode.changer'))];
  }

  function dessiner() {
    element.hidden = !oc || !(oc.gere || (oc.disponible && !oc.systeme && !autre()));
    if (element.hidden) return;
    remplacer(element, h('h3', null, t('opencode.titre')),
      !oc.gere ? aTelecharger() : oc.modele && !changer ? choisi() : choix());
  }

  return { element, charger, dessiner };
}
