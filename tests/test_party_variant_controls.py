from collections import Counter
import unittest
from unittest.mock import patch

from pvpoke_party_variants import expand


MOVE_DATA = {
    "QUICK": dict(energyGain=7, cooldown=500),
    "QUICK_ALT": dict(energyGain=8, cooldown=500),
    "ACID": dict(energyGain=10, cooldown=500),
    "CHARGE_A": dict(energy=40, type="normal", power=55),
    "CHARGE_B": dict(energy=60, type="flying", power=100),
    "CHARGE_C": dict(energy=45, type="water", power=70),
}
IV_CHOICES = {
    "rank1": (0, 14, 15),
    "attack": (6, 13, 14),
    "defense": (0, 15, 14),
}


def card(species, fast="QUICK"):
    return dict(id=f"current-{species}", species=species, fast=fast, charged1="CHARGE_A",
                charged2="CHARGE_B", atk=0, **{"def": 15}, hp=15, level=10, cp=1400)


def normalize(rows):
    result = []
    for row in rows:
        key = ":".join(str(row[field]) for field in
                       ("species", "fast", "charged1", "charged2", "atk", "def", "hp"))
        result.append(dict(row, id=key, level=12, cp=1499))
    return result


def entries(rows, *, fast=("QUICK", "QUICK_ALT"), charged=("CHARGE_A", "CHARGE_B", "CHARGE_C")):
    return {row["species"]: dict(fastMoves=list(fast), chargedMoves=list(charged)) for row in rows}


def expanded(rows, *, theory, catalog=None, species=None, meta=(), base=None, allow_evolution=False, **controls):
    catalog = entries(rows) if catalog is None else catalog
    species = {row["species"]: {} for row in rows} if species is None else species
    with (patch("pvpoke_party_variants.species_iv_floor", return_value=0),
          patch("pvpoke_party_variants.select_ranked_opponent_ivs", return_value=IV_CHOICES)):
        pool, evidence, skipped = expand(
            rows, rows if base is None else base, list(meta), species, (), normalize,
            theory=theory, development=True, owned_ids={row["id"] for row in rows},
            variant_limit=8, allow_evolution=allow_evolution, move_variants=True,
            catalog=catalog, move_data=MOVE_DATA, **controls)
    proposed = {row["id"]: row for row in pool if row["id"] in evidence}
    return pool, proposed, evidence, skipped


