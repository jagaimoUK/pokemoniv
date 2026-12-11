"""Reader button response is a complete multi-query batch, not quick_query."""
import unittest
from unittest.mock import patch

from pvpoke_reader_cleanup import reader_cleanup_payload
from pvpoke_score_search import search_low_scores


class ReaderCleanupContractTests(unittest.TestCase):
    def test_gothita_missing_from_snapshot_is_review_only(self):
        # 574 is absent in the pinned ranking while its whole evolution line is present.
        catalog = {
            "gothita": {"dex":574, "name":"Gothita"},
            "gothorita": {"dex":575, "name":"Gothorita"},
            "gothitelle": {"dex":576, "name":"Gothitelle"},
            "unown": {"dex":201, "name":"Unown"},
        }
        data = search_low_scores(species_catalog=catalog)
        self.assertTrue(any(x["name"]=="Gothita" and "未掲載" in x["reason"]
                            for x in data["unranked_review"]))
        self.assertFalse(any("Gothita" in q["query"] for q in data["queries"]))
        self.assertTrue(any("Gothita" in q["query"] for q in data["unranked_queries"]))
        payload = reader_cleanup_payload(catalog)
        self.assertEqual(payload["format"], "pokemoniv-search-queue-v1")
        self.assertGreaterEqual(payload["verified_query_count"], 1)
        self.assertGreaterEqual(payload["review_query_count"], 1)
        self.assertEqual(payload["review_species_count"], 1)
        self.assertEqual(payload["items"][-1]["confidence"], "unranked_review")
        self.assertTrue(any("Gothita" in item["search"] for item in payload["items"]))
        self.assertTrue(all("nickname" not in item for item in payload["items"]))
        self.assertTrue(all("!favorite" not in item["search"] for item in payload["items"]))
        self.assertFalse(payload["excluded_xxl"])
        self.assertTrue(all("!xxl" not in item["search"].split("&") for item in payload["items"]))

    def test_strong_or_unknown_descendants_do_not_enter_unranked_queries(self):
        rows = [
            {"name":"高評価進化", "dex":575,
             **{role:80 for role in ("overall","leads","closers","switches","chargers","attackers","consistency")}},
            {"name":"低評価進化", "dex":576,
             **{role:20 for role in ("overall","leads","closers","switches","chargers","attackers","consistency")}},
        ]
        cat = {"gothita":{"dex":574,"name":"Gothita"}}
        with patch("pvpoke_score_search.load_snapshot",return_value=("test",rows)), \
             patch("pvpoke_score_search.evolution_descendants",
                   return_value={574:(575,576),575:(576,),576:()}):
            result = search_low_scores(species_catalog=cat)
        self.assertFalse(result["unranked_queries"])
        self.assertFalse(result["unranked_review"])

    def test_prioritizes_high_coverage_and_gothita_review_before_cp_exceptions(self):
        data = {
            "source_date": "test",
            "queries": [
                {"query": "RareOne&!shadow&cp1000-1500", "species_count": 1},
                {"query": ",".join("ManySpecies" + str(i) for i in range(60)) + "&!shadow&cp-1500", "species_count": 60},
                {"query": ",".join("ShadowGroup" + str(i) for i in range(20)) + "&shadow&cp-1500", "species_count": 20},
                {"query": "RareTwo&!shadow&cp1100-1500", "species_count": 1},
            ],
            "unranked_queries": [{"query": "Gothita&!shadow&cp-1500"}],
            "unranked_review": [{"name": "Gothita", "reason": "未掲載"}],
            "unranked_review_count": 1,
            "searchable_count": 82,
            "exclusion_reasons": {},
        }
        with patch("pvpoke_reader_cleanup.search_low_scores", return_value=data):
            result = reader_cleanup_payload({})
        self.assertEqual(
            set(result["items"][0]["search"].split("&")[0].split(",")),
            set(data["queries"][1]["query"].split("&")[0].split(",")),
        )
        self.assertEqual(
            result["items"][0]["search"].split("&")[1:],
            data["queries"][1]["query"].split("&")[1:],
        )
        self.assertFalse(result["excluded_favorites"])
        self.assertFalse(result["single_query_complete"])
        self.assertEqual(result["original_query_count"], 5)
        self.assertTrue(all("!favorite" not in x["search"] for x in result["items"]))
        self.assertEqual(
            set(result["items"][1]["search"].split("&")[0].split(",")),
            set(data["queries"][2]["query"].split("&")[0].split(",")),
        )
        self.assertEqual(
            result["items"][1]["search"].split("&")[1:],
            data["queries"][2]["query"].split("&")[1:],
        )
        self.assertEqual(result["items"][2]["search"], "Gothita&!shadow&cp-1500")
        self.assertEqual(result["items"][2]["confidence"], "unranked_review")
        self.assertEqual(len(result["items"]), 5)

    def test_response_sends_every_verified_query_not_the_tiny_quick_subset(self):
        from pvpoke_reader_cleanup import reader_cleanup_payload
        fake = {
            "source_date":"test",
            "queries":[{"query":"Alpha&!shadow&cp-1500"},
                       {"query":"Beta&shadow&cp-1500"}],
            "unranked_queries":[{"query":"Gothita&!shadow&cp-1500"}],
            "unranked_review":[{"name":"Gothita","reason":"未掲載"}],
            "unranked_review_count":1,
            "source_date":"test",
            "searchable_count":2,
            "exclusion_reasons":{"evolution_protected":1},
            "quick_query":"201&cp-1500",
        }
        with patch("pvpoke_reader_cleanup.search_low_scores",return_value=fake):
            result = reader_cleanup_payload({})
        self.assertEqual(len(result["items"]),3)
        self.assertTrue(all("!xxl" not in q["search"].split("&") for q in result["items"]))
        self.assertEqual(result["verified_query_count"],2)
        self.assertNotIn(result["quick_query"] if "quick_query" in result else "201&cp-1500",
                         [x["search"] for x in result["items"]])
        self.assertTrue(all(len(x["search"])<=2000 for x in result["items"]))


    def test_excludes_entire_cp_sensitive_species_from_android_search(self):
        # Spritzee is below 70, but Aromatisse has a strong PvP score.
        # This fixture yields a genuine CP-dependent threshold in the old mode.
        catalog = {
            "spritzee": {"name": "Spritzee", "dex": 682,
                         "baseStats": {"atk": 100, "def": 100, "hp": 100}},
            "aromatisse": {"name": "Aromatisse", "dex": 683,
                           "baseStats": {"atk": 240, "def": 240, "hp": 240}},
            "unown": {"name": "Unown", "dex": 201},
        }
        original = search_low_scores(
            {"mode": "practical", "exclude_favorites": False}, catalog
        )
        self.assertTrue(any(
            "Spritzee" in row["query"] for row in original["queries"]
        ))
        self.assertTrue(any(
            row["name"] == "シュシュプ"
            for row in original["evolution_high_cp_exceptions"]
        ))

        safe = search_low_scores(
            {"mode": "practical", "exclude_favorites": False,
             "exclude_cp_dependent": True}, catalog
        )
        self.assertFalse(any(
            "Spritzee" in row["query"] for row in safe["queries"]
        ))
        self.assertEqual(safe["evolution_high_cp_count"], 0)
        self.assertTrue(any(
            row["name"] == "シュシュプ" and row["minimum_cp"] > 1
            for row in safe["cp_dependent_excluded"]
        ))
        self.assertEqual(
            safe["selected_count"],
            safe["searchable_count"] + safe["manual_review_count"]
            + safe["evolution_protected_count"] + safe["cp_dependent_excluded_count"],
        )

        exported = reader_cleanup_payload(catalog)
        self.assertTrue(exported["cp_dependent_excluded_count"] >= 1)
        self.assertTrue(exported["cp_dependent_excluded_species_count"] >= 1)
        self.assertFalse(any(
            "Spritzee" in item["search"] for item in exported["items"]
        ))
        self.assertTrue(all(
            "&cp-1500" in item["search"]
            for item in exported["items"]
        ))
        self.assertFalse(any(
            "!favorite" in item["search"] for item in exported["items"]
        ))

    def test_reader_preserves_explicit_positive_size_query(self):
        from unittest.mock import patch
        fake = {"source_date":"test", "queries":[{"query":"Pumpkaboo&xxl&cp-1500"}],
                "unranked_queries":[], "unranked_review":[], "unranked_review_count":0,
                "searchable_count":1, "exclusion_reasons":{}}
        with patch("pvpoke_reader_cleanup.search_low_scores",return_value=fake):
            result=reader_cleanup_payload({})
            self.assertEqual(result['items'][0]['search'],'Pumpkaboo&xxl&cp-1500')
            self.assertFalse(result['excluded_xxl'])

    def test_invalid_cp_dependent_flag_and_default_behavior(self):
        with self.assertRaises(ValueError):
            search_low_scores({"exclude_cp_dependent": "true"})
        # Diagnostic mode stays unchanged unless the reader explicitly opts in.
        standard = search_low_scores()
        self.assertEqual(standard["cp_dependent_excluded_count"], 0)
        # Tests with a complete species/stat catalog above cover the actual
        # CP exception; an empty catalog cannot prove any CP lower bound.

