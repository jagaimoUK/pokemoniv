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


if __name__ == "__main__":
    unittest.main()
