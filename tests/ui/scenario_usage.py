"""Journal d'usage : un clic part en événement quand le réglage est « gestes », rien ne part quand il est « desactive ».

Le réglage (`/api/usage/reglage`) est imposé par `page.route` ; l'envoi est intercepté, le journal du serveur de test
n'est jamais touché. La fermeture de la page (`pagehide`) vide le tampon sans attendre la minuterie de 15 s.
"""


def _reglage(page, mode):
    page.route("**/api/usage/reglage", lambda route: route.fulfill(json={"mode": mode})
               if route.request.method == "GET" else route.fallback())


def _envois(page):
    envois = []
    page.route("**/api/usage/evenements", lambda route: (envois.append(route.request.post_data_json), route.fulfill(json={"consignes": 1})))
    return envois


def test_un_clic_part_en_geste_au_mode_gestes(page):
    _reglage(page, "gestes")
    envois = _envois(page)
    # Le mode est lu de façon asynchrone (initUsage) : attendre sa réponse avant le clic, sinon le clic est jeté.
    with page.expect_response("**/api/usage/reglage"):
        page.goto(page.url_serveur + "/")
    page.locator("button").first.wait_for()
    page.locator("button").first.click()
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(300)
    gestes = [e["geste"] for lot in envois for e in lot["events"]]
    assert any(g.startswith("clic") for g in gestes), gestes
    assert not page.erreurs, page.erreurs


def test_rien_ne_part_quand_desactive(page):
    _reglage(page, "desactive")
    envois = _envois(page)
    page.goto(page.url_serveur + "/")
    page.locator("button").first.wait_for()
    page.locator("button").first.click()
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(300)
    assert envois == []
    assert not page.erreurs, page.erreurs
