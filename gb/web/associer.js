// Association : le code lu dans l'adresse, ou recopié, s'échange contre l'accès.
const $ = (id) => document.getElementById(id);
const bouton = document.querySelector('button');
let lu = '';

// Le fragment n'est envoyé dans aucune requête ; il quitte aussi l'adresse et l'historique.
function lireFragment() {
  try { lu = decodeURIComponent(location.hash.slice(1)).trim(); } catch { lu = ''; }
  if (/^\//.test(lu)) lu = '';               // adresse d'un écran de l'application, pas un code
  if (location.hash) history.replaceState(null, '', '/associer.html');
  $('saisie-code').hidden = Boolean(lu);
  $('lu').hidden = !lu;
}
function echec(texte) {
  $('erreur').textContent = texte;
  $('erreur').hidden = !texte;
}

document.querySelector('form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  echec('');
  const code = lu || $('code').value.trim();
  if (!lu && code.replace(/[\s-]/g, '').length !== 10) {
    echec('Le code compte dix lettres et chiffres.');
    $('code').focus();
    return;
  }
  bouton.disabled = true;
  bouton.textContent = 'Association…';
  try {
    const r = await fetch('/api/association', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-GB': '1' }, body: JSON.stringify({ code, nom: $('nom').value.trim() }),
    });
    const d = await r.json().catch(() => null);
    if (r.ok && d?.ok) { location.replace('/'); return; }
    // Un code refusé ne resservira pas : on revient à la saisie.
    lu = '';
    $('saisie-code').hidden = false;
    $('lu').hidden = true;
    const texte = d?.erreur || 'L’ordinateur ne répond pas. Vérifiez que Tailscale est activé ici et que l’ordinateur est allumé.';
    echec(texte.charAt(0).toUpperCase() + texte.slice(1).replace(/([^.!?])$/, '$1.'));
  } catch {
    echec('L’ordinateur ne répond pas. Vérifiez que Tailscale est activé ici et que l’ordinateur est allumé.');
  }
  bouton.disabled = false;
  bouton.textContent = 'Associer';
});
addEventListener('hashchange', lireFragment);
lireFragment();