class PartyVariantControlsTest(unittest.TestCase):
    def test_deferred_move_variants_keep_a_valid_source_in_the_full_pool(self):
        base = [card(f"base_{i}") for i in range(6)]
        first, tail, next_source = [card(name) for name in ("a_first", "b_tail", "c_next")]
        filler = [card(f"filler_{i}") for i in range(39)]
        rows = [*base, first, next_source, *filler, tail]
        self.assertEqual(len(rows), 48)
        pool, _, evidence, _ = expanded(
            rows, theory=True, base=base, catalog=entries([first, tail, next_source]))
        sources = {item["current"] for item in evidence.values() if item["kind"] == "moves"}
        self.assertEqual(len(sources), 2)
        self.assertIn(first["id"], sources)
        self.assertTrue(sources.issubset({row["id"] for row in pool}))
        self.assertEqual(len(pool), 48)

    def test_two_move_options_use_separate_species_under_the_eight_variant_limit(self):
        rows = [card(f"species_{i}") for i in range(6)]
        for theory, kind in ((True, "rank1"), (False, "power_up")):
            with self.subTest(theory=theory):
                pool, proposed, evidence, _ = expanded(rows, theory=theory)
                self.assertEqual(len(proposed), 8)
                self.assertEqual(Counter(e["kind"] for e in evidence.values()), {kind: 6, "moves": 2})
                self.assertEqual({p["species"] for key, p in proposed.items()
                                  if evidence[key]["kind"] == kind}, {row["species"] for row in rows})
                self.assertEqual(len({p["species"] for key, p in proposed.items()
                                      if evidence[key]["kind"] == "moves"}), 2)
                self.assertTrue({row["id"] for row in rows}.issubset({row["id"] for row in pool}))
                for key, item in evidence.items():
                    self.assertEqual(item["current"], f"current-{proposed[key]['species']}")
                    self.assertEqual(item["requires_training"], not theory)

    def test_frozen_species_keeps_only_its_current_card_and_move_lock_keeps_iv_or_power_up(self):
        rows = [card("frozen"), card("move_locked"), card("unlocked_a"), card("unlocked_b")]
        for theory, kind in ((True, "rank1"), (False, "power_up")):
            with self.subTest(theory=theory):
                pool, proposed, evidence, _ = expanded(
                    rows, theory=theory, frozen_species=("frozen",), move_locked_species=("move_locked",))
                self.assertIn(rows[0], pool)
                self.assertIn(rows[1], pool)
                by_species = {row["species"]: {evidence[key]["kind"] for key, p in proposed.items()
                                              if p["species"] == row["species"]} for row in rows}
                self.assertEqual(by_species["frozen"], set())
                self.assertIn(kind, by_species["move_locked"])
                self.assertNotIn("moves", by_species["move_locked"])
                self.assertIn("moves", by_species["unlocked_a"])
                self.assertIn("moves", by_species["unlocked_b"])

    def test_frozen_species_cannot_be_used_as_an_evolution_source_or_target(self):
        source, frozen = card("source"), card("frozen")
        eligible, blocked = card("eligible_target"), card("target_from_frozen")
        families = {"source": ["frozen", "eligible_target"], "frozen": ["target_from_frozen"]}
        rows = [source, frozen]
        meta = [eligible, blocked]
        species = {row["species"]: {} for row in [*rows, *meta]}
        with patch("pvpoke_party_variants.discover_reachable_forms",
                   side_effect=lambda sid, *_: {"evolutions": families[sid]}):
            pool, proposed, evidence, _ = expanded(
                rows, theory=False, catalog=entries([*rows, *meta]), species=species,
                meta=meta, allow_evolution=True, frozen_species=("frozen",))
        self.assertIn(frozen, pool)
        evolutions = {(e["current"], proposed[key]["species"]) for key, e in evidence.items()
                      if e["kind"] == "evolve"}
        self.assertEqual(evolutions, {(source["id"], eligible["species"])})

    def test_legacy_acid_is_not_acquired_from_the_move_pool_or_an_existing_template(self):
        rows = [card("plain"), card("plain_with_meta")]
        catalog = entries(rows, fast=("QUICK", "ACID"), charged=("CHARGE_A", "CHARGE_B"))
        species = {row["species"]: {"legacyMoves": ["ACID"]} for row in rows}
        meta = [card("plain_with_meta", fast="ACID")]
        for theory in (True, False):
            with self.subTest(theory=theory):
                _, proposed, evidence, _ = expanded(
                    rows, theory=theory, catalog=catalog, species=species, meta=meta)
                self.assertTrue(proposed)
                self.assertTrue(all(row["fast"] != "ACID" for row in proposed.values()))
                self.assertNotIn("moves", {item["kind"] for item in evidence.values()})

    def test_already_learned_acid_can_be_kept_when_the_other_move_changes(self):
        rows = [card("learned_acid", fast="ACID")]
        catalog = entries(rows, fast=("ACID",))
        species = {"learned_acid": {"legacyMoves": ["ACID"]}}
        for theory in (True, False):
            with self.subTest(theory=theory):
                _, proposed, evidence, _ = expanded(
                    rows, theory=theory, catalog=catalog, species=species)
                changes = [row for key, row in proposed.items() if evidence[key]["kind"] == "moves"]
                self.assertTrue(changes)
                self.assertTrue(all(row["fast"] == "ACID" for row in changes))
                self.assertTrue(all("CHARGE_C" in (row["charged1"], row["charged2"]) for row in changes))


if __name__ == "__main__":
    unittest.main()
