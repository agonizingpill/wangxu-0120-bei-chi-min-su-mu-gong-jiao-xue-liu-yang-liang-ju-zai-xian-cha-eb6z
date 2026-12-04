from pathlib import Path
from tempfile import TemporaryDirectory

from domain import pocket, seed
from runtime import dispatch
from runtime.errors import BusinessError
from tests.helpers import SampleCase


class PocketCase(SampleCase):
    def setUp(self):
        super().setUp()
        folder = self.enterContext(TemporaryDirectory(prefix="pocket-"))
        self.pocket_db = Path(folder) / "pocket.sqlite3"

    def fetch(self, command, body):
        return dispatch.invoke(command, body, "viewer", self.db)

    def publish(self):
        return self.call("edition-publish", {}, "admin")

    def sync(self, limit=25):
        with pocket.transaction(self.pocket_db) as conn:
            return pocket.sync(conn, self.fetch, limit=limit)

    def sync_all(self):
        while True:
            result = self.sync()
            if result["pending_edition"] is None:
                return result

    def search(self, **fields):
        args = {"query": "rabbet gauge", "features": ["depth", "marking"], "day": "2026-12-20",
                "low_mm": 10, "high_mm": 60, "precision_mm": .2}
        with pocket.transaction(self.pocket_db, write=False) as conn:
            return pocket.search(conn, {**args, **fields})

    def status(self):
        with pocket.transaction(self.pocket_db, write=False) as conn:
            return pocket.status(conn)

    def retire_depth(self):
        self.call("inventory-move", {"tool": "TOOL-DEPTH", "state": "inspection",
                                     "revision": 1, "reason": "Seal desk observation"})


class OfflineSearchTests(PocketCase):
    def test_search_recalls_by_name_and_craft_then_checks_range_and_calibration(self):
        self.publish()
        self.sync_all()
        result = self.search()
        self.assertEqual(result["active_edition"], 1)
        self.assertEqual([row["tool"] for row in result["choices"]], ["TOOL-DEPTH"])
        blocked = {row["tool"]: row["reason"] for row in result["unavailable"]}
        self.assertEqual(blocked["TOOL-OLD"], "protected tool does not qualify for this teaching scope")
        self.assertEqual(blocked["TOOL-MORTISE"], "outside signed calibration dates")
        self.assertEqual(blocked["TOOL-ANGLE"], "physical capabilities do not cover the lesson")

    def test_teaching_requirements_filter_measure_span_precision_and_signed_dates(self):
        self.publish()
        self.sync_all()
        coarse = self.search(precision_mm=.15)
        self.assertEqual(coarse["choices"], [])
        self.assertEqual({row["tool"]: row["reason"] for row in coarse["unavailable"]}["TOOL-DEPTH"],
                         "instrument increments exceed classroom precision")
        wide = self.search(high_mm=180)
        self.assertEqual({row["tool"]: row["reason"] for row in wide["unavailable"]}["TOOL-DEPTH"],
                         "requested interval exceeds the physical measuring range")
        late = self.search(day="2027-03-01")
        self.assertEqual({row["tool"]: row["reason"] for row in late["unavailable"]}["TOOL-DEPTH"],
                         "outside signed calibration dates")

    def test_unsynced_pocket_has_empty_catalog_and_no_lending_sheet(self):
        result = self.search()
        self.assertEqual(result["active_edition"], 0)
        self.assertEqual(result["choices"], [])
        self.assertNotIn("sheet", result)
        self.assertIn("online search sheet", result["notice"])

    def test_dirty_offline_query_is_rejected(self):
        self.publish()
        self.sync_all()
        for edits in ({"features": []}, {"day": "20-12-2026"}, {"high_mm": 5}, {"query": "@@@!"}):
            with self.subTest(edits=edits), self.assertRaises(BusinessError):
                self.search(**edits)


