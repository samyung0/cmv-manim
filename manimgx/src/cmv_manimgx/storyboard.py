"""`cmv-manimgx inspect`: the frames Capy's player shows at given times, with given slider
values, as storyboard sheets (PNG).

The film plays on the preview's page (serve.py) in the installed Google Chrome, headless, through
Playwright: the very player a Capy user gets, so a sheet shows its bar, its sliders' panel and
what the page draws itself (live objects, fractals). A drawn film needs WebGPU; without Chrome,
Playwright or WebGPU the command fails and says which, with no other renderer to fall back on.

Sliders only show at the end of their slide, so a time in a slide with a slider set shows that
slide's end, the frame its sliders apply to.
"""

import threading
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import cmv
from .serve import Film, page_url, server

PER_SHEET = 6  # as manimgx inspect's sheets
GAP, CAPTION = 8, 28
WIDTH = 820  # the page's width: under 860 px, so the slides list stays in its menu
PAD, BAR, TASK = 48, 54, 60  # the page's padding, the bar, a task's row under it
READY = 120_000  # ms the film may take to load


class Usage(ValueError):
    """The command was wrong (exit 2)."""


class Failure(RuntimeError):
    """The film couldn't be shown (exit 1)."""


@dataclass
class Shot:
    time: float
    label: str
    values: dict[int, float]  # slider index → value


def moments(given: list[str], end: float) -> list[float]:
    """Times in seconds from `-t` values (`-t 1,2` is `-t 1 -t 2`); `end` is the last frame's.
    In the order given, without repeats."""
    times: list[float] = []
    for part in ",".join(given).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            t = end if part == "end" else float(Fraction(part))
        except (ValueError, ZeroDivisionError):
            raise Usage(
                f"{part!r} is not a time: seconds from the start, or 'end'"
            ) from None
        if not 0 <= t <= end:
            raise Usage(f"the film ends at {end:.2f} s; there is no frame at {part} s")
        if t not in times:
            times.append(t)
    if not times:
        raise Usage("--time needs seconds from the start, or 'end'")
    return times


def settings(given: list[str], sliders: list[dict]) -> dict[int, float]:
    """Slider values from `--set name=value`, by the slider's index, checked against its range."""
    names = {s["name"]: k for k, s in enumerate(sliders)}
    values: dict[int, float] = {}
    for item in given:
        name, eq, text = item.partition("=")
        name = name.strip()
        if not eq:
            raise Usage(f"{item!r}: --set takes name=value")
        if name not in names:
            known = ", ".join(names) or "none"
            raise Usage(f"{name!r} is not one of the film's sliders ({known})")
        if names[name] in values:
            raise Usage(f"{name} is set twice")
        s = sliders[names[name]]
        try:
            value = float(text)
        except ValueError:
            raise Usage(f"{item!r}: {text!r} is not a number") from None
        if not s["min"] <= value <= s["max"]:
            raise Usage(
                f"{name} goes from {s['min']} to {s['max']}; {value} is outside"
            )
        values[names[name]] = round(value, s.get("digits", 2))
    return values


def plan(meta: dict, times: list[float], values: dict[int, float]) -> list[Shot]:
    """What each frame shows: a time in a slide with a slider set moves to that slide's end."""
    duration = meta["frames"] / meta["fps"]
    slides = meta.get("slides") or []
    rows = slides if len(slides) > 1 else [[0, duration, ""]]
    last = len(rows) - 1
    sliders = meta.get("sliders") or []
    shots = []
    for t in times:
        k = max((i for i, r in enumerate(rows) if t >= r[0]), default=0)
        start, end, title = rows[k]
        own = {
            i: v
            for i, v in values.items()
            if (
                sliders[i].get("section")
                if sliders[i].get("section") is not None
                else last
            )
            == k
        }
        at = max(start, end - 0.001) if own else t
        label = f"{at:.2f} s"
        if len(rows) > 1:
            label += f" · {k + 1}/{len(rows)} {title}"
        if own:
            label += " · " + ", ".join(
                f"{sliders[i]['name']} = {v:g}" for i, v in own.items()
            )
        shots.append(Shot(at, label, own))
    return shots


def default_times(meta: dict) -> list[float]:
    """Each slide's end, where the player stops; without slides, quarters and the end."""
    end = (meta["frames"] - 1) / meta["fps"]
    slides = meta.get("slides") or []
    if len(slides) > 1:
        return [max(s, min(e - 0.001, end)) for s, e, _ in slides]
    return [end * q for q in (0.25, 0.5, 0.75)] + [end]


