from runtime.errors import BusinessError
from tests.helpers import SampleCase


class RetrievalTests(SampleCase):
    def test_ranking_tracks_lexical_and_functional_contributions(self):
        result = self.query()
        self.assertEqual([row["tool"] for row in result["choices"]],["TOOL-OLD","TOOL-DEPTH"])
        top, second = result["choices"]
        self.assertGreater(top["text_score"],second["text_score"])
        self.assertEqual((top["feature_score"],second["feature_score"]),(1,1))
        self.assertGreater(top["score"],second["score"])

    def test_unseen_query_retrieves_through_explicit_capabilities(self):
        result = self.query(query="cabinetmaker demonstration")
        self.assertEqual(len(result["choices"]),2)
        for item in result["choices"]:
            self.assertEqual(item["text_score"],0)
            self.assertEqual(item["feature_score"],1)
        diagnostic = {r["tool"]:r["reason"] for r in result["unavailable"]}
        self.assertEqual(diagnostic["TOOL-ANGLE"],"physical capabilities do not cover the lesson")

    def test_most_relevant_term_cannot_override_hard_physical_range(self):
        eligible = self.query(high_mm=90)
        self.assertEqual([r["tool"] for r in eligible["choices"]],["TOOL-DEPTH"])
        rejection = {r["tool"]:r["reason"] for r in eligible["unavailable"]}
        self.assertIn("physical measuring range",rejection["TOOL-OLD"])
        miss = self.query(high_mm=180)
        self.assertEqual(miss["choices"],[])

    def test_finer_requirement_excludes_coarse_inventory(self):
        result = self.query(precision_mm=.15)
        self.assertEqual(result["choices"],[])
        blocked = {r["tool"]:r["reason"] for r in result["unavailable"]}
        self.assertEqual(blocked["TOOL-DEPTH"],"instrument increments exceed classroom precision")
        self.assertEqual(blocked["TOOL-MORTISE"],"outside signed calibration dates")

    def test_normalization_keeps_same_score_not_duplicate_keys(self):
        natural = self.query(query="rabbet gauge")
        variant = self.query(query="ＲＡＢＢＥＴ ＧＡＵＧＥ rabbet")
        self.assertEqual(natural["choices"],variant["choices"])
        self.assertNotEqual(natural["sheet"],variant["sheet"])

    def test_bounded_result_has_no_ghost_custody_choices(self):
        result = self.query(limit=1)
        sheet = self.call("sheet",{"sheet":result["sheet"]},"viewer")
        self.assertEqual(sheet["lesson"],"LESSON-DEPTH")
        self.assertEqual([row["tool"] for row in sheet["recorded"]],["TOOL-OLD"])
        denied = {"sheet":result["sheet"],"tool":"TOOL-DEPTH","ref":"LOAN-NOT-LISTED"}
        with self.assertRaisesRegex(BusinessError,"absent"):
            self.call("reserve",denied)

    def test_idempotency_header_cannot_serve_already_claimed_results(self):
        profile = {"lesson":"LESSON-DEPTH","query":"rabbet gauge","low_mm":10,"high_mm":60,"precision_mm":.2}
        initial = self.call("retrieve",profile,"viewer",key="same-query")
        held = self.call("reserve",{"sheet":initial["sheet"],"ref":"LOAN-GAUGE","tool":"TOOL-OLD"})
        self.assertEqual(held["custody"],"reserved")
        next_sheet = self.call("retrieve",profile,"viewer",key="same-query")
        self.assertNotEqual(next_sheet["sheet"],initial["sheet"])
        self.assertEqual([row["tool"] for row in next_sheet["choices"]],["TOOL-DEPTH"])

    def test_dirty_query_reports_human_readable_failure(self):
        for edits in ({"query":"@@@!"},{"high_mm":10},{"precision_mm":True},{"limit":0}):
            with self.subTest(edits=edits),self.assertRaises(BusinessError):
                self.query(**edits)
        self.assertEqual(self.query()["sheet"],1)
