from runtime.errors import BusinessError
from tests.helpers import SampleCase


class CalibrationTests(SampleCase):
    def test_calibration_samples_near_both_ends(self):
        middle = [{"expected":v,"observed":v} for v in (20,40,50)]
        with self.assertRaisesRegex(BusinessError,"both ends"):
            self.proposed_calibration(points=middle)
        denied = [{"expected":50,"observed":50}] * 3
        with self.assertRaisesRegex(BusinessError,"reference was repeated"):
            self.proposed_calibration(points=denied)

    def test_independent_witness_and_digest_approval(self):
        draft = self.proposed_calibration()
        self.assertEqual(draft["status"],"draft")
        with self.assertRaisesRegex(BusinessError,"draft or digest changed"):
            self.publish(draft,digest="obsolete")
        with self.assertRaisesRegex(BusinessError,"independent witness"):
            self.publish(draft,verifier="WU BENCH")
        published = self.publish(draft)
        self.assertEqual(published["verifier"],"Independent desk")

    def test_outside_range_is_rejected_without_retiring_current_card(self):
        points = [{"expected":v,"observed":v + .3} for v in (0,50,100)]
        draft = self.proposed_calibration(points=points)
        self.assertEqual(draft["largest_error"],.3)
        with self.assertRaisesRegex(BusinessError,"outside declared"):
            self.publish(draft)
        chosen = next(x for x in self.query()["choices"] if x["tool"]=="TOOL-DEPTH")
        self.assertEqual(chosen["calibration"],"CAL-DEPTH")

    def test_future_measurement_cannot_clear_earlier_classes(self):
        draft = self.proposed_calibration(measured="2026-12-21")
        published = self.publish(draft)
        self.assertEqual(published["status"],"valid")
        reject = {r["tool"]:r["reason"] for r in self.query()["unavailable"]}
        self.assertEqual(reject["TOOL-DEPTH"],"outside signed calibration dates")
        self.assertEqual(reject["TOOL-MORTISE"],"outside signed calibration dates")

    def test_new_card_must_be_later_than_current_card(self):
        old = self.proposed_calibration(measured="2026-11-19")
        with self.assertRaisesRegex(BusinessError,"measured later"):
            self.publish(old)
        historical = self.call("calibration-transcript",{"card":"CAL-DEPTH"})
        self.assertEqual(historical["card"]["status"],"valid")
        self.assertEqual(historical["points"][-1]["signed_offset"],.06)

    def test_superseding_card_invalidates_search_proof(self):
        first = self.query()
        draft = self.proposed_calibration()
        self.publish(draft)
        self.assertEqual(self.call("calibration-transcript",{"card":"CAL-DEPTH"})["card"]["status"],"withdrawn")
        checked = self.call("sheet",{"sheet":first["sheet"]},"viewer")
        affected = next(x for x in checked["current"] if x["tool"]=="TOOL-DEPTH")
        self.assertIn("Calibration changed",affected["blocked"])
        selected = next(x for x in self.query()["choices"] if x["tool"]=="TOOL-DEPTH")
        self.assertEqual(selected["calibration"],"CAL-NEW")

    def test_withdrawn_card_no_longer_supports_held_custody(self):
        held = self.held()
        self.call("calibration-withdraw",{"card":"CAL-DEPTH"},"admin")
        with self.assertRaisesRegex(BusinessError,"no current signed calibration"):
            self.checkout(held)
        result = self.call("reconcile",{"lesson":"LESSON-DEPTH"},"admin")
        self.assertEqual(result["voided"],[held["ref"]])
        receipt = self.call("custody-statement",{"ref":held["ref"]})
        self.assertEqual(receipt["trail"][-1]["memorandum"],"no current signed calibration")

    def test_drift_alignment_only_uses_equal_reference_points(self):
        points = [{"expected":point,"observed":point} for point in (0,40,100)]
        draft = self.proposed_calibration(points=points)
        report = self.call("calibration-drift",{"card":draft["card"],"prior":"CAL-DEPTH"})
        self.assertEqual(report["common_points"],2)
        self.assertEqual(report["point_drift"],[
            {"expected":0,"drift":-.05},{"expected":100,"drift":-.06},
        ])
        with self.assertRaisesRegex(BusinessError,"matching tool and seal"):
            self.call("calibration-drift",{"card":draft["card"],"prior":"CAL-OLD"})
