"""Le librerie che vanno in produzione sono quelle scritte in `requirements.lock`.

Una dipendenza aggiunta solo in `pyproject.toml` si installa in locale e manca nel
contenitore: il deploy si ferma all'avvio. Come si rifà l'elenco: docs/hosting.md.
"""

import re
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def locked(name: str) -> dict[str, str]:
    text = (ROOT / name).read_text(encoding="utf-8")
    return {canonicalize_name(n): v for n, v in re.findall(r"^([\w.\-]+)==([^\s\\]+)", text, re.M)}


@pytest.mark.parametrize(
    ("file", "wanted"),
    [
        ("requirements.lock", PROJECT["dependencies"]),
        ("requirements-dev.lock", PROJECT["dependencies"] + PROJECT["optional-dependencies"]["dev"]),
    ],
)
def test_every_dependency_is_locked(file, wanted):
    versions = locked(file)
    for requirement in map(Requirement, wanted):
        version = versions.get(canonicalize_name(requirement.name))
        assert version, f"{requirement.name} manca in {file}"
        assert requirement.specifier.contains(version), f"{requirement.name} {version} in {file}"


def test_ci_tries_the_versions_that_go_live():
    tried = locked("requirements-dev.lock")
    assert {n: tried.get(n) for n in locked("requirements.lock")} == locked("requirements.lock")
