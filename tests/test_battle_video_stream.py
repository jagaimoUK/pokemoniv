"""Separately generated local stream; no URL is resolved or passed to a downloader."""
from copy import deepcopy
from fractions import Fraction
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from battle_video_stream import split, playlist
from battle_video_measure import observations
from pvpoke_battle_video_archive import MAX_POINTS, V2
from pvpoke_battle_video_consult import moment
from pvpoke_battle_video_review import validate


def source():
    ref = dict(sha256="b"*64,stream_index=0,measurement_time_reference="first_video_frame",
               first_video_pts_us=55000)
    data = dict(schema="battle_video_observations_v1",source_identity=ref,
                video=dict(first_video_pts=55,time_base="1/1000",duration_s="20.0"),
                methods=dict(raw="portrait_v1"),options=dict(start_ms=0,end_ms=20000),frames=[])
    for i in range(40):
        t=i*500
        present=4<=i<14 or 22<=i<33
        hp=1.0 if i in (4,5,22,23) else .6
        fields=dict(self_hp=hp if present else None,opponent_hp=.99 if present else None)
        data["frames"].append(dict(frame_index=i,t_ms=t,t_us=t*1000,pts=55+t,
                                   raw=fields,quality_flags=[]))
    plan = dict(schema="battle_video_segments_v1",source_identity=ref,source_offset_ms=60000,
                local_processing_permitted=True)
    return data,plan


