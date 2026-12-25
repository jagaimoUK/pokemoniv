"""Write the synthetic two-game playlist and its seekable H.264 MP4.

Usage: python tests/make_visual_review_fixture.py path/to/stream.json
"""

import argparse
import hashlib
import json
import struct
from pathlib import Path


# Smallest frame accepted by the app's MP4 reader.
WIDTH = 240
HEIGHT = 480
FPS = 10
SECONDS = 20
TIMESCALE = 10240
FRAME_TICKS = TIMESCALE // FPS
OFFSET_US = 60_000_000


class Bits:
    """Write the bit fields and unsigned Exp-Golomb values in a NAL unit."""

    def __init__(self):
        self.bits = []

    def write(self, value, count=1):
        self.bits.extend((value >> shift) & 1 for shift in reversed(range(count)))

    def ue(self, value):
        code = value + 1
        self.write(0, code.bit_length() - 1)
        self.write(code, code.bit_length())

    def align(self):
        self.write(0, -len(self.bits) % 8)
        return bytes(sum(bit << (7 - i) for i, bit in enumerate(self.bits[start:start + 8]))
                     for start in range(0, len(self.bits), 8))


def nal(header, payload):
    unit = bytearray([header])
    zeros = 0
    for byte in payload:
        if zeros == 2 and byte <= 3:
            unit.append(3)
            zeros = 0
        unit.append(byte)
        zeros = 0 if byte else zeros + 1
    return bytes(unit)


