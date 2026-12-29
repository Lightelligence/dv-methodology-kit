import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "gate", ROOT / "skills/dv-perf-closure/scripts/gate.py"
)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / "pilot"
        shutil.copytree(ROOT / "examples/perf/pilot", self.base)
        self.plan = gate.read(self.base / "plan.json")
        self.release = gate.read(self.base / "release.json")
        self.qual = gate.read(self.base / "qualification.json")
        self.ev = self.base / "evidence"

    def collect(self):
        files = {p.name: gate.digest(p) for p in self.ev.glob("run*.json")}
        (self.ev / "index.json").write_text(json.dumps(files))

    def report(self, allow=True, rebaseline=False):
        for name, data in [
            ("plan", self.plan),
            ("release", self.release),
            ("qualification", self.qual),
        ]:
            path = self.base / (name + ".json")
            if rebaseline and name != "plan":
                data["plan_sha256"] = gate.digest(self.base / "plan.json")
            if gate.read(path) != data:
                path.write_text(json.dumps(data))
        return gate.evaluate(
            self.base / "plan.json",
            self.base / "release.json",
            self.base / "qualification.json",
            self.ev,
            allow,
        )

    def add_run(self, slot_id, scenario):
        record = gate.read(self.ev / "run2.json")
        record.update(slot_id=slot_id, scenario=scenario, run_id="DEMO-4")
        raw = self.ev / "run4.txt"
        raw.write_text("SYNTHETIC fixture for " + scenario)
        record["artifacts"] = [{"path": raw.name, "sha256": gate.digest(raw)}]
        (self.ev / "run4.json").write_text(json.dumps(record))
        self.collect()

    def complete(self):
        (self.ev / "run3.txt").write_text("SYNTHETIC fixture for contention at 180 ns")

        def change(e):
            e["metrics"]["p99_latency"]["value"] = 180
            e["artifacts"][0]["sha256"] = gate.digest(self.ev / "run3.txt")

        self.edit(3, change)
        self.add_run("S04", "post-recovery")

    def edit(self, i, fn):
        p = self.ev / f"run{i}.json"
        e = gate.read(p)
        fn(e)
        p.write_text(json.dumps(e))
        self.collect()

    def status(self, i):
        return self.report()["results"][i - 1]["status"]

    def test_demo(self):
        self.assertEqual(
            self.report()["counts"], {"PASS": 2, "FAIL": 1, "INVALID": 0, "STALE": 0, "NOT_RUN": 1}
        )

    def test_checked_in_report(self):
        self.assertEqual(self.report(), gate.read(self.base / "demo_report.json"))

    def test_extra_failed_qualification(self):
        self.qual["checks"].append({"id": "warmup_filter", "status": "FAIL"})
        self.assertIn("unqualified: warmup_filter", self.report()["errors"])

    def test_demo_disallowed(self):
        self.assertTrue(self.report(False)["errors"])

    def test_all_pass(self):
        self.complete()
        r = self.report()
        self.assertEqual(r["evidence_gate"], "PASS")
        self.assertFalse(r["release_authorized"])
        self.assertEqual(r["requirements"]["PERF-001"]["passed"], 4)

    def test_release_blocks_removed_slot(self):
        self.plan["slots"].pop()
        self.plan["slots"][2]["acceptance"][0]["value"] = 195
        self.assertIn("release plan digest mismatch", self.report()["errors"])

    def test_modified_contract(self):
        self.complete()
        (self.base / "measurement.md").write_text("wrong window")
        self.assertIn("modified measurement contract", self.report()["errors"][0])

    def test_relabelled_scenario(self):
        self.add_run("S04", "continuous")
        self.assertEqual(self.status(4), "INVALID")

    def test_unindexed_metric_edit(self):
        self.complete()
        path = self.ev / "run3.json"
        data = gate.read(path)
        data["metrics"]["p99_latency"]["value"] = 160
        path.write_text(json.dumps(data))
        self.assertIn("digest mismatch", self.report()["errors"][0])

    def test_deleted_failure(self):
        (self.ev / "run3.json").unlink()
        self.assertIn("index", self.report()["errors"][0])

    def test_boolean_seed(self):
        self.edit(1, lambda e: e.update(seed=True))
        self.assertEqual(self.status(1), "INVALID")

    def test_project_mode(self):
        self.complete()
        self.plan["mode"] = self.release["mode"] = self.qual["mode"] = "PROJECT"
        self.report(False, rebaseline=True)
        for n in range(1, 5):
            self.edit(
                n, lambda e: e.update(mode="PROJECT", plan_sha256=self.release["plan_sha256"])
            )
        self.assertEqual(self.report(False)["evidence_gate"], "PASS")
        self.assertTrue(self.report(True)["errors"])

    def test_no_index(self):
        (self.ev / "index.json").unlink()
        self.assertTrue(self.report()["errors"])

    def test_stale_qualification(self):
        self.qual["plan_sha256"] = "old"
        self.assertIn("qualification plan digest", self.report()["errors"][0])

    def test_empty(self):
        self.plan["slots"] = []
        self.assertIn("empty mandatory inventory", self.report(rebaseline=True)["errors"])

    def test_unmapped(self):
        self.plan["audit"][0]["requirement_ids"] = []
        self.assertIn("unmapped audit", self.report(rebaseline=True)["errors"][0])

    def test_tbd(self):
        self.plan["audit"][0]["disposition"] = "TBD"
        self.assertIn("unresolved", self.report(rebaseline=True)["errors"][0])

    def test_stale(self):
        self.edit(1, lambda e: e["revisions"].update(rtl="old"))
        self.assertEqual(self.status(1), "STALE")

    def test_insufficient_load(self):
        self.edit(1, lambda e: e["metrics"]["offered_load"].update(value=10))
        self.assertEqual(self.status(1), "INVALID")

    def test_dut_failure(self):
        self.edit(
            3,
            lambda e: (
                e["metrics"]["p99_latency"].update(value=170),
                e["metrics"]["achieved_outstanding"].update(value=8),
            ),
        )
        self.assertEqual(self.status(3), "FAIL")

    def test_missing_metric(self):
        self.edit(1, lambda e: e["metrics"].pop("p99_latency"))
        self.assertEqual(self.status(1), "INVALID")

    def test_unit(self):
        self.edit(1, lambda e: e["metrics"]["p99_latency"].update(unit="us"))
        self.assertEqual(self.status(1), "INVALID")

    def test_hash(self):
        (self.ev / "run1.txt").write_text("changed")
        self.assertEqual(self.status(1), "INVALID")

    def test_duplicate(self):
        e = gate.read(self.ev / "run1.json")
        e["run_id"] = "duplicate"
        (self.ev / "run4.json").write_text(json.dumps(e))
        self.collect()
        self.assertEqual(self.status(1), "INVALID")

    def test_qualification(self):
        self.qual["checks"][0]["status"] = "FAIL"
        self.assertTrue(self.report()["errors"])

    def test_simulator_failure(self):
        self.edit(1, lambda e: e.update(exit_code=1))
        self.assertEqual(self.status(1), "INVALID")

    def test_integrity_failure(self):
        self.edit(1, lambda e: e["metrics"]["data_mismatch"].update(value=1))
        self.assertEqual(self.status(1), "FAIL")


if __name__ == "__main__":
    unittest.main()
