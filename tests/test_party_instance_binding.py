import tempfile
import unittest
from pathlib import Path

from pvpoke_battle_store import BattleStore
from pvpoke_ownership import Ownership
from pvpoke_party_backend import PartyBuilder


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = BattleStore(self.work / "inventory.sqlite")
        self.inv = Ownership(self.store, species_ids={"test"})
        self.party = PartyBuilder(self.work)
        self.party.path = self.work / "party.sqlite"
        self.member = dict(species="test", atk=1, **{"def": 2}, hp=3)
        for ident in ("first", "second"):
            self.inv.confirm("event-" + ident, ident, expected_revision=0,
                             state="confirmed_owned", register_if_missing=True,
                             observation={"species_id": "test", "ivs": {"attack": 1, "defense": 2, "hp": 3},
                                          "current_cp": 980})
        self.link = dict(instance_id="first", revision=1,current_cp=980)
        self.other = dict(self.link, instance_id="second")

    def save(self, slots=None, **extra):
        payload = dict(name="Synthetic", members=[self.member, self.member], **extra)
        if slots is not None:
            payload["owned_bindings"] = dict(ledger_revision=self.inv.revision(), slots=slots)
        return self.party.save_party(payload, inventory=self.inv)

    def test_distinct_physical_ids_and_default_protection(self):
        saved = self.save([self.link, self.other])
        status = self.party.party_instance_status(saved["id"], inventory=self.inv)
        self.assertTrue(status["protection_enabled"])
        self.assertEqual([x["instance_id"] for x in status["slots"]], ["first", "second"])
        self.assertNotIn("owned_bindings", self.party.get_party(saved["id"]))
        self.assertNotIn("first", str(self.party.get_party(saved["id"])))

    def test_no_implicit_id_and_edit_no_rebind(self):
        self.member["instance_id"] = "first"
        saved = self.save()
        state = self.party.party_instance_status(saved["id"],inventory=self.inv)
        self.assertEqual(state["slots"], [{"status":"unknown"}]*2)
        self.assertNotIn("instance_id", self.party.get_party(saved["id"])["members"][0])
        bound = self.save([self.link, None])
        self.member["atk"]=4
        self.save(id=bound["id"],revision=1)
        self.assertEqual(self.party.party_instance_status(bound["id"],inventory=self.inv)["slots"][0]["status"], "unknown")

    def test_reject_duplicate_mismatch_and_stale_ledger(self):
        for slots in ([self.link,self.link],[dict(self.link,current_cp=981),None],
                      [dict(self.link,revision=2),None],[dict(self.link,instance_id="no-such-id"),None]):
            with self.assertRaises(ValueError):
                self.save(slots)
        with self.assertRaises(RuntimeError):
            self.party.save_party({"name":"Synthetic","members":[self.member],
                                   "owned_bindings":{"ledger_revision":1,"slots":[self.link]}},inventory=self.inv)
        self.assertEqual(self.party.list_parties()["items"],[])

    def test_change_ownership_and_protection_without_deleting(self):
        saved = self.save([self.link,None])
        other = self.save([self.link,None])
        self.save(id=saved["id"],revision=1,protection_enabled=False)
        self.assertFalse(self.party.party_instance_status(saved["id"],inventory=self.inv)["protection_enabled"])
        self.assertTrue(self.party.party_instance_status(other["id"],inventory=self.inv)["protection_enabled"])
        self.inv.confirm("gone", "first", expected_revision=1,state="unknown")
        self.assertEqual(self.party.party_instance_status(other["id"],inventory=self.inv)["slots"][0],{"status":"stale"})
        self.assertEqual(self.inv.get("first")["state"],"unknown")

    def test_revision_conflict_and_save_as_never_copy_without_explicit_link(self):
        saved = self.save([self.link,None])
        self.save(id=saved["id"],revision=1)
        with self.assertRaises(RuntimeError):
            self.save(id=saved["id"],revision=1,protection_enabled=False)
        copied = self.save()
        self.assertEqual(self.party.party_instance_status(copied["id"],inventory=self.inv)["slots"][0],{"status":"unknown"})
        self.assertEqual(self.party.party_instance_status(saved["id"],inventory=self.inv)["slots"][0]["status"],"unknown")
        self.assertEqual(self.party.party_instance_status(saved["id"],inventory=self.inv)["unresolved_count"],1)

    def test_actual_http_save_get_bound_identity(self):
        import json
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from unittest.mock import patch
        import pvpoke_web as web

        self.enterContext(patch.multiple(web, CATALOG={'ready':True, 'species': {'test':{}}}, PARTY=self.party))
        self.enterContext(patch.object(web.BattleStore,'from_volume',return_value=self.store))
        server = ThreadingHTTPServer(('127.0.0.1',0),web.Handler)
        self.enterContext(patch.object(web,'PORT',server.server_port))
        thread = Thread(target=server.serve_forever,daemon=True); thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join,2)
        self.addCleanup(server.shutdown)

        def post(action,payload,auth=True):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            headers={'Content-Type':'application/json'}
            if auth: headers['X-PvPoke-Token']=web.TOKEN
            try:
                conn.request('POST','/api/party/'+action,json.dumps(payload),headers)
                resp=conn.getresponse()
                return resp.status,json.loads(resp.read())
            finally: conn.close()

        payload = {'name':'Synthetic','members':[self.member],
                   'owned_bindings':{'ledger_revision':self.inv.revision(),'slots':[self.link]}}
        self.assertEqual(post('save',payload,False)[0],403)
        code,saved = post('save',payload)
        self.assertEqual(code,200)
        key={'id':saved['id']}
        self.assertEqual(post('get',dict(key,include_owned_bindings=True),False)[0],403)
        self.assertNotIn('owned_binding_status',post('get',key)[1])
        code,result=post('get',dict(key,include_owned_bindings=True))
        self.assertEqual(code,200)
        self.assertEqual(result['owned_binding_status']['slots'],[{'status':'verified',**self.link}])
        self.assertEqual(post('save',dict(payload,id=key['id'],revision=0))[0],409)
        code,projection=post('list',{'include_cleanup_protection':True})
        self.assertEqual(code,200)
        self.assertFalse(projection['cleanup_authorized'])
        self.assertNotIn('first',str(projection))
        self.assertEqual(projection['protected_groups'],[self.member])
        self.assertEqual(post('list',{'include_cleanup_protection':True},False)[0],403)
        lookup={'identity_lookup':{'species':'test','atk':1,'def':2,'hp':3}}
        self.assertEqual(post('owned-candidates',lookup,False)[0],403)
        code,data=post('owned-candidates',lookup)
        self.assertEqual(code,200)
        self.assertEqual([r['instance_id'] for r in data['items']],['first','second'])
        self.assertEqual(post('owned-candidates',{'identity_lookup':dict(lookup['identity_lookup'],ledger_revision=0)})[0],409)
        import sqlite3
        with patch.object(self.party,'save_party',side_effect=sqlite3.OperationalError('synthetic')):
            self.assertEqual(post('save',payload)[0],503)

    def test_legacy_same_iv_replacement_and_nested_fields(self):
        import json
        saved=self.save([self.link,self.other])
        self.member["instance_id"]="second"
        self.save(id=saved["id"],revision=1,candidate_pool=[dict(self.member, nested={"instance_id":"first"})])
        result=self.party.get_party(saved["id"])
        self.assertNotIn("instance_id",json.dumps(result))
        status=self.party.party_instance_status(saved["id"],inventory=self.inv)
        self.assertEqual(status["slots"],[{"status":"unknown"}]*2)
        self.assertEqual(status["unresolved_count"],2)
        projection=self.party.protection_projection(inventory=self.inv)
        self.assertEqual(projection["protected_instance_ids"],["first","second"])
        self.assertFalse(projection["cleanup_authorized"])
        # Simulate a pre-sidecar raw saved record, ordinary get strips fields.
        with self.party._db() as db:
            db.execute("UPDATE parties SET content=? WHERE id=?",(json.dumps(dict(members=[self.member],candidate_pool=[{"instance_id":"raw-id"}])),saved["id"]))
        self.assertNotIn("instance_id",json.dumps(self.party.get_party(saved["id"])))

    def test_explicit_unlink_rechecks_revision_and_protects_other_party(self):
        saved=self.save([self.link,None]); other=self.save([self.link,None])
        with self.assertRaises(RuntimeError):
            self.party.save_party({"id":saved["id"],"revision":1,"name":"Synthetic","members":[self.member],
                "owned_bindings":{"ledger_revision":1,"slots":[None]}},inventory=self.inv)
        self.assertEqual(self.party.get_party(saved["id"])["revision"],1)
        self.save([None,None],id=saved["id"],revision=1,protection_enabled=False)
        self.assertEqual(self.party.protection_projection(inventory=self.inv)["protected_instance_ids"],["first"])
        self.assertEqual(self.party.party_instance_status(saved["id"],inventory=self.inv)["unresolved_count"],0)
        self.save([None,None],id=other["id"],revision=1,protection_enabled=False)
        self.assertEqual(self.party.protection_projection(inventory=self.inv)["protected_instance_ids"],[])
        self.assertEqual(self.inv.get("first")["state"],"confirmed_owned")

    def test_injected_ledger_update_revalidated_before_commit(self):
        from unittest.mock import patch
        from pvpoke_party_instance_binding import verify_bindings
        def race(*args):
            result=verify_bindings(*args)
            self.inv.confirm("race", "first",expected_revision=1,state="unknown")
            return result
        saved=self.save()
        with patch("pvpoke_party_instance_binding.verify_bindings",side_effect=race):
            with self.assertRaises(RuntimeError):
                self.save([self.link,None],id=saved["id"],revision=1)
        self.assertEqual(self.party.get_party(saved["id"])["revision"],1)

    def test_transaction_rollback_sidecar_failure(self):
        import sqlite3
        saved=self.save()
        with self.party._db() as db:
            db.execute("""CREATE TRIGGER sidecar_fail BEFORE UPDATE ON party_instance_bindings_v1
             BEGIN SELECT RAISE(ABORT,'synthetic failure'); END""")
        with self.assertRaises(sqlite3.Error):
            self.save([self.link,None],id=saved["id"],revision=1)
        self.assertEqual(self.party.get_party(saved["id"])["revision"],1)

    def test_after_verification_race_stale_protected(self):
        saved=self.save([self.link,None])
        self.inv.confirm("race-post", "first",expected_revision=1,state="confirmed_absent")
        self.assertEqual(self.party.party_instance_status(saved["id"],inventory=self.inv)["slots"][0],{"status":"stale"})
        self.assertEqual(self.party.protection_projection(inventory=self.inv)["protected_instance_ids"],["first"])

    def test_exact_lookup_after_global_128_and_paginated_same_iv(self):
        from pvpoke_party_instance_binding import identity_page
        self.inv.species_ids={"test","other"}
        for i in range(130):
            self.inv.confirm(f"event-early-{i}",f"a{i:03}",expected_revision=0,state="confirmed_owned",register_if_missing=True,
                observation={"species_id":"other","ivs":{"attack":1,"defense":2,"hp":3},"current_cp":980})
        for i in range(135):
            self.inv.confirm(f"event-match-{i}",f"z{i:03}",expected_revision=0,state="confirmed_owned",register_if_missing=True,
                observation={"species_id":"test","ivs":{"attack":1,"defense":2,"hp":3},"current_cp":980,
                             "current_moves":{"fast":"FAST","charged":["ONLY"]}})
        self.inv.confirm("unknown","first",expected_revision=1,state="unknown")
        self.inv.confirm("absent","second",expected_revision=1,state="confirmed_absent")
        req=dict(species="test",atk=1,**{"def":2},hp=3)
        one=identity_page(self.inv,req)
        self.assertEqual(len(one["items"]),32)
        self.assertTrue(one["has_more"])
        self.assertEqual([r["state"] for r in one["items"][:2]],["unknown","confirmed_absent"])
        self.assertFalse(any(r["bindable"] for r in one["items"][:2]))
        self.assertEqual(one["items"][2]["moves_status"],"single_charged")
        self.assertTrue(one["items"][2]["bindable"])
        page=one;all_items=list(one["items"])
        while page["has_more"]:
            page=identity_page(self.inv,dict(req,after=page["next_after"],ledger_revision=one["ledger_revision"]))
            all_items.extend(page["items"])
        self.assertEqual(all_items[-1]["instance_id"],"z134")
        self.assertEqual(len({r["instance_id"] for r in all_items}),137)
        late=all_items[-1]
        saved=self.save([{"instance_id":late["instance_id"],"revision":late["instance_revision"],"current_cp":late["current_cp"]},None])
        self.assertEqual(self.party.party_instance_status(saved["id"],inventory=self.inv)["slots"][0]["instance_id"],"z134")
        empty=identity_page(self.inv,dict(req,atk=0))
        self.assertEqual(empty["items"],[])
        self.assertFalse(empty["has_more"])
        self.inv.confirm("new-event","z134",expected_revision=1,state="unknown")
        with self.assertRaises(RuntimeError):
            identity_page(self.inv,dict(req,after=one["next_after"],ledger_revision=one["ledger_revision"]))
        with self.assertRaises(ValueError):
            identity_page(Ownership(BattleStore(self.store.path,owner_scope="other-owner"),species_ids={"test"}),req)

    def test_defer_mixed_slots_preserves_protection_and_no_implicit_unlink(self):
        saved=self.save([self.link,self.other])
        self.save(["defer",self.other],id=saved["id"],revision=1)
        status=self.party.party_instance_status(saved["id"],inventory=self.inv)
        self.assertEqual(status["unresolved_count"],1)
        self.assertEqual(status["slots"][0],{"status":"unknown"})
        self.assertEqual(status["slots"][1]["instance_id"],"second")
        self.assertEqual(self.party.protection_projection(inventory=self.inv)["protected_instance_ids"],["first","second"])
        with self.assertRaises(RuntimeError):
            self.party.save_party({"id":saved["id"],"revision":2,"name":"Synthetic","members":[self.member],
                 "owned_bindings":{"ledger_revision":1,"slots":["defer"]}},inventory=self.inv)
