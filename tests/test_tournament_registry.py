"""Private tournament registry: isolated DB + actual same-origin HTTP + provider mock."""
from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pvpoke_tournament_ai import REPORT_SCHEMA_REGISTERED, server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry
from test_tournament_gateway import remote
import test_tournament_vertex_admin_review as review


SPECIES = ["azumarill", "registeel", "lanturn", "skarmory", "altaria", "medicham"]
SLOTS = [{"species": species, "fast": "BUBBLE" if species=="azumarill" else None,
          "charged1": "PLAY_ROUGH" if species=="azumarill" else None, "charged2": None}
         for species in SPECIES]
CAT = {"ready": True, "species": {species: {"fastMoves": [], "chargedMoves": []} for species in SPECIES},
       "moves": {"BUBBLE":{"name":"Bubble","name_ja":"あわ"}, "PLAY_ROUGH":{"name":"Play Rough","name_ja":"じゃれつく"},
                 "ICE_BEAM":{"name":"Ice Beam","name_ja":"れいとうビーム"}}}
CAT["species"]["azumarill"] = {"name":"Azumarill", "aliases":["マリルリ"], "fastMoves":["BUBBLE"],
                               "chargedMoves":["PLAY_ROUGH","ICE_BEAM"]}
CAT["species"]["altaria"]["aliases"]=["チルタリス"]
PARTY = '"練習相手,A",マリルリ|あわ|じゃれつく,registeel,lanturn,skarmory,チルタリス,medicham'


