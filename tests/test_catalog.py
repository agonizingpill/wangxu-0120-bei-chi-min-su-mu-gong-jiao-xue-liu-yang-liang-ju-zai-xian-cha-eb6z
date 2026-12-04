from domain import seed
from runtime.errors import BusinessError
from tests.helpers import SampleCase


class CatalogTests(SampleCase):
    def enter(self, **fields):
        default = {**seed.read("catalog")[0],"code":"TOOL-NEXT","seal":"SEAL-NEXT"}
        return self.call("inventory-enter",{**default,**fields},"admin")

    def move(self, state, revision=1, **fields):
        body = {"tool":"TOOL-DEPTH","state":state,"revision":revision,"reason":"Seal desk observation"}
        return self.call("inventory-move",{**body,**fields})

    def test_incompatible_resolution_is_rejected(self):
        with self.assertRaisesRegex(BusinessError,"span is too narrow"):
            self.enter(low_mm=2,high_mm=2.5)
        state = self.enter()["inventory"]
        self.assertEqual(state["revision"],1)
        self.assertEqual(state["state"],"ready")

    def test_folded_duplicate_features_never_enter_index(self):
        with self.assertRaisesRegex(BusinessError,"Duplicate"):
            self.enter(features=["ＤＥＰＴＨ","depth"])
        created = self.enter(features=["ＤＥＰＴＨ","marking"])
        self.assertEqual(created["features"],["depth","marking"])
        self.assertEqual(created["inventory"]["title"],"Box depth gauge")

    def test_independent_seal_change_requires_inspection(self):
        with self.assertRaisesRegex(BusinessError,"physical inspection"):
            self.move("inspection",seal="SEAL-SWAP")
        self.move("inspection")
        with self.assertRaisesRegex(BusinessError,"fresh seal"):
            self.move("ready",2)
        back = self.move("ready",2,seal="SEAL-SWAP")
        self.assertEqual(back["revision"],3)
        self.assertEqual(back["seal"],"SEAL-SWAP")

    def test_old_seal_cannot_be_used_on_a_second_record(self):
        self.move("inspection")
        self.move("ready",2,seal="SEAL-SWAP")
        with self.assertRaisesRegex(BusinessError,"cannot be reused"):
            self.enter(seal="SEAL-DEPTH")
        card = self.call("inventory-card",{"tool":"TOOL-DEPTH"},"viewer")
        self.assertEqual([e["seal"] for e in card["changes"]],["SEAL-DEPTH","SEAL-DEPTH","SEAL-SWAP"])
        self.assertEqual([e["revision"] for e in card["changes"]],[1,2,3])

    def test_collected_tool_needs_completed_return_first(self):
        item = self.held()
        self.checkout(item)
        with self.assertRaisesRegex(BusinessError,"completed return"):
            self.move("inspection")
        self.handback(item)
        moved = self.move("inspection")
        self.assertEqual(moved["state"],"inspection")

    def test_stale_revision_cannot_replace_current_inventory_status(self):
        self.move("inspection")
        with self.assertRaisesRegex(BusinessError,"Inventory revision has changed"):
            self.move("retired",1)
        self.assertEqual(self.call("inventory-card",{"tool":"TOOL-DEPTH"})["inventory"]["state"],"inspection")
        self.assertEqual(self.move("retired",2)["state"],"retired")
        with self.assertRaisesRegex(BusinessError,"Retired tools cannot"):
            self.move("ready",3,seal="SEAL-NEW")

    def test_new_seal_demotes_previous_calibration_evidence(self):
        before = self.query()
        self.assertIn("TOOL-DEPTH",[r["tool"] for r in before["choices"]])
        self.move("inspection")
        self.move("ready",2,seal="SEAL-SWAP")
        after = self.query()
        self.assertNotIn("TOOL-DEPTH",[r["tool"] for r in after["choices"]])
        rejected = {r["tool"]:r["reason"] for r in after["unavailable"]}
        self.assertEqual(rejected["TOOL-DEPTH"],"signed card belongs to a different seal")