class EditionSyncTests(PocketCase):
    def test_interrupted_sync_keeps_previous_edition_searchable(self):
        self.publish()
        self.sync_all()
        self.retire_depth()
        second = self.publish()
        self.assertEqual(second["removals"], 1)
        partial = self.sync(limit=1)
        self.assertEqual((partial["active_edition"], partial["pending_edition"]), (1, 2))
        self.assertGreater(partial["remaining"], 0)
        result = self.search()
        self.assertEqual(result["active_edition"], 1)
        blocked = {row["tool"]: row["reason"] for row in result["unavailable"]}
        self.assertEqual(blocked["TOOL-ANGLE"], "physical capabilities do not cover the lesson")

    def test_received_retire_record_pulls_tool_before_edition_completes(self):
        self.publish()
        self.sync_all()
        self.retire_depth()
        self.publish()
        self.sync(limit=1)
        self.assertEqual(self.status()["active_edition"], 1)
        blocked = {row["tool"]: row["reason"] for row in self.search()["unavailable"]}
        self.assertEqual(blocked["TOOL-DEPTH"], "tool left ready teaching inventory")

    def test_received_withdraw_record_pulls_tool_before_edition_completes(self):
        self.publish()
        self.sync_all()
        self.call("calibration-withdraw", {"card": "CAL-DEPTH"}, "admin")
        self.publish()
        self.sync(limit=1)
        self.assertEqual(self.status()["active_edition"], 1)
        blocked = {row["tool"]: row["reason"] for row in self.search()["unavailable"]}
        self.assertEqual(blocked["TOOL-DEPTH"], "signed calibration is no longer valid")

    def test_removal_survives_process_restart(self):
        self.publish()
        self.sync_all()
        self.retire_depth()
        self.publish()
        self.sync(limit=1)
        reopened = self.status()
        self.assertEqual((reopened["active_edition"], reopened["pending_edition"]), (1, 2))
        self.assertEqual(reopened["removals"], 1)
        blocked = {row["tool"]: row["reason"] for row in self.search()["unavailable"]}
        self.assertIn("TOOL-DEPTH", blocked)

    def test_new_edition_activates_only_when_every_record_arrived(self):
        self.publish()
        self.sync_all()
        extra = {**seed.read("catalog")[0], "code": "TOOL-NEXT", "seal": "SEAL-NEXT",
                 "synonyms": ["rabbet", "scribe"]}
        self.call("inventory-enter", extra, "admin")
        card = {**seed.read("calibration")[0], "card": "CAL-NEXT", "tool": "TOOL-NEXT",
                "seal": "SEAL-NEXT"}
        draft = self.call("calibration-submit", card)
        self.publish_card(draft)
        self.publish()
        self.sync(limit=2)
        state = self.status()
        self.assertEqual((state["active_edition"], state["pending_edition"]), (1, 2))
        self.assertNotIn("TOOL-NEXT", [row["tool"] for row in self.search()["choices"]])
        final = self.sync_all()
        self.assertEqual(final["active_edition"], 2)
        self.assertIn("TOOL-NEXT", [row["tool"] for row in self.search()["choices"]])

    def publish_card(self, draft):
        body = {"card": draft["card"], "digest": draft["digest"], "verifier": "Independent desk"}
        return self.call("calibration-publish", body, "admin")

    def test_late_record_from_old_edition_cannot_resurrect_tool(self):
        self.publish()
        self.sync_all()
        self.retire_depth()
        self.publish()
        self.sync_all()
        self.assertEqual(self.status()["active_edition"], 2)
        stale = self.fetch("edition-record", {"edition": 1, "record": "entry:TOOL-DEPTH"})
        with pocket.transaction(self.pocket_db) as conn:
            self.assertEqual(pocket.ingest(conn, 1, stale), "stale")
            self.assertEqual(pocket.ingest(conn, 1, stale), "stale")
        result = self.search()
        self.assertNotIn("TOOL-DEPTH", [row["tool"] for row in result["choices"]])
        with pocket.transaction(self.pocket_db, write=False) as conn:
            found = conn.execute("SELECT 1 FROM pocket_entries WHERE tool='TOOL-DEPTH'").fetchone()
        self.assertIsNone(found)

    def test_sync_retries_never_duplicate_records(self):
        self.publish()
        first = self.sync(limit=2)
        self.assertEqual(first["fetched"], 2)
        staged_once = self.status()["staged"]
        record = self.fetch("edition-record", {"edition": 1, "record": "entry:TOOL-DEPTH"})
        with pocket.transaction(self.pocket_db) as conn:
            self.assertEqual(pocket.ingest(conn, 1, record), "staged")
            self.assertEqual(pocket.ingest(conn, 1, record), "staged")
        self.assertEqual(self.status()["staged"], staged_once)
        self.sync_all()
        again = self.sync_all()
        self.assertEqual((again["fetched"], again["activated"]), (0, False))
        self.assertEqual(self.status()["entries"], 4)

    def test_manifest_digest_rejects_tampered_payload(self):
        self.publish()
        self.sync(limit=1)
        record = self.fetch("edition-record", {"edition": 1, "record": "entry:TOOL-DEPTH"})
        record["payload"]["title"] = "Forged gauge"
        with pocket.transaction(self.pocket_db) as conn:
            with self.assertRaisesRegex(BusinessError, "digest"):
                pocket.ingest(conn, 1, record)

    def test_removal_feed_covers_editions_skipped_between_syncs(self):
        self.publish()
        self.sync_all()
        self.retire_depth()
        self.publish()
        extra = {**seed.read("catalog")[0], "code": "TOOL-NEXT", "seal": "SEAL-NEXT"}
        self.call("inventory-enter", extra, "admin")
        self.publish()
        self.assertEqual(self.fetch("edition-status", {})["latest"], 3)
        self.sync(limit=1)
        self.assertEqual(self.status()["pending_edition"], 3)
        blocked = {row["tool"]: row["reason"] for row in self.search()["unavailable"]}
        self.assertEqual(blocked["TOOL-DEPTH"], "tool left ready teaching inventory")

    def test_reactivated_tool_returns_only_through_a_complete_new_edition(self):
        self.publish()
        self.sync_all()
        self.retire_depth()
        self.publish()
        self.sync_all()
        self.call("inventory-move", {"tool": "TOOL-DEPTH", "state": "ready", "revision": 2,
                                     "seal": "SEAL-BACK", "reason": "Inspection cleared"})
        self.publish()
        self.sync(limit=1)
        self.assertNotIn("TOOL-DEPTH", [row["tool"] for row in self.search()["choices"]])
        self.sync_all()
        blocked = {row["tool"]: row["reason"] for row in self.search()["unavailable"]}
        self.assertEqual(blocked["TOOL-DEPTH"], "signed card belongs to a different seal")


