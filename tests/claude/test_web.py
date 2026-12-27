"""The dashboard files: served with the right types, safe, and working without the internet."""

import mimetypes
import re

import pytest
from fastapi.testclient import TestClient

from sunwai import config, seed
from sunwai.api import create_app

FILES = sorted(path for path in config.WEB_DIR.rglob("*") if path.is_file())


def names() -> list[str]:
    return [path.relative_to(config.WEB_DIR).as_posix() for path in FILES]


def test_the_page_exists() -> None:
    assert "index.html" in names() and any(name.endswith(".js") for name in names())


@pytest.mark.parametrize("extension, expected", [(".js", "text/javascript"), (".css", "text/css")])
def test_types_are_right_even_if_windows_says_otherwise(monkeypatch, extension, expected) -> None:
    mimetypes.add_type("text/plain", extension)  # What a broken Windows registry does.
    with TestClient(create_app()) as client:
        for name in (name for name in names() if name.endswith(extension)):
            response = client.get(f"/{name}")
            assert response.headers["content-type"].split(";")[0] == expected
            assert response.headers["cache-control"] == "no-cache"  # An edited file shows at once.


def test_the_state_shows_the_pace(monkeypatch) -> None:
    seed.reset_demo()
    monkeypatch.setattr(config, "PACE", 0.4)
    with TestClient(create_app()) as client:
        assert client.get("/api/state").json()["pace"] == 0.4


@pytest.mark.parametrize("path", FILES, ids=names())
def test_files_are_safe_and_need_no_internet(path) -> None:
    source = path.read_text(encoding="utf-8")
    for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert unsafe not in source
    links = set(re.findall(r"https?://[^\s\"'`)]+", source)) - {"http://www.w3.org/2000/svg"}
    assert not links and "@import" not in source and "@font-face" not in source
