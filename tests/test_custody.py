from concurrent.futures import ThreadPoolExecutor

from runtime.errors import BusinessError
from tests.helpers import SampleCase


class CustodyTests(SampleCase):
    def test_single_physical_sample_cannot_be_reserved_concurrently(self):
        sheet = self.query()["sheet"]

        def compete(ref):
            try:
                self.call("reserve",{"sheet":sheet,"tool":"TOOL-DEPTH","ref":ref})
            except BusinessError as problem:
                return str(problem)
            return "reserved"

        with ThreadPoolExecutor(max_workers=2) as bound:
            outcomes = list(bound.map(compete,("LOAN-A","LOAN-B")))
        self.assertCountEqual(outcomes,["reserved","Physical tool already assigned"])
        later = self.query()
        self.assertNotIn("TOOL-DEPTH",[row["tool"] for row in later["choices"]])

    def test_badge_date_and_physical_seal_are_verified_separately(self):
        held = self.held()
        failures = (({"day":"2026-12-19"},"signed lesson date"),
                    ({"badge":"BADGE-JIA"},"does not match"),
                    ({"seal":"SEAL-OLD"},"disagrees"))
        for fields,expression in failures:
            with self.subTest(fields=fields),self.assertRaisesRegex(BusinessError,expression):
                self.checkout(held,**fields)
        signed = self.checkout(held)
        self.assertEqual(signed["checkout_signature"],"TEACH-OUT")

    def test_cannot_reuse_checkout_signature_as_return_signature(self):
        held = self.held()
        self.checkout(held)
        with self.assertRaisesRegex(BusinessError,"already used"):
            self.handback(held,signature="TEACH-OUT")
        returned = self.handback(held)
        self.assertEqual(returned["custody"],"returned")
        self.assertEqual(returned["return_signature"],"TEACH-IN")

    def test_damaged_return_releases_custody_but_quarantines_catalogue(self):
        held = self.held()
        self.checkout(held)
        returned = self.handback(held,condition="needs_inspection",note="Bent reference stop")
        self.assertEqual(returned["received_condition"],"needs_inspection")
        state = self.call("custody-statement",{"ref":held["ref"]})
        self.assertEqual(state["physical_state"],"inspection")
        self.assertEqual(state["current_inventory_revision"],2)
        self.assertEqual([e["state"] for e in state["trail"]],["reserved","collected","returned"])
        self.assertNotIn("TOOL-DEPTH",[row["tool"] for row in self.query()["choices"]])

    def test_return_may_proceed_after_lesson_revoked(self):
        held = self.held()
        self.checkout(held)
        self.call("lesson-review",{"lesson":"LESSON-DEPTH","revision":2,"decision":"revoked"},"admin")
        self.assertEqual(self.call("reconcile",{"lesson":"LESSON-DEPTH"},"admin")["voided"],[])
        self.assertEqual(self.handback(held)["custody"],"returned")

    def test_reconciliation_frees_stale_provisional_hold_idempotently(self):
        held = self.held()
        draft = self.proposed_calibration()
        self.publish(draft)
        with self.assertRaisesRegex(BusinessError,"Calibration changed"):
            self.checkout(held)
        first = self.call("reconcile",{"lesson":"LESSON-DEPTH"},"admin")
        self.assertEqual(first["voided"],[held["ref"]])
        again = self.call("reconcile",{"lesson":"LESSON-DEPTH"},"admin")
        self.assertEqual(again["voided"],[])
        final = self.call("custody-statement",{"ref":held["ref"]})
        self.assertEqual(final["trail"][-1]["state"],"void")
        self.assertIn("TOOL-DEPTH",[row["tool"] for row in self.query()["choices"]])

    def test_manual_void_does_not_substitute_for_return(self):
        held = self.held()
        self.checkout(held)
        request = {"ref":held["ref"],"reason":"Missing stock contact"}
        with self.assertRaisesRegex(BusinessError,"Only a provisional"):
            self.call("void",request)
        self.assertEqual(self.call("custody-statement",{"ref":held["ref"]})["receipt"]["custody"],"collected")
        self.assertEqual(self.handback(held)["custody"],"returned")

    def test_tray_inventory_distinguishes_reserved_collected_and_damaged(self):
        tray = {"tray":"TRAY-A"}
        held = self.held()
        row = self.call("tray-manifest",tray)["specimens"][0]
        self.assertTrue(row["should_be_on_tray"])
        self.assertEqual(row["status"],"reserved")
        self.checkout(held)
        signed = self.call("tray-manifest",tray)["specimens"][0]
        self.assertFalse(signed["should_be_on_tray"])
        self.assertEqual(signed["lesson"],"LESSON-DEPTH")
        self.handback(held,condition="needs_inspection")
        back = self.call("tray-manifest",tray)["specimens"][0]
        self.assertEqual(back["status"],"inspection")
        self.assertIsNone(back["ref"])
