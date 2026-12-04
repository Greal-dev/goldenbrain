// Rôle : bouton micro de la barre d'envoi d'une tâche (INV-DICTEE-1) ; seul ce bouton est créé d'emblée.
// Frontières : deux voies, chargées au premier clic seulement (INV-REACTIVITE-1) : transcription locale (`dictee-locale.js`,
// si `[dictee] commande` est réglée) sinon reconnaissance du navigateur (`dictee-ecoute.js`) ; sans l'une ni l'autre, pas de
// bouton. N'envoie jamais le message.
import { h } from './dom.js';
import { t } from './langues.js';
import { api } from './api.js';
import { erreur } from './store.js';

export function boutonDictee(ta) {
  const reco = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  const micro = !!navigator.mediaDevices?.getUserMedia;
  if (!reco && !micro) return null;
  let voie = null;
  const b = h('button', { class: 'btn petit', type: 'button', 'data-id': 'dictee', 'aria-pressed': 'false',
    'aria-label': t('dictee.titre'), title: t('dictee.titre') }, '🎤');
  b.classList.add('dictee');
  const etat = (e) => { b.classList.toggle('ecoute', e === 'ecoute'); b.classList.toggle('attente', e === 'attente'); b.disabled = e === 'attente'; b.setAttribute('aria-pressed', String(e === 'ecoute')); };
  const dire = (cle, brut = false) => erreur(brut ? cle : t(cle));
  async function choisir() {
    const { locale } = await api('/dictee').catch(() => ({ locale: false })); // INV-DICTEE-1 : la voie locale prime quand elle est réglée
    if (locale && micro) return (await import('./dictee-locale.js')).enregistreur(ta, etat, dire);
    if (reco) return (await import('./dictee-ecoute.js')).ecouteur(ta, etat, dire);
    return null;
  }
  b.addEventListener('click', async () => {
    try { voie ??= await choisir(); } catch { return dire('dictee.erreur'); }
    if (!voie) { b.hidden = true; return dire('dictee.indisponible'); }
    voie.basculer();
  });
  return b;
}