def inspect(
    path: Path, given: list[str], sets: list[str], out: Path | None
) -> tuple[list[Path], list[Shot]]:
    """The film's frames at the times `given` (default: each slide's end), with sliders set,
    as sheets; returns the sheets written and the shots on them."""
    try:
        data = path.read_bytes()
    except OSError as e:
        raise Usage(f"{path}: {e.strerror}") from None
    try:
        meta = cmv.validate(data)
    except cmv.Invalid as e:
        raise Failure(f"{path}: invalid: {e}") from None
    target = out or path.with_name(f"{path.stem}.storyboard.png")
    if target.suffix.lower() != ".png":
        raise Usage(f"{target}: a storyboard is a PNG image; name the output *.png")
    end = (meta["frames"] - 1) / meta["fps"]
    times = moments(given, end) if given else default_times(meta)
    shots = plan(meta, times, settings(sets, meta.get("sliders") or []))
    pictures = shoot(data, meta, shots, path.name)
    tiles = list(zip((s.label for s in shots), pictures, strict=True))
    written = []
    for n, first in enumerate(range(0, len(tiles), PER_SHEET), start=1):
        sheet_path = (
            target if n == 1 else target.with_name(f"{target.stem}-{n}{target.suffix}")
        )
        sheet(tiles[first : first + PER_SHEET]).save(sheet_path, compress_level=3)
        written.append(sheet_path)
    return written, shots


def shoot(data: bytes, meta: dict, shots: list[Shot], name: str) -> list[Image.Image]:
    """Each shot's frame as the player shows it, in headless Chrome."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise Failure(
            "inspect needs Playwright: pip install 'cmv-manimgx[inspect]'"
            " (it drives your installed Google Chrome)"
        ) from None
    import io

    film = Film()
    film.set(data)
    srv = server(film)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    film_width = WIDTH - PAD
    height = round(film_width * meta["height"] / meta["width"]) + PAD + BAR + TASK
    duration = meta["frames"] / meta["fps"]
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(
                    channel="chrome", headless=True, args=["--enable-unsafe-webgpu"]
                )
            except Error as e:
                raise Failure(
                    "inspect needs Google Chrome installed (Playwright couldn't start it): "
                    + str(e).strip().splitlines()[0]
                ) from None
            try:
                page = browser.new_page(
                    viewport={"width": WIDTH, "height": height}, device_scale_factor=1
                )
                page.goto(page_url(srv, name, watch=False))
                if meta["form"] == "drawn" and not page.evaluate(
                    "async () => !!(navigator.gpu && await navigator.gpu.requestAdapter())"
                ):
                    raise Failure(
                        "this Chrome has no WebGPU, which drawn films need: update Chrome,"
                        " or check chrome://gpu"
                    )
                try:
                    page.wait_for_function(
                        "d => window.capyFilm?.ready(d)", arg=duration, timeout=READY
                    )
                except Error:
                    said = page.inner_text("body").strip() or "nothing"
                    raise Failure(
                        f"the film didn't load; the page says: {said}"
                    ) from None
                pictures = []
                for shot in shots:
                    page.evaluate(
                        "([t, v]) => window.capyFilm.show(t, v)",
                        [shot.time, {str(k): v for k, v in shot.values.items()}],
                    )
                    box = page.evaluate("window.capyFilm.box()")
                    png = page.screenshot(clip=box)
                    pictures.append(Image.open(io.BytesIO(png)).convert("RGB"))
                return pictures
            finally:
                browser.close()
    finally:
        srv.shutdown()


def sheet(tiles: list[tuple[str, Image.Image]]) -> Image.Image:
    """Tiles in two columns (one if alone), each captioned above, as manimgx's sheets."""
    columns = 1 if len(tiles) == 1 else 2
    rows = -(-len(tiles) // columns)
    width = max(p.size[0] for _, p in tiles)
    height = max(p.size[1] for _, p in tiles)
    out = Image.new(
        "RGB",
        (columns * (width + GAP) - GAP, rows * (height + CAPTION + GAP) - GAP),
        (32, 32, 32),
    )
    draw = ImageDraw.Draw(out)
    font = ImageFont.load_default(size=20)
    for i, (text, picture) in enumerate(tiles):
        row, column = divmod(i, columns)
        x, y = column * (width + GAP), row * (height + CAPTION + GAP)
        draw.text((x + 6, y + 4), text, fill=(235, 235, 235), font=font)
        out.paste(picture, (x, y + CAPTION))
    return out
