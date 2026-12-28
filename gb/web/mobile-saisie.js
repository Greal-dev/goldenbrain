// Conversation mobile : le fil, la zone de saisie, les pièces jointes, la dictée.
import { store, api, q, profileLabel, fmtTime } from './core.js';
import { Conversation } from './detail.js';
import {
  h, ic, rond, btn, ligne, bulle, tenter, feuille, fermer, choisir, confirmer, aller, redige, icFichier, memoire, $,
} from './mobile-base.js';

const DEPOT_MAX = 20 * 1048576;
const JOINTS = /(?:^|\n\n)Fichiers joints :\n((?:- `[^`\n]+`(?:\n|$))+)$/;

const changee = (cible) => document.dispatchEvent(new CustomEvent('gb:saisie', { detail: cible }));
const brouillon = (cible) => store.drafts.get('msg:' + cible) || '';
const pieces = (cible) => store.drafts.get('pieces:' + cible) || [];

export function ajouterTexte(cible, texte) {
  const avant = brouillon(cible).trimEnd();
  store.drafts.set('msg:' + cible, (avant ? avant + ' ' : '') + texte);
  changee(cible);
}
export function ajouterPiece(cible, piece) {
  if (!pieces(cible).some((p) => p.chemin === piece.chemin)) store.drafts.set('pieces:' + cible, [...pieces(cible), piece]);
  changee(cible);
}
// Chemin que l'agent pourra lire, quel que soit le dossier où il travaille.
export async function citer(source, chemin) {
  if (source === 'poste') return '~/' + chemin;
  if (source === 'cerveau') return `${store.etat.cerveau.racine}/${chemin}`;
  const { liens } = await api('POST', '/liens', { refs: [chemin], base: '' });
  return liens[chemin]?.absolu || chemin;
}

// ---------- Fichiers du téléphone ----------
const envois = new Map(); // cible -> noms en cours d'envoi
export async function deposer(cible, fichier) {
  const nom = fichier.name || 'fichier';
  if (fichier.size > DEPOT_MAX) { bulle(`${nom} dépasse 20 Mo.`, true); return false; }
  const liste = envois.get(cible) || [];
  envois.set(cible, liste);
  liste.push(nom);
  changee(cible);
  const ok = await tenter(async () => {
    const r = await api('POST', '/depot' + q({ cible, nom }), fichier);
    ajouterPiece(cible, { nom: r.nom, chemin: r.chemin });
  });
  liste.splice(liste.indexOf(nom), 1);
  if (!ok && memoire.coupe) bulle(`${nom} n’est pas parti. À joindre de nouveau au retour de l’ordinateur.`, true);
  changee(cible);
  return ok;
}
function depuisTelephone(cible, reglages) {
  const champ = h('input', { type: 'file', hidden: true, ...reglages });
  champ.addEventListener('change', () => {
    for (const f of champ.files) deposer(cible, f);
    champ.remove();
  });
  champ.addEventListener('cancel', () => champ.remove());
  $('m').append(champ);
  champ.click();
  fermer();
}

// ---------- Dictée ----------
// Le résultat rejoint le brouillon, même si l'on a changé d'écran entre-temps.
const suivies = new Set();
export function suivreDictee(cible) {
  const id = store.drafts.get('dictee:' + cible);
  if (!id || suivies.has(id)) return;
  suivies.add(id);
  const finir = () => { suivies.delete(id); store.drafts.delete('dictee:' + cible); changee(cible); };
  const sonder = async () => {
    if (!memoire.coupe && !document.hidden) {
      try {
        const r = await api('GET', '/dictee' + q({ id }));
        if (r.etat === 'fait') {
          finir();
          if (r.texte?.trim()) ajouterTexte(cible, r.texte.trim()); else bulle('Aucune parole reconnue.', true);
          return;
        }
        if (r.etat === 'echec') { finir(); bulle(r.erreur || 'La transcription a échoué.', true); return; }
      } catch (e) {
        if (!e.muet) { finir(); bulle('Dictée perdue : ' + e.message, true); return; }
      }
    }
    setTimeout(sonder, 1500);
  };
  setTimeout(sonder, 600);
}
export function reprendreDictees() {
  for (const cle of [...store.drafts.keys()]) if (cle.startsWith('dictee:')) suivreDictee(cle.slice(7));
}
const peutDicter = () => Boolean(store.etat?.dictee && window.MediaRecorder && navigator.mediaDevices?.getUserMedia);

const nomsJoints = (liste) => liste.trim().split('\n').map((l) => l.slice(3, -1));

export class Discussion extends Conversation {
  // onSent : l'écran qui n'affiche pas le fil mène à la conversation une fois le message parti.
  constructor(cible, options) {
    super(cible, options);
    this.invite = options.invite;
    this.onSent = options.onSent;
    this.area.placeholder = this.invite || 'Écrire à l’agent';
    this.surMaj = (ev) => { if (ev.detail === cible) this.reprendre(); };
    document.addEventListener('gb:saisie', this.surMaj);
    this.reprendre();
  }

  // ----- Fil -----
  empty() {
    if (this.log.childElementCount) return;
    this.log.append(h('p', { class: 'vide empty' }, this.cible.startsWith('d:')
      ? 'Vous parlez au responsable de ce projet. Il voit ses tâches et les confie.'
      : 'Aucun échange sur cette tâche. Dites à l’agent par où commencer.'));
  }

  render(ev, afterCommand) {
    this.log.querySelector(':scope > .outils')?.remove();
    switch (ev.t) {
      case 'utilisateur': {
        if (ev.commande) return h('div', { class: 'commande' }, ev.texte);
        this.recus = (this.recus || 0) + 1;
        this.dernierMoi = ev.texte;
        const joints = JOINTS.exec(ev.texte);
        const texte = joints ? ev.texte.slice(0, joints.index).trim() : ev.texte;
        return h('div', { class: 'envoye' },
          joints && nomsJoints(joints[1]).map((c) => h('span', { class: 'piece' },
            ic(icFichier(c)), h('span', { 'data-ref': c }, c.split('/').pop()))),
          texte && h('div', { class: 'moi' }, texte),
          ev.en_attente && h('small', { class: 'waiting' }, 'Sera lu à la fin du travail en cours'));
      }
      case 'texte':
        this.dernierTexte = ev.texte;
        return redige(ev.texte, 'div', 'agent md');
      case 'outil': {
        const texte = String(ev.texte ?? '');
        const tete = texte.split('\n')[0] || 'Action';
        let trace = this.log.lastElementChild;
        const suite = trace?.classList.contains('trace');
        if (!suite) trace = h('details', { class: 'trace' }, h('summary', {}, ic('chev'), h('span')), h('ul'));
        const liste = trace.querySelector('ul');
        liste.append(h('li', {}, texte === tete && tete.length < 90 ? tete
          : h('details', {}, h('summary', {}, tete), h('pre', {}, texte))));
        const n = liste.childElementCount;
        trace.querySelector('summary span').textContent = n > 1 ? `${n} actions sur l’ordinateur` : 'Une action sur l’ordinateur';
        return suite ? null : trace;
      }
      case 'erreur':
        return h('div', { class: 'erreur' }, h('p', {}, ev.texte), ev.limite && h('p', {}, 'Limite d’usage atteinte.'),
          ev.interrompue && btn('Voir les tâches interrompues', () => aller('a-traiter')));
      case 'fin': {
        super.render(ev);
        const arret = /^arrêtée?\.?$/i.test(ev.texte || '');
        const touches = this.ended.filter((f) => f.protege && f.etat !== 'cree');
        const echec = !arret && ev.code !== undefined && ev.code !== null && ev.code !== 0;
        const mots = [ev.limite && 'Limite d’usage atteinte.', arret ? 'Travail arrêté à votre demande.'
          : ev.texte || (echec && `Travail terminé en échec (code ${ev.code}).`)].filter(Boolean).join(' ');
        if (!mots && !touches.length) return null;
        return h('div', { class: echec || ev.limite || touches.length ? 'erreur' : 'vide' }, mots && h('p', {}, mots),
          touches.length > 0 && [h('b', {}, touches.length > 1 ? 'Des fichiers protégés ont été touchés' : 'Un fichier protégé a été touché'),
            touches.map((f) => h('p', {}, f.chemin, f.etat === 'supprime' ? ' : supprimé' : ' : modifié'))]);
      }
      case 'brut':
        return super.render(ev);
      default:
        if (ev.attente_ressources) return h('p', { class: 'vide', role: 'status' }, 'En attente de ressources. ', ev.texte);
        return h('p', { class: ev.alerte ? 'erreur' : afterCommand ? 'vide resultat' : 'vide' }, ev.texte);
    }
  }

  setActive(active) {
    this.active = Boolean(active);
    this.running.hidden = !this.active;
    this.area.placeholder = this.active ? 'Ajouter une consigne' : this.invite || 'Écrire à l’agent';
    this.droite();
    this.log.querySelector(':scope > .outils')?.remove();
    if (!this.active && this.log.lastElementChild?.classList.contains('agent') && navigator.clipboard) {
      this.log.append(h('div', { class: 'outils' }, rond('copie', 'Copier la réponse', () => tenter(async () => {
        await navigator.clipboard.writeText(this.dernierTexte);
        bulle('Réponse copiée');
      }))));
    }
  }

  // Envoi coupé en route : si l'ordinateur l'avait reçu, le brouillon n'a plus lieu d'être.
  onLoad() {
    const doute = this.incertain;
    this.incertain = null;
    if (!doute || this.recus <= doute.recus || this.dernierMoi !== doute.message) return;
    this.vider();
    bulle('Le message était bien arrivé.');
  }

  connect() {
    this.recus = 0;
    super.connect();
  }

  // ----- Saisie -----
  buildComposer() {
    const cle = 'msg:' + this.cible;
    this.running.className = 'travail';
    this.running.replaceChildren(h('i', { class: 'tourne' }), h('span', { role: 'status' }, 'Au travail sur l’ordinateur'));
    this.stopButton = h('i');
    this.sendButton = h('i');
    this.queueNote = h('p');
    this.ghost = h('div');
    this.picker = h('div', { hidden: true });
    this.menu = h('div', { class: 'commandes', role: 'listbox', 'aria-label': 'Commandes', hidden: true });
    this.pill = h('button', { type: 'button', class: 'puce', onclick: () => this.choisirHarnais() });
    this.choix = h('div', { class: 'choix', hidden: true }, this.pill);
    this.joints = h('div', { class: 'pieces' });
    this.fin = h('div', { class: 'rang' });
    const area = h('textarea', {
      rows: 1, 'aria-label': 'Message', value: store.drafts.get(cle) || '', autocomplete: 'off',
      oninput: () => { store.drafts.set(cle, area.value); this.dismissed = null; this.ajuster(); this.suggest(); },
      onfocus: () => { this.choix.hidden = false; this.suggest(); },
      onblur: () => { this.menu.hidden = true; },
      onclick: () => this.suggest(true),
      onkeydown: (ev) => {
        const commande = area.value.startsWith('/') && !area.value.includes('\n');
        if (ev.isComposing || ev.key !== 'Enter' || !(ev.ctrlKey || ev.metaKey || (commande && !ev.shiftKey))) return;
        ev.preventDefault();
        const item = !this.menu.hidden && this.selected;
        if (commande && item && item.insert.trim() !== area.value.trim()) this.insert(item.insert);
        else this.envoyer();
      },
    });
    this.area = area;
    this.rang = h('div', { class: 'rang' }, rond('plus', 'Joindre', () => this.joindre()), area, this.fin);
    this.boite = h('div', { class: 'saisie' }, this.menu, this.joints, this.rang, this.choix);
    return this.boite;
  }

  insert(text) { super.insert(text); this.ajuster(); }

  ajuster() {
    this.area.style.height = '46px';
    this.area.style.height = Math.min(this.area.scrollHeight, 144) + 'px';
    this.droite();
  }

  droite() {
    const vide_ = !this.area.value.trim() && !pieces(this.cible).length;
    const arret = this.active && vide_ && !memoire.coupe;
    const nom = memoire.coupe ? 'Garder en brouillon' : this.active ? 'Envoyer ensuite' : 'Envoyer';
    const signature = [peutDicter() && !store.drafts.get('dictee:' + this.cible), arret, nom, vide_].join();
    if (signature === this.fin.dataset.sig) return; // le bouton touché n'est pas remplacé sous le doigt
    this.fin.dataset.sig = signature;
    this.fin.replaceChildren(...[
      peutDicter() && !store.drafts.get('dictee:' + this.cible) && rond('micro', 'Dicter', () => this.dicter()),
      arret ? rond('stop', 'Arrêter le travail', () => this.arreter(), 'envoi stop')
        : rond('envoi', nom, () => this.envoyer(), 'envoi' + (vide_ ? ' pale' : ''))].filter(Boolean));
  }

  // Le brouillon a changé ailleurs (dictée, pièce jointe) : la saisie suit, sans perdre le focus.
  reprendre() {
    const texte = brouillon(this.cible);
    if (this.area.value !== texte) this.area.value = texte;
    const encours = envois.get(this.cible) || [];
    this.joints.replaceChildren(
      ...pieces(this.cible).map((p) => h('span', { class: 'puce' }, ic(icFichier(p.nom)), h('span', {}, p.nom),
        h('button', { type: 'button', class: 'oter', 'aria-label': 'Retirer ' + p.nom, onclick: () => {
          store.drafts.set('pieces:' + this.cible, pieces(this.cible).filter((x) => x.chemin !== p.chemin));
          this.reprendre();
        } }, ic('croix')))),
      ...encours.map((nom) => h('span', { class: 'puce encours', role: 'status' }, h('i', { class: 'tourne' }), h('span', {}, 'Envoi de ' + nom))),
      ...(store.drafts.get('dictee:' + this.cible)
        ? [h('span', { class: 'puce encours', role: 'status' }, h('i', { class: 'tourne' }), h('span', {}, 'Transcription sur l’ordinateur'))] : []));
    if (this.area.value || pieces(this.cible).length) this.choix.hidden = false;
    this.ajuster();
  }

  vider() {
    store.drafts.delete('msg:' + this.cible);
    store.drafts.delete('pieces:' + this.cible);
    this.reprendre();
    this.suggest();
  }

  async envoyer() {
    const texte = this.area.value.trim();
    const joints = pieces(this.cible);
    if (this.parti) return;
    if (!texte && !joints.length) { this.area.focus(); return; }
    if (envois.get(this.cible)?.length) { bulle('Un fichier est encore en cours d’envoi.'); return; }
    if (memoire.coupe) { bulle('Gardé en brouillon. À envoyer au retour de l’ordinateur.'); return; }
    this.parti = true;
    const message = joints.length
      ? `${texte || 'Regarde ce fichier.'}\n\nFichiers joints :\n${joints.map((p) => '- `' + p.chemin + '`').join('\n')}` : texte;
    const recus = this.recus;
    await this.pending;
    try {
      await this.post(message);
      // Ce qui a été ajouté pendant l'envoi reste dans la saisie.
      if (this.area.value.trim() === texte) store.drafts.delete('msg:' + this.cible);
      store.drafts.delete('pieces:' + this.cible);
      this.reprendre();
      this.suggest();
      this.onSent?.();
    } catch (e) {
      if (!e.status) this.incertain = { message, recus };
      if (e.muet && !e.status) bulle('Gardé en brouillon. À envoyer au retour de l’ordinateur.');
      else if (!e.muet) bulle(e.message, true);
    } finally { this.parti = false; }
  }

  async command(texte) {
    this.pending = this.pending.then(() => tenter(() => this.post(texte)));
    return this.pending;
  }

  async arreter() {
    if (!await confirmer('Arrêter ce travail ?', 'L’agent s’interrompt. Ce qui est déjà écrit reste en place.', 'Arrêter', true)) return;
    await tenter(async () => {
      await api('POST', '/stop', { cible: this.cible, confirmer: true });
      bulle('Travail arrêté');
    });
  }

  joindre() {
    feuille([h('h2', {}, 'Joindre'),
      ligne('dossier', 'Un fichier de l’ordinateur', null, () => { memoire.joindre = this.cible; aller('fichiers'); }),
      ligne('photo', 'Une photo', 'Appareil photo', () => depuisTelephone(this.cible, { accept: 'image/*', capture: 'environment' }), null),
      ligne('joindre', 'Un fichier du téléphone', null, () => depuisTelephone(this.cible, { multiple: true }), null)]);
  }

  // ----- Harnais et modèle -----
  renderPill() {
    const id = this.effective();
    this.pill.hidden = !store.etat;
    this.pill.textContent = [profileLabel(id) || 'Harnais', this.models[id]].filter(Boolean).join(' · ');
    this.pill.setAttribute('aria-label', 'Harnais : ' + this.pill.textContent);
  }

  choisirHarnais() {
    const id = this.effective();
    const profils = store.etat?.profils || [];
    choisir('Qui répond ?', [...profils.map((p) => [p.id, p.libelle, [p.defaut && 'Par défaut',
      p.epuise_jusqua && 'épuisé jusqu’à ' + fmtTime(p.epuise_jusqua), !p.installe && 'non installé'].filter(Boolean).join(', '),
    'ecran', !p.installe]), ['', 'Changer de modèle', this.models[id] || 'Modèle par défaut', 'reglage']], id, async (v) => {
      if (!v) { this.choisirModele(id); return; }
      await this.command('/harnais ' + v);
    });
  }

  async choisirModele(id) {
    this.known.get(id) || await this.loadModels(id);
    const liste = [{ id: '', libelle: 'Modèle par défaut' }, ...(this.known.get(id) || [])];
    choisir('Quel modèle ?', liste.map((m) => [m.id, m.libelle, m.id && m.id !== m.libelle ? m.id : null, 'reglage']),
      this.models[id] || '', (v) => this.command('/model ' + (v || 'defaut')));
  }

  // ----- Dictée -----
  async dicter() {
    let flux;
    try { flux = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { bulle('Micro refusé. Autorisez-le dans les réglages du téléphone.', true); return; }
    if (this.dead) { flux.getTracks().forEach((t) => t.stop()); return; }
    const morceaux = [];
    const type = ['audio/webm;codecs=opus', 'audio/mp4'].find((t) => MediaRecorder.isTypeSupported(t));
    const rec = new MediaRecorder(flux, type ? { mimeType: type } : {});
    const debut = Date.now();
    const temps = h('span', { class: 'temps' }, '0:00');
    const top = setInterval(() => {
      const s = Math.floor((Date.now() - debut) / 1000);
      temps.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
    }, 500);
    let garder = false;
    rec.ondataavailable = (ev) => { if (ev.data.size) morceaux.push(ev.data); };
    rec.onstop = () => {
      clearInterval(top);
      flux.getTracks().forEach((t) => t.stop());
      delete document.documentElement.dataset.dictee;
      this.enregistreur = null;
      onde.replaceWith(this.rang);
      if (garder && morceaux.length) this.transcrire(new Blob(morceaux, { type: rec.mimeType || 'audio/webm' }));
    };
    const finir = (g) => { garder = g; if (rec.state !== 'inactive') rec.stop(); };
    const onde = h('div', { class: 'rang dictee' }, rond('croix', 'Annuler la dictée', () => finir(false)),
      h('div', { class: 'onde', role: 'status', 'aria-label': 'Enregistrement en cours' },
        Array.from({ length: 22 }, (_, i) => h('i', { style: `animation-delay:-${(i * 137) % 900}ms` }))),
      temps, rond('coche', 'Terminer la dictée', () => finir(true), 'envoi'));
    this.enregistreur = { finir };
    document.documentElement.dataset.dictee = '1';
    this.rang.replaceWith(onde);
    rec.start(1000);
  }

  async transcrire(son) {
    const { cible } = this;
    const partir = async () => {
      const { id } = await api('POST', '/dictee', son);
      store.drafts.set('dictee:' + cible, id);
      changee(cible);
      suivreDictee(cible);
    };
    try { await partir(); } catch (e) {
      // L'enregistrement n'est pas perdu tant que l'on n'y renonce pas.
      const encore = await confirmer('Dictée non transmise', e.message + ' L’enregistrement est encore là.', 'Réessayer');
      if (encore) this.transcrire(son);
    }
  }

  destroy() {
    this.enregistreur?.finir(true);
    document.removeEventListener('gb:saisie', this.surMaj);
    super.destroy();
  }
}