class RegistryStore(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.store = TournamentRegistry(self.path,lambda:CAT)
        self.owner = server_actor(private_root_key=True)
        self.other = server_actor(verified_subject="separate",authorized_admin_subject="separate")

    def call(self,operation,**kwargs):
        return self.store.request(self.owner,{"operation":operation,**kwargs})

    def test_persistence_versions_and_same_name_not_auto_combined(self):
        one = self.call("save-roster",name="相手A",slots=SLOTS)
        duplicate = self.call("save-roster",name="相手A",slots=SLOTS)
        self.assertNotEqual(one["opponent_id"],duplicate["opponent_id"])
        updated = deepcopy(SLOTS); updated[0]["charged1"]="ICE_BEAM"
        new = self.call("save-roster",name="相手A",slots=updated,opponent_id=one["opponent_id"])
        self.assertEqual(new["opponent_id"],one["opponent_id"])
        self.assertNotEqual(new["roster_id"],one["roster_id"])
        self.assertEqual(new,self.call("save-roster",name="相手A",slots=updated,opponent_id=one["opponent_id"]))
        self.store = TournamentRegistry(self.path,lambda:CAT)
        rows = self.call("list-opponents")["opponents"]
        self.assertEqual([len(x["rosters"]) for x in rows],[1,2])
        self.assertEqual(rows[1]["rosters"][1]["slots"][0]["charged1"],"PLAY_ROUGH")
        self.assertEqual(self.store.request(self.other,{"operation":"list-opponents"}),{"opponents":[]})
        with self.assertRaises(Denied):
            self.store.request(self.other,{"operation":"list-series","roster_id":one["roster_id"]})

    def test_pgtm_weather_ball_uses_only_selected_form_legal_variant(self):
        catalog = deepcopy(CAT)
        catalog["species"].update({
            "ninetales_shadow": {"fastMoves": [], "chargedMoves": ["WEATHER_BALL_FIRE","ENERGY_BALL"]},
            "ninetales_alolan_shadow": {"fastMoves": [], "chargedMoves": ["WEATHER_BALL_ICE","CHILLING_WATER"]},
        })
        catalog["moves"].update({
            "WEATHER_BALL_FIRE":{"name":"Weather Ball (Fire)"},
            "WEATHER_BALL_ICE":{"name":"Weather Ball (Ice)"},
            "ENERGY_BALL":{"name":"Energy Ball","name_ja":"エナジーボール"},
            "CHILLING_WATER":{"name":"Chilling Water","name_ja":"ひやみず"},
        })
        self.store = TournamentRegistry(self.path, lambda:catalog)
        base = "検証相手,ninetales_shadow||ウェザーボール|エナジーボール|1496,ninetales_alolan_shadow||Weather Ball|ひやみず|1498,registeel,lanturn,skarmory,altaria"
        preview = self.call("import-rosters",csv=base,preview=True)
        self.assertEqual(preview["errors"],[])
        self.assertEqual([(v["charged1"],v["cp"]) for v in preview["entries"][0]["slots"][:2]],
                         [("WEATHER_BALL_FIRE",1496),("WEATHER_BALL_ICE",1498)])
        typed = base.replace("ウェザーボール","ウェザーボール（ほのお）")
        self.assertEqual(self.call("import-rosters",csv=typed,preview=True)["entries"],preview["entries"])
        bad = base.replace("ウェザーボール","ウェザーボール（こおり）")
        self.assertEqual(len(self.call("import-rosters",csv=bad,preview=False)["errors"]),1)
        self.assertEqual(self.call("list-opponents"),{"opponents":[]})
        catalog["species"]["ninetales_shadow"]["chargedMoves"].append("WEATHER_BALL_ICE")
        self.assertEqual(len(self.call("import-rosters",csv=base,preview=True)["errors"]),1)

    def test_csv_quote_move_alias_legacy_and_row_errors(self):
        draft = self.call("import-rosters",csv=PARTY+'\n相手B,unknown',preview=True)
        self.assertEqual(draft["errors"][0]["row"],2)
        self.assertEqual(draft["entries"][0],{"name":"練習相手,A","slots":SLOTS})
        self.assertEqual(self.call("list-opponents"),{"opponents":[]})
        self.assertEqual(len(self.call("import-rosters",csv=PARTY+"\n"+PARTY,preview=False)["saved"]),2)
        legacy="相手名,ポケモン名,通常技,ゲージ技1,ゲージ技2\n"+"\n".join("相手C,"+r+",,," for r in SPECIES)
        self.assertFalse(self.call("import-rosters",csv=legacy,preview=True)["errors"])
        unavailable=PARTY.replace("じゃれつく","未確認")
        self.assertEqual(self.call("import-rosters",csv=unavailable,preview=False)["errors"][0]["row"],1)
        self.assertEqual(len(self.call("list-opponents")["opponents"]),2)

    def test_csv_optional_cp_preview_persistence_and_old_row_compatibility(self):
        raw=PARTY.replace("じゃれつく", "じゃれつく||ＣＰ１５００").replace("registeel", "registeel||||10")
        preview=self.call("import-rosters",csv=raw,preview=True)
        expected=deepcopy(SLOTS); expected[0]["cp"]=1500; expected[1]["cp"]=10
        self.assertEqual(preview,{"entries":[{"name":"練習相手,A","slots":expected}],"errors":[]})
        self.assertEqual(self.call("list-opponents"),{"opponents":[]})
        saved=self.call("import-rosters",csv=raw,preview=False)["saved"][0]
        self.store=TournamentRegistry(self.path,lambda:CAT)
        self.assertEqual(self.call("list-opponents")["opponents"][0]["rosters"][0]["slots"],expected)
        self.assertEqual(self.call("save-roster",name="練習相手,A",slots=expected,opponent_id=saved["opponent_id"]),saved)
        for marker in ("", "?", "不明"):
            unknown=PARTY.replace("registeel","registeel||||"+marker)
            self.assertEqual(self.call("import-rosters",csv=unknown,preview=True)["entries"][0]["slots"],SLOTS)

    def test_csv_invalid_cp_reports_slot_and_does_not_partially_store(self):
        for bad in ("9","100000","1500.0","-2","abc","1498|junk"):
            with self.subTest(cp=bad):
                raw=PARTY+"\n"+PARTY.replace("registeel","registeel||||"+bad)
                result=self.call("import-rosters",csv=raw,preview=False)
                self.assertEqual(result["errors"][0]["row"],2)
                self.assertIn("2枠目",result["errors"][0]["message"])
                self.assertEqual(self.call("list-opponents"),{"opponents":[]})
        for bad in (True,[],14.5):
            slots=deepcopy(SLOTS);slots[0]["cp"]=bad
            result=self.call("save-roster",name="相手",slots=slots)
            self.assertIn("1枠目",result["errors"][0]["message"])

    def test_bo3_partial_choices_immutable_conflict_and_no_forced_third(self):
        rid = self.call("save-roster",name="相手A",slots=SLOTS)["roster_id"]
        pending = self.call("save-game",roster_id=rid,lead=None,bench=[3,None],outcome=None)
        key = pending["series_id"]
        next_game = self.call("save-game",roster_id=rid,series_id=key,lead=1,bench=[3,2],outcome="win")
        self.assertEqual(next_game["game"],2)
        self.assertEqual(next_game,self.call("save-game",roster_id=rid,series_id=key,game=2,lead=1,bench=[2,3],outcome="win"))
        with self.assertRaises(Denied) as err:
            self.call("save-game",roster_id=rid,series_id=key,game=2,lead=1,bench=[2,3],outcome="loss")
        self.assertEqual(err.exception.status,409)
        games=self.call("list-series",roster_id=rid)["series"][0]["games"]
        self.assertEqual([x["outcome"] for x in games],[None,"win"])
        self.assertEqual(games[0]["bench"],[3,None])

    def test_csv_numbered_multiple_sets_reimport_retains_gap_and_invalid_is_atomic(self):
        rid = self.call("save-roster",name="相手A",slots=SLOTS)["roster_id"]
        pattern="セット番号,試合番号,先発,控え1,控え2,勝敗\n1,1,マリルリ,registeel,?,勝ち\n1,3,?,registeel,?,負け\n2,1,azumarill,registeel,?,引分"
        saved=self.call("import-games",roster_id=rid,csv=pattern,preview=False)["saved"]
        self.assertEqual(self.call("import-games",roster_id=rid,csv=pattern,preview=False)["saved"],saved)
        series=self.call("list-series",roster_id=rid)["series"]
        self.assertEqual([[g["game"] for g in s["games"]] for s in series],[[1,3],[1]])
        self.assertTrue(self.call("import-games",roster_id=rid,csv="azumarill,invalid,?,勝ち",preview=False)["errors"])
        self.assertEqual(self.call("list-series",roster_id=rid)["series"],series)

    def test_bulk_rejects_same_name_without_roster_then_keeps_people_and_events_distinct(self):
        one=self.call("save-roster",name="相手",slots=SLOTS)
        two=self.call("save-roster",name="相手",slots=SLOTS)
        ambig="相手名,セット番号,試合番号,先発,控え1,控え2,勝敗\n相手,1,1,azumarill,registeel,?,勝ち"
        result=self.call("import-games",csv=ambig,preview=False)
        self.assertEqual(result["counts"],{"valid":0,"invalid":1,"unassigned":0})
        self.assertEqual(result["errors"][0]["row"],2)
        self.assertEqual(self.call("list-series",roster_id=one["roster_id"])["series"],[])
        header="相手名,編成ID,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗"
        def line(row,event,outcome):
            return "相手,"+row["roster_id"]+","+event+",1,1,azumarill,registeel,?,"+outcome
        raw="\n".join([header,line(one,"sample_A","勝ち"),line(two,"sample_A","負け"),line(one,"sample_B","引分")])
        preview=self.call("import-games",csv=raw,preview=True)
        self.assertEqual(preview["counts"]["valid"],3)
        self.assertEqual(self.call("list-series",roster_id=one["roster_id"])["series"],[])
        result=self.call("import-games",csv=raw,preview=False)
        self.assertEqual(self.call("import-games",csv=raw,preview=False),result)
        one_sets=self.call("list-series",roster_id=one["roster_id"])["series"]
        two_sets=self.call("list-series",roster_id=two["roster_id"])["series"]
        self.assertEqual([x["games"][0]["outcome"] for x in one_sets],["win","draw"])
        self.assertEqual(two_sets[0]["games"][0]["outcome"],"loss")
        known=result["saved"][0]["series_id"]
        foreign="roster_id,series_id,game,lead,bench1,bench2\n"+two["roster_id"]+","+known+",2,azumarill,?,?"
        bad=self.call("import-games",csv=foreign,preview=False)
        self.assertEqual(bad["errors"][0]["row"],2)
        self.assertEqual(self.call("list-series",roster_id=two["roster_id"])["series"],two_sets)

    def test_bulk_keeps_unknown_rows_without_making_fake_sets_and_refuses_mixed_invalid_batch(self):
        one=self.call("save-roster",name="相手A",slots=SLOTS)
        updated=deepcopy(SLOTS); updated[0]["charged1"]="ICE_BEAM"
        second=self.call("save-roster",name="相手A",slots=updated,opponent_id=one["opponent_id"])
        header="相手名,編成ID,セット番号,試合番号,先発,控え1,控え2,勝敗"
        rows=[header,
              "相手A,"+one["roster_id"]+",?,?,?,registeel,?,引分",
              "相手A,"+one["roster_id"]+",?,?,?,registeel,?,引分",
              "相手A,"+one["roster_id"]+",2,?,azumarill,?, ?,負け",
              "相手A,"+second["roster_id"]+",2,3,azumarill,registeel,?,勝ち"]
        raw="\n".join(rows)
        invalid=self.call("import-games",csv=raw+"\n相手A,,2,1,azumarill,?, ?,勝ち",preview=False)
        self.assertEqual(invalid["counts"],{"valid":4,"invalid":1,"unassigned":3})
        self.assertEqual(self.call("list-series",roster_id=one["roster_id"]),{"series":[]})
        result=self.call("import-games",csv=raw,preview=False)
        self.assertEqual(self.call("import-games",csv=raw,preview=False),result)
        old=self.call("list-series",roster_id=one["roster_id"])
        self.assertEqual(old["series"],[])
        self.assertEqual([r["series"] for r in old["unassigned"]],[None,None,2])
        self.assertEqual([r["game"] for r in old["unassigned"]],[None,None,None])
        self.assertEqual([r["outcome"] for r in old["unassigned"]],["draw","draw","loss"])
        self.assertEqual(self.call("list-series",roster_id=second["roster_id"])["series"][0]["games"][0]["game"],3)


class RegistryHTTP(review.VertexAdminReviewTests):
    def setUp(self):
        super().setUp()
        remote.backend._request.return_value=CAT

    def test_registry_uses_same_origin_and_never_starts_vendor(self):
        valid={"operation":"save-roster","name":"相手A","slots":SLOTS}
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            self.assertEqual(self._post(valid,Authorization="")[0],401)
            self.assertEqual(self._post(valid,Origin="https://elsewhere.invalid")[0],403)
            self.assertIn("roster_id",self._post(valid)[1])
            self.assertEqual(len(self._post({"operation":"list-opponents"})[1]["opponents"]),1)
        self.vertex.assert_not_called()

    def test_authenticated_roster_csv_cp_preview_and_save(self):
        raw=PARTY.replace("registeel","registeel||||1498")
        body={"operation":"import-rosters","csv":raw,"preview":True}
        self.assertEqual(self._post(body,Authorization="")[0],401)
        code,preview=self._post(body)
        self.assertEqual((code,preview["entries"][0]["slots"][1]["cp"]),(200,1498))
        self.assertEqual(self._post({"operation":"list-opponents"})[1]["opponents"],[])
        code,saved=self._post({**body,"preview":False})
        self.assertEqual(code,200)
        record=self._post({"operation":"list-opponents"})[1]["opponents"][0]["rosters"][0]
        self.assertEqual(record["id"],saved["saved"][0]["roster_id"])
        self.assertEqual(record["slots"][1]["cp"],1498)
        self.vertex.assert_not_called()

    def test_registered_v2_provider_receives_moves_and_outcomes_not_local_ids(self):
        slots=deepcopy(SLOTS);slots[0]["cp"]=1497
        one=self._post({"operation":"save-roster","name":"非公開相手X","slots":slots})[1]
        two=self._post({"operation":"save-roster","name":"非公開相手X","slots":SLOTS})[1]
        report=deepcopy(self.body["report"])
        report["schema"]=REPORT_SCHEMA_REGISTERED
        report["opponent_moves"]=[{k:s[k] for k in ("fast","charged1","charged2")} for s in SLOTS]
        report["observations"]["matches"][0]["outcome"]="win"
        body=dict(self.body, report=report, private_roster_id=one["roster_id"])
        illegal=deepcopy(body); illegal["report"]["opponent_moves"][0]["fast"]="SPURIOUS"
        self.assertEqual(self._post(illegal)[0],409)
        self.assertEqual(self._post({**illegal,"private_roster_id":None})[0],422)
        self.vertex.assert_not_called()
        code,result=self._post(body)
        self.assertEqual((code,result.get("status"),result.get("history_saved")),(200,"complete",True),result)
        content=str(self.fixture.queries)
        for secret in [one["opponent_id"],one["roster_id"],"非公開相手X"]:
            self.assertNotIn(secret,content)
        self.assertNotIn("1497",content)
        self.assertIn("PLAY_ROUGH",content)
        self.assertIn("win",content)
        first=self._post({"operation":"list-history","page":0,"opponent_id":one["opponent_id"]})[1]
        self.assertEqual(first["entries"][0]["roster_id"],one["roster_id"])
        self.assertFalse(self._post({"operation":"list-history","page":0,"opponent_id":two["opponent_id"]})[1]["entries"])


for _name in vars(review.VertexAdminReviewTests):
    if _name.startswith("test_"):
        setattr(RegistryHTTP,_name,None)
