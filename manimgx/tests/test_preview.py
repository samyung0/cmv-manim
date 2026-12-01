"""preview and inspect: the local server, the files a preview watches, and inspect's
arguments."""

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from cmv_manimgx import serve, storyboard

SLIDERS = [
    {
        "name": "a",
        "label": "a",
        "min": 0,
        "max": 2,
        "value": 1,
        "digits": 1,
        "section": 0,
    },
    {
        "name": "n",
        "label": "n",
        "min": 1,
        "max": 4,
        "value": 3,
        "digits": 0,
        "section": 1,
    },
]
META = {
    "frames": 150,
    "fps": 30,
    "slides": [[0, 2, "First"], [2, 5, "Second"]],
    "sliders": SLIDERS,
}


def test_times_parse_seconds_fractions_and_end():
    assert storyboard.moments(["0,2.5", "1/2", "end"], 4.9) == [0, 2.5, 0.5, 4.9]


def test_a_time_past_the_end_is_a_usage_error():
    with pytest.raises(storyboard.Usage, match="ends at 4.90"):
        storyboard.moments(["6"], 4.9)


def test_set_reads_sliders_by_name_at_their_digits():
    assert storyboard.settings(["n=3.6", "a=0.25"], SLIDERS) == {1: 4.0, 0: 0.2}


@pytest.mark.parametrize("given", ["b=1", "a=3", "a", "a=x"])
def test_set_refuses_unknown_names_out_of_range_and_non_numbers(given):
    with pytest.raises(storyboard.Usage):
        storyboard.settings([given], SLIDERS)


def test_a_time_in_a_slide_with_a_slider_set_shows_its_end():
    shots = storyboard.plan(META, [0.5, 3], {1: 4})
    assert [s.time for s in shots] == [0.5, 4.999]
    assert shots[1].values == {1: 4}
    assert shots[1].label == "5.00 s · 2/2 Second · n = 4"


def test_default_times_are_each_slides_end():
    assert storyboard.default_times(META) == [1.999, 149 / 30]


@pytest.fixture
def page(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<!doctype html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "engine.wasm").write_bytes(b"\0asm")
    monkeypatch.setattr(serve, "PAGE", tmp_path)
    film = serve.Film()
    srv = serve.server(film)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    host, port = srv.server_address[:2]
    yield film, f"http://{host}:{port}"
    srv.shutdown()


def get(url: str) -> tuple[bytes, str, str]:
    with urllib.request.urlopen(url) as r:
        return r.read(), r.headers["Content-Type"], r.headers["Cache-Control"]


def test_the_server_serves_the_page_the_film_and_its_state(page):
    film, base = page
    film.set(b"CMV0film")
    assert get(base + "/")[:2] == (b"<!doctype html>", "text/html; charset=utf-8")
    assert get(base + "/assets/engine.wasm")[1] == "application/wasm"
    assert get(base + "/film.cmv") == (
        b"CMV0film",
        "application/octet-stream",
        "no-store",
    )
    film.fail("boom")
    assert json.loads(get(base + "/state.json")[0]) == {"version": 1, "error": "boom"}


def test_the_server_serves_nothing_outside_the_page(page):
    _, base = page
    with pytest.raises(urllib.error.HTTPError, match="404"):
        get(base + "/%2e%2e/secret")


def test_the_server_answers_only_this_machines_names_for_it(page):
    _, base = page
    asked = urllib.request.Request(
        base + "/film.cmv", headers={"Host": "rebound.example"}
    )
    with pytest.raises(urllib.error.HTTPError, match="403"):
        urllib.request.urlopen(asked)


def test_a_preview_watches_the_modules_beside_the_scene_it_imports(tmp_path):
    (tmp_path / "scene.py").write_text(
        "import numpy\nfrom words import TITLE\nfrom kit.parts import x\n"
    )
    (tmp_path / "words.py").write_text("from . import colors\n")
    (tmp_path / "colors.py").write_text("")
    (tmp_path / "kit").mkdir()
    (tmp_path / "kit" / "__init__.py").write_text("")
    (tmp_path / "kit" / "parts.py").write_text("")
    (tmp_path / "unused.py").write_text("")
    found = {
        p.relative_to(tmp_path.resolve())
        for p in serve.local_imports(tmp_path / "scene.py")
    }
    assert found == {
        Path(p)
        for p in (
            "scene.py",
            "words.py",
            "colors.py",
            "kit/__init__.py",
            "kit/parts.py",
        )
    }


def test_an_export_error_keeps_the_scenes_own_frames(tmp_path):
    scene = tmp_path / "scene.py"
    text = "\n".join(
        [
            "Traceback (most recent call last):",
            '  File "/lib/cli.py", line 1, in main',
            "    export()",
            f'  File "{scene}", line 9, in construct',
            "    oops.shift(UP)",
            "NameError: name 'oops' is not defined",
        ]
    )
    assert serve.own_frames(text, tmp_path).splitlines()[1:] == [
        f'  File "{scene}", line 9, in construct',
        "    oops.shift(UP)",
        "NameError: name 'oops' is not defined",
    ]
