"""SQLite-backed workshop records shared by business test classes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from domain import seed
from runtime import dispatch, storage


class SampleCase(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory(prefix="tool-study-"))
        self.db = Path(folder) / "test.sqlite"
        with storage.transaction(self.db) as conn:
            seed.seed(conn)

    def call(self, operation, body=None, role="operator", key=None):
        return dispatch.invoke(operation,body if body is not None else {},role,self.db,key)

    def query(self, **fields):
        args = {"lesson":"LESSON-DEPTH","query":"rabbet gauge","low_mm":10,
                "high_mm":60,"precision_mm":.2}
        return self.call("retrieve",{**args,**fields},"viewer")

    def proposed_calibration(self, **fields):
        args = {**seed.read("calibration")[0],"card":"CAL-NEW",
                "measured":"2026-12-15","expires":"2027-01-31"}
        return self.call("calibration-submit",{**args,**fields})

    def publish(self, draft, **fields):
        body = {"card":draft["card"],"digest":draft["digest"],"verifier":"Independent desk"}
        return self.call("calibration-publish",{**body,**fields},"admin")

    def held(self, *, tool="TOOL-DEPTH", ref="LOAN-ONE"):
        shortlist = self.query()
        return self.call("reserve",{"sheet":shortlist["sheet"],"ref":ref,"tool":tool})

    def checkout(self, held, **fields):
        body = {"ref":held["ref"],"day":"2026-12-20","badge":"BADGE-MEI",
                "seal":held["seal"],"signature":"TEACH-OUT"}
        return self.call("checkout",{**body,**fields})

    def handback(self, held, **fields):
        body = {"ref":held["ref"],"seal":held["seal"],"signature":"TEACH-IN",
                "condition":"sound","note":"All physical points verified"}
        return self.call("return",{**body,**fields})
