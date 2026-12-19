import copy
import unittest

from pvpoke_reader_priority import build_read_priority


def event(read_id, species_id, status="confirmed"):
    return {"read_id": read_id, "species_id": species_id, "status": status}


class ReaderPriorityTests(unittest.TestCase):
    def test_public_example(self):
        catalog = {"pikachu": "Pikachu", "bulbasaur": "Bulbasaur", "eevee": "Eevee"}
        rows = [event("p", "pikachu"), event(" p ", "pikachu")]
        rows.extend(event(str(i), "bulbasaur") for i in range(3))
        original = copy.deepcopy((catalog, rows))
        self.assertEqual(build_read_priority(catalog, iter(rows), complete=True), {
            "complete": True,
            "candidates": [
                {"species_id": "eevee", "name": "Eevee", "confirmed_reads": 0},
                {"species_id": "pikachu", "name": "Pikachu", "confirmed_reads": 1},
            ],
            "queries": ["Eevee,Pikachu"],
            "omitted_species_ids": [],
        })
        self.assertEqual((catalog, rows), original)

    def test_incomplete_never_opens_events(self):
        class Unavailable:
            def __iter__(self):
                raise AssertionError("events accessed")

        self.assertEqual(build_read_priority({"a": "A"}, Unavailable(), complete=False), {
            "complete": False, "candidates": [], "queries": [], "omitted_species_ids": [],
        })

    def test_conflicts_are_permanent_and_order_independent(self):
        rows = [event("1", "a"), event("1", "unknown"), event("1", "a"),
                event("2", "a"), event("2", "b"), event("3", "a", "pending"),
                event("3", "unknown", "failed"), dict(event("3", "b"), extra=True),
                event("4", "unknown")]
        for stream in (iter(rows), reversed(rows)):
            result = build_read_priority({"b": "B", "a": "A"}, stream, complete=True)
            self.assertEqual(result["candidates"], [
                {"species_id": "a", "name": "A", "confirmed_reads": 0},
                {"species_id": "b", "name": "B", "confirmed_reads": 1},
            ])

    def test_catalog_wide_collisions_and_omission_order(self):
        catalog = {"a": "Straße", "b": " Flabe\u0301be\u0301 ", "c": "FLABÉBÉ",
                   "d": "STRASSE", "e": "Too Long", "f": "F"}
        rows = [event("1", "a"), event("2", "d"), event("3", "d")]
        result = build_read_priority(catalog, rows, complete=True, min_reads=2, max_query_chars=7)
        self.assertEqual(result["omitted_species_ids"], ["b", "c", "e", "a"])
        self.assertEqual(result["queries"], ["F"])
        self.assertEqual(result["candidates"][0]["name"], "Flabébé")
        self.assertEqual(len(result["candidates"]), 5)

    def test_empty_complete_and_exact_character_limit(self):
        catalog = {"d": "D", "c": "B♀", "b": "Longer", "a": " A\u0301 "}
        result = build_read_priority(catalog, [], complete=True, max_query_chars=4)
        self.assertEqual(result["queries"], ["Á,B♀", "D"])
        self.assertEqual(result["omitted_species_ids"], ["b"])
        self.assertEqual([c["species_id"] for c in result["candidates"]], list("abcd"))
        self.assertEqual(build_read_priority({"a": "AA"}, [], complete=True,
                                            max_query_chars=1)["queries"], [])

    def test_valid_boundaries_and_punctuation(self):
        sid = "_" * 100
        name = "Mr. Mime-Farfetch'd’♂2"
        result = build_read_priority({sid: name}, [event("x" * 100, sid)], complete=True,
                                     min_reads=100, max_query_chars=512)
        self.assertEqual(result["queries"], [name])
        self.assertEqual(build_read_priority({sid: name}, [event("x", sid)], complete=True,
                                            min_reads=1)["candidates"], [])

    def test_invalid_catalog_even_when_incomplete(self):
        invalid = [None, [], {1: "A"}, {"": "A"}, {"A": "A"}, {"a\n": "A"},
                   {"x" * 101: "A"}, {"a": None}]
        invalid.extend({"a": name} for name in (" ", "♀.-\u0301", "A,B", "A&x", "A\nB",
                                                "A\tB", "A_B", "A (X)", "!A", "A\u200b"))
        for catalog in invalid:
            with self.subTest(catalog=catalog), self.assertRaises(ValueError):
                build_read_priority(catalog, [], complete=False)

    def test_invalid_events_even_after_threshold(self):
        bad = [None, [], {}, {"read_id": "1", "species_id": "a"},
               event("1", "A", "pending"), event("1", [], "failed"),
               event("1", "unknown", []), event("1", "a", "Confirmed")]
        bad.extend(event(value, "a") for value in ("  ", None, 1, "x" * 101))
        for row in bad:
            with self.subTest(row=row), self.assertRaises(ValueError):
                build_read_priority({"a": "A"}, [event("1", "a"), row], complete=True, min_reads=1)
        with self.assertRaises(ValueError):
            build_read_priority({}, None, complete=True)

    def test_arguments(self):
        with self.assertRaises(TypeError):
            build_read_priority({}, [])
        for value in (0, 1, None, "true"):
            with self.assertRaises(ValueError):
                build_read_priority({}, [], complete=value)
        for key, high in (("min_reads", 101), ("max_query_chars", 513)):
            for value in (True, False, 0, high, 1.0, "1", None):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    build_read_priority({}, [], complete=False, **{key: value})


if __name__ == "__main__":
    unittest.main()
