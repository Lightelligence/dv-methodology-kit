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

    def test_include_metrics_and_hop_latencies(self):
        hops = {
            "ucie_rx": {"mean_ns": 32.0, "p99_ns": 38.0},
            "eth_mac": {"mean_ns": 54.0, "p99_ns": 62.0},
            "serdes_tx": {"mean_ns": 35.0, "p99_ns": 40.0},
        }
        self.edit(1, lambda e: e.update(hop_latencies=hops))
        r = gate.evaluate(
            self.base / "plan.json",
            self.base / "release.json",
            self.base / "qualification.json",
            self.ev,
            True,
            include_metrics=True,
        )
        self.assertEqual(r["results"][0]["status"], "PASS")
        self.assertEqual(r["results"][0]["hop_latencies"], hops)
        self.assertIn("p99_latency", r["results"][0]["observed_metrics"])

        # Malformed hop_latencies fails closed as INVALID
        self.edit(1, lambda e: e.update(hop_latencies={"ucie_rx": {"mean_ns": "bad"}}))
        self.assertEqual(self.status(1), "INVALID")

    def test_baseline_drift_detects_margin_erosion_before_budget_fail(self):
        self.complete()
        # Capture baseline snapshot with S01 p99_latency = 140 ns
        base_report = gate.evaluate(
            self.base / "plan.json",
            self.base / "release.json",
            self.base / "qualification.json",
            self.ev,
            True,
            include_metrics=True,
        )
        base_file = self.base / "baseline_report.json"
        base_file.write_text(json.dumps(base_report), encoding="utf-8")

        # Regress S01 p99_latency from 140 ns -> 168 ns (+20%, still <= 180 ns budget)
        self.edit(1, lambda e: e["metrics"]["p99_latency"].update(value=168))

        # Alert-only mode: budget still passes, but drift report flags S01 regression
        r_warn = gate.evaluate(
            self.base / "plan.json",
            self.base / "release.json",
            self.base / "qualification.json",
            self.ev,
            True,
            baseline_path=base_file,
            drift_pct=5.0,
            fail_on_drift=False,
        )
        self.assertEqual(r_warn["evidence_gate"], "PASS")
        self.assertEqual(r_warn["baseline_drift"]["regressed_count"], 1)
        s01_drift = [x for x in r_warn["baseline_drift"]["slots"] if x["slot_id"] == "S01"][0]
        p99_row = [m for m in s01_drift["metrics"] if m["metric"] == "p99_latency"][0]
        self.assertEqual(p99_row["direction"], "REGRESSED")
        self.assertAlmostEqual(p99_row["delta_pct"], 20.0, places=2)

        # Strict mode: blocks gate on drift regression
        r_strict = gate.evaluate(
            self.base / "plan.json",
            self.base / "release.json",
            self.base / "qualification.json",
            self.ev,
            True,
            baseline_path=base_file,
            drift_pct=5.0,
            fail_on_drift=True,
        )
        self.assertEqual(r_strict["evidence_gate"], "BLOCKED")
        self.assertTrue(any("baseline drift regression" in err for err in r_strict["errors"]))

    def test_baseline_drift_accepts_previous_evidence_dir(self):
        self.complete()
        prev_ev = self.base / "prev_evidence"
        shutil.copytree(self.ev, prev_ev)
        self.edit(1, lambda e: e["metrics"]["p99_latency"].update(value=155))
        r = gate.evaluate(
            self.base / "plan.json",
            self.base / "release.json",
            self.base / "qualification.json",
            self.ev,
            True,
            baseline_path=prev_ev,
            drift_pct=5.0,
        )
        self.assertEqual(r["baseline_drift"]["regressed_count"], 1)


verify_spec = importlib.util.spec_from_file_location(
    "verify_samples", ROOT / "skills/dv-perf-closure/scripts/verify_samples.py"
)
verify_samples = importlib.util.module_from_spec(verify_spec)
verify_spec.loader.exec_module(verify_samples)


