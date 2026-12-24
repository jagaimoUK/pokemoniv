from tools.verify_flashcard_catalog import *

import copy
import unittest

def finalize(obj):
    value=copy.deepcopy(obj);value.pop("revision",None)
    value["revision"]=sha(canonical(value))
    return canonical(value)

def make_fixture(remove=False):
    rows=[{"speciesId":s,"speciesName":s.upper(),"fastMoves":["F"],"chargedMoves":["X","Y"],"tags":[]} for s in ("a","b") if not(remove and s=="b")]
    gm={"timestamp":"2026-12-24 00:00:00","pokemon":rows,"moves":[{"moveId":"F","name":"Fast","energyGain":8,"turns":2},{"moveId":"X","name":"X","energy":35},{"moveId":"Y","name":"Y","energy":50}]}
    ranking=[{"speciesId":s["speciesId"],"moveset":["F","X","Y"],"score":90} for s in rows]
    raw={"gamemaster.json":canonical(gm),"move_names.csv":"move_id,local_language_id,name\n1,9,Fast\n1,1,はやい\n".encode(),
         "legacy.csv":b"a,F,X,Y\n","presets.json":canonical({"items":[{"id":"pvpoke:great","name":"Great","csv":"a,F,X,Y\n"},{"id":"pvpoke:disabled","name":"Disabled","available":False}]})}
    raw.update({f"rankings-{cap}.json":canonical(ranking) for cap in CAPS})
    manifest={k:{"repo":repo,"path":path,"commit":"a"*40 if repo=="pvpoke/pvpoke" else "b"*40,"sha256":sha(raw[k])} for k,(repo,path) in FILES.items()}
    rank_rows=[{"species":r["speciesId"],"fast":["F"],"charged":["X","Y"],"score":90} for r in ranking]
    catalog={"version":1,"retrieved":"2026-12-24","timestamp":gm["timestamp"],"sources":{"sha256":{k:manifest[k]["sha256"] for k in RAW}},
             "species":{r["speciesId"]:{"name":r["speciesName"],"ja":r["speciesName"],"aliases":[],"fast":["F"],"charged":["X","Y"]} for r in rows},
             "moves":{"F":{"name":"Fast","ja":"はやい","gain":8,"cost":0,"turns":2},"X":{"name":"X","ja":"X","gain":0,"cost":35,"turns":0},"Y":{"name":"Y","ja":"Y","gain":0,"cost":50,"turns":0}},
             "leagues":[{"id":f"rank:{cap}","name":name,"rows":copy.deepcopy(rank_rows),"unavailable":[]} for cap,name in zip(CAPS,NAMES)],
             "decks":[{"id":"meta:legacy","name":"これまでのカスタムメタ","source":"meta","rows":[{"species":"a","fast":["F"],"charged":["X","Y"]}]},
                      {"id":"meta:pvpoke:great","name":"Great","source":"meta","rows":[{"species":"a","fast":["F"],"charged":["X","Y"]}]}]}
    return raw,manifest,finalize(catalog)

class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.raw,self.manifest,self.catalog=make_fixture()
    def reject(self, edit):
        altered=load(self.catalog);edit(altered)
        with self.assertRaises(Invalid):
            verify_coverage(finalize(altered),self.raw,self.manifest)
    def test_baseline_small_allowed_no_count_threshold(self):
        verify_coverage(self.catalog,self.raw,self.manifest)
    def test_partial_species(self):
        self.reject(lambda c:c["species"].pop("b"))
    def test_partial_rank(self):
        self.reject(lambda c:c["leagues"][0]["rows"].pop())
    def test_fabricated_unavailable(self):
        def edit(c):
            c["leagues"][0]["rows"].pop();c["leagues"][0]["unavailable"].append("b")
        self.reject(edit)
    def test_rank_duplicate(self):
        self.reject(lambda c:c["leagues"][0]["rows"].append(c["leagues"][0]["rows"][0]))
    def test_rank_score(self):
        self.reject(lambda c:c["leagues"][0]["rows"][0].__setitem__("score",91))
    def test_move_pool(self):
        self.reject(lambda c:c["species"]["a"]["charged"].pop())
    def test_preset_missing(self):
        self.reject(lambda c:c["decks"].pop())
    def test_move_energy(self):
        self.reject(lambda c:c["moves"]["X"].__setitem__("cost",40))
    def test_duplicate_raw_rank(self):
        raw=copy.deepcopy(self.raw);m=copy.deepcopy(self.manifest);rows=load(raw["rankings-1500.json"]);rows.append(rows[0]);raw["rankings-1500.json"]=canonical(rows);m["rankings-1500.json"]["sha256"]=sha(raw["rankings-1500.json"])
        with self.assertRaisesRegex(Invalid,"duplicate ID"):
            verify_coverage(self.catalog,raw,m)
    def test_source_hash_and_mix(self):
        raw=copy.deepcopy(self.raw);raw["move_names.csv"]+=b"x"
        with self.assertRaisesRegex(Invalid,"source byte hash mismatch"):
            verify_coverage(self.catalog,raw,self.manifest)
        m=copy.deepcopy(self.manifest);m["rankings-1500.json"]["commit"]="f"*40
        with self.assertRaisesRegex(Invalid,"mixed source revision"):
            verify_coverage(self.catalog,self.raw,m)
    def test_review_legitimate_removal_and_stale_rejection(self):
        old=review_receipt(self.catalog,self.catalog,self.raw,self.manifest)
        raw,m,new=make_fixture(remove=True)
        r=review_receipt(new,self.catalog,raw,m)
        self.assertEqual(r["delta"]["species"]["removed"],["b"])
        self.assertEqual(r["delta"]["rankings"]["rank:1500"]["removed"],["b"])
        with self.assertRaises(Invalid):verify_review(new,self.catalog,raw,m,old)
        verify_review(new,self.catalog,raw,m,r)
        altered=load(new);altered["retrieved"]="2026-12-25"
        with self.assertRaises(Invalid):verify_review(finalize(altered),self.catalog,raw,m,r)
    def test_duplicate_json_object(self):
        with self.assertRaisesRegex(Invalid,"duplicate JSON key"):load(b'{"x":1,"x":2}')
if __name__=="__main__":
    unittest.main()
