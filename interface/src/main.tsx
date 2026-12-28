import { createRoot } from 'react-dom/client'
import { watchLinks } from '../../gb/web/links.js'
import { TOUTES, ceder, relire, reprendre } from './donnees'
import App, { precharger } from './App'
import { coque } from './socle'
import './style.css'

// Écran étroit : l'interface du téléphone prend la main, avec la même adresse.
const etroit = matchMedia('(max-width: 927px)'), controler = () => { if (etroit.matches) ceder() }
reprendre()
controler()
etroit.addEventListener('change', controler)
document.documentElement.dataset.coque = coque.lire()
precharger()
if (coque.lire() !== 'volets') relire(TOUTES)
relire('/arbre') // en même temps que l'état, sans attendre l'affichage
relire('/etat').then(() => { createRoot(document.getElementById('racine')!).render(<App />); watchLinks() })
