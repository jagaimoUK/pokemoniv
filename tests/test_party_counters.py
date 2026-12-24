import unittest
from itertools import product

import pvpoke_party_core as core
from pvpoke_party_counters import counters, plan, templates
from pvpoke_party_field import aggregate, delta, explain, sample, fixed_order


def table(a,b,values=None):
    values = values or {}
    return {(x,y,s):values.get(x+y,450) for x,y,s in product(a,b,core.ALL_SHIELDS)}


class CounterTests(unittest.TestCase):
    def test_abb_lead_and_assignments(self):
        m = table("abcz","ABC",dict(aB=650,bC=640,cA=600,zA=350))
        m.update(table("ABC","abcz",dict(Ac=650,Ba=650,Ca=660)))
        # c walls both backs but loses to A. Both backs beat a, who beats A.
        self.assertEqual(templates("ABC","abcz",m)["ABB"][0][0],"A")
        a = counters("abcz","BC","ABC",m,expected_lead="A")
        self.assertEqual(a["order"],("c","a","b"))
        self.assertTrue(a["lead_rescue"])
        self.assertEqual(a["covered"],6)
        for s in core.ALL_SHIELDS:
            m["a","A",s]=550
        self.assertEqual(counters("abcz","BC","ABC",m,expected_lead="A")["order"][0],"c")

    def test_two_shields_are_shared(self):
        m = table("abc","AB")
        for s in core.ALL_SHIELDS:
            if s[0]==2:
                m["a","A",s]=m["b","B",s]=600
        self.assertIsNone(counters("abc","AB","AB",m))
        m["b","B",(0,0)] = 600
        self.assertEqual(counters("abc","AB","AB",m)["covered"],3)
        self.assertIsNone(counters("abc","AB","AB",m,clause=dict(a=1,b=1,c=2)))
        self.assertIsNone(counters("abc","AB","AB",m,clause=dict(a=1,b=2,c=1),fixed=["c"]))

    def test_preview_not_actual_moves_or_pick(self):
        ours,foes,other = "abcdef","ABCDEF","UVWXYZ"
        m=table(ours,foes,dict(aA=620,bB=620))
        m.update(table(foes,ours))
        m.update({(k,q,s):700 for k,q,s in product(other,ours,core.ALL_SHIELDS)})
        m.update(table(ours,other))
        m.update(table(other,ours))
        p=plan(ours,foes,ours,foes,m)
        hidden=plan(ours,other,ours,foes,m)
        self.assertEqual(p["choices"],hidden["choices"])
        self.assertEqual(p["acc"],hidden["acc"])
        self.assertEqual(p["acc"]["against"],"pressure")
        self.assertNotIn("ACC",p["structures"])
        self.assertEqual(len(set(p["enemy"])),60)
        self.assertEqual(sum(set(o[1:])=={"A","B"} for o in p["enemy"]),4)
        self.assertEqual(sum({"A","B"}<=set(o) for o in p["enemy"]),12)

    def test_forecast_cannot_read_actual_own_ivs_or_moves(self):
        own, foe, preview = "abcdef", "ABCDEF", "uvwxyz"
        m = table(own,foe,dict(bB=640,cC=640))
        m.update(table(foe,preview,dict(Bu=600,Cv=600)))
        m.update(table(preview,foe))
        self.assertNotIn(("A","a",(0,0)),m)
        p = plan(own,foe,preview,foe,m)
        self.assertEqual(len(p["enemy"]),60)

    def test_abb_is_countered_by_both_sides(self):
        ours,foes="abcdef","ABCDEF"
        m=table(ours,foes,dict(aB=680,aC=680,bA=650,cA=650,dB=650,eC=620))
        m.update(table(foes,ours,dict(Ab=680,Ac=680,Ba=650,Ca=650,Db=650,Ec=620)))
        p=plan(ours,foes,ours,foes,m)
        self.assertEqual(p["acc"]["against"],"ABB")
        self.assertIn("ACC",p["structures"])
        self.assertTrue(any("ACC" in tags for tags in p["tags"]))

    def test_user_watched_backs_are_a_hypothesis(self):
        us,them="abcdef","ABCDEF"
        m=table(us,them,dict(bD=630,cF=650))
        m.update(table(them,us))
        p=plan(us,them,us,them,m,focus=["D","F"])
        self.assertEqual(p["acc"]["against"],"specified")
        self.assertEqual(p["acc"]["order"][1:],("b","c"))
        self.assertEqual(sum("specified" in t for t in p["tags"]),4)
        self.assertEqual(len(p["enemy"]),60)
        self.assertEqual(p["search"]["orders"],120)
        self.assertNotIn(p["reserve"][0],{o[0] for _,o in p["choices"]})

    def test_fixed_selection_requires_unambiguous_correspondence(self):
        cards={k:dict(roster_clause_id=k.lower()) for k in "abcdefABCxy"}
        self.assertEqual(fixed_order("abcdef","fxedbA","cab",cards),("x","A","b"))
        self.assertIsNone(fixed_order("abcdef","xydefA","abc",cards))
        self.assertEqual(fixed_order("abcdef","xydefA","aed",cards),("A","e","d"))

    def test_form_mass_before_moves(self):
        rows=[dict(id=str(i),species="a_shadow" if i<4 else "b") for i in range(5)]
        selected=sample(rows,core.weight_rows(rows,{"a_shadow":2}),1)
        self.assertEqual(selected[0]["species"],"a_shadow")

    def test_losses_and_missing_cross_checks(self):
        self.assertEqual(explain(["LLLLLLLLT","WLWLLDL?L","LWWLLLLLL","LLLWLLWWL"]),
            ["selection","policy","either","both","remaining","draw","both","unknown","unknown"])
        for seq,reason in [("LDLLW","selection"),("LLLWW","selection"),("LLWLW","either"),
                           ("L?LLW","selection"),("LLLWT","unknown"),("LLLL?","unknown")]:
            self.assertEqual(explain(list(seq)),[reason])
        d=delta("WD?LT","DLWWW")
        self.assertEqual((d["worse"],d["draws_lost"],d["improved"],d["unresolved"]),([0],[1],[3],2))

    def test_no_average_hides_loss(self):
        def env(after):
            def outcome(x):
                return dict(outcomes=x,wins=x.count("W"),losses=x.count("L"),draws=x.count("D"),
                            uncomputed=x.count("?"),requested=len(x))
            base="LW"
            return dict(matches=[dict(plans=[
                dict(results=[outcome(base)]*4,remedies=["remaining","other"]),
                dict(results=[outcome(after)]*4,difference=[delta(base,after)]*4)])])
        good=env("WW")
        self.assertEqual(aggregate([good]*3)["comparison"]["status"],"candidate")
        self.assertEqual(aggregate([good,good,env("WL")])["comparison"]["status"],"regressed")
        s=aggregate([good,good,env("?W")])
        self.assertIsNone(s["worst"])
        self.assertEqual(s["comparison"]["status"],"incomplete")
