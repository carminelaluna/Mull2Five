"""
test_scripts.py — I comandi di m2f.ps1 si leggono e sono tutti nella guida.

Windows PowerShell legge un file senza BOM con la codifica di Windows: gli accenti
diventano simboli, e una virgoletta rotta ferma lo script. bash non parte con gli a
capo di Windows.
"""
import importlib.util
import re
from pathlib import Path

from sqlalchemy import JSON, String, Text

from backend.app.models import Base

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = ROOT / "scripts" / "comandi"


def test_ogni_comando_e_nella_guida():
    guide = (ROOT / "docs" / "script.md").read_text(encoding="utf-8")
    names = {path.stem for path in COMMANDS.glob("*.ps1")} - {"comune"}
    assert len(names) > 10
    assert [name for name in sorted(names) if f"`.\\m2f {name}" not in guide] == []


def test_ogni_comando_e_nel_menu():
    menu = (COMMANDS / "menu.ps1").read_text(encoding="utf-8-sig")
    names = {path.stem for path in COMMANDS.glob("*.ps1")} - {"comune", "menu"}
    # commit e pubblica compongono le parole in una funzione: @('commit'), @('pubblica', ...
    assert [name for name in sorted(names) if f"$words = '{name}'" not in menu and f"@('{name}'" not in menu] == []


def test_gli_script_si_leggono():
    for path in [ROOT / "m2f.ps1", *COMMANDS.glob("*.ps1")]:
        text = path.read_bytes()
        assert text.startswith(b"\xef\xbb\xbf"), f"{path.name}: manca il BOM"
        if path.stem != "comune":
            assert b".SYNOPSIS" in text, path.name
    for path in COMMANDS.glob("*.sh"):
        assert b"\r" not in path.read_bytes(), f"{path.name}: a capo di Windows"


def _scrubber():
    spec = importlib.util.spec_from_file_location("anonimizza", ROOT / "scripts" / "anonimizza.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_lo_script_dello_staging_conosce_ogni_colonna_di_testo():
    """Una colonna di testo nuova va messa fra quelle da togliere o fra quelle innocue: dimenticata,
    porterebbe nello staging dati di persone vere (fino al 02/01/2027 mancavano Google, telefoni e Discord)."""
    script = _scrubber()
    rewritten = {(table, column) for table, change in script.RISCRITTURE
                 for column in re.findall(r"(\w+) = ", change)}
    known = rewritten | {tuple(name.split(".")) for name in script.INNOCUE}
    columns = {(table.name, column.name) for table in Base.metadata.sorted_tables if table.name not in script.SVUOTATE
               for column in table.columns if isinstance(column.type, String | Text | JSON) and not column.foreign_keys}
    assert sorted(columns - known) == [], "da mettere in RISCRITTURE, SVUOTATE o INNOCUE"
    assert sorted(known - columns) == [], "colonne che non esistono più"


def test_lo_script_dello_staging_toglie_i_dati(db_session):
    from backend.app.models import DeviceToken, Notification, Organization, User, UserIdentity

    people = [User(email=f"vera{n}@example.com", display_name=f"Mario Vero {n}", password_hash="x") for n in (1, 2)]
    shops = [Organization(name=f"Negozio di Mario Vero {n}", slug=f"mario-vero-{n}", address="Via Vera 1",
                          stripe_account_id="acct_vero", discord_webhook="https://discord.com/api/webhooks/vero")
             for n in (1, 2)]
    db_session.add_all(people + shops)
    db_session.flush()
    db_session.add_all([
        UserIdentity(user_id=people[0].id, provider="google", subject="vero-google", email="vera1@example.com"),
        DeviceToken(user_id=people[0].id, token="vero-telefono"),
        Notification(user_id=people[0].id, kind="ticket", body="Ciao Mario Vero"),
    ])
    db_session.commit()

    _scrubber().anonimizza(db_session.connection())
    db_session.commit()

    for table in Base.metadata.sorted_tables:
        for row in db_session.execute(table.select()):
            assert not re.search("vero|vera", str(row), re.I), f"{table.name}: {row}"