def parameter_sets():
    sequence = Bits()
    sequence.write(66, 8)  # Baseline profile, level 3.1.
    sequence.write(0xC0, 8)
    sequence.write(31, 8)
    sequence.ue(0)  # Sequence parameter set ID.
    sequence.ue(0)  # Four-bit frame number.
    sequence.ue(2)  # No separate picture-order count field.
    sequence.ue(1)  # Maximum of one reference frame.
    sequence.write(0)  # No gaps in frame numbers.
    sequence.ue(WIDTH // 16 - 1)
    sequence.ue(HEIGHT // 16 - 1)
    sequence.write(1)  # Frame-coded pictures.
    sequence.write(1)  # Direct 8x8 inference.
    sequence.write(0, 2)  # No crop or VUI.
    sequence.write(1)  # RBSP stop bit.

    picture = Bits()
    picture.ue(0)  # Picture parameter set ID.
    picture.ue(0)  # Sequence parameter set ID.
    picture.write(0, 2)  # CAVLC and no bottom-field POC.
    picture.ue(0)  # One slice group.
    picture.ue(0)  # One default reference for list zero.
    picture.ue(0)  # One default reference for list one.
    picture.write(0, 3)  # No weighted prediction.
    for _ in range(3):
        picture.ue(0)  # Signed zero for the initial QP, QS, and chroma offset.
    picture.write(1)  # Deblocking filter control is present in the slice.
    picture.write(0, 2)  # No constrained intra prediction or redundancy.
    picture.write(1)  # RBSP stop bit.
    return nal(0x67, sequence.align()), nal(0x68, picture.align())


def frame(index):
    header = Bits()
    header.ue(0)  # First macroblock.
    header.ue(2)  # I-slice.
    header.ue(0)  # Picture parameter set ID.
    header.write(0, 4)  # IDR pictures have frame number zero.
    header.ue(index % 2)  # Distinguish adjacent IDR pictures.
    header.write(0, 2)  # Normal output and no long-term references.
    header.ue(0)  # QP offset is signed zero.
    header.ue(1)  # Disable deblocking.

    # I_PCM embeds each 16x16 luma block and two 8x8 chroma blocks directly.
    # Keep the synthetic bands visibly different at neighboring times.
    header.ue(25)
    payload = bytearray(header.align())
    macroblock = Bits()
    macroblock.ue(25)
    next_header = macroblock.align()
    chroma = bytes([128]) * 128
    for row in range(HEIGHT // 16):
        for col in range(WIDTH // 16):
            if row or col:
                payload.extend(next_header)
            shade = 32 + (index * 3 + (row % 2) * 40 + col * 12) % 176
            payload.extend(bytes([shade]) * 256)
            payload.extend(chroma)
    payload.append(0x80)  # RBSP stop bit after the final PCM bytes.
    unit = nal(0x65, payload)
    return struct.pack(">I", len(unit)) + unit


def uints(*values):
    return struct.pack(">" + "I" * len(values), *values)


def box(kind, payload):
    return struct.pack(">I4s", len(payload) + 8, kind) + payload


def full_box(kind, payload, flags=0):
    return box(kind, uints(flags) + payload)


def make_mp4():
    sequence, picture = parameter_sets()
    samples = [frame(i) for i in range(FPS * SECONDS)]
    duration = len(samples) * FRAME_TICKS
    ftyp = box(b"ftyp", b"isom" + uints(512) + b"isomiso2avc1mp41")
    media_offset = len(ftyp) + 8
    matrix = uints(0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)

    avcc = (b"\x01" + sequence[1:4] + b"\xff\xe1" + struct.pack(">H", len(sequence)) + sequence
            + b"\x01" + struct.pack(">H", len(picture)) + picture)
    avc1 = box(b"avc1", bytes(6) + struct.pack(">H", 1) + bytes(16)
               + struct.pack(">HHIIIH", WIDTH, HEIGHT, 0x480000, 0x480000, 0, 1)
               + bytes(32) + struct.pack(">Hh", 24, -1) + box(b"avcC", avcc))
    samples_table = box(b"stbl", b"".join([
        full_box(b"stsd", uints(1) + avc1),
        full_box(b"stts", uints(1, len(samples), FRAME_TICKS)),
        full_box(b"stsc", uints(1, 1, len(samples), 1)),
        full_box(b"stsz", uints(0, len(samples), *map(len, samples))),
        full_box(b"stco", uints(1, media_offset)),
    ]))
    data_reference = box(b"dinf", full_box(b"dref", uints(1) + full_box(b"url ", b"", 1)))
    media_info = box(b"minf", full_box(b"vmhd", bytes(8), 1) + data_reference + samples_table)
    media_header = full_box(b"mdhd", uints(0, 0, TIMESCALE, duration) + struct.pack(">HH", 0x55C4, 0))
    handler = full_box(b"hdlr", uints(0) + b"vide" + bytes(12) + b"VideoHandler\0")
    track_header = full_box(b"tkhd", uints(0, 0, 1, 0, duration) + bytes(16) + matrix
                            + uints(WIDTH << 16, HEIGHT << 16), 7)
    track = box(b"trak", track_header + box(b"mdia", media_header + handler + media_info))
    movie_header = full_box(b"mvhd", uints(0, 0, TIMESCALE, duration, 0x10000)
                            + struct.pack(">H", 0x100) + bytes(10) + matrix + bytes(24) + uints(2))
    return ftyp + box(b"mdat", b"".join(samples)) + box(b"moov", movie_header + track)


def make_playlist(media):
    # Match the browser's existing two-stage source file check.
    salt = "0" * 32
    fingerprint = hashlib.sha256(media).hexdigest()
    asset = salt + hashlib.sha256((salt + fingerprint).encode("ascii")).hexdigest()[:32]

    def review(start, end):
        return {
            "schema": "battle_video_review_v1",
            "asset": asset,
            "clock": [1, TIMESCALE, 0, start * 100_000],
            "method": "portrait",
            "sampled": True,
            "points": [[i, i * FRAME_TICKS, (i - start) * 100_000, None, None, None, None, "partial"]
                       for i in range(start, end)],
            "events": [],
            "windows": [],
            "engine": None,
            "stream": {"schema": "battle_video_stream_position_v1", "boundary": "manual",
                       "offset_us": OFFSET_US, "end_us": end * 100_000},
        }

    ranges = [
        ("non_battle", 0, 20), ("match", 20, 70), ("non_battle", 70, 110),
        ("match", 110, 165), ("non_battle", 165, 200),
    ]
    return {
        "schema": "battle_video_playlist_us_v1",
        "segments": [[kind, OFFSET_US + start * 100_000, OFFSET_US + end * 100_000]
                     for kind, start, end in ranges],
        "reviews": [review(start, end) for kind, start, end in ranges if kind == "match"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("playlist", type=Path, help="new .json path beside the generated .mp4")
    output = parser.parse_args().playlist
    if output.suffix != ".json":
        parser.error("the output path must end in .json")
    media_path = output.with_suffix(".mp4")
    if output.exists() or media_path.exists():
        parser.error("choose an output path with neither a playlist nor an MP4")
    media = make_mp4()
    playlist = make_playlist(media)
    with media_path.open("xb") as file:
        file.write(media)
    with output.open("x", encoding="utf-8") as file:
        json.dump(playlist, file, separators=(",", ":"))


if __name__ == "__main__":
    main()
