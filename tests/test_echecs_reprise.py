"""Reprise hebdomadaire lue par `echecs.heure_reprise` (INV-QUOTA-3) : jour, date, fuseau, formes réelles."""

import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from orchestrateur import echecs

VENDREDI = dt.datetime(2026, 12, 4, 10, 0)  # vendredi
SAMEDI_16H = dt.datetime(2026, 12, 5, 16, 0)


# --- date de reprise hebdomadaire ---------------------------------------------------------------
@pytest.mark.parametrize("motif, attendu", [
    ("resets Sat 4pm", SAMEDI_16H),
    ("limit reached, resets Saturday at 4:00 PM.", SAMEDI_16H),
    ("resets Dec 6, 4pm", dt.datetime(2026, 12, 6, 16, 0)),
    ("resets Dec 6 at 4pm", dt.datetime(2026, 12, 6, 16, 0)),
    ("resets December 6th at 4:30 pm", dt.datetime(2026, 12, 6, 16, 30)),
    ("resets Dec 3, 4pm", dt.datetime(2027, 12, 3, 16, 0)),  # date passée : l'an prochain
    ("resets Fri 9am", dt.datetime(2026, 12, 11, 9, 0)),  # l'heure du jour est passée : la semaine suivante
])
def test_reprise_hebdomadaire_lit_jour_ou_date(motif, attendu):
    assert echecs.heure_reprise(motif, VENDREDI) == attendu


def test_reprise_hebdomadaire_samedi_apres_16h_vise_le_samedi_suivant():
    assert echecs.heure_reprise("resets Sat 4pm", dt.datetime(2026, 12, 5, 17, 0)) == dt.datetime(2026, 12, 12, 16, 0)
    assert echecs.heure_reprise("resets Sat 4pm", dt.datetime(2026, 12, 5, 16, 0)) == dt.datetime(2026, 12, 12, 16, 0)


def test_reprise_hebdomadaire_veille_de_samedi_vise_le_lendemain():
    assert echecs.heure_reprise("resets Sat 4pm", dt.datetime(2026, 12, 4, 23, 59)) == SAMEDI_16H


def test_reprise_hebdomadaire_convertit_le_fuseau_connu_et_ignore_l_inconnu():
    attendu = dt.datetime(2026, 12, 5, 16, 0, tzinfo=ZoneInfo("Asia/Tokyo")).astimezone().replace(tzinfo=None)
    assert echecs.heure_reprise("resets Sat 4pm (Asia/Tokyo)", VENDREDI) == attendu
    assert echecs.heure_reprise("resets Sat 4pm (Mars/Olympus)", VENDREDI) == SAMEDI_16H


def test_reprise_heure_ambigue_reste_none_et_formes_existantes_inchangees():
    assert echecs.heure_reprise("resets 3", VENDREDI) is None
    assert echecs.heure_reprise("resets Sat 4", VENDREDI) is None
    assert echecs.heure_reprise("try again at 3:14 PM.", VENDREDI) == dt.datetime(2026, 12, 4, 15, 14)
    assert echecs.heure_reprise("resets 9am", VENDREDI) == dt.datetime(2026, 12, 5, 9, 0)
    assert echecs.heure_reprise("retry in 2 hours", VENDREDI) == dt.datetime(2026, 12, 4, 12, 0)
    assert echecs.heure_reprise("rate limited, retry in 20 minutes", VENDREDI) == dt.datetime(2026, 12, 4, 10, 20)


# --- formes réelles relevées dans les incidents ---------------------------------------------------
def test_formes_reelles_des_incidents_claude_antigravity_codex():
    claude = "You've hit your weekly limit · resets 4pm (Europe/Paris) · out of usage credits"
    assert echecs.est_quota(claude)
    attendu = dt.datetime(2026, 12, 4, 16, 0, tzinfo=ZoneInfo("Europe/Paris")).astimezone().replace(tzinfo=None)
    assert echecs.heure_reprise(claude, dt.datetime(2026, 12, 4, 10, 0)).time() == attendu.time()
    agy = "Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 3h9m45s."
    assert echecs.heure_reprise(agy, VENDREDI) == VENDREDI + dt.timedelta(hours=3, minutes=9, seconds=45)
    tiers = "Third-party quota reached. Please switch to Gemini models. Resets in 155h22m11s."
    assert echecs.heure_reprise(tiers, VENDREDI) == VENDREDI + dt.timedelta(hours=155, minutes=22, seconds=11)
    codex = "You've hit your usage limit. Upgrade to Pro to continue."
    assert echecs.est_quota(codex) and echecs.heure_reprise(codex, VENDREDI) is None
