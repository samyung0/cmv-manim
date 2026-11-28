"""validate(): a film's structure, as the server checks it before taking an upload."""

import struct

import pytest
import zstandard

from cmv_manimgx import cmv

SLIDES = [[0, 2, "First"], [2, 4.5, "Second"]]
CAPTIONS = [[0.5, 2, "A caption"]]


def drawn(**extra) -> bytes:
    """A one-frame drawn film: its draw part an empty zstd frame."""
    part = zstandard.ZstdCompressor().compress(b"")
    meta = {
        "cmv": cmv.VERSION,
        "form": "drawn",
        "width": 64,
        "height": 36,
        "fps": 30,
        "frames": 1,
        "chunks": 1,
        "tracks": [],
        "engine": {"name": "manimgx", "version": "0.1.1", "take": cmv.TAKE_VERSION},
        "q": {"point": 0.001},
        **extra,
    }
    return cmv.header(meta, [(0, len(part), 0, 0, 1)]) + part


def video(sound: bytes = b"", offset: int | None = None, **extra) -> bytes:
    """A one-frame video film (one keyframe access unit), its sound after its chunk."""
    unit = b"\x00\x00\x00\x01\x65\x88"  # an IDR slice's NAL
    part = struct.pack("<BIII", 1, 0, 0, 1) + struct.pack("<I", len(unit)) + unit
    meta = {
        "cmv": cmv.VERSION,
        "form": "video",
        "width": 64,
        "height": 36,
        "fps": 30,
        "frames": 1,
        "chunks": 1,
        "tracks": [{"width": 64, "height": 36, "alpha": False}],
        **extra,
    }
    if sound:
        at = len(part) if offset is None else offset
        meta["sound"] = {"offset": at, "bytes": len(sound), "type": "audio/aac"}
    return cmv.header(meta, [(0, 0, len(part), 0, 1)]) + part + sound


def test_a_drawn_film_with_slides_and_captions_is_valid():
    meta = cmv.validate(drawn(slides=SLIDES, captions=CAPTIONS))
    assert (meta["slides"], meta["captions"]) == (SLIDES, CAPTIONS)


def test_a_video_film_with_its_sound_after_its_chunks_is_valid():
    meta = cmv.validate(video(b"\xff\xf1sound", slides=SLIDES))
    assert meta["sound"]["bytes"] == 7


def test_a_sound_out_of_place_is_refused():
    # a drawn film's sound is in its draw messages, not after its chunks
    with pytest.raises(cmv.Invalid, match="sound"):
        cmv.validate(drawn(sound={"offset": 0, "bytes": 1, "type": "audio/aac"}))
    # a video film's sound starts just after its last chunk
    with pytest.raises(cmv.Invalid, match="sound"):
        cmv.validate(video(b"\xff\xf1sound", offset=0))


def test_slides_are_start_end_title_rows():
    with pytest.raises(cmv.Invalid, match="slides"):
        cmv.validate(drawn(slides=[[0, 2]]))