class VerifySamplesTests(unittest.TestCase):
    def test_recomputes_percentiles_fairness_hops_and_crosschecks_evidence(self):
        rows = []
        for i in range(100):
            lat = 100.0 + (i % 10) * 5.0  # 100..145 repeating steadily across window
            rows.append(
                {
                    "start_ns": 1000.0 + i * 50.0,
                    "end_ns": 1000.0 + i * 50.0 + lat,
                    "status": "ok",
                    "flow_id": f"flow_{i % 4}",
                    "bytes": 256,
                    "hops": {"ucie_rx": 30.0, "noc": lat - 60.0, "eth_tx": 30.0},
                }
            )
        evidence = {
            "metrics": {
                "samples": {"value": 100, "unit": "count"},
                "p99_latency": {"value": 145.0, "unit": "ns"},
                "jains_fairness": {"value": 1.0, "unit": "ratio"},
            }
        }
        rep = verify_samples.analyze_samples(
            rows,
            percentile_method="nearest-rank",
            min_samples=50,
            max_drift_pct=5.0,
            min_fairness=0.95,
            hop_tolerance_ns=0.5,
            evidence=evidence,
            evidence_tolerance_pct=1.0,
        )
        self.assertTrue(rep["ok"], msg=rep["failures"])
        self.assertEqual(rep["latency_ns"]["p99"], 145.0)
        self.assertTrue(rep["convergence"]["converged"])
        self.assertEqual(rep["fairness"]["jains_fairness"], 1.0)
        self.assertTrue(rep["hop_breakdown"]["reconciled"])
        self.assertTrue(rep["evidence_crosscheck"]["matched"])

    def test_catches_non_stationary_climbing_queue(self):
        rows = [{"start_ns": float(i * 10), "latency_ns": 100.0 if i < 20 else 160.0} for i in range(40)]
        rep = verify_samples.analyze_samples(rows, max_drift_pct=10.0)
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["convergence"]["converged"])

    def test_catches_censored_and_in_flight_samples(self):
        rows = [{"latency_ns": 110.0, "status": "ok"} for _ in range(20)]
        rows.append({"status": "in_flight"})
        rows.append({"status": "dropped"})
        rep = verify_samples.analyze_samples(rows, max_censored=0)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["censored_total"], 2)

    def test_catches_flow_starvation_via_jains_fairness(self):
        rows = [{"latency_ns": 120.0, "flow_id": "hot"} for _ in range(95)]
        rows += [{"latency_ns": 120.0, "flow_id": "starved"} for _ in range(5)]
        rep = verify_samples.analyze_samples(rows, min_fairness=0.90)
        self.assertFalse(rep["ok"])
        self.assertLess(rep["fairness"]["jains_fairness"], 0.65)

    def test_catches_hop_reconciliation_mismatch_and_sv_p99_discrepancy(self):
        rows = [
            {"latency_ns": 180.0, "hops": {"a": 50.0, "b": 50.0}}
            for _ in range(20)
        ]
        ev = {"metrics": {"p99_latency": {"value": 120.0, "unit": "ns"}}}
        rep = verify_samples.analyze_samples(rows, hop_tolerance_ns=1.0, evidence=ev)
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["hop_breakdown"]["reconciled"])
        self.assertFalse(rep["evidence_crosscheck"]["matched"])

    def test_csv_loader_with_warmup_and_hop_columns(self):
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "raw.csv"
            lines = ["start_ns,end_ns,status,flow_id,bytes,hop.rx,hop.tx"]
            # 5 warm-up spikes before 500ns
            for i in range(5):
                lines.append(f"{i * 50},{i * 50 + 900},ok,f0,64,450,450")
            # 20 steady-state rows >= 500ns
            for i in range(20):
                s = 500 + i * 20
                lines.append(f"{s},{s + 100},ok,f{i % 2},64,40,60")
            csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            rows = verify_samples.load_samples(csv_path)
            rep = verify_samples.analyze_samples(rows, warmup_ns=500.0, min_samples=20, min_fairness=0.99)
            self.assertTrue(rep["ok"], msg=rep["failures"])
            self.assertEqual(rep["warmup_excluded"], 5)
            self.assertEqual(rep["latency_ns"]["p99"], 100.0)
            self.assertEqual(rep["hop_breakdown"]["hops"]["rx"]["mean_ns"], 40.0)


if __name__ == "__main__":
    unittest.main()
