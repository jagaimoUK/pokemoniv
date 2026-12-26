"""Generate synthetic, local-only R01 browser regression inputs."""
import json
from pathlib import Path
import subprocess
import sys

from test_battle_video_archive import review
from test_battle_video_team import document
from pvpoke_battle_video_review import validate


def write_review(folder, name, doc, indent=2):
    validate(doc)
    (folder / name).write_text(json.dumps(doc, indent=indent), encoding="utf-8")


def main(folder):
    folder.mkdir(exist_ok=True)
    # Two horizontal gauges with a visible drop. The first candidate fills
    # the recording, so the real browser can also seek to the media endpoint.
    filters = []
    for x, y in ((40, 400), (180, 240)):
        for dx, dy, w, h, color, when in (
            (0, 0, 98, 10, "white", ""), (1, 1, 98, 8, "0x444444", ""),
            (2, 2, 86, 6, "0x14de8f", ""),
            (2, 2, 98, 6, "0x14de8f", ":enable='lt(n,15)'"),
        ):
            filters.append(f"drawbox=x={x+dx}:y={y+dy}:w={w}:h={h}:c={color}:t=fill{when}")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x505050:s=360x800:r=10:d=12",
                    "-vf", ",".join(filters), "-c:v", "libx264", "-threads", "1", "-crf", "12",
                    "-bf", "0", "-use_editlist", "0", str(folder / "local.mp4")], check=True)
    media = (folder / "local.mp4").read_bytes()
    (folder / "different.mp4").write_bytes(media + b"\0\0\0\x08free")

    # Match the Android instrumentation fixture's source PTS and frame
    # indices. The 4096-point extension exercises only the file-size limit.
    for n, indent, name in ((4, 2, "android.json"), (4096, 4, "android-4096.json")):
        android = review(n)
        android["clock"] = [1, 1000000, 0, 1105000]
        android["points"] = [[12+i*5, stamp, stamp - 1105000, 798, 517, 300, 200, "ok"]
                             for i, stamp in enumerate(range(1200000, 1200000 + n*500000, 500000))]
        android["stream"] = dict(schema="battle_video_stream_position_v1", boundary="manual",
                                 offset_us=0, end_us=2800000 if n==4 else android["points"][-1][1]+100000)
        write_review(folder, name, android, indent)

    team = document(("fast","fast"), ("fast","wait"), ("fast","wait"))
    team["schema"] = "battle_video_review_v2"
    write_review(folder, "practice.json", team)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