class EditionPublishTests(PocketCase):
    def test_publish_without_changes_reuses_current_edition(self):
        first = self.publish()
        self.assertEqual((first["edition"], first["published"]), (1, True))
        again = self.publish()
        self.assertEqual((again["edition"], again["published"]), (1, False))
        self.retire_depth()
        third = self.publish()
        self.assertEqual((third["edition"], third["published"], third["removals"]), (2, True, 1))

    def test_viewer_cannot_publish_editions(self):
        with self.assertRaisesRegex(BusinessError, "Role cannot perform"):
            self.call("edition-publish", {}, "viewer")

    def test_manifest_orders_removals_before_entries_and_cards(self):
        self.publish()
        self.retire_depth()
        self.publish()
        listing = self.fetch("edition-manifest", {"edition": 2})
        kinds = [row["kind"] for row in listing["records"]]
        rank = {"removal": 0, "entry": 1, "card": 2}
        self.assertEqual(kinds[0], "removal")
        self.assertEqual(kinds, sorted(kinds, key=rank.__getitem__))
        payload = self.fetch("edition-record", {"edition": 2, "record": "removal:TOOL-DEPTH"})
        self.assertEqual(payload["payload"]["kind"], "retire")

    def test_sync_is_a_noop_when_pocket_is_current(self):
        self.publish()
        self.sync_all()
        result = self.sync()
        self.assertEqual((result["fetched"], result["remaining"], result["activated"]), (0, 0, False))
        self.assertEqual(result["active_edition"], 1)
