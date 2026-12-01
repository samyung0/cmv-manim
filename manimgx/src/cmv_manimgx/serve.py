"""`cmv-manimgx preview`: a film in Capy's own player, on a local page, exported again on each
save of its scene.

The page is Capy Notebook's film player built as a standalone page (`preview/`, see its NOTICE):
the same controls, sliders, grabbable objects, fractals and slides a Capy user gets. It fetches
the engine, its worker and the film, so it is served over HTTP on 127.0.0.1 (a free port), with
the film at `/film.cmv` and the preview's state at `/state.json`, which the page polls: a new
version is a new export, opened where the last one was; an error shows above the last good film.
`inspect` serves the same page without the state.
"""

import ast
import json
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import cmv

PAGE = Path(__file__).parent / "preview"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript",
    ".css": "text/css",
    ".wasm": "application/wasm",
    ".woff2": "font/woff2",
    ".json": "application/json",
    ".cmv": "application/octet-stream",
}
POLL = 0.2  # seconds between looks at the files
ERROR_LINES = 60  # of a failed export's output, shown on the page


class Film:
    """What the page plays: the film's bytes, their version (one per export) and the last
    export's error, if it failed."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.data: bytes | None = None
        self.version = 0
        self.error: str | None = None

    def set(self, data: bytes) -> None:
        with self.lock:
            self.data, self.version, self.error = data, self.version + 1, None

    def fail(self, error: str) -> None:
        with self.lock:
            self.error = error

    def state(self) -> bytes:
        with self.lock:
            return json.dumps({"version": self.version, "error": self.error}).encode()


class PortTaken(ValueError):
    """The asked-for port is in use (the command was wrong: exit 2)."""


def server(film: Film, port: int = 0) -> ThreadingHTTPServer:
    """A server on 127.0.0.1 (`port` 0: a free one) for the page, the film and its state."""
    root = PAGE.resolve()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            # only this machine's names for the server: a page whose own name
            # was pointed here (DNS rebinding) is refused the film and its state
            at = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}"):
                self.send_error(403)
                return
            path = urlsplit(self.path).path
            if path == "/film.cmv":
                body, kind = film.data, TYPES[".cmv"]
            elif path == "/state.json":
                body, kind = film.state(), TYPES[".json"]
            else:
                file = (root / (path.lstrip("/") or "index.html")).resolve()
                inside = file.is_relative_to(root) and file.is_file()
                body = file.read_bytes() if inside else None
                kind = TYPES.get(file.suffix, "application/octet-stream")
            if body is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass  # quiet: the command's own lines are what it says

    try:
        return ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        raise PortTaken(f"port {port}: {e.strerror}") from None


def page_url(srv: ThreadingHTTPServer, name: str, watch: bool) -> str:
    host, port = srv.server_address[:2]
    url = f"http://{host}:{port}/?film=/film.cmv&name={quote(name)}"
    return url + "&watch=/state.json" if watch else url


def local_imports(file: Path) -> set[Path]:
    """The scene file and the modules beside it that it imports, and theirs, read from their
    import statements."""
    root = file.resolve().parent
    seen: set[Path] = set()
    todo = [file.resolve()]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            continue  # being saved, or broken: the export says so
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [(root, a.name) for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = root
                if node.level:
                    base = f.parent
                    for _ in range(node.level - 1):
                        base = base.parent
                module = node.module or ""
                names = [(base, module)] + [
                    (base, f"{module}.{a.name}" if module else a.name)
                    for a in node.names
                ]
            else:
                continue
            for base, dotted in names:
                parts = [p for p in dotted.split(".") if p]
                for k in range(1, len(parts) + 1):
                    stem = base.joinpath(*parts[:k])
                    for candidate in (stem.with_suffix(".py"), stem / "__init__.py"):
                        if candidate.is_file():
                            todo.append(candidate.resolve())
    return seen


def stamps(paths: set[Path]) -> dict[Path, float]:
    return {p: p.stat().st_mtime if p.exists() else 0.0 for p in paths}


def changed(seen: dict[Path, float]) -> bool:
    return stamps(set(seen)) != seen


def export_once(
    scene: Path, name: str | None, out: Path, args: list[str], seen
) -> str | None:
    """Export the scene to `out` in a process of its own; the error's text if it failed. A
    save meanwhile cuts it (`cut` returned)."""
    command = [sys.executable, "-m", "cmv_manimgx", "export", str(scene)]
    command += [name] if name else []
    command += ["-o", str(out), *args]
    started = time.perf_counter()
    with tempfile.TemporaryFile() as log:
        run = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        try:
            while run.poll() is None:
                if changed(seen):
                    return "cut"
                time.sleep(POLL)
        finally:  # cut, or Ctrl+C
            if run.poll() is None:
                run.kill()
                run.wait()
        log.seek(0)
        text = log.read().decode(errors="replace").strip()
    if run.returncode:
        text = own_frames(text, scene.resolve().parent)
        return (
            "\n".join(text.splitlines()[-ERROR_LINES:])
            or f"export failed ({run.returncode})"
        )
    print(f"exported in {time.perf_counter() - started:.1f} s", file=sys.stderr)
    return None


def own_frames(text: str, root: Path) -> str:
    """A traceback with only the frames of files in `root` (the scene's folder), or its last
    frame if none is; other text as it is."""
    lines = text.splitlines()
    head = "Traceback (most recent call last):"
    if head not in lines:
        return text
    start = len(lines) - 1 - lines[::-1].index(head)
    frames: list[list[str]] = []
    i = start + 1
    while i < len(lines) and lines[i].startswith("  "):
        if lines[i].startswith('  File "'):
            frames.append([])
        if frames:
            frames[-1].append(lines[i])
        i += 1
    own = [f for f in frames if Path(f[0].split('"')[1]).resolve().is_relative_to(root)]
    kept = own or frames[-1:]
    return "\n".join([head, *(line for f in kept for line in f), *lines[i:]])


def preview_scene(
    scene: Path, name: str | None, args: list[str], port: int, show: bool
) -> None:
    """Serve the scene's film, exported again on each save of it or a module beside it that
    it imports. Runs until Ctrl+C."""
    film = Film()
    srv = server(film, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = page_url(srv, name or scene.stem, watch=True)
    print(url, flush=True)
    if show:
        webbrowser.open(url)
    try:
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "film.cmv"
            while True:
                seen = stamps(local_imports(scene))
                error = export_once(scene, name, out, args, seen)
                if error == "cut":
                    continue
                if error is None:
                    try:
                        data = out.read_bytes()
                        cmv.validate(data)
                        film.set(data)
                    except (OSError, cmv.Invalid) as e:
                        error = f"the exported film can't be played: {e}"
                if error is not None:
                    print(error, file=sys.stderr)
                    film.fail(error)
                while not changed(seen):
                    time.sleep(POLL)
                time.sleep(POLL)  # an editor saving in steps: let it finish
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()


def preview_film(path: Path, port: int, show: bool) -> None:
    """Serve a film, read again when it changes on disk. Runs until Ctrl+C."""
    film = Film()
    film.set(read_film(path))  # invalid: refused before serving
    srv = server(film, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = page_url(srv, path.name, watch=True)
    print(url, flush=True)
    if show:
        webbrowser.open(url)
    try:
        seen = stamps({path})
        while True:
            time.sleep(POLL)
            if not changed(seen):
                continue
            time.sleep(POLL)
            seen = stamps({path})
            try:
                film.set(read_film(path))
            except (OSError, cmv.Invalid) as e:
                print(f"error: {path}: {e}", file=sys.stderr)
                film.fail(f"{path.name}: {e}")
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()


def read_film(path: Path) -> bytes:
    data = path.read_bytes()
    cmv.validate(data)
    return data
