// Rôle : commandes `/` de la barre de message d'une tâche (INV-COMMANDES-1) : menu au clavier par sections (GoldenBrain, puis le harnais
//        de la tâche, INV-COMMANDES-2), appel du serveur, confirmation.
// Frontières : les tables vivent côté serveur (`/commandes?tache=`) ; une commande GoldenBrain n'envoie rien à l'IA ; une commande du
//        harnais n'est pas interceptée (envoi ordinaire) ; vide le composeur (via `apres`) seulement si la commande GoldenBrain a réussi.
import { h } from './dom.js';
import { api, post } from './api.js';
import { t } from './langues.js';
import { ouvrir, erreur } from './store.js';

const CMD = /^\/([\w-]+)(?:\s+([\s\S]*))?$/; // « /nom texte » ; « //texte » et « /chemin/x » n'en sont pas
const NOM = /^\/([\w-]*)$/; // nom en cours de frappe

export function commandes(ta, source, apres) {
  let liste = null, choix = 0, ouvertes = [];
  const menu = h('div', { class: 'cmd-menu', role: 'menu', hidden: true, 'aria-label': t('commandes.menu_label') });
  const conf = h('div', { class: 'note cmd-confirmation', role: 'status', hidden: true });
  const charger = () => (liste ??= api(`/commandes?tache=${encodeURIComponent(source())}`).catch(() => { liste = null; return []; }));
  const fermer = () => { menu.hidden = true; ouvertes = []; };
  const dessiner = () => {
    menu.replaceChildren(...ouvertes.flatMap((c, i) => [
      ...(c.groupe !== ouvertes[i - 1]?.groupe ? [h('div', { class: 'cmd-section', 'data-groupe': c.groupe }, c.section)] : []),
      h('button', { class: `cmd-item${i === choix ? ' actif' : ''}`, type: 'button', role: 'menuitem', 'data-nom': c.nom, title: c.description,
        onmousedown: (e) => { e.preventDefault(); choisir(i); } }, h('b', null, `/${c.nom}`), c.argument ? h('span', { class: 'cmd-arg' }, ` ${c.argument}`) : '', ' ', h('span', { class: 'note' }, c.description))]));
    menu.hidden = !ouvertes.length;
    menu.querySelector('.actif')?.scrollIntoView({ block: 'nearest' });
  };
  function choisir(i) {
    ta.value = `/${ouvertes[i].nom} `;
    fermer();
    ta.dispatchEvent(new Event('input')); // le brouillon suit la saisie complétée
    ta.focus();
  }
  async function majMenu() {
    conf.hidden = true;
    if (!NOM.test(ta.value)) return fermer();
    const toutes = await charger();
    const m = NOM.exec(ta.value); // la saisie a pu changer pendant l'attente
    if (!m) return fermer();
    ouvertes = toutes.filter((c) => c.nom.startsWith(m[1]));
    choix = Math.min(choix, Math.max(0, ouvertes.length - 1));
    dessiner();
  }
  ta.addEventListener('input', majMenu);
  ta.addEventListener('keydown', (e) => {
    if (menu.hidden || e.ctrlKey || e.metaKey) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { choix = (choix + (e.key === 'ArrowDown' ? 1 : ouvertes.length - 1)) % ouvertes.length; dessiner(); }
    else if (e.key === 'Enter' || e.key === 'Tab') choisir(choix);
    else if (e.key === 'Escape') fermer();
    else return;
    e.preventDefault();
  });
  async function lancer(texte) { // vrai si le texte était une commande (réussie ou non) : l'envoi ordinaire n'a pas lieu
    const m = CMD.exec(texte);
    if (!m) return false;
    const c = (await charger()).find((x) => x.nom === m[1]);
    if ((c && c.groupe !== 'goldenbrain') || m[1] === 'remote-control') { fermer(); return false; } // INV-COMMANDES-2 : part tel quel, comme un message ; /remote-control : intercepté par le serveur (INV-REMOTE-1)
    conf.hidden = true;
    try {
      const rep = await post(`/commandes/${encodeURIComponent(m[1])}`, { source: source(), texte: m[2] ?? '' });
      apres(); fermer();
      conf.replaceChildren(c?.confirmation ?? '', ' ', h('button', { class: 'btn petit', type: 'button', 'data-id': 'cmd-ouvrir', title: rep.titre, onclick: () => ouvrir(rep.tache) }, t('commandes.ouvrir')));
      conf.hidden = false;
    } catch (e) { erreur(e.message); }
    return true;
  }
  return { el: h('div', { class: 'cmd-zone' }, menu, conf), lancer };
}
