"""
test_scripts.py — I comandi di m2f.ps1 si leggono e sono tutti nella guida.

Windows PowerShell legge un file senza BOM con la codifica di Windows: gli accenti
diventano simboli, e una virgoletta rotta ferma lo script. bash non parte con gli a
capo di Windows.
"""
from pathlib import Path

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