if __name__=="__main__":
    unittest.main()



class BooleanCompactionTests(unittest.TestCase):
    def test_shadow_and_region_partition_merge_without_other_species(self):
        from pvpoke_go_query_compact import compact_search_groups
        rows = [
            {"query": "A,B&!shadow&!alola&cp-1500"},
            {"query": "A&shadow&!alola&cp-1500"},
            {"query": "A&!shadow&alola&cp-1500"},
            {"query": "A&shadow&alola&cp-1500"},
        ]
        out = compact_search_groups(rows)
        self.assertEqual({x["query"] for x in out},
            {"A&cp-1500", "B&!alola&!shadow&cp-1500"})
        self.assertEqual(sum(x["species_count"] for x in out), 2)

    def test_different_cp_bounds_never_merge(self):
        from pvpoke_go_query_compact import compact_search_groups
        rows = [
            {"query": "A&!shadow&cp1000-1500"},
            {"query": "A&shadow&cp1100-1500"},
            {"query": "B&!shadow&cp-1500"},
            {"query": "B&shadow&cp-1500"},
        ]
        actual = {r["query"] for r in compact_search_groups(rows)}
        self.assertEqual(actual, {"A&!shadow&cp1000-1500",
                                  "A&shadow&cp1100-1500", "B&cp-1500"})

    def test_long_groups_split_below_go_input_limit(self):
        from pvpoke_go_query_compact import compact_search_groups
        query = ",".join("Candidate" + str(i) for i in range(250)) + "&!shadow&cp-1500"
        result = compact_search_groups([{"query": query}])
        self.assertGreater(len(result), 1)
        self.assertEqual(sum(x["species_count"] for x in result), 250)
        self.assertTrue(all(len(x["query"]) <= 950 for x in result))

    def test_boolean_union_equivalent_on_status_region_and_cp_boundaries(self):
        from pvpoke_go_query_compact import compact_search_groups
        rows = [
            {"query": "A,C&!shadow&!alola&cp-1500"},
            {"query": "A&shadow&!alola&cp-1500"},
            {"query": "A&!shadow&alola&cp-1500"},
            {"query": "A&shadow&alola&cp-1500"},
            {"query": "B&shadow&cp1000-1500"},
            {"query": "B&!shadow&cp1250-1500"},
        ]
        result = compact_search_groups(rows)
        def matched(q, name, shadow, alola, cp):
            names, *conditions = q.split("&")
            if name not in names.split(","):
                return False
            for term in conditions:
                if term == "shadow" and not shadow: return False
                if term == "!shadow" and shadow: return False
                if term == "alola" and not alola: return False
                if term == "!alola" and alola: return False
                if term.startswith("cp"):
                    lo, hi = term[2:].split("-")
                    if not (int(lo) if lo else 0) <= cp <= (int(hi) if hi else 999999):
                        return False
            return True
        for name in ("A","B","C","D"):
            for shadow in (False,True):
                for alola in (False,True):
                    for cp in (1,999,1000,1249,1250,1500,1501):
                        before = any(matched(r["query"],name,shadow,alola,cp) for r in rows)
                        after = any(matched(r["query"],name,shadow,alola,cp) for r in result)
                        self.assertEqual(before, after, (name, shadow, alola, cp))


