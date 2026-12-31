"""Only new combinations of confirmed missing footage and saved tournament evidence."""
from unittest import TestCase

import test_party_tournament_bo3 as fixtures
from test_battle_video_archive import review
from pvpoke_tournament_budget import Denied


VIDEO = "abcde_123-4"


def mark(t, refs, **changes):
    game = t.report(refs)["sets"][0]["games"][0]
    note = dict(video_id=None, seconds=None, region="unknown", own=None, enemy=None, no_video=True)
    note.update(changes)
    refs[0] = t.call("link-record-material", refs=[game["ref"]], kind="bo3",
                     material=dict(basis=game["basis"], note=note))["refs"][0]


def pgtm(t):
    refs = [g["ref"] for g in t.report(t.pgtm_pair())["sets"][0]["games"]]
    mark(t, refs)
    refs[1] = t.annotate(refs, own=None, enemy=None, region="unknown",
                         appearance=dict(own=[fixtures.SPECIES[1], None, None],
                                         enemy=[fixtures.SPECIES[2], None, None]))
    return t.report(refs), t.call("read-match-review", ref=refs[0])


class NoVideo(TestCase):
    def setUp(self):
        self.t = fixtures.TournamentBo3Tests()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()

    def test_pgtm_no_video_still_counts_and_opens_review_without_inventing_a_lead(self):
        data, packet = pgtm(self.t)
        series, = data["sets"]
        first, second = series["games"]
        self.assertTrue(first["note"]["no_video"])
        self.assertIsNone(first["note"]["seconds"])
        self.assertIsNone(first["own"]["lead"])
        self.assertIsNone(first["enemy"]["lead"])
        self.assertEqual(series["g2"]["winner"]["lead"], "changed")
        self.assertEqual(series["g2"]["loser"]["lead"], "unknown")
        self.assertEqual(data["g2"]["winner"]["rows"]["swap1"]["count"], 1)
        self.assertEqual(series["final"], "own")
        self.assertEqual(len(packet["slots"]), 6)
        self.assertEqual(packet["matches"][0]["ref"], first["ref"])
        self.assertIsNone(packet["matches"][0]["observation"]["lead"])
        self.assertNotIn("no_video", second["note"])
        with self.assertRaises(Denied):
            self.t.call("read-match-review", actor=self.t.other, ref=first["ref"])

    def test_only_explicit_absence_and_explicit_correction(self):
        refs = self.t.add_set(("win", "win"))
        for edit in (dict(no_video=1), dict(no_video=None), dict(seconds=0),
                     dict(video_id=VIDEO, seconds=0),
                     dict(appearance={"own": [fixtures.SPECIES[0], None, None]}),
                     dict(sources=[dict(video_id=VIDEO, seconds=0, outcome=None, matched=True)])):
            with self.subTest(edit=edit), self.assertRaisesRegex(Denied, "invalid_input"):
                mark(self.t, refs, **edit)
        mark(self.t, refs)
        g = self.t.report(refs)["sets"][0]["games"][0]
        note = dict(g["note"])
        del note["no_video"]
        with self.assertRaisesRegex(Denied, "stale_input"):
            self.t.call("link-record-material", refs=refs[:1], kind="bo3", material=dict(note=note, basis=g["basis"]))
        mark(self.t, refs, no_video=False)
        self.assertFalse(self.t.report(refs)["sets"][0]["games"][0]["note"]["no_video"])

    def test_incompatible_links_in_either_order_but_allow_nonvideo_roles(self):
        t = self.t
        roles = dict(own=fixtures.SPECIES, side="enemy", plan=fixtures.SPECIES[:3],
                     reported=[None]*3, notes="", video=[])
        def link(ref, kind, value):
            return t.call("link-record-material", refs=[ref], kind=kind, material=value)["refs"][0]
        def archive(ref):
            t.call("save-video-review", ref=ref, previous=None, review=review(n=3),
                   focus=0, topic="timing")
            return ref
        refs = t.add_set(("win", "win"))
        mark(t, refs)
        refs[0] = link(refs[0], "roles", roles)
        for attach in (archive, lambda r: link(r, "video", dict(label="fixture", seconds=0, nonce="a"*32)),
                       lambda r: link(r, "roles", dict(roles, video=[[fixtures.SPECIES[0], "lead"]]))):
            with self.assertRaisesRegex(Denied, "source_review_required"):
                attach(refs[0])
            other = t.add_set(("win", "win"))
            other[0] = attach(other[0])
            with self.assertRaisesRegex(Denied, "source_review_required"):
                mark(t, other)
        self.assertTrue(t.report(refs)["sets"][0]["games"][0]["note"]["no_video"])

    def test_no_video_cannot_erase_a_marker_or_hide_sibling_duplicates(self):
        refs = self.t.add_set(("win", "loss", "win"))
        mark(self.t, refs, no_video=False, video_id=VIDEO, seconds=1)
        with self.assertRaisesRegex(Denied, "source_review_required"):
            mark(self.t, refs)
        refs = self.t.add_set(("win", "loss", "win"))
        mark(self.t, refs)
        for i in (1, 2):
            game = self.t.report(refs)["sets"][0]["games"][i]
            material = dict(basis=game["basis"], note=dict(video_id=VIDEO, seconds=37,
                                                            region="unknown", own=None, enemy=None))
            refs[i] = self.t.call("link-record-material", refs=[refs[i]], kind="bo3", material=material)["refs"][0]
        report = self.t.report(refs)
        self.assertEqual(report["sets"], [])
        self.assertEqual(report["excluded"]["duplicate_time"], 1)

    def test_saved_analysis_and_practice_keep_the_unrecorded_game_after_revision(self):
        t = self.t
        refs = [g["ref"] for g in t.report(t.pgtm_pair())["sets"][0]["games"]]
        mark(t, refs)
        own = fixtures.SLOTS
        snap = t.call("prepare-record-analysis", refs=refs, own=own)
        linked = t.call("link-record-material", refs=refs, kind="analysis",
                        material=dict(own=own, digest=snap["digest"]))
        stored = t.call("read-record-analysis", id=linked["material_id"])["report"]
        self.assertEqual(stored, snap["report"])
        self.assertNotIn("no_video", str(stored))
        first = next(m for m in stored["observations"]["matches"] if m["game"] == 1)
        self.assertEqual(first["outcome"], "win")
        self.assertIsNone(first["lead"])
        self.assertEqual(set(first["selected"]), set(fixtures.SPECIES[:3]))
        self.assertTrue(snap["practice"])
        updated = t.report(linked["refs"])["sets"][0]["games"][0]
        self.assertTrue(updated["note"]["no_video"])
        self.assertEqual(t.call("read-match-review", ref=updated["ref"])["matches"][0]["ref"], updated["ref"])
