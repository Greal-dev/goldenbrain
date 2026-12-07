"""Verrou de veille automatique (INV-VEILLE-1) : tenu si et seulement si au moins un tour est en cours.

Faux moteur et faux lanceur : aucun vrai verrou n'est jamais pris.
"""

import asyncio

from orchestrateur import veille


class FauxFils:
    def __init__(self):
        self.vivant = True
        self.ferme = False

        class _Stdin:
            def close(s):
                self.ferme = True
                self.vivant = False

        self.stdin = _Stdin()

    def poll(self):
        return None if self.vivant else 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.vivant = False


class FauxMoteur:
    def __init__(self):
        self.tours = {}
        self.ferme = False
        self.files = []

    def abonner(self):
        q = asyncio.Queue()
        self.files.append(q)
        return q

    def desabonner(self, q):
        self.files.remove(q)


def _veille(moteur, argv=("inhibe",)):
    lances = []

    def lanceur(a):
        f = FauxFils()
        lances.append(f)
        return f

    return veille.Veille(moteur, lanceur=lanceur, argv=list(argv)), lances


def test_verrou_suit_les_tours():
    m = FauxMoteur()
    v, lances = _veille(m)
    v.ajuster()
    assert not lances and not v.tenu
    m.tours = {"a": 1, "b": 1}
    v.ajuster()
    v.ajuster()
    assert len(lances) == 1 and v.tenu
    m.tours = {"b": 1}
    v.ajuster()
    assert v.tenu
    m.tours = {}
    v.ajuster()
    assert not v.tenu and lances[0].ferme


def test_debut_prend_avant_inscription_et_ferme_refuse():
    m = FauxMoteur()
    v, lances = _veille(m)
    v.ajuster(debut=True)
    assert v.tenu
    v.relacher()
    m.ferme = True
    v.ajuster(debut=True)
    assert not v.tenu and len(lances) == 1


def test_fils_mort_remplace():
    m = FauxMoteur()
    m.tours = {"a": 1}
    v, lances = _veille(m)
    v.ajuster()
    lances[0].vivant = False
    v.ajuster()
    assert len(lances) == 2 and v.tenu


def test_sans_commande_rien():
    m = FauxMoteur()
    v, lances = _veille(m, argv=())
    v.demarrer()
    assert not m.files and not lances
    v.fermer()


def test_ecoute_des_evenements_et_fermeture():
    async def scenario():
        m = FauxMoteur()
        v, lances = _veille(m)
        v.demarrer()
        q = m.files[0]
        await q.put({"type": "tour_debut"})
        await asyncio.sleep(0.01)
        assert v.tenu
        await q.put({"type": "autre"})
        await asyncio.sleep(0.01)
        assert v.tenu
        await q.put({"type": "tour_fin"})
        await asyncio.sleep(0.01)
        assert not v.tenu
        m.tours = {"a": 1}
        await q.put({"type": "tour_debut"})
        await asyncio.sleep(0.01)
        v.fermer()
        await asyncio.sleep(0)
        assert not v.tenu and not m.files and len(lances) == 2

    asyncio.run(scenario())
