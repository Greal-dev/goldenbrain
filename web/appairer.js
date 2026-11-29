// Rôle : page d'appairage d'un téléphone : ouverte par le code QR de Réglages → Appareils, ou, loin du poste,
// par le lien que `/appairer` rend sur Telegram (demande d'accès autorisée d'un bouton, INV-APPAIRAGE-2).
// INV-DISTANT-5 : le code voyage dans le fragment (location.hash), jamais envoyé dans l'adresse ni écrit dans un journal HTTP ;
// il est échangé une fois contre le cookie de l'appareil (HttpOnly, posé par le serveur), puis effacé de l'adresse.
// INV-APPAIRAGE-2 : sans code, la page demande l'accès ; le secret rendu ne quitte pas la mémoire de la page,
// qui l'échange dès l'autorisation (202 tant qu'elle attend).
// Frontières : POST /api/appareils/echange et /demande seulement (et la langue, INV-LANGUE-1) ; page autonome.
import { t, traduireDom } from './langues.js';

traduireDom();
document.title = t('appairer.titre');
const message = document.getElementById('message');
const code = decodeURIComponent(location.hash.slice(1));
history.replaceState(null, '', location.pathname);
const ATTENTE_MS = 2000;

function bouton(texte, action) {
  const b = Object.assign(document.createElement('button'), { type: 'button', className: 'btn', textContent: texte });
  b.style.cssText = 'display:block;margin-top:12px;min-height:48px';
  b.addEventListener('click', action);
  return b;
}

// Échec : le code reste en mémoire de la page (jamais dans l'adresse), « Réessayer » rejoue l'échange sans re-scanner.
function echec(texte, rejouable) {
  message.textContent = texte;
  if (rejouable) message.append(bouton(t('appairer.reessayer'), echanger));
  // un code refusé est périmé ou déjà utilisé : seul un nouveau code sur le poste aide
}

const envoyer = (chemin, corps) => fetch(chemin, { method: 'POST',
  headers: { 'X-Orchestrateur': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(corps) });

async function echanger() {
  message.textContent = t('appairer.appairage_de_cet_appareil');
  try {
    const r = await envoyer('/api/appareils/echange', { code });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { echec(t('appairer.refuse', { motif: d.detail || r.status })); return; }
    message.textContent = t('appairer.ok', { nom: d.nom });
    location.replace('/');
  } catch { echec(t('appairer.injoignable'), true); }
}

// Sans code : un nom, « Demander l'accès » ; la demande part sur Telegram, la page attend l'autorisation.
function formulaire(avant = '') {
  message.textContent = avant || t('appairer.sans_code');
  const champ = Object.assign(document.createElement('input'), { type: 'text', maxLength: 40, autocomplete: 'off' });
  champ.setAttribute('aria-label', t('appairer.nom_appareil'));
  champ.placeholder = t('appairer.nom_appareil');
  champ.style.cssText = 'display:block;width:100%;margin-top:12px;min-height:44px';
  message.append(champ, bouton(t('appairer.demander'), () => demander(champ.value)));
}

async function demander(nom) {
  message.textContent = t('appairer.demande_en_cours');
  let d;
  try {
    const r = await envoyer('/api/appareils/demande', { nom });
    d = await r.json().catch(() => ({}));
    if (!r.ok) { formulaire(t('appairer.demande_impossible', { motif: d.detail || r.status })); return; }
  } catch { formulaire(t('appairer.injoignable')); return; }
  message.textContent = t('appairer.demande_envoyee', { ip: d.ip });
  const fin = Date.now() + d.valide_s * 1000;
  while (Date.now() < fin) {
    await new Promise((ok) => setTimeout(ok, ATTENTE_MS));
    let r, e;
    try {
      r = await envoyer('/api/appareils/echange', { code: d.secret });
      e = await r.json().catch(() => ({}));
    } catch { continue; }   // réseau coupé un instant : on réessaie jusqu'à l'échéance
    if (r.status === 202 || r.status === 429 || r.status >= 500) continue;  // attente, verrou ou serveur passager
    if (r.ok) { message.textContent = t('appairer.ok', { nom: e.nom }); location.replace('/'); return; }
    formulaire(t('appairer.demande_impossible', { motif: e.detail || r.status })); return;
  }
  formulaire(t('appairer.demande_expiree'));
}

if (code) echanger(); else formulaire();
