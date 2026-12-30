"""Standalone persistence, separately scoped from the existing party store."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pvpoke_party_pattern_favorites import PatternFavorites, SelectionContext


class PatternFavoritesTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "favorites.sqlite3"
        self.legacy = self.path.with_name("team_builder.sqlite3")
        self.legacy.write_bytes(b"existing party data")
        self.scope = SelectionContext(tuple(f"own{i}" for i in range(6)),
                                      tuple(f"enemy{i}" for i in range(6)),
                                      "normal", 1500, 50, 0, 0, "a" * 64, "party-static-v1")
        self.a, self.b = ("enemy0", "enemy1", "enemy2"), ("enemy0", "enemy2", "enemy1")

    def save(self, order=None, owner="owner-a"):
        return PatternFavorites(self.path).save(
            owner, self.scope, order or self.a, legal_orders=[self.a, self.b])

    def test_exact_order_survives_reopen_and_duplicate_is_idempotent(self):
        first = self.save()
        self.assertEqual(self.save(), first)
        self.assertNotEqual(self.save(self.b), first)
        got = PatternFavorites(self.path).list("owner-a", self.scope)
        self.assertEqual({tuple(row["ordered_three"]) for row in got["current"]},
                         {self.a, self.b})
        self.assertEqual(got["stale"], [])
        self.assertEqual(self.legacy.read_bytes(), b"existing party data")

    def test_context_changes_do_not_reuse_the_snapshot(self):
        self.save()
        for key, value in (
            ("own_roster", (*self.scope.own_roster[:5], "new_own")),
            ("enemy_roster", (*self.scope.enemy_roster[:5], "new_enemy")),
            ("cup_id", "special"), ("cp_cap", 2500), ("max_level", 51),
            ("max_megas_in_six", 3), ("calculation_version", "b" * 64),
            ("evaluation_version", "party-static-v2"),
        ):
            with self.subTest(key=key):
                got = PatternFavorites(self.path).list("owner-a", replace(self.scope, **{key: value}))
                self.assertFalse(got["current"])
                self.assertEqual(len(got["stale"]), 1)

    def test_owner_has_no_cross_visibility_or_remove(self):
        first = self.save()
        store = PatternFavorites(self.path)
        self.assertEqual(store.list("owner-b", self.scope), {"current": [], "stale": []})
        self.assertFalse(store.remove("owner-b", first))
        self.assertEqual(self.save(owner="owner-b"), first)
        self.assertTrue(store.remove("owner-a", first))
        self.assertEqual(len(store.list("owner-b", self.scope)["current"]), 1)

    def test_illegal_or_unknown_order_and_missing_version_are_rejected(self):
        for order in (("enemy0", "enemy1", "enemy3"), ("enemy0", "evil", "enemy1"),
                      ("enemy0", "enemy0", "enemy1"), ("enemy0", "enemy1")):
            with self.subTest(order=order), self.assertRaises(ValueError):
                self.save(order)
        with self.assertRaises(ValueError):
            replace(self.scope, calculation_version=None)
        self.assertFalse(self.path.exists())

    def test_full_store_keeps_existing_snapshot_and_accepts_replay(self):
        with patch("pvpoke_party_pattern_favorites.MAX_FAVORITES", 1):
            first = self.save()
            with self.assertRaises(ValueError):
                self.save(self.b)
            self.assertEqual(self.save(), first)
            self.assertTrue(self.save(owner="owner-b"))
            self.assertEqual(len(PatternFavorites(self.path).list("owner-a", self.scope)["current"]), 1)


class FavoriteJobs(unittest.TestCase):
    def test_authenticated_job_scope_and_snapshot(self):
        import json, os, sqlite3
        from contextlib import closing
        from types import SimpleNamespace
        from pvpoke_party_backend import PartyBuilder
        from pvpoke_party_core import EVALUATION_VERSION
        from pvpoke_party_opponent_contrast import tactics_revision
        from pvpoke_party_pattern_favorites import request, selection_snapshot

        with TemporaryDirectory() as path, patch.dict(os.environ, PVP_ARCHIVE_DIR=path):
            root = Path(path)
            builder = PartyBuilder(root)
            alice, bob = ("oauth:" + ch * 64 for ch in "ab")
            order = ["e2", "e1", "e0"]
            version = "d"*64

            def job(jid, owner=alice, match="z"*64, own="123", fast="CHARM", version=version):
                def cards(side):
                    return [dict(id=side+str(i), species="fixture"+str(i), fast=fast,
                                 charged1="SWIFT", charged2="ICY_WIND", cp=1491) for i in range(6)]
                data = selection_snapshot({"pattern_match":match}, cards("o"), cards("e"),
                                          builder._mega_policy_from_args({}),
                                          SimpleNamespace(CP_CAP=1500, MAX_LEVEL=50), version)
                preview = dict(pattern_source=dict(tactics=tactics_revision(version)),
                               selected=dict(selection=["o"+i for i in own]),
                               opponent_patterns=[dict(selection=order)])
                builder._active, builder._active_run_owner = jid, owner
                builder._record(jid, "queued", {})
                builder._record(jid, "done", dict(result=dict(review=preview),
                                _pattern=dict(data, evaluation_version=EVALUATION_VERSION)))
                self.assertNotIn("_pattern", builder.run_status(jid, run_owner=owner))

            def call(op="list", jid="base", owner=alice, version=version, **kwargs):
                return request(PartyBuilder(root), owner, dict(op=op, job_id=jid, **kwargs), version)

            job("base")
            job("other", bob)
            first = call("save", order=order)
            self.assertEqual(first, call("save", order=order))
            self.assertEqual(first, call())
            key = first["current"][0]["id"]
            self.assertEqual(call(jid="other", owner=bob), {"current":[], "stale":[]})
            for op, params in [("list",{}), ("save",dict(order=order)), ("remove",dict(id=key))]:
                with self.assertRaises(ValueError):
                    call(op, owner=bob, **params)
            with self.assertRaises(ValueError):
                call("remove", "other", bob, id=key)
            with self.assertRaises(ValueError):
                call("save", order=order[::-1])
            with self.assertRaises(ValueError):
                call(version="e"*64)
            for change in [dict(own="321"), dict(match="x"*64), dict(fast="POUND"), dict(version="e"*64)]:
                jid = next(iter(change))
                job(jid, **change)
                result = call(jid=jid, version=change.get("version",version))
                self.assertEqual(result["current"], [])
                self.assertEqual(result["stale"][0]["id"], key)
                self.assertEqual(result["stale"][0]["changes"], [
                    {"own":"自分の選出順", "match":"試合", "fast":"編成・技", "version":"計算版"}[jid]])
            with closing(sqlite3.connect(builder.path.with_name("opponent_pattern_favorites.sqlite3"))) as db:
                raw, = db.execute("SELECT snapshot FROM opponent_pattern_favorites").fetchone()
                self.assertNotIn("z"*64, raw)
                snapshot = json.loads(raw)
                context = snapshot["context"]
                self.assertEqual(snapshot["ordered_three"], order)
                self.assertEqual(context["selection"]["own"], ["o1","o2","o3"])
                self.assertEqual(context["calculation_version"],version)
                cards = context["selection"]["cards"]
                self.assertEqual(len(cards), 12)
                self.assertEqual([cards[8][k] for k in ("id","fast","charged1","charged2")],
                                 ["e2","CHARM","SWIFT","ICY_WIND"])
            self.assertEqual(call("remove", id=key), {"current":[], "stale":[]})
            self.assertEqual(call()["current"], [])


if __name__ == "__main__":
    unittest.main()
