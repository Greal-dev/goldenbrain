// Paramètres du bureau : téléphones associés, code d'association, révocation.
import { h, api, attempt, toast, fmtDay } from './core.js';

let minuteur;
let annonce; // dernière association connue

export async function appareils(zone) {
  clearInterval(minuteur);
  let d;
  try { d = await api('GET', '/appareils'); } catch (e) {
    zone.replaceChildren(h('h2', {}, 'Appareils'), h('p', { class: 'hint' }, e.message));
    return;
  }
  annonce = d.annonce?.quand;
  const revoquer = (corps, demande) => {
    if (confirm(demande)) attempt(zone, async () => { await api('POST', '/appareils/revoquer', corps); await appareils(zone); });
  };
  const ajout = h('div', { class: 'ajout' });
  zone.replaceChildren(...[
    h('h2', {}, 'Appareils'),
    !d.actif && h('p', { class: 'state' }, 'Accès distant fermé : aucun téléphone ne peut joindre ce poste. Il s’ouvre dans le fichier de configuration, section [distant].'),
    d.appareils.length > 0 && h('ul', { class: 'appareils' }, d.appareils.map((a) => h('li', {},
      h('div', { class: 'row-main' }, h('strong', {}, a.nom), h('small', {}, `Associé ${fmtDay(a.cree)} · vu ${fmtDay(a.vu)}`)),
      h('button', { class: 'btn small ghost danger', 'aria-label': 'Révoquer ' + a.nom,
        onclick: () => revoquer({ nom: a.nom }, `Révoquer « ${a.nom} » ? Son accès est coupé aussitôt.`) }, 'Révoquer')))),
    d.actif && !d.appareils.length && h('p', { class: 'state' }, 'Aucun téléphone associé.'),
    ajout,
    h('div', { class: 'actions' },
      d.actif && h('button', { class: 'btn small primary', onclick: (ev) => { ev.target.hidden = true; demander(zone, ajout); } }, 'Ajouter un téléphone'),
      d.appareils.length > 1 && h('button', { class: 'btn small ghost danger',
        onclick: () => revoquer({ tous: true }, 'Révoquer tous les téléphones ? Leur accès est coupé aussitôt.') }, 'Tout révoquer')),
  ].filter(Boolean));
}

function demander(zone, ajout) {
  const nom = h('input', { type: 'text', maxlength: 40, placeholder: 'Téléphone', autocomplete: 'off' });
  ajout.replaceChildren(h('form', { onsubmit: (ev) => { ev.preventDefault(); montrer(zone, ajout, nom.value.trim()); } },
    h('label', { class: 'field' }, h('span', {}, 'Nom du téléphone'), nom),
    h('div', { class: 'actions' }, h('button', { class: 'btn small primary', type: 'submit' }, 'Afficher le code'),
      h('button', { class: 'btn small ghost', type: 'button', onclick: () => appareils(zone) }, 'Annuler'))));
  nom.focus();
}

function montrer(zone, ajout, nom) {
  return attempt(zone, async () => {
    const c = await api('POST', '/appareils', { nom });
    const fin = Date.now() + c.expire_s * 1000;
    const reste = h('p', { class: 'hint', role: 'timer' });
    // Le dessin du serveur passe par une image : aucun balisage reçu n'entre dans la page.
    ajout.replaceChildren(h('div', { class: 'code-qr' },
      h('img', { src: 'data:image/svg+xml,' + encodeURIComponent(c.qr), alt: 'Code QR d’association' }),
      h('p', {}, 'Scannez ce code avec l’appareil photo du téléphone, Tailscale activé.'),
      h('p', {}, 'Ou ouvrez ', h('b', {}, new URL(c.adresse).host), ' sur le téléphone et recopiez :'),
      h('code', { class: 'code-court' }, c.code), reste,
      h('button', { class: 'btn small ghost', onclick: () => appareils(zone) }, 'Fermer')));
    const avant = annonce;
    let tic = 0;
    const suivre = async () => {
      if (!zone.isConnected) { clearInterval(minuteur); return; }
      const s = Math.max(0, Math.round((fin - Date.now()) / 1000));
      reste.textContent = `Valable encore ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}, une seule fois.`;
      if (!s) {
        clearInterval(minuteur);
        ajout.replaceChildren(h('p', { class: 'state' }, 'Le code a expiré.'),
          h('button', { class: 'btn small primary', onclick: () => montrer(zone, ajout, nom) }, 'Afficher un nouveau code'));
        return;
      }
      if (tic++ % 2) return;
      const d = await api('GET', '/appareils').catch(() => null);
      if (d?.annonce && d.annonce.quand !== avant && zone.isConnected && ajout.isConnected) {
        clearInterval(minuteur);
        toast(`« ${d.annonce.nom} » est associé à ce poste`);
        appareils(zone);
      }
    };
    clearInterval(minuteur);
    minuteur = setInterval(suivre, 1000);
    suivre();
  });
}

// Une association s'annonce aussi quand les paramètres sont fermés.
export async function annoncerAppareils(actif) {
  if (!actif || document.querySelector('.set-devices')) return;
  const d = await api('GET', '/appareils').catch(() => null);
  if (!d) return;
  const quand = d.annonce?.quand;
  if (annonce !== undefined && quand && quand !== annonce) toast(`« ${d.annonce.nom} » est associé à ce poste`);
  annonce = quand || null;
}
