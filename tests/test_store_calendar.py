"""
test_store_calendar.py — I tornei di un negozio fuori dal nostro sito: il calendario
da collegare e il riquadro da incollare. Negozi e tornei sono inventati.
"""
from datetime import timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.models import Organization, Tournament, TournamentStatus
from tests.test_tournament_day import _tournament, _user


@pytest.fixture
def shop(client):
    org = _user(client, "calendario-org", role="organizer")
    opened = client.post("/api/organizations/mine", headers=org, json={"name": "Bottega Prova"})
    return org, f"/api/organizations/{opened.json()['slug']}"


def _other_shop(client):
    other = _user(client, "calendario-altro", role="organizer")
    client.post("/api/organizations/mine", headers=other, json={"name": "Altro Negozio"})
    _tournament(client, other, name="Torneo di un altro")


def test_the_calendar_has_only_the_public_tournaments_of_that_store(client, shop, db_session):
    org, base = shop
    _other_shop(client)
    day = local_today()
    tid = _tournament(client, org, name="Serata del venerdì", starts_on="2027-07-10", entry_fee_cents=500)
    _tournament(client, org, name="Ancora una bozza", status="draft")
    for name, state, ago in (("Finito ieri", TournamentStatus.COMPLETED, 1), ("Annullato", TournamentStatus.CANCELLED, 0),
                             ("Di un anno fa", TournamentStatus.COMPLETED, 365)):
        old = db_session.get(Tournament, _tournament(client, org, name=name))
        old.status, old.starts_on = state, day - timedelta(days=ago)
    db_session.commit()

    answer = client.get(f"{base}/calendar.ics")
    text = answer.text.replace("\r\n ", "")
    assert answer.status_code == 200 and answer.headers["content-type"].startswith("text/calendar")
    assert "X-WR-CALNAME:Bottega Prova" in text
    assert "Serata del venerdì" in text and "Finito ieri" in text
    for hidden in ("Torneo di un altro", "Ancora una bozza", "Annullato", "Di un anno fa"):
        assert hidden not in text
    # Chi lo legge nel telefono deve poterci arrivare: Google mostra solo la descrizione.
    ref = db_session.get(Tournament, tid).ref
    assert f"URL:http://testserver/event.html?id={ref}" in text
    assert f"\\nhttp://testserver/event.html?id={ref}" in text


def test_the_widget_shows_what_is_coming_and_nothing_else(client, shop, db_session):
    org, base = shop
    _other_shop(client)
    _tournament(client, org, name="Coppa <b>&\"Draft\"", entry_fee_cents=1250)
    _tournament(client, org, name="Ancora una bozza", status="draft")
    past = db_session.get(Tournament, _tournament(client, org, name="Mai chiuso"))
    past.starts_on = local_today() - timedelta(days=1)
    db_session.commit()

    page = client.get(f"{base}/widget.html").text
    assert "Coppa &lt;b&gt;&amp;&quot;Draft&quot;" in page and "<b>&" not in page
    assert "20:30" in page and "12,50 €" in page
    for hidden in ("Torneo di un altro", "Ancora una bozza", "Mai chiuso", "@example.com"):
        assert hidden not in page
    assert "<script" not in page
    assert page.count("<a ") == page.count('target="_blank" rel="noopener"')   # mai dentro il riquadro


def test_an_empty_widget_says_so_in_the_readers_language(client, shop):
    _, base = shop
    assert "Nessun torneo in programma." in client.get(f"{base}/widget.html").text
    german = client.get(f"{base}/widget.html", headers={"Accept-Language": "de-AT,de;q=0.9,en;q=0.5"})
    assert '<html lang="de">' in german.text and "Nessun torneo" not in german.text
    assert '<html lang="it">' in client.get(f"{base}/widget.html", headers={"Accept-Language": "ja"}).text


def test_only_the_widget_can_be_framed(client, shop):
    _, base = shop
    widget = client.get(f"{base}/widget.html").headers
    assert "frame-ancestors *" in widget["content-security-policy"]
    assert "default-src 'none'" in widget["content-security-policy"] and "x-frame-options" not in widget
    for path in ("/health", f"{base}/calendar.ics", f"{base}/profile", "/api/organizations/non-esiste/widget.html"):
        closed = client.get(path).headers
        assert "frame-ancestors 'none'" in closed["content-security-policy"] and closed["x-frame-options"] == "DENY"
    assert client.get("/docs").headers["x-frame-options"] == "DENY"


def test_a_closed_store_has_neither(client, shop, db_session):
    _, base = shop
    store = db_session.query(Organization).filter_by(name="Bottega Prova").one()
    store.closed_at = store.created_at
    db_session.commit()
    assert client.get(f"{base}/calendar.ics").status_code == 404
    assert client.get(f"{base}/widget.html").status_code == 404