# Latest one-query contract: the historical multi-query diagnostics above remain
# available for comparison; the public reader endpoint uses this new contract.
from pvpoke_cleanup_ranking import build_snapshot, payload, RankingCache, search_query

def snapshot(normal=None, mega=None):
    gm = [{'speciesId': 'a', 'dex': 1, 'released': True, 'family': {'evolutions': ['b']}},
          {'speciesId': 'b', 'dex': 2, 'released': True},
          {'speciesId': 'b_mega', 'dex': 2, 'released': True},
          {'speciesId': 'c', 'dex': 3, 'released': True},
          {'speciesId': 'd', 'dex': 4, 'released': True},
          {'speciesId': 'delibird', 'dex': 225, 'released': True},
          {'speciesId': 'future', 'dex': 226, 'released': False}]
    return build_snapshot(normal or [{'speciesId': 'a', 'score': 40}, {'speciesId': 'c', 'score': 69.9}, {'speciesId': 'd', 'score': 70}],
                          mega or [{'speciesId': 'b_mega', 'score': 70}], gm, [], 'a'*40, '2026-12-09')


class CleanupTests(unittest.TestCase):
    def test_query_includes_unranked_and_curr_only(self):
        result = payload(snapshot())
        self.assertEqual(result['items'], [{'search': '3,225&!#curr', 'confidence': 'unranked_review'}])
        self.assertEqual(result['unranked_dex'], [225])
        self.assertEqual(result['selected_count'], 2)
        self.assertEqual(search_query([3, 4, 5, 225]), '3-5,225&!#curr')

    def test_invalid_ranking(self):
        for row in [{'speciesId': 'a', 'score': float('nan')}, {'speciesId': 'a', 'score': True}, {'speciesId': 'bad', 'score': 1}]:
            with self.assertRaises(ValueError):
                snapshot(normal=[row])

    def test_failure_retains_old_snapshot(self):
        def bad(_):
            raise OSError('offline')
        cache = RankingCache(snapshot(), loader=bad, clock=lambda: 100)
        result = cache.get(force=True)
        self.assertEqual(result['ranking_status'], 'fallback')
        self.assertEqual(result['items'], payload(snapshot())['items'])

    def test_update_and_rate_limit(self):
        calls = []
        changed = snapshot(mega=[{'speciesId': 'b_mega', 'score': 69.9}])
        def load(_):
            calls.append(1)
            return changed
        cache = RankingCache(snapshot(), loader=load, clock=lambda: 100)
        result = cache.get(force=True)
        self.assertEqual(result['added_dex'], [1, 2])
        self.assertEqual(result['items'][0]['search'], '1-3,225&!#curr')
        cache.get(force=True)
        self.assertEqual(len(calls), 1)

    def test_bundled_latest_seed(self):
        import json
        from pvpoke_cleanup_ranking import SEED, selected_dex
        seed = json.loads(SEED.read_text(encoding='utf-8'))
        result = payload(seed)
        self.assertEqual(seed['source_date'], '2026-12-09')
        self.assertEqual(seed['counts'], [1157, 1221])
        self.assertEqual(len(selected_dex(seed)), 233)
        self.assertEqual(result['unranked_review_count'], 81)
        self.assertIn(225, selected_dex(seed))
        self.assertEqual(len(result['items'][0]['search']), 656)


