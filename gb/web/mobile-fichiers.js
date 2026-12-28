// Fichiers de l'ordinateur, vus du téléphone : dossiers, recherche, aperçus, copie, pièce jointe.
import { api, q } from './core.js';
import { DocView } from './detail.js';
import {
  h, ic, btn, vide, redige, ligne, bulle, tenter, jour, taille, nomNiveau, aller, feuille, confirmer, charger, memoire,
  niveauDe, icFichier, versCible,
} from './mobile-base.js';
import { ajouterPiece, citer } from './mobile-saisie.js';
import { choisirDiscussion, titreDe } from './mobile-ecrans.js';

const nomDe = (chemin) => chemin.split('/').pop();
const estNote = (nom) => /\.md$/i.test(nom);
const ouvrir = (f) => (f.lien && !memoire.joindre ? window.open(f.lien, '_blank', 'noopener,noreferrer') : aller(...(f.source === 'cerveau' && estNote(f.nom) ? ['note', f.chemin] : ['doc', f.source + '/' + f.chemin])));
const cadenas = (texte) => h('p', { class: 'note' }, ic('cadenas'), h('span', {}, texte));

async function lister(chemin) {
  if (!chemin) {
    const r = await api('GET', '/poste');
    return { dossiers: [{ nom: 'Second cerveau', chemin: 'cerveau/', detail: 'Projets, notes et documents' },
      ...r.dossiers.map((d) => ({ nom: d.nom, chemin: 'poste/' + d.chemin, detail: d.chemin.split('/').slice(0, -1).join(' / ') || 'Dossier personnel' }))], fichiers: [], masques: 0, racine: true };
  }
  const [source, ...bouts] = chemin.split('/');
  const rel = bouts.join('/');
  if (source === 'poste') {
    const r = await api('GET', '/poste' + q({ chemin: rel }));
    return { dossiers: r.dossiers.map((d) => ({ nom: d.nom, chemin: 'poste/' + d.chemin })), fichiers: r.documents, masques: r.masques, tronque: r.tronque };
  }
  const niveau = niveauDe(rel, true);
  const sous = rel.slice(niveau.length).replace(/^\//, '');
  const [n, d] = await Promise.all([sous ? null : api('GET', '/niveau' + q({ chemin: niveau })), api('GET', '/documents' + q({ chemin: niveau, sous }))]);
  return {
    dossiers: [...(n?.sous_dossiers || []).map((x) => ({ nom: nomDe(x.chemin), chemin: 'cerveau/' + x.chemin })),
      ...d.dossiers.map((x) => ({ nom: x.nom, chemin: 'cerveau/' + (niveau ? niveau + '/' : '') + x.sous }))],
    fichiers: [...(n?.notes || []).map((x) => ({ nom: nomDe(x.chemin), chemin: x.chemin, source: 'cerveau', modifie: x.modifie })), ...d.documents],
    masques: d.masques || 0, projet: d.niveau ? rel : null,
  };
}

export function fichiers(chemin) {
  chemin = chemin.replace(/\/+$/, '');
  if (chemin === 'poste') chemin = '';
  const pour = memoire.joindre;
  const bouts = chemin.split('/');
  const resultat = h('div');
  const e = {
    onglet: 'fichiers', retour: Boolean(chemin || pour), sous: chemin ? null : 'Sur votre ordinateur',
    titre: !chemin ? 'Fichiers' : chemin === 'cerveau' ? 'Second cerveau' : bouts.at(-1), corps: resultat,
  };
  // Au-dessus : la racine, puis les dossiers traversés. Un dossier cité par une tâche ne montre pas ses parents.
  const fil = () => (chemin ? h('nav', { class: 'chemin', 'aria-label': 'Dossiers' }, h('button', { type: 'button', onclick: () => aller('fichiers') }, 'Fichiers'),
    bouts[0] === 'cerveau' && bouts.slice(0, -1).map((x, i) => [h('span', { 'aria-hidden': 'true' }, '/'),
      h('button', { type: 'button', onclick: () => aller('fichiers', bouts.slice(0, i + 1).join('/')) }, i ? x : 'Second cerveau')])) : null);
  const choix = () => pour && h('div', { class: 'choixpour' }, h('span', {}, 'Choisissez un fichier pour votre message'),
    h('button', { type: 'button', onclick: () => { memoire.joindre = null; aller(...arrivee(pour)); } }, 'Annuler'));
  const rang = (f, detail) => ligne(icFichier(f.nom), f.nom, detail, () => ouvrir(f));

  let mot = '';
  let reponse = null;
  let montres = 200;
  e.refresh = () => charger(e, async () => (reponse ? { reponse, mot } : { liste: await lister(chemin), montres }), ({ liste, reponse: r }) => {
    if (r) {
      return [choix(), r.documents.length ? r.documents.map((f) => rang(f, f.dossier || 'Second cerveau')) : vide('Aucun fichier à ce nom dans les dossiers visibles.'),
        r.partiel && h('p', { class: 'note' }, ic('cherche'), h('span', {}, 'Liste incomplète : précisez le nom.'))];
    }
    const { dossiers, fichiers: fs, masques, tronque, racine, projet } = liste;
    return [choix(), fil(), projet != null && !pour && ligne('parler', 'Discussion avec le responsable', null, () => aller('parler', projet)), dossiers.map((d) => ligne('dossier', d.nom, d.detail, () => aller('fichiers', d.chemin))),
      fs.slice(0, montres).map((f) => rang(f, [taille(f.taille), f.modifie && jour(f.modifie.slice(0, 10))].filter(Boolean).join(', '))),
      fs.length > montres && btn(`Voir la suite (${fs.length - montres})`, () => { montres += 200; e.refresh(); }, 'discret'),
      !dossiers.length && !fs.length && vide('Ce dossier est vide.'),
      tronque && h('p', { class: 'note' }, ic('dossier'), h('span', {}, 'Dossier très fourni : cherchez le fichier par son nom.')),
      racine && cadenas('Seuls le second cerveau et les dossiers cités par vos tâches sont visibles d’ici.'),
      masques > 0 && cadenas(masques > 1 ? `${masques} éléments masqués, car ils peuvent contenir un secret.` : 'Un élément masqué, car il peut contenir un secret.')];
  });
  let minuteur;
  e.zone = h('label', { class: 'champ recherche' }, ic('cherche'), h('input', {
    type: 'search', placeholder: 'Chercher un fichier', 'aria-label': 'Chercher un fichier', enterkeyhint: 'search',
    oninput: (ev) => {
      mot = ev.target.value.trim();
      clearTimeout(minuteur);
      minuteur = setTimeout(async () => {
        const demande = mot;
        if (demande.length < 2) { reponse = null; e.refresh(); return; }
        await tenter(async () => {
          const r = await api('GET', '/poste/recherche' + q({ q: demande }));
          if (demande !== mot) return;
          const ici = bouts.slice(1).join('/');
          r.documents.sort((a, b) => Number(ici && b.chemin.startsWith(ici)) - Number(ici && a.chemin.startsWith(ici)));
          reponse = r;
          e.refresh();
        });
      }, 250);
    },
  }));
  return e;
}
const arrivee = (cible) => (cible === 'd:' ? ['accueil'] : versCible(cible));

// ---------- Aperçu ----------
class Apercu extends DocView {
  get unreadable() { return 'Ce fichier ne peut pas être affiché ici.'; }
  get unsupported() { return 'Pas d’aperçu pour ce type de fichier. Joignez-le à une discussion ou copiez-le sur ce téléphone.'; }
  findInfo() {}

  // Chrome pour Android n'affiche pas un PDF dans une page : le poste en rend les images.
  async pdf(adresse, message) {
    this.wait(message);
    try {
      const { pages } = await api('GET', '/pages' + this.params);
      if (this.dead) return;
      const zone = h('div', { class: 'pages' });
      const image = (n) => {
        const img = h('img', { src: `/api/page${this.params}&n=${n}`, alt: `Page ${n} sur ${pages}`, loading: 'lazy', class: 'attend' });
        img.addEventListener('load', () => img.classList.remove('attend'));
        img.addEventListener('error', () => b.replaceWith(h('p', { class: 'vide' }, `La page ${n} n’a pas pu être affichée.`)));
        const b = h('button', { type: 'button', 'aria-label': `Page ${n} sur ${pages}, agrandir`, onclick: () => {
          const grand = zone.classList.toggle('grand');
          b.setAttribute('aria-label', `Page ${n} sur ${pages}, ${grand ? 'réduire' : 'agrandir'}`);
          b.scrollIntoView({ block: 'nearest' });
        } }, img);
        return b;
      };
      zone.append(...Array.from({ length: pages }, (_, i) => image(i + 1)));
      this.stage.replaceChildren(zone);
    } catch (err) { if (!this.dead && !err.muet) this.fail(err.message, () => this.pdf(adresse, message)); }
  }
}

async function copier(adresse, nom) {
  if (!await confirmer('Copier sur ce téléphone ?', 'Le fichier quittera l’ordinateur et restera dans les téléchargements du téléphone.', 'Copier')) return;
  const lien = h('a', { href: adresse, download: nom, hidden: true });
  document.body.append(lien);
  lien.click();
  lien.remove();
}

export function apercu(source, chemin) {
  const nom = nomDe(chemin);
  const dossier = chemin.includes('/') ? chemin.slice(0, chemin.lastIndexOf('/')) : '';
  const e = { onglet: 'fichiers', retour: true, titre: nom, sous: dossier ? nomDe(dossier) : nomNiveau(''), corps: h('div', { class: 'apercu' }) };
  memoire.vus = [{ nom, chemin, source }, ...memoire.vus.filter((f) => f.chemin !== chemin)].slice(0, 8);
  const ajouter = (cible) => tenter(async () => {
    ajouterPiece(cible, { nom, chemin: await citer(source, chemin) });
    memoire.joindre = null;
    aller(...arrivee(cible));
    bulle('Fichier joint');
  });
  const supprimer = async () => {
    if (!await confirmer('Supprimer ce fichier ?', nom + ' ira à la corbeille : celle de l’ordinateur, et celle de Google Drive s’il est en ligne.', 'Supprimer', true)) return;
    await tenter(async () => {
      try { await api('POST', '/suppression', { chemin, source }); } catch (e) {
        if (e.status !== 428) throw e;
        // À distance, toute suppression revient ici ; seule la donnée protégée mérite une seconde question.
        if (/protégé/.test(e.message) && !await confirmer('Supprimer quand même ?', e.message, 'Supprimer', true)) return;
        await api('POST', '/suppression', { chemin, source, confirmer: true });
      }
      memoire.vus = memoire.vus.filter((f) => f.chemin !== chemin);
      bulle('Fichier mis à la corbeille');
      history.back();
    });
  };
  e.zone = h('div', { class: 'gestes bord' }, source !== 'poste' && h('button', { type: 'button', class: 'btn danger seul', 'aria-label': 'Supprimer ce fichier', onclick: supprimer }, ic('corbeille')), btn('Copier ici', () => copier('/api/fichier' + q({ chemin, source }), nom)),
    btn('Joindre', () => (memoire.joindre ? ajouter(memoire.joindre) : choisirDiscussion('Joindre à quelle discussion ?', ajouter)), 'plein'));
  if (estNote(nom)) {
    e.refresh = () => charger(e, async () => (source === 'cerveau' ? (await api('GET', '/note' + q({ chemin }))).contenu : (await api('GET', '/texte' + q({ chemin, source }))).texte), (texte) => {
      const corps = texte.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
      const titre = /^\s*#\s+(.+?)[ \t]*(\n|$)/.exec(corps);
      return h('article', { class: 'note-lue', 'data-base': source === 'cerveau' ? chemin : null }, h('h1', {}, titre ? titre[1] : titreDe(nom)),
        redige(titre ? corps.slice(titre[0].length) : corps));
    });
    return e;
  }
  e.plein = true;
  e.refresh = () => { if (!e.vue || e.vue.stage.querySelector('[role=alert]')) { e.vue?.destroy(); e.vue = new Apercu(e.corps, source, chemin, { level: '' }); } };
  e.masquer = () => { e.vue?.destroy(); e.vue = null; };
  e.destroy = () => e.vue?.destroy();
  return e;
}

export function recentsFichiers() {
  feuille([h('h2', {}, 'Fichiers récents'), memoire.vus.length ? memoire.vus.map((f) => ligne(icFichier(f.nom), f.nom, nomDe(f.chemin.split('/').slice(0, -1).join('/')) || 'Second cerveau', () => ouvrir(f)))
    : vide('Aucun fichier ouvert depuis le lancement.')]);
}
