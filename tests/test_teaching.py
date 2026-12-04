from domain import seed
from runtime import storage
from runtime.errors import BusinessError
from tests.helpers import SampleCase


class TeachingTests(SampleCase):
    def open_lesson(self, **fields):
        draft = {**seed.read("labs")["lessons"][0],"code":"LESSON-NEW","room":"SHOP-WEST"}
        return self.call("lesson-open",{**draft,**fields})

    def badge_update(self, **fields):
        badge = {"badge":"BADGE-MEI","revision":1,"authorized_until":"2027-02-15",
                 "enabled":True,"accredited":True}
        return self.call("badge-update",{**badge,**fields},"admin")

    def decide(self, decision, revision=1, lesson="LESSON-NEW"):
        return self.call("lesson-review",{"lesson":lesson,"decision":decision,"revision":revision},"admin")

    def test_lesson_under_review_cannot_query_catalogue(self):
        created = self.open_lesson()
        self.assertEqual(created["review"],"draft")
        with self.assertRaisesRegex(BusinessError,"approved teaching scope"):
            self.query(lesson=created["code"])
        signed = self.decide("approved")
        self.assertEqual(signed["revision"],2)
        self.assertTrue(self.query(lesson=created["code"])["choices"])

    def test_revoked_badge_stops_existing_lesson(self):
        self.badge_update(enabled=False)
        with self.assertRaisesRegex(BusinessError,"authorized dates"):
            self.query()
        card = self.call("lesson-brief",{"lesson":"LESSON-DEPTH"},"viewer")
        self.assertFalse(card["badge_authorized"])
        self.assertFalse(card["controlled_scope"])
        self.assertEqual(card["badge_revision"],2)

    def test_reissuing_same_badge_breaks_previously_signed_sheet(self):
        result = self.query()
        badge = self.badge_update()
        self.assertEqual(badge["revision"],2)
        hold = {"sheet":result["sheet"],"ref":"LOAN-OLD","tool":"TOOL-DEPTH"}
        with self.assertRaisesRegex(BusinessError,"badge changed"):
            self.call("reserve",hold)
        updated = self.query()
        replacement = self.call("reserve",dict(hold,sheet=updated["sheet"]))
        self.assertEqual(replacement["custody"],"reserved")

    def test_offsite_and_unaccredited_are_distinct_custody_reasons(self):
        self.assertTrue(self.call("lesson-brief",{"lesson":"LESSON-DEPTH"})["controlled_scope"])
        for lesson in ("LESSON-TRAVEL","LESSON-START"):
            with self.subTest(lesson=lesson):
                self.assertFalse(self.call("lesson-brief",{"lesson":lesson})["controlled_scope"])
                response = self.query(lesson=lesson)
                self.assertEqual([e["tool"] for e in response["choices"]],["TOOL-DEPTH"])
                excluded = {e["tool"]:e["reason"] for e in response["unavailable"]}
                self.assertIn("protected tool",excluded["TOOL-OLD"])

    def test_one_lesson_cannot_be_approved_after_badge_expiry(self):
        self.open_lesson()
        self.badge_update(authorized_until="2026-12-19")
        with self.assertRaisesRegex(BusinessError,"authorized dates"):
            self.decide("approved")
        with self.assertRaisesRegex(BusinessError,"authorized dates"):
            self.open_lesson(code="LESSON-LATE",day="2026-12-22")
        unchanged = self.call("lesson-brief",{"lesson":"LESSON-NEW"})["lesson"]
        self.assertEqual(unchanged["review"],"draft")

    def test_revoked_lesson_cannot_be_reopened_by_old_approval(self):
        self.decide("revoked",2,"LESSON-DEPTH")
        with self.assertRaisesRegex(BusinessError,"revision already changed"):
            self.decide("approved",2,"LESSON-DEPTH")
        with self.assertRaisesRegex(BusinessError,"Unpermitted"):
            self.decide("approved",3,"LESSON-DEPTH")
        with self.assertRaisesRegex(BusinessError,"approved teaching scope"):
            self.query()

    def test_seed_does_not_restore_revoked_training_papers(self):
        self.decide("revoked",2,"LESSON-DEPTH")
        with storage.transaction(self.db) as conn:
            tally = seed.seed(conn)
        self.assertEqual(tally["lessons"],3)
        member = self.call("lesson-brief",{"lesson":"LESSON-DEPTH"})
        self.assertEqual(member["lesson"]["review"],"revoked")
        self.assertFalse(member["controlled_scope"])

    def test_revocation_appears_in_calendar_without_deleting_lesson(self):
        query = {"badge":"BADGE-MEI","from":"2026-12-19","through":"2026-12-21"}
        initial = self.call("instructor-calendar",query)
        self.assertEqual(len(initial["lessons"]),2)
        self.assertTrue(all(row["teachable"] for row in initial["lessons"]))
        self.decide("revoked",2,"LESSON-DEPTH")
        after = self.call("instructor-calendar",query)
        self.assertEqual(after["lessons"][0]["lesson"]["review"],"revoked")
        self.assertFalse(after["lessons"][0]["teachable"])
        self.assertTrue(after["lessons"][1]["teachable"])