class LatestRankingPersistenceTests(unittest.TestCase):
    def test_restart_and_failed_refresh_preserve_snapshot(self):
        import tempfile
        from pathlib import Path
        from pvpoke_cleanup_ranking import candidate_dex
        seed = snapshot()
        changed = snapshot(mega=[{'speciesId': 'b_mega', 'score': 69.9}])
        changed['source_date'] = '2026-12-10'
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'cache.json'
            cache = RankingCache(seed, loader=lambda _: changed, clock=lambda: 100, storage=path)
            result = cache.get(force=True)
            self.assertEqual(result['candidate_query'], '4&!#curr')
            self.assertEqual(result['candidate_count'], 1)
            self.assertEqual(candidate_dex(seed), {1, 2, 4})
            def offline(_):
                raise OSError('offline')
            restarted = RankingCache(seed, loader=offline, clock=lambda: 100, storage=path)
            actual = restarted.get(force=True)
            self.assertEqual(actual['source_date'], '2026-12-10')
            self.assertEqual(actual['items'], result['items'])
            self.assertEqual(actual['added_dex'], [1, 2])
            self.assertEqual(actual['ranking_status'], 'fallback')

    def test_corrupt_cache_and_failed_atomic_replace(self):
        import tempfile
        from pathlib import Path
        from pvpoke_cleanup_persistence import load_cache, save_cache
        seed = snapshot()
        changed = snapshot()
        changed['source_date'] = '2026-12-10'
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'cache.json'
            path.write_text('{')
            self.assertEqual(load_cache(path, seed), (seed, None))
            save_cache(path, seed, None)
            with patch('pvpoke_cleanup_persistence.os.replace', side_effect=OSError('test')):
                with self.assertRaises(OSError):
                    save_cache(path, changed, seed)
            self.assertEqual(load_cache(path, seed), (seed, None))
            self.assertEqual(list(Path(d).iterdir()), [path])

    def test_candidate_and_cleanup_are_disjoint_and_complete_for_seed(self):
        import json
        from pvpoke_cleanup_ranking import SEED, selected_dex, candidate_dex
        seed = json.loads(SEED.read_text(encoding='utf-8'))
        a, b = selected_dex(seed), candidate_dex(seed)
        self.assertFalse(a & b)
        self.assertEqual(a | b, {d for d, _, _, released in seed['rows'] if released})
        self.assertNotIn(225, b)
        self.assertLessEqual(len(payload(seed)['candidate_query']), 2000)
