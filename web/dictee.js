// Rôle : bouton micro de la dictée vocale (INV-DICTEE-1) : celui de la barre d'envoi d'une tâche (`boutonDictee`) et le
// micro flottant de toute autre zone de texte libre, posé DANS le champ qui a le focus (délégation `focusin`, un seul bouton).
// Frontières : deux voies, chargées au premier clic seulement (INV-REACTIVITE-1) : transcription locale (`dictee-locale.js`,
// si `[dictee] commande` est réglée) sinon reconnaissance du navigateur (`dictee-ecoute.js`) ; sans l'une ni l'autre, pas de
// bouton. N'envoie jamais rien : le texte s'insère au curseur par un événement `input`.
import { h } from './dom.js';
import { t } from './langues.js';
import { api } from './api.js';
import { erreur } from './store.js';

// `cible()` : le champ où écrire au moment du clic ; une voie par champ (elle garde sa plage d'insertion).
function micro(cible, attrs) {
  const reco = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  const capte = !!navigator.mediaDevices?.getUserMedia;
  if (!reco && !capte) return null;
  const voies = new WeakMap();
  const b = h('button', { class: 'btn petit', type: 'button', 'aria-pressed': 'false', ...attrs }, '🎤');
  b.classList.add('dictee');
  const etat = (e) => { b.classList.toggle('ecoute', e === 'ecoute'); b.classList.toggle('attente', e === 'attente'); b.disabled = e === 'attente'; b.setAttribute('aria-pressed', String(e === 'ecoute')); };
  const dire = (cle, brut = false) => erreur(brut ? cle : t(cle));
  async function choisir(ta) {
    const { locale } = await api('/dictee').catch(() => ({ locale: false })); // INV-DICTEE-1 : la voie locale prime quand elle est réglée
    if (locale && capte) return (await import('./dictee-locale.js')).enregistreur(ta, etat, dire);
    if (reco) return (await import('./dictee-ecoute.js')).ecouteur(ta, etat, dire);
    return null;
  }
  b.addEventListener('click', async () => {
    const ta = cible();
    if (!ta) return;
    let voie = voies.get(ta);
    try { if (!voie) { voie = await choisir(ta); voies.set(ta, voie); } } catch { return dire('dictee.erreur'); }
    if (!voie) { b.hidden = true; return dire('dictee.indisponible'); }
    voie.basculer();
  });
  return b;
}

export const boutonDictee = (ta) => micro(() => ta, { 'data-id': 'dictee', 'aria-label': t('dictee.titre'), title: t('dictee.titre') });

// --- Micro partout : toute zone de texte libre (INV-DICTEE-1) ---
// Exclus : réglages (commandes, jetons), champs structurés (motif), lecture seule, et la barre d'envoi qui a déjà le sien.
const EXCLUS = '.reglages, [data-dictee="non"]';
export function dictable(el) {
  const texte = el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && el.type === 'text');
  return texte && !el.readOnly && !el.disabled && !el.pattern && !el.closest(EXCLUS)
    && !el.parentElement?.querySelector(':scope > [data-id="dictee"]');
}

let champ = null, flottant = null;
const occupe = () => !!flottant && (flottant.disabled || flottant.getAttribute('aria-pressed') === 'true');

function placer() {
  if (!champ || !flottant || flottant.hidden) return;
  const r = champ.getBoundingClientRect(), l = flottant.offsetWidth, ht = flottant.offsetHeight;
  if (!r.width) { flottant.hidden = true; return; }
  // Superposé à droite, dans le champ : il n'ajoute aucune hauteur (la modale « Nouvelle tâche » tient en 1366×768).
  const haut = champ instanceof HTMLTextAreaElement ? r.top + 3 : r.top + (r.height - ht) / 2;
  flottant.style.left = `${r.right - l - 3}px`;
  flottant.style.top = `${haut}px`;
}

function montrer(el) {
  flottant ??= micro(() => champ, { 'data-id': 'dictee-champ', 'aria-label': t('dictee.titre_champ'), title: t('dictee.titre_champ'), tabindex: '-1' });
  if (!flottant) return;
  flottant.classList.add('dictee-flottant');
  // Un clic sur le micro ne retire pas le focus au champ (sa position de curseur est celle de l'insertion).
  flottant.onmousedown = (e) => e.preventDefault();
  champ = el;
  const hote = el.closest('dialog') || document.body; // une modale est en couche supérieure : le micro doit y vivre
  if (flottant.parentNode !== hote) hote.append(flottant);
  flottant.hidden = false;
  placer();
}

const cacher = () => { if (flottant && !occupe()) flottant.hidden = true; };

/** Champ qui reçoit le focus : micro posé s'il est dictable. Appelée aussi au chargement paresseux, pour le champ déjà focalisé. */
export function surFocus(cible) {
  if (occupe() || cible === flottant) return;
  if (dictable(cible)) montrer(cible); else cacher();
}
document.addEventListener('focusin', (e) => surFocus(e.target));
document.addEventListener('focusout', (e) => {
  if (e.target === champ) setTimeout(() => { if (document.activeElement !== champ) cacher(); }, 0);
});
window.addEventListener('scroll', placer, true);
window.addEventListener('resize', placer);
document.addEventListener('input', (e) => { if (e.target === champ) placer(); });
