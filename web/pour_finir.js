// Rôle : section « Pour finir » du volet Manager — au plus 3 tâches proches de la fin, chacune avec son pas (INV-FINIR-1).
// Frontières : le choix des lignes est fait par le serveur (pour_finir.py) ; ici, affichage et « Pas maintenant » seulement.
// Le bouton n'écrit que le silence côté serveur : aucun statut ne change. INV-WEB-1 : tout texte passe par h().
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';

export async function dessinerPourFinir(zone) {
  if (!zone) return;
  let lignes = [];
  try { lignes = (await api('/manager/supervision/pour-finir')).lignes || []; } catch (e) { erreur(e.message); }
  zone.hidden = !lignes.length;
  remplacer(zone, lignes.length ? h('b', { class: 'mgr-finir-titre' }, t('pour_finir.titre')) : null, ...lignes.map(ligne));
}

function ligne(l) {
  const pas = h('span', { class: 'mgr-finir-pas' }, t(`pour_finir.pas_${l.classe}`, { but: l.but || '' }), l.jours ? ` · ${t('pour_finir.jours', { n: l.jours })}` : '');
  const bouton = h('button', { type: 'button', class: 'btn petit', onclick: () => pasMaintenant(l.tache, bouton) }, t('pour_finir.pas_maintenant'));
  return h('div', { class: 'mgr-finir-ligne', 'data-classe': l.classe },
    h('a', { class: 'lien-tache', href: `#t=${encodeURIComponent(l.tache)}` }, l.titre), pas, bouton);
}

async function pasMaintenant(tache, bouton) {
  bouton.disabled = true;
  try { await post(`/manager/supervision/pour-finir/${encodeURIComponent(tache)}/pas-maintenant`); bouton.closest('.mgr-finir-ligne')?.remove(); }
  catch (e) { erreur(e.message); bouton.disabled = false; }
}