@skipUnless(shutil.which("node"),"uses shared JS detector")
class StreamTests(TestCase):
    def test_v2_export_keeps_all_match_points_with_the_shared_stream_clock(self):
        data, plan = source()
        raw = data["frames"][4]["raw"]
        data["frames"] = [dict(frame_index=i, t_ms=t, t_us=t*1000, pts=55+t, raw=raw, quality_flags=[])
                          for i, t in enumerate(range(0, 20000, 10))]
        plan["segments"] = [["match", 0, 5000], ["unknown", 5000, 15000], ["match", 15000, 20000]]
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"obs.json").write_text(json.dumps(data))
            (folder/"plan.json").write_text(json.dumps(plan))
            command = [sys.executable, str(ROOT/"tools/battle_video_stream.py"), "obs.json", "plan.json", "--v2"]
            proc = subprocess.run([*command, "--output-dir", "result"], cwd=folder, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads((folder/"result/playlist.json").read_text())
            first, second = report["reviews"]
            self.assertEqual(first["asset"], second["asset"])
            for review, start in ((first, 0), (second, 15000)):
                validate(review)
                self.assertEqual(review["schema"], V2)
                self.assertFalse(review["sampled"])
                self.assertEqual([point[1] for point in review["points"]], list(range(55+start, 5055+start, 10)))
                self.assertEqual(review["clock"][3], start*1000)
                self.assertEqual(review["stream"]["offset_us"], 60_000_000)

            first_frame = data["frames"][0]
            data["frames"] = [dict(first_frame, frame_index=i, t_ms=i, t_us=i*1000, pts=55+i)
                              for i in range(MAX_POINTS+1)]
            (folder/"obs.json").write_text(json.dumps(data))
            proc = subprocess.run([*command, "--output-dir", "too-long"], cwd=folder, capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(b"4,096 points. Split the clip", proc.stderr)
            self.assertFalse((folder/"too-long").exists())

    @skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires FFmpeg")
    def test_right_hand_picture_vfr_and_interleaved_audio(self):
        # Independent picture made from FFmpeg shapes. Active on the right
        # only, interrupted at high HP. Exact frame windows are [24,60)
        # and [180,204); all other frames are outside these two games.
        with TemporaryDirectory() as tmp:
            video=Path(tmp)/"wide.mp4"
            filters=[]
            for x,y in [(1104,400),(1244,240)]:
                active="between(n,24,59)+between(n,180,203)"
                for dx,h,w,color,when in [(0,10,98,"white",active),(1,8,98,"0x444444",active),
                        (2,6,86,"0x14de8f",active),
                        (2,6,98,"0x14de8f","between(n,24,35)+between(n,180,191)")]:
                    filters.append(f"drawbox=x={x}:y={y+dx}:w={w}:h={h}:color={color}:t=fill:enable='{when}'")
            filters+=["settb=1/90000","setpts='PTS+33*gte(N,12)+270*eq(mod(N,8),3)'"]
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=0x505050:s=1424x800:r=12:d=18",
                "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=18",
                "-vf",",".join(filters),"-c:v","libx264","-threads","1","-crf","12","-g","15","-bf","2",
                "-fps_mode","vfr","-enc_time_base","1:90000","-video_track_timescale","90000",
                "-bsf:v","setts=pts=PTS:dts=DTS:duration=7500","-c:a","aac","-b:a","32k",str(video)],check=True)
            packets=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
                "-show_entries","packet=pts","-of","json",str(video)]))["packets"]
            pts=sorted(int(r["pts"]) for r in packets)
            self.assertEqual(len(pts),216)
            self.assertGreater(len({b-a for a,b in zip(pts,pts[1:])}),1)
            self.assertEqual([pts[i] for i in (24,60,180,204)],[180033,450033,1350033,1530033])
            probe="""const fs=require('node:fs'), {readVideoSamples}=require('./pvpoke_battle_video_mp4.js');
                const src=fs.readFileSync(process.argv[1]);
                const parsed=readVideoSamples(src.buffer.slice(src.byteOffset,src.byteOffset+src.length));
                console.log(JSON.stringify(parsed.ordered.map(s=>s.pts)));"""
            actual=json.loads(subprocess.check_output(["node","-e",probe,str(video)],cwd=ROOT))
            self.assertEqual(actual,pts)
            if os.getenv("EXPORT_SYNTHETIC_WIDE"):
                with Path(os.environ["EXPORT_SYNTHETIC_WIDE"]).open("xb") as f:
                    f.write(video.read_bytes())

    def test_fractional_pts_have_one_boundary_from_detection_through_consult(self):
        data,plan=source()
        # 90 kHz clock, one non-integer millisecond offset and a short
        # variable frame interval. Keep clip time zero on the opening frame.
        data["video"].update(time_base="1/90000",first_video_pts=4950,duration_s="20.000367")
        data["options"]["end_ms"]=None
        for i,p in enumerate(data["frames"]):
            ticks=45000*i+(33 if i>0 else 0)+(51 if i in (6,10) else 0)
            p.update(pts=ticks+4950,t_us=round(Fraction(ticks*1000,90)),t_ms=round(Fraction(ticks,90)))
        index,games=split(data,plan,auto=True)
        doc=games[1][1]
        self.assertEqual(doc["clock"][3],11000367)
        self.assertEqual(doc["points"][0][:3],[22,994983,0])
        self.assertEqual(doc["stream"]["end_us"],16500367)
        self.assertEqual(moment(doc,3)["source_us"],72500367)
        listed=playlist(index,games)
        self.assertEqual(listed["schema"],"battle_video_playlist_us_v1")
        self.assertEqual(listed["segments"][3],["match",71000367,76500367])
        self.assertEqual(listed["segments"][-1][-1],80000367)
        plan["match_inputs"]=[{},dict(window_ms=[11000,16500])]
        with self.assertRaises(ValueError):
            split(data,plan,auto=True)
        plan["match_inputs"][1]=dict(window_us=[11000367,16500367])
        split(data,plan,auto=True)
        plan["match_inputs"][1]["scenario"]={}
        with self.assertRaises(ValueError):
            split(data,plan,auto=True,gm=Path("unused"))

    def test_auto_full_coverage_hud_occlusion_pts_and_permitted_manual_annotations(self):
        data,plan = source()
        data["frames"][8]["raw"]["self_hp"]=None
        index,games = split(data,plan,auto=True)
        expected = [["non_battle",60000,62000],["match",62000,67000],["non_battle",67000,71000],
                    ["match",71000,76500],["non_battle",76500,80000]]
        self.assertEqual(playlist(index,games)["segments"],expected)
        self.assertEqual(len(games),2)
        review = games[1][1]
        self.assertEqual(review["points"][0][1:3],[11055,0])
        self.assertEqual(moment(review,1)["source_us"],71500000)
        self.assertIsNone(review["engine"])
        self.assertEqual(review["events"],[])
        self.assertNotIn("sha256",json.dumps(playlist(index,games)))
        notes = dict(window_ms=[11000,16500],annotations=dict(
            source_identity=plan["source_identity"],events=[[12555,"self","switch"],[16055,"result","draw"]]))
        plan["match_inputs"]=[{},notes]
        _,enriched=split(data,plan,auto=True)
        self.assertEqual(enriched[1][1]["events"],[[3,"self","switch"],[10,"result","draw"]])
        self.assertEqual(enriched[0][1]["events"],[])
        notes["window_ms"]=[2000,7000]
        with self.assertRaises(ValueError):
            split(data,plan,auto=True)

    def test_missing_permission_mismatched_clock_no_double_count_and_no_static_game(self):
        data,plan=source()
        for changes in (dict(local_processing_permitted=False),dict(local_processing_permitted=1),
                        dict(source_identity={}),dict(source_offset_ms=86400000),dict(segments=[])):
            with self.assertRaises(ValueError):
                split(data,dict(plan,**changes),auto=True)
        for p in data["frames"]:
            p["raw"]=dict(self_hp=.8,opponent_hp=.7)
        index,games=split(data,plan,auto=True)
        self.assertFalse(games)
        self.assertEqual(index["segments"][0]["kind"],"unknown")
        for p in data["frames"]:
            p["raw"]=dict(self_hp=None,opponent_hp=None)
        index,games=split(data,plan,auto=True)
        self.assertEqual(playlist(index,games)["segments"],[["unknown",60000,80000]])
        data["frames"][20]["t_us"]+=1
        with self.assertRaises(ValueError):
            split(data,plan,auto=True)

    def test_unsupported_metadata_and_imprecise_end_never_saved(self):
        data,plan=source()
        doc=split(data,plan,auto=True)[1][0][1]
        for changes in (dict(url="example"),dict(boundary="verified"),dict(offset_us=True),
                        dict(end_us=doc["clock"][3]+doc["points"][-1][2]),dict(offset_us=86400000000)):
            wrong=deepcopy(doc)
            wrong["stream"].update(**changes)
            with self.assertRaises(ValueError):
                validate(wrong)

    def test_early_interruption_high_hp_then_reset_keeps_two_records(self):
        data,plan=source()
        for i,p in enumerate(data["frames"]):
            visible=i<10 or i>=30
            p["raw"]["self_hp"]=(1 if i in (0,30) else .85) if visible else None
            p["raw"]["opponent_hp"]=.95 if visible else None
        index,games=split(data,plan,auto=True)
        self.assertEqual(playlist(index,games)["segments"],
                         [["match",60000,65000],["unknown",65000,75000],["match",75000,80000]])
        self.assertEqual(games[0][1]["asset"],games[1][1]["asset"])

    def test_return_after_long_occlusion_without_full_bars(self):
        for after in (.9,.939,.85,.68):
            with self.subTest(after=after):
                data,plan=source()
                for i,p in enumerate(data["frames"]):
                    if i<10:
                        hp=1 if not i else .85
                    elif i<30:
                        hp=None
                    else:
                        hp=after if i==30 else after-.17
                    p["raw"]=dict(self_hp=hp,opponent_hp=None if hp is None else .95)
                listing=playlist(*split(data,plan,auto=True))
                expected=([["match",60000,65000],["unknown",65000,75000],["match",75000,80000]]
                          if after>.85 else [["match",60000,80000]])
                self.assertEqual(listing["segments"],expected)

    @skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_three_game_broadcast_keeps_uncertain_gap_out_of_bo3(self):
        # The second game ends with high HP. A later opening may also be a
        # switch, so do not label the intervening four seconds as non-battle.
        with TemporaryDirectory() as folder:
            path = Path(folder) / "three-games.mp4"
            bars = []
            for start, drop in [(20, 7), (110, 3), (200, 8)]:
                for x, y in [(40, 400), (180, 240)]:
                    outline = [(0, 0, 98, 10, "white"), (1, 1, 98, 8, "0x444444"), (2, 2, 98, 6, "0x14de8f")]
                    for dx, dy, w, h, color in outline:
                        bars.append(f"drawbox=x={x+dx}:y={y+dy}:w={w}:h={h}:c={color}:t=fill:"
                                    f"enable='between(n,{start},{start+49})'")
                    for j in range(1, 5):
                        bars.append(f"drawbox=x={x+100-j*drop}:y={y+2}:w={j*drop}:h=6:c=0x444444:t=fill:"
                                    f"enable='between(n,{start+j*10},{start+49})'")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x151515:s=360x800:r=10:d=27",
                            "-vf", ",".join(bars), "-an", "-c:v", "libx264", "-bf", "2", "-g", "15",
                            "-crf", "10", "-threads", "1", str(path)], check=True)
            # Known synthetic bar locations let the offline job exercise the
            # real decoder without depending on the optional NumPy detector.
            def bar(x, y):
                return dict(kind="bar", roi=[(x+2)/360, (y+2)/800, (x+100)/360, (y+8)/800],
                            fill=[[20, 222, 143]], empty=[[68, 68, 68]])
            absent = dict(kind="vertical", unavailable="not_visible")
            fields = dict(self_hp=bar(40, 400), opponent_hp=bar(180, 240),
                          self_charge_1=absent, self_charge_2=absent)
            data = observations(path, {"fields": fields})
            plan = dict(schema="battle_video_segments_v1", local_processing_permitted=True,
                        source_identity=data["source_identity"], source_offset_ms=60000)
            index, games = split(data, plan, auto=True, v2=True)
            self.assertEqual(playlist(index, games)["segments"], [
                ["non_battle", 60000, 62000], ["match", 62000, 67000], ["non_battle", 67000, 71000],
                ["match", 71000, 76000], ["unknown", 76000, 80000], ["match", 80000, 85000],
                ["non_battle", 85000, 87000]])
            for (_, review), start in zip(games, [20, 110, 200], strict=True):
                self.assertEqual(review["points"][0][:3], [start, data["frames"][start]["pts"], 0])
                self.assertEqual(review["events"], [])

    @skipUnless(importlib.util.find_spec("numpy") and shutil.which("ffmpeg") and shutil.which("ffprobe"),
                "requires FFmpeg and NumPy")
    def test_real_decoder_with_two_synthetic_games_and_blank_intervals(self):
        import numpy as np
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            video=folder/"stream.mp4"
            with subprocess.Popen(["ffmpeg","-v","error","-f","rawvideo","-video_size","360x800",
                    "-pix_fmt","rgb24","-r","10","-i","pipe:0","-an","-c:v","libx264","-threads","1",
                    "-crf","10","-pix_fmt","yuv420p","-bf","2","-g","15",str(video)],stdin=subprocess.PIPE) as proc:
                for i in range(200):
                    pixels=np.full((800,360,3),80,dtype=np.uint8)
                    if 20<=i<70 or 110<=i<165:
                        t = i-(20 if i<70 else 110)
                        # In game two, the first three turns fit the same
                        # WATER_GUN / BUBBLE assumptions as the team fixture.
                        bars = (98-8*(t//10),98-6*(t//10))
                        if i>=110 and t<20:
                            bars = (98,98) if t<15 else (94,95)
                        for x,y,n in [(40,400,bars[0]),(180,240,bars[1])]:
                            pixels[y:y+10,x:x+98]=245
                            pixels[y+1:y+9,x:x+98]=68
                            pixels[y+2:y+8,x:x+n]=[20,222,143]
                    proc.stdin.write(pixels.tobytes())
                proc.stdin.close()
                self.assertEqual(proc.wait(),0)
            data=observations(video,{"detector":"portrait_v1"})
            plan=dict(schema="battle_video_segments_v1",local_processing_permitted=True,
                      source_identity=data["source_identity"],source_offset_ms=60000)
            (folder/"obs.json").write_text(json.dumps(data))
            (folder/"plan.json").write_text(json.dumps(plan))
            proc=subprocess.run([sys.executable,str(ROOT/"tools/battle_video_stream.py"),"obs.json","plan.json",
                                 "--auto","--output-dir","result"],cwd=folder,capture_output=True)
            self.assertEqual(proc.returncode,0,proc.stderr)
            report=json.loads((folder/"result/playlist.json").read_text())
            self.assertEqual([r for r in report["segments"] if r[0]=="match"],
                             [["match",62000,67000],["match",71000,76500]])
            for doc,start in zip(report["reviews"],[20,110],strict=True):
                validate(doc)
                self.assertEqual(doc["points"][0][:3],[start,data["frames"][start]["pts"],0])
            subprocess.run(["node",str(ROOT/"tests/battle_video_stream_contract.cjs"),str(video),
                            str(folder/"result/playlist.json")],check=True)
            from test_battle_video_team import ROWS, MASTER, solve
            members=[dict(row,energy_points=0) for row in ROWS]
            members[0]["fast"]="WATER_GUN"
            def pts(index):
                return data["frames"][index]["pts"]
            team = dict(source_identity=data["source_identity"],start_pts=pts(110),end_pts=pts(125),
                        teams=[[members[i] for i in group] for group in ([0,1,4],[2,3,5])],
                        reserves=[members[i] for i in (2,3,5)],shields=[1,1])
            annotations=dict(source_identity=data["source_identity"],
                events=[[pts(111),"opponent","fast_start"],*[ [pts(i),"self","fast_hit"] for i in (115,120,125)],
                        [pts(125),"opponent","fast_hit"]])
            plan["match_inputs"]=[{},dict(window_ms=[11000,16500],team=team,annotations=annotations)]
            (folder/"plan.json").write_text(json.dumps(plan))
            proc=subprocess.run([sys.executable,str(ROOT/"tools/battle_video_stream.py"),"obs.json","plan.json",
                                 "--auto","--gm",str(MASTER),"--output-dir","annotated"],cwd=folder,capture_output=True)
            self.assertEqual(proc.returncode,0,proc.stderr)
            report=json.loads((folder/"annotated/playlist.json").read_text())
            self.assertNotIn("team",report["reviews"][0])
            second=report["reviews"][1]
            self.assertEqual(moment(second,15)["source_us"],72500000)
            only, = solve(second,15)["options"]
            self.assertEqual(only["hits"],[3,1])
            self.assertEqual(only["sides"][0]["team"][0][1:4],[158,164,9])
            if os.getenv("EXPORT_SYNTHETIC_STREAM"):
                output=Path(os.environ["EXPORT_SYNTHETIC_STREAM"])
                with output.open("x") as f:
                    json.dump(report,f,separators=(",",":"))
                with output.with_suffix(".mp4").open("xb") as f:
                    f.write(video.read_bytes())
