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

    def test_new_competition_two_headerless_batches_six_opponents_and_replay(self):
        request=dict(name="合成の杯",date="2026-12-17")
        event=self.call("save-event",**request)["event"]
        self.assertEqual(self.call("save-event",**request)["event"],event)
        self.assertEqual({"events":[event]},self.call("list-events"))
        self.assertEqual({"events":[]},self.store.request(self.other,{"operation":"list-events"}))
        event_id=event["event_id"]
        counts=[3,3,3,2,2,2]
        parties="\n".join(f'相手{i},'+",".join(SPECIES) for i in range(6))
        games="\n".join(f'相手{i},{i+1},{g},?,registeel,lanturn,'+
                       ("loss" if n==3 and g==1 else "win")
                       for i,n in enumerate(counts) for g in range(1,n+1))
        prepare=lambda op,data,preview:self.call(op,csv=data,preview=preview,event_id=event_id)
        self.assertEqual(len(prepare("import-rosters",parties,True)["entries"]),6)
        rosters=prepare("import-rosters",parties,False)
        self.assertEqual(len(rosters["saved"]),6)
        self.assertEqual(rosters,prepare("import-rosters","opponent,P1,P2,P3,P4,P5,P6\n"+parties,False))
        self.assertEqual(sum(len(p["rosters"][0]["slots"]) for p in self.call("list-opponents")["opponents"]),36)
        self.assertEqual(prepare("import-games",games,True)["counts"],{"valid":15,"invalid":0,"unassigned":0})
        saved=prepare("import-games",games,False)
        self.assertEqual(len(saved["saved"]),15)
        self.assertEqual(saved,prepare("import-games","opponent,series,game,lead,bench1,bench2,outcome\n"+games,False))
        lists=[self.call("list-series",roster_id=r["roster_id"])["series"] for r in rosters["saved"]]
        self.assertEqual([len(group[0]["games"]) for group in lists],counts)
        self.assertTrue(all(g[0]["event_id"]==event_id and g[0]["event_name"]==event["name"] for g in lists))
        self.assertTrue(all(x["lead"] is None for group in lists for x in group[0]["games"]))
        outside=self.call("save-event",name="別の大会")["event"]["event_id"]
        explicit=f"相手0,{outside},2,1,?,registeel,lanturn,loss"
        other=prepare("import-games",explicit,False)["saved"][0]
        self.assertEqual(self.call("list-series",roster_id=other["roster_id"])["series"][-1]["event_id"],outside)
        with self.assertRaises(Denied):
            self.store.request(self.other,{"operation":"import-rosters","csv":parties,"preview":True,"event_id":event_id})

    def test_event_only_disambiguates_when_one_scope_match_and_preserves_old_roster(self):
        e1=self.call("save-event",name="大会1",date="2026-12-17")["event"]["event_id"]
        e2=self.call("save-event",name="大会2")["event"]["event_id"]
        r1=self.call("save-roster",name="同名",slots=SLOTS,event_id=e1)
        r2=self.call("save-roster",name="同名",slots=SLOTS,event_id=e2)
        g1=self.call("save-game",roster_id=r1["roster_id"],event_id=e1,round_label="予選2",played_on="2026-12-18",
            lead=None,bench=[1,2],outcome="win",game=1)
        first=self.call("list-series",roster_id=r1["roster_id"])["series"][0]
        self.assertEqual((first["round_label"],first["played_on"],first["event_id"]),("予選2","2026-12-18",e1))
        with self.assertRaises(Denied):
            self.call("save-game",roster_id=r1["roster_id"],series_id=g1["series_id"],event_id=e2,
                lead=None,bench=[1,2],outcome="loss",game=2)
        csv="同名,1,1,?,registeel,lanturn,loss"
        unique=self.call("import-games",csv=csv,event_id=e2,preview=True)
        self.assertEqual(unique["entries"][0]["roster_id"],r2["roster_id"])
        correction=deepcopy(SLOTS)
        correction[0].update(cp=1491,charged1="ICE_BEAM")
        newer=self.call("save-roster",name="同名",slots=correction,opponent_id=r1["opponent_id"],event_id=e1)
        self.assertNotEqual(newer["roster_id"],r1["roster_id"])
        self.assertEqual(self.call("list-series",roster_id=r1["roster_id"])["series"],[first])
        self.assertEqual(self.call("list-series",roster_id=newer["roster_id"])["series"],[])
        ambiguous=self.call("import-games",csv=csv,event_id=e1,preview=False)
        choices=ambiguous["errors"][0]["roster_choices"]
        self.assertEqual({a["roster_id"] for a in choices},
                         {r1["roster_id"],newer["roster_id"]})
        self.assertEqual({(a["slots"][0]["charged1"],a["slots"][0]["cp"]) for a in choices},
                         {("PLAY_ROUGH",None),("ICE_BEAM",1491)})
        self.assertEqual(self.call("list-series",roster_id=r1["roster_id"])["series"],[first])
        malformed=self.call("import-games",csv="opponent,series,game,lead,bench1,typo,outcome\n"+csv,event_id=e2,preview=True)
        self.assertEqual(malformed["errors"][0]["row"],1)

    def test_single_opponent_legacy_csv_in_event_does_not_lose_old_set_or_repeat(self):
        event=self.call("save-event",name="大会テスト")["event"]["event_id"]
        roster=self.call("save-roster",name="合成相手",slots=SLOTS)["roster_id"]
        untagged=self.call("save-game",roster_id=roster,lead=None,bench=[1,2],outcome="loss")["series_id"]
        legacy_csv="lead,bench1,bench2,outcome\n?,registeel,lanturn,win\n?,registeel,lanturn,loss"
        request=dict(roster_id=roster,event_id=event,csv=legacy_csv)
        self.assertEqual(len(self.call("import-games",**request,preview=True)["entries"]),2)
        initial=self.call("import-games",**request,preview=False)
        self.assertEqual(initial,self.call("import-games",**request,preview=False))
        labeled=initial["saved"][0]["series_id"]
        self.assertNotEqual(labeled,untagged)
        self.assertEqual(labeled,initial["saved"][1]["series_id"])
        sets={s["id"]:s for s in self.call("list-series",roster_id=roster)["series"]}
        self.assertEqual(2,len(sets))
        self.assertNotIn("event_id",sets[untagged])
        self.assertEqual(event,sets[labeled]["event_id"])
        self.assertEqual(2,len(sets[labeled]["games"]))
        with self.assertRaises(Denied):
            self.call("import-games",**request,series_id=untagged,preview=True)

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

    def test_public_bracket_only_links_to_same_tournament_and_scoped_recent(self):
        from pvpoke_tournament_public import _Table
        tid = "aa000000-0000-4000-8000-000000000001"
        match = "bb000000-0000-4000-8000-000000000002"
        parser = _Table(tid)
        path = f"/ja/tournaments/{tid}/matches/{match}"
        parser.feed(f'<table><tr><td>架空</td><td><a href="{path}">○2-1</a></td>'
                    f'<td><a href="https://untrusted.invalid{path}">●0-2</a></td>'
                    f'<td><a href="{path.replace(tid,match)}">●0-2</a></td></tr></table>')
        self.assertEqual(parser.rows,[dict(name="架空", matches=[[match,"○2-1"]])])
        self.assertTrue(self.call("pgtm-bracket", tournament="../x")["errors"])
        row = dict(tournament=tid, **parser.rows[0])
        self.call("pgtm-remember", **row)
        self.assertEqual(self.call("pgtm-recent")["recent"],row)
        self.assertIsNone(self.store.request(self.other,{"operation":"pgtm-recent"})["recent"])
        self.assertFalse(self.call("list-records")["records"])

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


    def test_unordered_observations_roundtrip_without_guessing_roles(self):
        one=self.call("save-roster",name="相手A",slots=[dict(slot,cp=1300+i) for i,slot in enumerate(SLOTS)])
        rid=one["roster_id"]
        header="opponent,roster_id,event,series,game,lead,bench1,bench2,outcome"
        legacy=header+"\n相手A,"+rid+",demo,1,1,?,?,?,loss"
        legacy_result=self.call("import-games",csv=legacy,preview=False)
        before=self.call("list-series",roster_id=rid)
        self.assertEqual(before["series"][0]["games"][0], dict(game=1,lead=None,bench=[None,None],outcome="loss"))
        def query(picks):
            return header+",observed1,observed2,observed3\n相手A,"+rid+",demo,1,1,?,?,?,loss,"+picks
        imported=query("lanturn,マリルリ,チルタリス")
        preview=self.call("import-games",csv=imported,preview=True)
        self.assertEqual(preview["errors"],[])
        self.assertEqual(preview["entries"][0]["observed_picks"],[0,2,4])
        self.assertEqual(self.call("list-series",roster_id=rid),before)
        result=self.call("import-games",csv=imported,preview=False)
        self.assertEqual(result,legacy_result)
        self.assertEqual(self.call("import-games",csv=query("altaria,lanturn,azumarill"),preview=False),result)
        self.assertEqual(self.call("import-games",csv=legacy,preview=False),result)
        after=self.call("list-series",roster_id=rid)["series"][0]["games"][0]
        self.assertEqual(after,dict(before["series"][0]["games"][0],
            observed_picks=[0,2,4], observed_source="imported_unordered_v1"))
        self.assertEqual(self.call("list-opponents")["opponents"][0]["rosters"][0]["slots"][4]["cp"],1304)
        obs=self.call("rehearsal-read",event_id="demo")
        self.assertEqual((obs["sample"]["lead_known"],obs["sample"]["trio_known"],obs["unverified"]),(0,1,0))
        row=obs["tasks"][0]
        self.assertIsNone(row["opponent_lead"])
        self.assertEqual(row["opponent_bench_unordered"],[None,None])
        self.assertEqual(row["opponent_selected_unordered"],["azumarill","lanturn","altaria"])
        self.assertEqual(row["dynamic_status"],"uncomputed")

    def test_unordered_observations_fail_closed_on_scope_form_or_conflict(self):
        one=self.call("save-roster",name="同名",slots=SLOTS)
        second=self.call("save-roster",name="同名",slots=SLOTS)
        header="opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3"
        rid=one["roster_id"]
        def query(roster=rid,name="同名",event="A",series="1",game="1",lead="?",outcome="loss",picks="skarmory,lanturn,altaria"):
            return header+"\n"+",".join([name,roster,event,series,game,lead,"?","?",outcome,picks])
        for bad in (query(roster=""),query(roster=second["roster_id"],name="別名"),query(event="?"),
                    query(series="?"),query(game="?"),query(lead="skarmory"),
                    query(picks="マリルリ,azumarill,altaria"),
                    query(picks="?,lanturn,altaria"),query(picks="otherform,lanturn,altaria"),
                    query().replace(",observed3","").rsplit(",",1)[0]):
            self.assertTrue(self.call("import-games",csv=bad,preview=False)["errors"])
        self.assertEqual(self.call("list-series",roster_id=rid),{"series":[]})
        batch=query()+"\n"+query(game="2",picks="skarmory,invalid,altaria").split("\n")[-1]
        self.assertTrue(self.call("import-games",csv=batch,preview=False)["errors"])
        self.assertEqual(self.call("list-series",roster_id=rid),{"series":[]})
        # A prior formal ordering stays authoritative, even when members agree.
        formal="opponent,roster_id,event,series,game,lead,bench1,bench2,outcome\n同名,"+rid+",A,1,1,skarmory,lanturn,altaria,loss"
        self.assertFalse(self.call("import-games",csv=formal,preview=False)["errors"])
        self.assertTrue(self.call("import-games",csv=query(),preview=False)["errors"])
        self.assertFalse(self.call("import-games",csv=query(event="B"),preview=False)["errors"])
        self.assertTrue(self.call("import-games",csv=query(event="B",outcome="win"),preview=False)["errors"])
        self.assertTrue(self.call("import-games",csv=query(event="B",picks="skarmory,registeel,altaria"),preview=False)["errors"])
        self.assertTrue(self.store.request(self.other,dict(operation="import-games",csv=query(),preview=False))["errors"])
        with self.assertRaises(Denied) as err:
            self.store.request(self.other,dict(operation="list-series",roster_id=rid))
        self.assertEqual(err.exception.status,404)
        second_games=self.call("list-series",roster_id=second["roster_id"])
        self.assertEqual(second_games,{"series":[]})
        rows=self.call("list-series",roster_id=rid)["series"]
        self.assertEqual(rows[0]["games"][0],dict(game=1,lead=3,bench=[2,4],outcome="loss"))
        self.assertEqual(rows[1]["games"][0]["observed_picks"],[2,3,4])


    def test_pgtm_match_provenance_bound_to_owner_event_roster_round(self):
        chosen=self.call("save-roster",name="相手A",slots=SLOTS)["roster_id"]
        other=self.call("save-roster",name="相手B",slots=SLOTS)["roster_id"]
        event="aa000000-0000-4000-8000-000000000001"
        first="bb000000-0000-4000-8000-000000000002"
        second="cc000000-0000-4000-8000-000000000003"
        header="opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3,source_match"
        def draft(*,name="相手A",rid=chosen,event_id=event,round_no=1,game=1,match=first):
            return header+"\n"+",".join([name,rid,event_id,str(round_no),str(game),"?", "?", "?", "loss",
                       "skarmory","lanturn","altaria",match])
        def load(raw,preview=False):
            return self.call("import-games",csv=raw,preview=preview)
        a=load(draft(),True)
        self.assertFalse(a["errors"])
        self.assertEqual(a["entries"][0]["source_match"],first)
        self.assertEqual(self.call("list-series",roster_id=chosen),{"series":[]})
        baseline=load(draft())
        self.assertFalse(baseline["errors"])
        self.assertEqual(load(draft(match=first.upper(),event_id=event.upper())),baseline)
        self.assertTrue(load(draft(match=second))["errors"])
        self.assertTrue(load(draft(match=second,game=2))["errors"])
        self.assertTrue(load(draft(match=first,round_no=2))["errors"])
        self.assertTrue(load(draft(match=first,name="相手B",rid=other))["errors"])
        self.assertTrue(load(draft(match=first+"x",game=2))["errors"])
        self.assertTrue(load(draft(match=first,event_id="legacy",game=2))["errors"])
        self.assertTrue(self.store.request(self.other,dict(operation="import-games",csv=draft(),preview=False))["errors"])
        again=self.call("list-series",roster_id=chosen)["series"][0]["games"]
        self.assertEqual(len(again),1)
        self.assertEqual((again[0]["lead"], again[0]["bench"],again[0]["source_match"]),(None,[None,None],first))
        manual=header.replace(",observed1,observed2,observed3,source_match","")
        manual+="\n"+",".join(["相手A",chosen,event,"3","1","skarmory","lanturn","altaria","loss"])
        self.assertFalse(load(manual)["errors"])
        self.assertTrue(load(draft(round_no=3,match=second))["errors"])
        still=self.call("list-series",roster_id=chosen)["series"][1]["games"][0]
        self.assertIsNotNone(still["lead"])
        self.assertNotIn("source_match",still)


    def test_roster_bulk_receipts_are_owner_scoped_and_preserve_distinct_rows(self):
        operation=dict(operation="import-rosters",csv=PARTY+"\n"+PARTY,preview=False)
        first=self.store.request(self.owner,operation)["saved"]
        self.assertEqual(2,len(first))
        self.assertNotEqual(first[0]["opponent_id"],first[1]["opponent_id"])
        self.assertEqual(first,self.store.request(self.owner,operation)["saved"])
        self.assertEqual(first,self.store.request(self.owner,{**operation,"csv":"\ufeff"+operation["csv"]+"\n"})["saved"])
        second_owner=self.store.request(self.other,operation)["saved"]
        self.assertTrue({x["roster_id"] for x in first}.isdisjoint(x["roster_id"] for x in second_owner))
        self.assertEqual(2,len(self.call("list-opponents")["opponents"]))

    def test_roster_batch_rolls_back_precommit_and_concurrent_receipts_are_identical(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        batch=dict(operation="import-rosters",csv=PARTY+"\n"+PARTY.replace("練習相手,A","練習相手,B"),preview=False)
        original=self.store._save_roster
        def fail_second(db,owner,name,slots):
            if name.endswith(",B"):
                raise Denied("test_precommit",503)
            return original(db,owner,name,slots)
        with patch.object(self.store,"_save_roster",side_effect=fail_second):
            with self.assertRaises(Denied):
                self.store.request(self.owner,batch)
        self.assertEqual({"opponents":[]},self.call("list-opponents"))
        gate=Barrier(2)
        def simultaneous():
            gate.wait(timeout=5)
            return self.store.request(self.owner,batch)
        with ThreadPoolExecutor(max_workers=2) as pool:
            submissions=[pool.submit(simultaneous) for _ in range(2)]
            first,second=[x.result(timeout=10) for x in submissions]
        self.assertEqual(first,second)
        self.assertEqual(2,len(self.call("list-opponents")["opponents"]))
        self.assertEqual(first,self.store.request(self.owner,batch))

    def test_ambiguous_bulk_bindings_reject_foreign_or_conflicting_rows_atomically(self):
        first=self.call("save-roster",name="同名",slots=SLOTS)
        alternate=self.call("save-roster",name="同名",slots=[{**r,"cp":1498} for r in SLOTS],opponent_id=first["opponent_id"])
        other=self.store.request(self.other,dict(operation="save-roster",name="同名",slots=SLOTS))
        header="opponent,event,series,game,lead,bench1,bench2,outcome"
        csv=header+"\n同名,synthetic,1,1,?,skarmory,lanturn,loss\n同名,synthetic,1,2,?,skarmory,lanturn,win"
        preview=self.call("import-games",csv=csv,preview=True)
        self.assertEqual([2,3],[e["row"] for e in preview["errors"]])
        self.assertEqual({first["roster_id"],alternate["roster_id"]},
                         {r["roster_id"] for r in preview["errors"][0]["roster_choices"]})
        choice=lambda n,match: dict(row=n,**match)
        for bindings in ([choice(2,first),choice(3,other)],
                         [choice(2,first),choice(2,first)],
                         [choice(2,first),choice(4,first)]):
            ans=self.call("import-games",csv=csv,preview=False,roster_bindings=bindings)
            self.assertTrue(ans["errors"])
            self.assertEqual({"series":[]},self.call("list-series",roster_id=first["roster_id"]))
        bindings=[choice(2,alternate),choice(3,alternate)]
        result=self.call("import-games",csv=csv,preview=False,roster_bindings=bindings)
        self.assertEqual([],result["errors"])
        self.assertEqual(result,self.call("import-games",csv=csv,preview=False,roster_bindings=bindings))
        self.assertEqual({"series":[]},self.call("list-series",roster_id=first["roster_id"]))
        series=self.call("list-series",roster_id=alternate["roster_id"])["series"]
        self.assertEqual(2,len(series[0]["games"]))
        self.assertTrue(all(g["lead"] is None for g in series[0]["games"]))
        competing=csv.replace("lanturn,win","lanturn,loss")
        self.assertTrue(self.call("import-games",csv=competing,preview=False,roster_bindings=bindings)["errors"])
        self.assertEqual(series,self.call("list-series",roster_id=alternate["roster_id"])["series"])

    def test_guarded_new_roster_does_not_duplicate_owner_name_or_change_legacy(self):
        header="相手名,枠1,枠2,枠3,枠4,枠5,枠6"
        csv=header+"\n"+",".join(["SyntheticNew",*(slot["species"]+"||||1500" for slot in SLOTS)])
        options=dict(csv=csv,reject_existing_name=True)
        self.assertFalse(self.call("import-rosters",**options,preview=True)["errors"])
        self.assertFalse(self.call("list-opponents")["opponents"])
        self.assertFalse(self.call("import-rosters",**options,preview=False)["errors"])
        self.assertTrue(self.call("import-rosters",**options,preview=True)["errors"])
        self.assertTrue(self.call("import-rosters",**options,preview=False)["errors"])
        self.assertTrue(self.call("import-rosters",csv=csv.replace("SyntheticNew","syntheticnew"),reject_existing_name=True,preview=False)["errors"])
        self.assertEqual(len(self.call("list-opponents")["opponents"]),1)
        self.assertFalse(self.call("import-rosters",csv=csv,preview=False)["errors"])
        self.assertEqual(len(self.call("list-opponents")["opponents"]),2)
        self.assertFalse(self.store.request(self.other,dict(operation="import-rosters",**options,preview=True))["errors"])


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

    def test_authenticated_unordered_import_and_rehearsal_never_contact_vendor(self):
        roster=self._post({"operation":"save-roster","name":"相手A","slots":SLOTS})[1]["roster_id"]
        csv=("opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3"
             +"\n相手A,"+roster+",verified_event,2,1,?,?,?,loss,チルタリス,registeel,マリルリ")
        payload=dict(operation="import-games",csv=csv,preview=False)
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            self.assertEqual(self._post(payload,Authorization="")[0],401)
            self.assertEqual(self._post(payload,Origin="https://elsewhere.invalid")[0],403)
            code,answer=self._post(payload)
            self.assertEqual((code,answer["errors"]),(200,[]))
            self.assertEqual(self._post(payload)[1],answer)
            code,record=self._post({"operation":"list-series","roster_id":roster})
            self.assertEqual(code,200)
            self.assertEqual(record["series"][0]["games"][0],dict(game=1,lead=None,bench=[None,None],outcome="loss",
                observed_picks=[0,1,4],observed_source="imported_unordered_v1"))
            code,guide=self._post({"operation":"rehearsal-read","event_id":"verified_event"})
            self.assertEqual(code,200)
            self.assertEqual((guide["sample"]["lead_known"],guide["sample"]["trio_known"]),(0,1))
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
