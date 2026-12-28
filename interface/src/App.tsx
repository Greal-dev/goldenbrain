import { Suspense, lazy, useLayoutEffect } from 'react'
import { coque } from './socle'

const CODE = { volets: () => import('./Volets'), atelier: () => import('./Atelier') }
const COQUES = { volets: lazy(CODE.volets), atelier: lazy(CODE.atelier) }
/** Charge l'interface choisie sans attendre l'état. */
export const precharger = () => { CODE[coque.lire()]() }
export default function App() {
  const c = coque.use(), Vue = COQUES[c]
  useLayoutEffect(() => { document.documentElement.dataset.coque = c }, [c])
  return <Suspense><Vue key={c} /></Suspense>
}
