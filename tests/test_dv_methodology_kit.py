#!/usr/bin/env python3
"""Unit tests for dv-methodology-kit core parser and RHEL/LSF hooks."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
PARSE_SCRIPT = REPO_ROOT / "skills" / "dv-triage-debug" / "scripts" / "parse_vcs_log.py"
CLUSTER_SCRIPT = REPO_ROOT / "skills" / "dv-regression-triage" / "scripts" / "cluster_regression.py"
CHECK_DV_DIFF_SCRIPT = REPO_ROOT / "skills" / "dv-dev" / "scripts" / "check_dv_diff.py"
CLASSIFY_SCRIPT = REPO_ROOT / "skills" / "dv-review" / "scripts" / "classify_diff.py"
AUDIT_TESTPLAN_SCRIPT = REPO_ROOT / "skills" / "dv-spec-to-testplan" / "scripts" / "audit_testplan.py"
SUMMARIZE_COV_SCRIPT = REPO_ROOT / "skills" / "dv-coverage-closure" / "scripts" / "summarize_coverage.py"
AUDIT_RAL_SCRIPT = REPO_ROOT / "skills" / "ral-csr-selfcheck" / "scripts" / "audit_ral.py"
TRACE_NETLIST_SCRIPT = REPO_ROOT / "skills" / "netlist-structural-check" / "scripts" / "trace_netlist.py"
CHECK_RESET_TIMING_SCRIPT = REPO_ROOT / "skills" / "reset-release-settle-check" / "scripts" / "check_reset_timing.py"
SIM_WATCH_SCRIPT = REPO_ROOT / "skills" / "sim-heartbeat-monitor" / "scripts" / "sim_watch.py"
EXTRACT_TP_BRIEF_SCRIPT = REPO_ROOT / "skills" / "wave-inspector" / "scripts" / "extract_tp_brief.py"
CHECK_EDA_ENV_SCRIPT = REPO_ROOT / "skills" / "eda-env" / "scripts" / "check_eda_env.py"
PRETOOL_SCRIPT = REPO_ROOT / "hooks" / "pretool_guard.py"
SESSION_SCRIPT = REPO_ROOT / "hooks" / "session_env_check.py"


class TestParseVcsLog(unittest.TestCase):
    def _run_parser(self, content: str) -> dict:
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as fh:
            fh.write(content)
            path = Path(fh.name)
        try:
            proc = subprocess.run(
                [sys.executable, str(PARSE_SCRIPT), str(path)],
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(proc.stdout)
        finally:
            path.unlink(missing_ok=True)

    def test_uvm_first_error_and_cascade(self) -> None:
        log = "\n".join([
            "Command: simv +UVM_TESTNAME=sys_iod_eth_smoke +ntb_random_seed=42",
            "FSDB Dumper: dumping to /nfs/regression/lwang/x3/waves/test.fsdb",
            "UVM_INFO @ 100ns: uvm_test_top [INIT] started",
            "UVM_ERROR hw/dv/scb.sv(128) @ 5420ns: uvm_test_top.env.scb [DATA_MISMATCH] exp=0xdead got=0xbeef",
            "UVM_ERROR hw/dv/scb.sv(128) @ 5430ns: uvm_test_top.env.scb [DATA_MISMATCH] exp=0x1111 got=0x2222",
            "UVM_FATAL @ 9000ns: reporter [PH_TIMEOUT] phase timeout",
            "UVM_ERROR :    2",
            "UVM_FATAL :    1",
        ])
        res = self._run_parser(log)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["stage"], "runtime_uvm")
        self.assertEqual(res["metadata"]["uvm_testname"], "sys_iod_eth_smoke")
        self.assertEqual(res["metadata"]["seed"], "42")
        self.assertEqual(res["metadata"]["fsdb_files"], ["/nfs/regression/lwang/x3/waves/test.fsdb"])
        self.assertEqual(res["first_error"]["id"], "DATA_MISMATCH")
        self.assertEqual(res["first_error"]["time"], "5420ns")
        self.assertEqual(res["first_error"]["source"], "hw/dv/scb.sv:128")
        self.assertEqual(res["cascade_summary"]["total_error_events"], 3)

    def test_license_error(self) -> None:
        log = "Error-[LIC] No license key for VCS on host sh-login01\n"
        res = self._run_parser(log)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["stage"], "env_license")
        self.assertEqual(res["first_error"]["kind"], "license_error")

    def test_pass_log(self) -> None:
        log = "\n".join([
            "UVM_INFO @ 10ns: reporter [RNTST] Running test +UVM_TESTNAME=sys_sanity",
            "Automatic random seed used: 12345",
            "UVM_ERROR :    0",
            "UVM_FATAL :    0",
            "** TEST PASSED **",
        ])
        res = self._run_parser(log)
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["stage"], "pass")
        self.assertIsNone(res["first_error"])

    def test_xinanriver_custom_uvmf_error_and_sequence(self) -> None:
        log = "\n".join([
            "Command: simv +ntb_random_seed=99 +UVM_TESTNAME=sys_iod_test +UVMF_TOP_LEVEL_SEQUENCE=sys_env_pkg::sys_iod_eth_seq_c",
            "%I-(       sys_iod_eth_seq.svh:  42)[top_level_sequence]{ 100.000} starting",
            "%E-(     sys_env_eth_scb.sv: 612)[environment.scoreboard.eth_frame_scb]{ 5420.125} port 0 mismatch exp=0xaa got=0xbb",
            "%F-(         global_env.svh: 210)[environment.global_env]{ 9000.000} PH_TIMEOUT watchdog expired",
            "UVM_ERROR :    1",
            "UVM_FATAL :    1",
        ])
        res = self._run_parser(log)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["stage"], "runtime_uvm")
        self.assertEqual(res["metadata"]["uvmf_sequence"], "sys_env_pkg::sys_iod_eth_seq_c")
        self.assertEqual(res["first_error"]["kind"], "UVM_ERROR")
        self.assertEqual(res["first_error"]["id"], "%E-")
        self.assertEqual(res["first_error"]["source"], "sys_env_eth_scb.sv:612")
        self.assertEqual(res["first_error"]["hierarchy"], "environment.scoreboard.eth_frame_scb")
        self.assertEqual(res["first_error"]["time"], "5420.125")
        self.assertEqual(res["cascade_summary"]["total_error_events"], 2)

    def test_ignores_benign_killed_in_uvm_info_and_parses_underscore_padded_err(self) -> None:
        log = "\n".join([
            "%I-( : 0)[+ment.host_env.pcie_agt.driver_transaction_seqr[0]]{ 828953.347} Dropping response for sequence 7345, sequence not found. Probable cause: sequence exited or has been killed",
            "%E-(+five_route_ptpx_power_seq.svh:_708)[top_level_sequence________________________________]{_887001.304} The analysis window is not a sustained five-route window",
            "UVM_ERROR :    1",
        ])
        res = self._run_parser(log)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["stage"], "runtime_uvm")
        self.assertEqual(res["cascade_summary"]["env_hits"], 0)
        self.assertEqual(res["first_error"]["kind"], "UVM_ERROR")
        self.assertEqual(res["first_error"]["source"], "+five_route_ptpx_power_seq.svh:708")
        self.assertEqual(res["first_error"]["hierarchy"], "top_level_sequence")
        self.assertEqual(res["first_error"]["time"], "887001.304")

    def test_xinanriver_finish_and_sibling_pass_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_path = Path(td) / "stdout.log"
            log_path.write_text(
                "\n".join([
                    "Command: simv +ntb_random_seed=1874766368 +UVM_TESTNAME=sys_iod_test +UVMF_TOP_LEVEL_SEQUENCE=sys_env_pkg::perf_seq",
                    "--- UVM Report Summary ---",
                    "UVM_INFO : 100",
                    "UVM_WARNING : 0",
                    "UVM_ERROR : 0",
                    "UVM_FATAL : 0",
                    "$finish at simulation time  892148.268ns",
                    "           V C S   S i m u l a t i o n   R e p o r t ",
                ]),
                encoding="utf-8",
            )
            (Path(td) / "stdout.log.pass").write_text("sh-ic20\nNo Err found\n", encoding="utf-8")
            (Path(td) / "rerun.sh").write_text(
                "\n".join([
                    'if (( rc != 0 )) && [[ "${SIMMER_KEEP_TERMINAL:-0}" == 1 && -t 0 ]]; then',
                    '  read -r -p "Press Enter" || true',
                    "fi",
                    '"$SIMMER_BIN" -t //hw/dv/project_benches/sys/tb/tests:my_perf_test --seed 1874766368',
                ]) + "\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(PARSE_SCRIPT), str(log_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            res = json.loads(proc.stdout)
            self.assertEqual(res["verdict"], "PASS")
            self.assertEqual(res["stage"], "pass")
            self.assertEqual(res["metadata"]["finish_time"], "892148.268ns")
            self.assertEqual(res["metadata"]["sibling_status"], "pass")
            self.assertEqual(res["metadata"]["rerun_selector"], "//hw/dv/project_benches/sys/tb/tests:my_perf_test")

    def test_ral_alias_warning_does_not_hijack_real_uvm_error(self) -> None:
        log = "\n".join([
            "UVM_WARNING @ 0ns: reporter [uvm_reg_map] RegModel In map default_map overlaps with address 0x100",
            "UVM_ERROR hw/dv/scb.sv(99) @ 5420ns: uvm_test_top.env.scb [CRC_ERR] bad crc",
            "UVM_ERROR : 1",
            "UVM_FATAL : 0",
        ])
        res = self._run_parser(log)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["first_error"]["id"], "CRC_ERR")
        self.assertEqual(res["first_error"]["source"], "hw/dv/scb.sv:99")
        self.assertEqual(res["metadata"]["ral_alias_warning_count"], 1)
        self.assertIn("ral-csr-selfcheck", res["recommended_specialists"])

    def test_catches_fake_pass_variants_as_suspect_pass(self) -> None:
        # 1. Zero-time $finish
        res0 = self._run_parser("\n".join([
            "UVM_INFO @ 0ns: reporter [RNTST] Running test +UVM_TESTNAME=smoke_test",
            "UVM_ERROR : 0",
            "UVM_FATAL : 0",
            "$finish at simulation time 0ns",
            "** TEST PASSED **",
        ]))
        self.assertEqual(res0["verdict"], "SUSPECT_PASS")
        self.assertTrue(any("zero_time_finish" in f for f in res0["fake_pass_flags"]))
        self.assertIn("wave-inspector", res0["recommended_specialists"])

        # 2. Zero checked transactions + disabled assertions
        res1 = self._run_parser("\n".join([
            "Command: simv +UVM_TESTNAME=smoke_test -assert disable",
            "UVM_INFO @ 100ns: uvm_test_top.env.scb [SCB] Summary: 0 transactions checked",
            "UVM_ERROR : 0",
            "UVM_FATAL : 0",
            "$finish at simulation time 1000ns",
            "** TEST PASSED **",
        ]))
        self.assertEqual(res1["verdict"], "SUSPECT_PASS")
        self.assertTrue(any("zero_checked_transactions" in f for f in res1["fake_pass_flags"]))
        self.assertTrue(any("assertions_disabled_or_demoted" in f for f in res1["fake_pass_flags"]))

        # 3. GLS timing violation inside passing run
        res2 = self._run_parser("\n".join([
            "UVM_INFO @ 50ns: reporter [RNTST] Running test +UVM_TESTNAME=gls_smoke_test",
            "Warning-[TCHK_SETUPHOLD] Timing violation at 200ns on u_dut.u_ff",
            "UVM_ERROR : 0",
            "UVM_FATAL : 0",
            "$finish at simulation time 1000ns",
            "** TEST PASSED **",
        ]))
        self.assertEqual(res2["verdict"], "SUSPECT_PASS")
        self.assertEqual(res2["metadata"]["gls_timing_violation_count"], 1)
        self.assertIn("reset-release-settle-check", res2["recommended_specialists"])

        # 4. +UVM_TESTNAME with zero UVM activity & no report summary -> SUSPECT_PASS and --strict exits 1
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as fh:
            fh.write("Command: simv +UVM_TESTNAME=empty_test\n$finish at simulation time 10ns\n")
            p = Path(fh.name)
        try:
            proc = subprocess.run(
                [sys.executable, str(PARSE_SCRIPT), str(p), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res3 = json.loads(proc.stdout)
            self.assertEqual(res3["verdict"], "SUSPECT_PASS")
            self.assertTrue(any("missing_uvm_activity" in f for f in res3["fake_pass_flags"]))
        finally:
            p.unlink(missing_ok=True)

    def test_parses_vcs_multiline_compile_standalone_sv_error_dpi_crash_and_daidir(self) -> None:
        # Multi-line VCS Error-[...] with file/line on next line + daidir extraction
        res_comp = self._run_parser("\n".join([
            "Chronologic VCS simulator using /work/build/sys_tb__VCS_VCOMP/simv.daidir",
            "Error-[ICPSD] Illegal combination of procedural and continuous drivers",
            '  "hw/dv/tb_top.sv", 88: signal foo has multiple drivers',
        ]))
        self.assertEqual(res_comp["verdict"], "FAIL")
        self.assertEqual(res_comp["stage"], "compile")
        self.assertEqual(res_comp["first_error"]["source"], "hw/dv/tb_top.sv:88")
        self.assertEqual(res_comp["metadata"]["daidir_paths"], ["/work/build/sys_tb__VCS_VCOMP/simv.daidir"])

        # Standalone SV $error without `at time`
        res_sv = self._run_parser('Error: "hw/dv/chk.sv", 42: unexpected crc mismatch\n')
        self.assertEqual(res_sv["verdict"], "FAIL")
        self.assertEqual(res_sv["first_error"]["kind"], "SV_ERROR")
        self.assertEqual(res_sv["first_error"]["source"], "hw/dv/chk.sv:42")

        # DPI-C crash
        res_dpi = self._run_parser("simv: hw/dv/ref_model.cpp:55: void step(): Assertion `ptr != nullptr' failed.\n")
        self.assertEqual(res_dpi["verdict"], "FAIL")
        self.assertEqual(res_dpi["first_error"]["kind"], "DPI_OR_SIM_CRASH")
        self.assertEqual(res_dpi["first_error"]["source"], "hw/dv/ref_model.cpp:55")


class TestPretoolGuard(unittest.TestCase):
    def _eval(self, tool_name: str, args: dict) -> dict:
        payload = {"toolCall": {"id": "t1", "name": tool_name, "args": args}}
        proc = subprocess.run(
            [sys.executable, str(PRETOOL_SCRIPT)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)

    def test_blocks_bare_vcs(self) -> None:
        res = self._eval("run_command", {"CommandLine": "vcs -full64 foo.sv"})
        self.assertEqual(res["decision"], "deny")

    def test_blocks_wrong_lsf_queue(self) -> None:
        res = self._eval("run_command", {"CommandLine": "bsub -q interactive simmer -t sys_tb:foo"})
        self.assertEqual(res["decision"], "deny")

    def test_allows_syn_queue_single_simmer(self) -> None:
        res = self._eval("run_command", {"CommandLine": "bsub -K -q syn simmer -t sys_tb:sys_sanity --simulator VCS"})
        self.assertEqual(res["decision"], "allow")

    def test_blocks_dir_suffix(self) -> None:
        res = self._eval("run_command", {"CommandLine": "bsub -K -q syn simmer -t sys_tb:foo --dir-suffix bar"})
        self.assertEqual(res["decision"], "deny")

    def test_asks_on_make_regress(self) -> None:
        res = self._eval("run_command", {"CommandLine": "make regress-lsf TAG=ci_gate"})
        self.assertEqual(res["decision"], "force_ask")

    def test_allows_readonly_grep_mentioning_vcs(self) -> None:
        res = self._eval("run_command", {"CommandLine": "rg 'vcs' hw/dv/README.md"})
        self.assertEqual(res["decision"], "allow")

    def test_blocks_third_party_claude_kit_edit(self) -> None:
        res = self._eval("edit_file", {"Path": "/repo/third_party/claude_kit/src/a.py"})
        self.assertEqual(res["decision"], "deny")

    def test_asks_on_waiver_el_edit(self) -> None:
        res = self._eval("edit_file", {"Path": "/repo/hw/dv/coverage/cov_fsm_unreachable.el"})
        self.assertEqual(res["decision"], "force_ask")

    def test_blocks_perf_evidence_edit(self) -> None:
        for path in (
            "/repo/dv/performance/ucie/evidence/run1.json",
            "/repo/dv/perf/evidence/index.json",
        ):
            res = self._eval("edit_file", {"Path": path})
            self.assertEqual(res["decision"], "deny", msg=path)

    def test_asks_on_frozen_perf_baseline_and_gate_edit(self) -> None:
        for path in (
            "/repo/dv/performance/ucie/plan.json",
            "/repo/dv/perf/release.json",
            "/repo/dv/performance/ucie/qualification.json",
            "/repo/dv/performance/ucie/waivers.json",
            "/repo/dv/performance/ucie/correlation.json",
            "/repo/dv/performance/ucie/tiers.json",
            "/repo/dv/performance/ucie/measurement.md",
            "/repo/skills/dv-perf-closure/scripts/gate.py",
            "/repo/skills/dv-perf-closure/scripts/verify_samples.py",
            "/repo/skills/dv-perf-closure/scripts/check_correlation.py",
            "/repo/skills/dv-perf-closure/scripts/select_tier.py",
        ):
            res = self._eval("edit_file", {"Path": path})
            self.assertEqual(res["decision"], "force_ask", msg=path)

    def test_allows_kit_pilot_example_and_template_edits(self) -> None:
        for path in (
            "/repo/examples/perf/pilot/plan.json",
            "/repo/templates/perf/measurement.md",
        ):
            res = self._eval("edit_file", {"Path": path})
            self.assertEqual(res["decision"], "allow", msg=path)


class TestSessionStartHook(unittest.TestCase):
    def test_emits_valid_protojson(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT)],
            input=json.dumps({"cwd": str(REPO_ROOT), "workspacePaths": [str(REPO_ROOT)]}),
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertIn("injectSteps", data)
        self.assertNotIn("xverif", proc.stdout.lower())
        self.assertTrue(data["injectSteps"][0]["systemMessage"]["systemMessage"].startswith("[dv-methodology-kit env snapshot]"))


class TestClusterRegression(unittest.TestCase):
    def test_clusters_by_normalized_signature_and_picks_lightest_rep(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Passing run
            pass_dir = root / "sys_tb__vcs__smoke_test__1"
            pass_dir.mkdir()
            (pass_dir / "stdout.log").write_text("$finish at simulation time 100ns\n", encoding="utf-8")
            (pass_dir / "stdout.log.pass").write_text("sh-ic01\nNo Err found\n", encoding="utf-8")

            # Two failing runs sharing normalized signature (different numbers/hex, different sizes)
            fail_a = root / "sys_tb__vcs__eth_test__101"
            fail_a.mkdir()
            (fail_a / "stdout.log").write_text(
                "\n".join([
                    "Command: simv +ntb_random_seed=101 +UVM_TESTNAME=sys_iod_test",
                    "%E-(scb.sv: 55)[env.scb]{ 500.0} mismatch exp=0xdead got=0xbeef",
                    "UVM_ERROR : 1",
                ]) + "\n",
                encoding="utf-8",
            )
            (fail_a / "stdout.log.err").write_text("mismatch\n", encoding="utf-8")

            fail_b = root / "sys_tb__vcs__eth_test__202"
            fail_b.mkdir()
            (fail_b / "stdout.log").write_text(
                "\n".join([
                    "Command: simv +ntb_random_seed=202 +UVM_TESTNAME=sys_iod_test",
                    "padding " * 100,
                    "%E-(scb.sv: 55)[env.scb]{ 900.0} mismatch exp=0x1234 got=0x5678",
                    "UVM_ERROR : 1",
                ]) + "\n",
                encoding="utf-8",
            )
            (fail_b / "stdout.log.err").write_text("mismatch\n", encoding="utf-8")

            # Infra license failure
            fail_lic = root / "sys_tb__vcs__lic_test__303"
            fail_lic.mkdir()
            (fail_lic / "stdout.log").write_text("Error-[LIC] No license key on host\n", encoding="utf-8")
            (fail_lic / "stdout.log.err").write_text("No license key\n", encoding="utf-8")

            # Completed failing run with persistent 0-byte simmer .run.lock file (must NOT be misclassified as running)
            (root / "sys_tb__vcs__eth_test__101.run.lock").write_text("", encoding="utf-8")

            # Summary directory that should be skipped
            reg_res = root / "regression_results"
            reg_res.mkdir()
            (reg_res / "summary.log").write_text("summary\n", encoding="utf-8")

            # Running (locked, no primary log yet) run
            running = root / "sys_tb__vcs__active_test__404"
            running.mkdir()
            (root / "sys_tb__vcs__active_test__404.run.lock").write_text("pid=123\n", encoding="utf-8")

            # Known signatures file matching eth mismatch
            known_file = root / "known.json"
            known_file.write_text(
                json.dumps([{"label": "JIRA-123", "pattern": "scb\\.sv:55"}]),
                encoding="utf-8",
            )

            proc = subprocess.run(
                [sys.executable, str(CLUSTER_SCRIPT), "--root", str(root), "--known-file", str(known_file)],
                capture_output=True,
                text=True,
                check=True,
            )
            res = json.loads(proc.stdout)
            self.assertEqual(res["summary"]["total"], 5)
            self.assertEqual(res["summary"]["passed"], 1)
            self.assertEqual(res["summary"]["failed"], 3)
            self.assertEqual(res["summary"]["running"], 1)
            self.assertEqual(res["summary"]["unique_failure_buckets"], 2)

            b1, b2 = res["clusters"][0], res["clusters"][1]
            self.assertEqual(b1["count"], 2)
            self.assertEqual(b1["classification"], "Known")
            self.assertEqual(b1["known_ref"], "JIRA-123")
            # fail_a has smaller stdout.log than fail_b
            self.assertEqual(b1["representative"]["run_name"], "sys_tb__vcs__eth_test__101")
            self.assertEqual(b2["count"], 1)
            self.assertEqual(b2["classification"], "Infra")

    def test_catches_fake_pass_flaky_fsdb_rep_baseline_diff_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Clean passing seed 1 of eth_smoke_test
            p1 = root / "sys_tb__vcs__eth_smoke_test__1"
            p1.mkdir()
            (p1 / "stdout.log").write_text(
                "Command: simv +ntb_random_seed=1 +UVM_TESTNAME=eth_smoke_test\n"
                "UVM_INFO @ 10ns: reporter [RNTST] running\n"
                "UVM_ERROR : 0\nUVM_FATAL : 0\n"
                "$finish at simulation time 500ns\n** TEST PASSED **\n",
                encoding="utf-8",
            )
            (p1 / "stdout.log.pass").write_text("ok\n", encoding="utf-8")

            # 2. Fake pass WITH .pass sibling (0ns finish + 0 transactions checked) -> MUST be SUSPECT_PASS
            fp = root / "sys_tb__vcs__fake_pass_test__1"
            fp.mkdir()
            (fp / "stdout.log").write_text(
                "Command: simv +ntb_random_seed=1 +UVM_TESTNAME=fake_pass_test\n"
                "UVM_INFO @ 0ns: scb [SCB] 0 transactions checked\n"
                "UVM_ERROR : 0\nUVM_FATAL : 0\n"
                "$finish at simulation time 0ns\n** TEST PASSED **\n",
                encoding="utf-8",
            )
            (fp / "stdout.log.pass").write_text("ok\n", encoding="utf-8")

            # 3. Failing seed 2 of eth_smoke_test (larger log, but HAS waves.fsdb)
            f2 = root / "sys_tb__vcs__eth_smoke_test__2"
            f2.mkdir()
            (f2 / "stdout.log").write_text(
                "Command: simv +ntb_random_seed=2 +UVM_TESTNAME=eth_smoke_test\n"
                + ("pad " * 100) + "\n"
                "UVM_ERROR hw/dv/scb.sv(40) @ 300ns: uvm_test_top.env.scb [MIS] exp=0x1 got=0x2\n"
                "UVM_ERROR : 1\n",
                encoding="utf-8",
            )
            (f2 / "waves.fsdb").write_bytes(b"FSDB_MOCK_DATA")

            # 4. Failing seed 3 of eth_smoke_test (smaller log, NO waves.fsdb)
            f3 = root / "sys_tb__vcs__eth_smoke_test__3"
            f3.mkdir()
            (f3 / "stdout.log").write_text(
                "Command: simv +ntb_random_seed=3 +UVM_TESTNAME=eth_smoke_test\n"
                "UVM_ERROR hw/dv/scb.sv(40) @ 310ns: uvm_test_top.env.scb [MIS] exp=0x3 got=0x4\n"
                "UVM_ERROR : 1\n",
                encoding="utf-8",
            )

            # Previous baseline report with 1 old resolved signature and 100% pass rate
            baseline = root / "prev_triage.json"
            baseline.write_text(
                json.dumps({
                    "summary": {"total": 2, "passed": 2},
                    "clusters": [{"signature": "runtime_uvm|UVM_ERROR|old.sv:1|old bug", "count": 1}],
                }),
                encoding="utf-8",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(CLUSTER_SCRIPT),
                    "--root",
                    str(root),
                    "--baseline",
                    str(baseline),
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["summary"]["total"], 4)
            self.assertEqual(res["summary"]["passed"], 1)
            self.assertEqual(res["summary"]["suspect_passed"], 1)
            self.assertEqual(res["summary"]["failed"], 2)
            self.assertEqual(res["summary"]["pass_rate_pct"], 25.0)

            # Suspect pass captured cleanly with wave-inspector routing
            self.assertEqual(res["suspect_passes"][0]["run_name"], "sys_tb__vcs__fake_pass_test__1")
            self.assertIn("wave-inspector", res["suspect_passes"][0]["recommended_specialists"])

            # Flaky multi-seed detection on eth_smoke_test
            self.assertEqual(len(res["flaky_tests"]), 1)
            self.assertEqual(res["flaky_tests"][0]["test"], "eth_smoke_test")
            self.assertEqual(res["flaky_tests"][0]["passed_count"], 1)
            self.assertEqual(res["flaky_tests"][0]["failed_count"], 2)

            # representative = smallest log (f3), fsdb_representative = smallest with FSDB (f2)
            b1 = res["clusters"][0]
            self.assertEqual(b1["representative"]["run_name"], "sys_tb__vcs__eth_smoke_test__3")
            self.assertEqual(b1["fsdb_representative"]["run_name"], "sys_tb__vcs__eth_smoke_test__2")

            # Baseline diff
            bdiff = res["baseline_diff"]
            self.assertEqual(bdiff["pass_rate_delta_pct"], -75.0)
            self.assertEqual(bdiff["new_bucket_count"], 1)
            self.assertEqual(bdiff["resolved_bucket_count"], 1)


class TestCheckDvDiff(unittest.TestCase):
    def test_clean_uvm_and_sva_files_pass_strict_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            svh = root / "clean_seq.svh"
            svh.write_text(
                "`ifndef CLEAN_SEQ_SVH\n"
                "`define CLEAN_SEQ_SVH\n"
                "class clean_dv_seq extends uvm_sequence;\n"
                "  `uvm_object_utils(clean_dv_seq)\n"
                "  `uvm_object_new\n"
                "  task pre_start();\n"
                "    `uvm_info(\"SEQ\", $sformatf(\"jitter=%0d\", $urandom_range(0, 3)), UVM_LOW)\n"
                "  endtask\n"
                "  task body();\n"
                "    // Comment mentioning req.randomize(); and force dut.sig = 1'b0;\n"
                "    if (!uvm_config_db#(int)::get(null, \"\", \"cfg\", cfg)) `uvm_fatal(\"CFG\", \"missing\")\n"
                "    `DV_CHECK_RANDOMIZE_FATAL(req)\n"
                "    `CMN_CHECK_RANDOMIZE_WITH_FATAL(req, { len == 4; })\n"
                "    if (!req.randomize()) `uvm_fatal(\"RND\", \"fail\")\n"
                "    if (sig === 1'bx) `uvm_error(\"X\", \"unknown\")\n"
                "  endtask\n"
                "endclass\n"
                "`endif\n",
                encoding="utf-8",
            )
            pkg = root / "clean_pkg.sv"
            pkg.write_text(
                "package clean_pkg;\n"
                "  `include \"clean_seq.svh\"\n"
                "endpackage\n"
                "module clean_sva(input logic clk, rst_n, req, ack);\n"
                "  property p_req_ack;\n"
                "    @(posedge clk) disable iff (!rst_n) req |-> ##[1:4] ack;\n"
                "  endproperty\n"
                "  a_req_ack: assert property (p_req_ack) else $error(\"timeout\");\n"
                "  c_req_ack: cover property (p_req_ack);\n"
                "endmodule\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(CHECK_DV_DIFF_SCRIPT), "--files", str(svh), str(pkg), "--strict-warnings"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            res = json.loads(proc.stdout)
            self.assertTrue(res["summary"]["ok"])
            self.assertEqual(res["findings"], [])

    def test_catches_uvm_sva_lowrisc_errors_and_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "other_pkg.sv").write_text("package other_pkg; endpackage\n", encoding="utf-8")
            bad = root / "bad_dv.svh"
            bad.write_text(
                "class bad_test extends uvm_test;\n"
                "  task pre_body();\n"
                "    $display(\"bad log\");\n"
                "  endtask\n"
                "  task run_phase(uvm_phase phase);\n"
                "    uvm_config_db#(int)::get(this, \"\", \"cfg\", cfg);\n"
                "    uvm_resource_db#(int)::set(\"*\", \"a\", 1);\n"
                "    req.randomize();\n"
                "    void'(req.randomize());\n"
                "    assert(req.randomize());\n"
                "    if (sig == 1'bx) `uvm_error(\"X\", $psprintf(\"v=%0d\", $random));\n"
                "    #100ns;\n"
                "    for (int i = 0; i < 4; i++) begin\n"
                "      fork\n"
                "        drive(i);\n"
                "      join_none\n"
                "    end\n"
                "    disable fork;\n"
                "  endtask\n"
                "  covergroup cg; cp: coverpoint a { illegal_bins bad = {3}; } endgroup\n"
                "endclass\n"
                "module bad_sva(input logic clk, a, b);\n"
                "  a_unb: assert property (@(posedge clk) a |-> ##[1:$] b);\n"
                "endmodule\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(CHECK_DV_DIFF_SCRIPT), "--files", str(bad), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            rules = {f["rule"] for f in res["findings"]}
            for expected_err in (
                "missing_uvm_factory_macro",
                "unchecked_config_db_get",
                "deprecated_config_api",
                "unchecked_randomize",
                "side_effect_in_assert",
                "forbidden_system_task",
                "x_equality_hazard",
                "unbounded_sva_delay",
                "sva_missing_disable_iff",
            ):
                self.assertIn(expected_err, rules)
            for expected_warn in (
                "missing_include_guard",
                "unincluded_svh",
                "display_in_uvm_class",
                "pre_post_body_usage",
                "illegal_bins_as_checker",
                "hardcoded_time_delay",
                "unguarded_disable_fork",
                "fork_join_none_loop_capture",
                "sva_missing_companion_cover",
            ):
                self.assertIn(expected_warn, rules)

    def test_skips_vendor_and_vip_paths_automatically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vip = root / "vendor" / "pcie_vip" / "vip_seq.sv"
            vip.parent.mkdir(parents=True)
            vip.write_text("class v extends uvm_test; task t(); assert(req.randomize()); endtask endclass\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(CHECK_DV_DIFF_SCRIPT), "--files", str(vip), "--strict-warnings"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["summary"]["files"], 0)
            self.assertEqual(res["summary"]["skipped_vendor"], 1)
            self.assertEqual(res["findings"], [])

    def test_git_diff_catches_removed_checker_and_added_force(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
            scb = repo / "my_scb.sv"
            scb.write_text(
                "class my_scb extends uvm_scoreboard;\n"
                "  `uvm_component_utils(my_scb)\n"
                "  task check_pkt();\n"
                "    `uvm_error(\"SCB\", \"mismatch\")\n"
                "  endtask\n"
                "endclass\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)

            scb.write_text(
                "class my_scb extends uvm_scoreboard;\n"
                "  `uvm_component_utils(my_scb)\n"
                "  task check_pkt();\n"
                "    force dut.ok = 1'b1;\n"
                "  endtask\n"
                "endclass\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(CHECK_DV_DIFF_SCRIPT), "--repo", str(repo), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            rules = {f["rule"] for f in res["findings"]}
            self.assertIn("removed_checker_in_diff", rules)
            self.assertIn("added_force_or_catcher_in_diff", rules)


class TestClassifyDiff(unittest.TestCase):
    def test_routes_checklists_and_flags_checker_removal_and_waiver(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)

            (repo / "hw" / "dv" / "scb").mkdir(parents=True)
            (repo / "hw" / "rtl").mkdir(parents=True)
            scb_file = repo / "hw" / "dv" / "scb" / "my_scb.sv"
            rtl_file = repo / "hw" / "rtl" / "dut.sv"
            el_file = repo / "hw" / "dv" / "cov_excl.el"
            scb_file.write_text(
                "class my_scb extends uvm_scoreboard;\n"
                "  task check_it();\n"
                "    `uvm_error(\"SCB\", \"mismatch\")\n"
                "  endtask\n"
                "endclass\n",
                encoding="utf-8",
            )
            rtl_file.write_text("module dut(input logic clk); endmodule\n", encoding="utf-8")
            el_file.write_text("# exclusions\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)

            # Modify scoreboard (delete uvm_error, add SVA + force), RTL, DPI, Bazel, and .el waiver
            scb_file.write_text(
                "class my_scb extends uvm_scoreboard;\n"
                "  import \"DPI-C\" function int ref_step(int x);\n"
                "  assert property (@(posedge clk) disable iff (!rst_n) a |-> b);\n"
                "  task check_it();\n"
                "    force dut.sig = 1'b0;\n"
                "  endtask\n"
                "endclass\n",
                encoding="utf-8",
            )
            rtl_file.write_text("module dut(input logic clk, input logic rst_n); endmodule\n", encoding="utf-8")
            el_file.write_text("# exclusions\nexclude foo\n", encoding="utf-8")
            (repo / "hw" / "dv" / "BUILD").write_text("# bazel\n", encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(CLASSIFY_SCRIPT), "--repo", str(repo)],
                capture_output=True,
                text=True,
                check=True,
            )
            res = json.loads(proc.stdout)
            self.assertEqual(
                set(res["checklists"]),
                {"checklists/dpi.md", "checklists/rtl.md", "checklists/scoreboard.md", "checklists/sva.md", "checklists/uvm.md"},
            )
            self.assertTrue(res["summary"]["bazel_changed"])
            self.assertTrue(any(f["kind"] == "waiver_or_exclusion" for f in res["boundary_flags"]))
            hit_kinds = {h["kind"] for h in res["checker_risk_hits"]}
            self.assertIn("removed_uvm_error_or_fatal", hit_kinds)
            self.assertIn("added_force", hit_kinds)

    def test_ignores_comments_catches_downgrade_catcher_perf_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)

            (repo / "hw" / "dv").mkdir(parents=True)
            (repo / "dv" / "perf" / "ucie" / "evidence").mkdir(parents=True)
            scb = repo / "hw" / "dv" / "scb.sv"
            scb.write_text(
                "class my_scb extends uvm_scoreboard;\n"
                "  task chk();\n"
                "    `uvm_error(\"SCB\", \"bad\")\n"
                "  endtask\n"
                "endclass\n",
                encoding="utf-8",
            )
            plan = repo / "dv" / "perf" / "ucie" / "plan.json"
            plan.write_text("{}\n", encoding="utf-8")
            ev = repo / "dv" / "perf" / "ucie" / "evidence" / "run1.json"
            ev.write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)

            # Downgrade uvm_error -> uvm_warning, add report catcher, add benign comment mentioning force
            scb.write_text(
                "class my_scb extends uvm_scoreboard;\n"
                "  // Do not force signals here\n"
                "  uvm_report_catcher my_catcher;\n"
                "  task chk();\n"
                "    `uvm_warning(\"SCB\", \"bad\")\n"
                "  endtask\n"
                "endclass\n",
                encoding="utf-8",
            )
            plan.write_text('{"changed": true}\n', encoding="utf-8")
            ev.write_text('{"tampered": true}\n', encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(CLASSIFY_SCRIPT), "--repo", str(repo), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            hit_kinds = {h["kind"] for h in res["checker_risk_hits"]}
            self.assertNotIn("added_force", hit_kinds)
            self.assertIn("downgraded_uvm_error", hit_kinds)
            self.assertIn("added_report_catcher_or_override", hit_kinds)
            flag_kinds = {f["kind"] for f in res["boundary_flags"]}
            self.assertIn("perf_governance", flag_kinds)
            self.assertIn("perf_evidence", flag_kinds)
            self.assertIn("dv-perf-review", res["recommended_specialists"])


class TestAuditTestplan(unittest.TestCase):
    def test_detects_duplicates_gaps_blocking_ambiguity_and_unregistered_tests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bzl = root / "iod_top_tests.bzl"
            bzl.write_text(
                'verilog_dv_test_cfg(name = "sys_iod_pcie_smoke_test")\n'
                'verilog_dv_test_cfg(name = "sys_iod_eth_smoke_test")\n',
                encoding="utf-8",
            )
            plan = root / "testplan.md"
            plan.write_text(
                "# Testplan\n\n"
                "| Amb ID | Spec Ref | Issue | Impact | Severity | Status | Resolution |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| AMB-001 | Sec 5.1 | Default mismatch | Mode | Blocking | Open | TBD |\n"
                "| AMB-002 | Sec 7.2 | Naming | Minor | Non-Blocking | Resolved | Done |\n\n"
                "| VP ID | Spec Ref | Priority | Category | Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| VP-001 | Sec 3.1 | P0 | Positive | PCIe smoke | `sys_iod_pcie_smoke_test` (pcie_seq_c) | pcie_scb | pcie_cg::cp_ok | Verified |\n"
                "| VP-001 | Sec 3.2 | P0 | Boundary | Dup & missing cov | `sys_iod_missing_test` | TBD | N/A | Implemented |\n"
                "| VP-002 | Sec 3.3 | P1 | Negative | Justified N/A cov | `sys_iod_eth_smoke_test` | eth_sva | N/A (directed sanity) | Planned |\n",
                encoding="utf-8",
            )

            proc = subprocess.run(
                [sys.executable, str(AUDIT_TESTPLAN_SCRIPT), "--plan", str(plan), "--tests-bzl", str(bzl), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["summary"]["total_vps"], 3)
            self.assertEqual(res["duplicate_vp_ids"], ["VP-001"])
            self.assertEqual(res["blocking_open_ambiguities"], ["AMB-001"])
            self.assertEqual(res["unmapped_checkers"], ["VP-001"])
            self.assertEqual(res["unmapped_coverpoints"], ["VP-001"])
            self.assertEqual(res["summary"]["matched_bzl_test_count"], 2)
            self.assertEqual(res["summary"]["unregistered_test_count"], 1)
            self.assertEqual(res["unregistered_tests"][0]["test"], "sys_iod_missing_test")

    def test_dv_methods_reject_lint_cdc_and_exempt_formal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bzl = root / "tests.bzl"
            bzl.write_text('verilog_dv_test_cfg(name = "pcie_smoke_test")\n', encoding="utf-8")
            plan = root / "testplan.md"
            plan.write_text(
                "| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| VP-01 | Sec 1.1 | P0 | Sim | Positive | Smoke | `pcie_smoke_test` | pcie_scb | cg::ok | Implemented |\n"
                "| VP-02 | Sec 1.2 | P0 | Formal | Concurrency/Perf | Deadlock free | `fpv_arb_deadlock` | a_no_deadlock | c_grant | Implemented |\n"
                "| VP-03 | Sec 1.3 | P1 | GLS | Reset/Recovery | Reset settle | `gls_rst_test` | rst_sva | cg::rst | Planned |\n"
                "| VP-04 | Sec 1.4 | P1 | Emu | Boundary | Long burst | `emu_burst_test` | emu_scb | cg::burst | Planned |\n"
                "| VP-05 | Sec 1.5 | P1 | Lint-CDC | Negative | RTL lint | `lint_job` | lint_rule | N/A (lint) | Planned |\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(AUDIT_TESTPLAN_SCRIPT), "--plan", str(plan), "--tests-bzl", str(bzl), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["by_method"], {"Emu": 1, "Formal": 1, "GLS": 1, "Lint-CDC": 1, "Sim": 1})
            self.assertEqual(res["invalid_methods"], [{"vp_id": "VP-05", "method": "Lint-CDC"}])
            # Formal target `fpv_arb_deadlock` is NOT flagged in unregistered_tests
            unreg_names = {u["test"] for u in res["unregistered_tests"]}
            self.assertNotIn("fpv_arb_deadlock", unreg_names)
            self.assertEqual(res["summary"]["unregistered_implemented_test_count"], 0)

    def test_catches_weak_p0_checker_missing_spec_ref_unjustified_waiver_and_unlinked_perf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plan = root / "testplan.md"
            plan.write_text(
                "| Amb ID | Spec Ref | Issue | Impact | Severity | Status | Resolution / Owner |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| AMB-1 | Sec 1 | Gap | Med | Non-Blocking | Open | TBD |\n"
                "| AMB-1 | Sec 2 | Dup | Low | Non-Blocking | Resolved | Alice |\n\n"
                "| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| VP-01 | TBD | P0 | Sim | Positive | Basic | `a_test` | manual waveform inspection only | cg::a | Planned |\n"
                "| VP-02 | Sec 2.1 | P0 | Sim | Positive | Waived bare | `b_test` | scb_b | cg::b | Waived |\n"
                "| VP-03 | Sec 2.2 | P1 | Sim | Positive | Waived ok | `c_test` | scb_c | cg::c | Waived (DV-Lead: covered in top) |\n"
                "| VP-04 | Sec 2.3 | P0 | Sim | Concurrency/Perf | P99 latency <= 180 ns | `d_test` | perf_mon | cg::d | Planned |\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(AUDIT_TESTPLAN_SCRIPT), "--plan", str(plan), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["unmapped_spec_refs"], ["VP-01"])
            self.assertEqual(res["p0_weak_checkers"][0]["vp_id"], "VP-01")
            self.assertEqual([w["vp_id"] for w in res["unjustified_waivers"]], ["VP-02"])
            self.assertEqual(res["unlinked_perf_vps"], ["VP-04"])
            self.assertEqual(res["duplicate_amb_ids"], ["AMB-1"])
            self.assertEqual(res["unowned_open_ambiguities"], ["AMB-1"])
            self.assertEqual(set(res["missing_recommended_categories"]), {"boundary", "negative", "reset"})

    def test_strict_catches_unregistered_implemented_past_30_planned_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bzl = root / "tests.bzl"
            bzl.write_text('verilog_dv_test_cfg(name = "existing_smoke_test")\n', encoding="utf-8")
            rows = [
                "| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |",
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
            ]
            for i in range(1, 36):
                rows.append(
                    f"| VP-{i:03d} | Sec 1.{i} | P1 | Sim | Positive | Case {i} | `planned_{i}_test` | scb | cg::c{i} | Planned |"
                )
            rows.append(
                "| VP-099 | Sec 9.9 | P0 | Sim | Negative | Missing impl | `ghost_impl_test` | scb | cg::g | Implemented |"
            )
            plan = root / "testplan.md"
            plan.write_text("\n".join(rows) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(AUDIT_TESTPLAN_SCRIPT), "--plan", str(plan), "--tests-bzl", str(bzl), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["summary"]["unregistered_implemented_test_count"], 1)
            self.assertEqual(res["unregistered_implemented_tests"][0]["test"], "ghost_impl_test")

    def test_baseline_diff_and_sv_dir_and_tests_list_registries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sv_dir = root / "uvm_tests"
            sv_dir.mkdir()
            (sv_dir / "eth_dv_test.sv").write_text(
                "class eth_base_dv_test extends uvm_test;\nendclass\n", encoding="utf-8"
            )
            tlist = root / "emu_tests.txt"
            tlist.write_text("# emu targets\nemu_long_test\n", encoding="utf-8")

            base = root / "baseline.md"
            base.write_text(
                "| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| VP-01 | Sec 1 | P0 | Sim | Positive | A | `eth_base_dv_test` | eth_scb | cg::a | Implemented |\n"
                "| VP-02 | Sec 2 | P0 | Sim | Negative | B | `eth_base_dv_test` | eth_sva | cg::b | Implemented |\n"
                "| VP-03 | Sec 3 | P0 | Emu | Boundary | C | `emu_long_test` | emu_scb | cg::c | Implemented |\n",
                encoding="utf-8",
            )
            # Current deletes VP-03, downgrades VP-01 P0->P2, weakens VP-02 checker to manual
            cur = root / "current.md"
            cur.write_text(
                "| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| VP-01 | Sec 1 | P2 | Sim | Positive | A | `eth_base_dv_test` | eth_scb | cg::a | Implemented |\n"
                "| VP-02 | Sec 2 | P0 | Sim | Negative | B | `eth_base_dv_test` | manual wave check | cg::b | Waived (Lead: temp) |\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(AUDIT_TESTPLAN_SCRIPT),
                    "--plan",
                    str(cur),
                    "--sv-dir",
                    str(sv_dir),
                    "--tests-list",
                    str(tlist),
                    "--baseline",
                    str(base),
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["summary"]["matched_bzl_test_count"], 1)
            self.assertEqual(res["summary"]["unregistered_test_count"], 0)
            bdiff = res["baseline_diff"]
            self.assertEqual(bdiff["deleted_vps"], ["VP-03"])
            self.assertEqual(bdiff["downgraded_priorities"], [{"vp_id": "VP-01", "baseline": "P0", "current": "P2"}])
            self.assertEqual(bdiff["weakened_checkers"][0]["vp_id"], "VP-02")
            self.assertEqual(bdiff["newly_waived_p0_vps"], ["VP-02"])


class TestSummarizeCoverage(unittest.TestCase):
    def test_parses_urg_text_report_and_flags_vc_cov_unr_el(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rep = root / "urg_rep"
            rep.mkdir()
            (rep / "dashboard.txt").write_text(
                "Dashboard\n"
                "Date: Sat Dec  5 06:37:23 2026\n"
                "Version: Y-2026.03-SP1\n"
                "Number of tests: 42\n"
                "-------------------------------------------------------------------------------\n"
                "Total Coverage Summary \n"
                "SCORE  LINE   COND   TOGGLE FSM    BRANCH ASSERT GROUP  \n"
                " 89.79  92.59  92.32  74.08  82.65  88.56  99.67  98.65 \n",
                encoding="utf-8",
            )
            (rep / "modlist.txt").write_text(
                "Design Module List\n"
                "Total modules in report: 3\n"
                "-------------------------------------------------------------------------------\n"
                "SCORE  LINE   COND   TOGGLE FSM    BRANCH ASSERT NAME\n"
                "  0.00 --     --     --     --     --       0.00 uvm_pkg\n"
                " 52.10  60.00  50.00  45.00  55.00  50.50 --     u_pcie_glue\n"
                "  ----------------\n"
                "  SCORE  LINE   COND   TOGGLE FSM    BRANCH ASSERT NAME\n"
                "  40.00  40.00  --     --     --     --     --     u_pcie_glue ( parameter W=8 )\n"
                "\n"
                "----------------\n"
                "SCORE  LINE   COND   TOGGLE FSM    BRANCH ASSERT NAME\n"
                "100.00 100.00 100.00 100.00 100.00 100.00 100.00 u_clean_blk\n",
                encoding="utf-8",
            )
            (rep / "groups.txt").write_text(
                "Testbench Group List\n"
                "Total groups in report: 2\n"
                "-------------------------------------------------------------------------------\n"
                "SCORE  INSTANCES WEIGHT GOAL   AT LEAST PER INSTANCE AUTO BIN MAX PRINT MISSING MERGE INSTANCES COMMENT NAME\n"
                "--     --        1      100    1        0            1024         64                            uvm_cfg_cg\n"
                " 41.87  41.87    1      100    1        1            64           64            1               sys_env_pkg::perf_cg\n",
                encoding="utf-8",
            )
            (rep / "asserts.txt").write_text(
                "Assertions\n"
                "Summary for Assertions\n"
                "                 NUMBER PERCENT\n"
                "Total Number        100  100.00\n"
                "Uncovered             1    1.00\n"
                "Failure               0    0.00\n"
                "-------------------------------------------------------------------------------\n"
                "Detail Report for Assertions\n"
                "Assertions Uncovered:\n"
                "ASSERTIONS CATEGORY SEVERITY ATTEMPTS REAL SUCCESSES FAILURES INCOMPLETE\n"
                "hdl_top.pcie_sva.a_uncov 0 0 1000 0 0 0\n",
                encoding="utf-8",
            )

            el_dir = root / "cov"
            el_dir.mkdir()
            (el_dir / "coverage_top_exclude.f").write_text("./cov_ok.el\n./cov_bad.el\n", encoding="utf-8")
            (el_dir / "cov_ok.el").write_text(
                '// Do NOT feed VC Formal ANNOTATION: "VC_COV_UNR" directly to URG\n'
                'CHECKSUM: "123 456"\nINSTANCE: hdl_top.dut.u_a\n',
                encoding="utf-8",
            )
            (el_dir / "cov_bad.el").write_text(
                'ANNOTATION: "VC_COV_UNR"\nBlock 1 "dead"\n',
                encoding="utf-8",
            )
            (el_dir / "cov_orphan.el").write_text("// orphan\n", encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SUMMARIZE_COV_SCRIPT),
                    "--report-dir",
                    str(rep),
                    "--el-dir",
                    str(el_dir),
                    "--top",
                    "5",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            res = json.loads(proc.stdout)
            self.assertEqual(res["coverage"]["dashboard"]["total_summary"]["score"], 89.79)
            self.assertEqual(res["coverage"]["dashboard"]["num_tests"], 42)
            # uvm_pkg filtered out by default; u_clean_blk is 100.0 so only u_pcie_glue appears in worst
            self.assertEqual(len(res["coverage"]["modules"]["worst"]), 1)
            self.assertEqual(res["coverage"]["modules"]["worst"][0]["name"], "u_pcie_glue")
            self.assertEqual(res["coverage"]["groups"]["worst"][0]["name"], "sys_env_pkg::perf_cg")
            self.assertEqual(res["coverage"]["assertions"]["uncovered_count"], 1)
            self.assertEqual(res["el_audit"]["unlisted_el_files"], ["cov_orphan.el"])
            self.assertEqual(len(res["el_audit"]["vc_formal_syntax_risks"]), 1)
            self.assertEqual(res["el_audit"]["vc_formal_syntax_risks"][0]["file"], "cov_bad.el")

    def test_anti_fake_coverage_waiver_inflation_el_hygiene_baseline_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            waived = root / "waived"
            unwaived = root / "unwaived"
            el_dir = root / "cov_el"
            waived.mkdir()
            unwaived.mkdir()
            el_dir.mkdir()

            (waived / "dashboard.txt").write_text(
                "Dashboard\n"
                "Total Coverage Summary\n"
                "SCORE  LINE   COND   TOGGLE FSM    BRANCH ASSERT GROUP\n"
                " 90.00  88.00  92.00  85.00  90.00  91.00 100.00  94.00\n",
                encoding="utf-8",
            )
            (unwaived / "dashboard.txt").write_text(
                "Dashboard\n"
                "Total Coverage Summary\n"
                "SCORE  LINE   COND   TOGGLE FSM    BRANCH ASSERT GROUP\n"
                " 75.00  68.00  90.00  85.00  90.00  90.00 100.00  94.00\n",
                encoding="utf-8",
            )
            (waived / "groups.txt").write_text(
                "Testbench Group List\n"
                "Total groups in report: 2\n"
                "SCORE  INSTANCES WEIGHT GOAL   AT LEAST PER INSTANCE AUTO BIN MAX PRINT MISSING MERGE INSTANCES COMMENT NAME\n"
                "--     --        1      100    1        0            1024         64                            pkg::never_sampled_cg\n"
                " 0.00   0.00     1      100    1        1            64           64            1               pkg::zero_hit_cg\n",
                encoding="utf-8",
            )
            (waived / "asserts.txt").write_text(
                "Summary for Assertions\n"
                "Total Number        10  100.00\n"
                "Without Attempts     2   20.00\n"
                "Failure              0    0.00\n"
                "-------------------------------------------------------------------------------\n"
                "Summary for Cover Properties\n"
                "Total Number         5  100.00\n"
                "Uncovered            1   20.00\n",
                encoding="utf-8",
            )
            (el_dir / "custom_exclude.f").write_text("./cov_rules.el\n", encoding="utf-8")
            (el_dir / "cov_rules.el").write_text(
                'CHECKSUM: "11 22"\n'
                "INSTANCE: top.dut.u_a\n"
                'ANNOTATION: "lwang: tied-off mode_sel==0 in rtl/u_a.sv:44"\n'
                'Block 1 "dead branch"\n'
                'ANNOTATION: "TBD"\n'
                'Branch 2 "missing justification"\n'
                "Assert top.dut.a_proto_req\n",
                encoding="utf-8",
            )

            baseline = root / "prev_cov.json"
            baseline.write_text(
                json.dumps({"coverage": {"dashboard": {"total_summary": {"line": 92.0, "score": 91.0}}}}),
                encoding="utf-8",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SUMMARIZE_COV_SCRIPT),
                    "--report-dir",
                    str(waived),
                    "--unwaived-report-dir",
                    str(unwaived),
                    "--max-waiver-inflation",
                    "10.0",
                    "--baseline",
                    str(baseline),
                    "--el-dir",
                    str(el_dir),
                    "--min-line",
                    "90.0",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            cov = res["coverage"]
            el = res["el_audit"]

            # Anti-fake-coverage flags
            flags = " | ".join(cov["fake_coverage_flags"])
            self.assertIn("unattempted_assertions", flags)
            self.assertIn("uncovered_cover_properties", flags)
            self.assertIn("unsampled_or_uninstantiated_groups", flags)
            self.assertIn("zero_score_groups", flags)
            self.assertEqual(cov["groups"]["unscored_names"], ["pkg::never_sampled_cg"])
            self.assertEqual(cov["groups"]["zero_score_names"], ["pkg::zero_hit_cg"])

            # Waiver inflation (line: 88 - 68 = +20% > 10% limit)
            self.assertEqual(cov["waiver_inflation"]["metrics"]["line"]["inflation_pct"], 20.0)
            self.assertTrue(any(e["metric"] == "line" for e in cov["waiver_inflation"]["exceeded"]))

            # Baseline regression (line: 88 < 92) and threshold failure (88 < 90)
            self.assertTrue(any(r["metric"] == "line" for r in cov["baseline_diff"]["regressions"]))
            self.assertEqual(cov["threshold_failures"][0]["metric"], "line")

            # .el hygiene: Branch 2 ("TBD") + Assert (missing annotation) flagged; Block 1 valid
            self.assertEqual(el["assertion_exclusion_count"], 1)
            self.assertEqual(el["unjustified_exclusion_count"], 2)


class TestAuditRal(unittest.TestCase):
    def test_clean_32bit_and_64bit_ral_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ral = Path(td) / "clean_ral.sv"
            ral.write_text(
                "class ctrl_reg extends uvm_reg;\n"
                "  rand uvm_reg_field en;\n"
                "  rand uvm_reg_field mode;\n"
                "  function new(string name = \"ctrl_reg\");\n"
                "    super.new(name, 32, UVM_NO_COVERAGE);\n"
                "  endfunction\n"
                "  virtual function void build();\n"
                "    this.en = uvm_reg_field::type_id::create(\"en\");\n"
                "    this.en.configure(this, 1, 0, \"RW\", 0, 1'h1, 1, 1, 0);\n"
                "    this.mode = uvm_reg_field::type_id::create(\"mode\");\n"
                "    this.mode.configure(this, 4, 4, \"RW\", 0, 4'h3, 1, 1, 0);\n"
                "    add_hdl_path_slice(\"ctrl_q\", 0, 32);\n"
                "  endfunction\n"
                "endclass\n\n"
                "class addr64_reg extends uvm_reg;\n"
                "  rand uvm_reg_field base_addr;\n"
                "  function new(string name = \"addr64_reg\");\n"
                "    super.new(name, 64, UVM_NO_COVERAGE);\n"
                "  endfunction\n"
                "  virtual function void build();\n"
                "    this.base_addr = uvm_reg_field::type_id::create(\"base_addr\");\n"
                "    this.base_addr.configure(this, 48, 12, \"RW\", 0, 48'h0, 1, 1, 0);\n"
                "    add_hdl_path_slice(\"addr64_q\", 0, 64);\n"
                "  endfunction\n"
                "endclass\n\n"
                "class top_reg_block extends uvm_reg_block;\n"
                "  rand ctrl_reg ctrl;\n"
                "  rand addr64_reg addr64;\n"
                "  virtual function void build();\n"
                "    default_map = create_map(\"default_map\", 'h0, 8, UVM_LITTLE_ENDIAN);\n"
                "    default_map.add_reg(this.ctrl, 'h0, \"RW\");\n"
                "    default_map.add_reg(this.addr64, 'h8, \"RW\");\n"
                "  endfunction\n"
                "endclass\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(AUDIT_RAL_SCRIPT), "--ral", str(ral), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            st = json.loads(proc.stdout)["static_audit"]["summary"]
            self.assertEqual(st["reg_classes"], 2)
            self.assertEqual(st["reg_blocks"], 1)
            self.assertEqual(st["add_reg_calls"], 2)
            self.assertEqual(st["hdl_path_calls"], 2)
            self.assertEqual(st["bit_overlap_count"], 0)
            self.assertEqual(st["width_overflow_count"], 0)
            self.assertEqual(st["reset_overflow_count"], 0)
            self.assertEqual(st["duplicate_offset_count"], 0)
            self.assertEqual(st["misaligned_offset_count"], 0)
            self.assertEqual(st["reg_test_bypass_count"], 0)
            self.assertEqual(st["auto_predict_count"], 0)

    def test_defective_ral_and_runtime_alias_log_fail_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ral = root / "bad_ral.sv"
            ral.write_text(
                "class bad_reg extends uvm_reg;\n"
                "  rand uvm_reg_field f_lo;\n"
                "  rand uvm_reg_field f_hi;\n"
                "  rand uvm_reg_field f_over;\n"
                "  function new(string name = \"bad_reg\");\n"
                "    super.new(name, 32, UVM_NO_COVERAGE);\n"
                "  endfunction\n"
                "  virtual function void build();\n"
                "    this.f_lo.configure(this, 8, 0, \"RW\", 0, 8'hFF, 1, 1, 0);\n"
                "    // Overlaps f_lo [7:0] at bits [7:4] AND reset exceeds 4-bit width\n"
                "    this.f_hi.configure(this, 4, 4, \"BOGUS_POL\", 0, 8'h3F, 1, 1, 0);\n"
                "    // Exceeds 32-bit register width [35:28]\n"
                "    this.f_over.configure(this, 8, 28, \"RW\", 0, 8'h0, 1, 1, 0);\n"
                "  endfunction\n"
                "endclass\n\n"
                "class bad_block extends uvm_reg_block;\n"
                "  rand bad_reg ch_cfg_0;\n"
                "  rand bad_reg ch_cfg_1;\n"
                "  rand bad_reg unaligned_reg;\n"
                "  virtual function void build();\n"
                "    default_map = create_map(\"default_map\", 'h0, 4, UVM_LITTLE_ENDIAN);\n"
                "    default_map.add_reg(this.ch_cfg_0, 'h100, \"RW\");\n"
                "    default_map.add_reg(this.ch_cfg_1, 'h100, \"RW\");\n"
                "    default_map.add_reg(this.unaligned_reg, 'h106, \"RW\");\n"
                "    uvm_resource_db#(bit)::set({\"REG::\", get_full_name(), \".ch_cfg_0\"}, \"NO_REG_TESTS\", 1, this);\n"
                "    default_map.set_auto_predict(1);\n"
                "  endfunction\n"
                "endclass\n",
                encoding="utf-8",
            )
            log = root / "sim.log"
            log.write_text(
                "UVM_WARNING @ 0ns: reporter [RegModel] In map 'top_map' register 'lane_0' maps to same address as register 'lane_1': 'h200\n"
                "UVM_WARNING @ 0ns: reporter [RegModel] In map 'top_map' register 'lane_2' maps to same address as register 'lane_0': 'h200\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(AUDIT_RAL_SCRIPT), "--ral", str(ral), "--log", str(log), "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            sa = res["static_audit"]
            st = sa["summary"]
            self.assertEqual(st["bit_overlap_count"], 1)
            self.assertEqual(st["width_overflow_count"], 1)
            self.assertEqual(st["reset_overflow_count"], 1)
            self.assertEqual(st["unknown_policy_count"], 1)
            self.assertEqual(st["duplicate_offset_count"], 1)
            self.assertTrue(sa["duplicate_offsets"][0]["suspected_stride_loss"])
            self.assertEqual(st["misaligned_offset_count"], 1)
            self.assertEqual(st["reg_test_bypass_count"], 1)
            self.assertEqual(st["auto_predict_count"], 1)

            la = res["log_audit"]
            self.assertEqual(la["alias_warning_lines"], 2)
            self.assertEqual(la["unique_alias_addresses"], 1)
            self.assertEqual(la["alias_groups"][0]["count"], 3)
            self.assertTrue(la["alias_groups"][0]["suspected_stride_loss"])


class TestTraceNetlist(unittest.TestCase):
    def test_cross_hierarchy_trace_gzip_multiline_and_parity(self) -> None:
        import gzip

        nl_src = (
            "module top (input por_rst_n, input clk, input d_in, output q_out);\n"
            "  wire n1, rst_mid;\n"
            "  INVD1 u_inv_top (\n"
            "    .I(por_rst_n),\n"
            "    .ZN(n1)\n"
            "  );\n"
            "  assign rst_mid = n1;\n"
            "  sub_blk u_sub (\n"
            "    .clk(clk),\n"
            "    .rst_in(rst_mid),\n"
            "    .d(d_in),\n"
            "    .q(q_out)\n"
            "  );\n"
            "endmodule\n\n"
            "module sub_blk (clk, rst_in, d, q);\n"
            "  input clk, rst_in, d;\n"
            "  output q;\n"
            "  wire rst_buf, rst_loc;\n"
            "  BUFD2 u_buf (\n"
            "    .I(rst_in),\n"
            "    .Z(rst_buf)\n"
            "  );\n"
            "  CKINVD1 u_inv_sub (\n"
            "    .I(rst_buf),\n"
            "    .ZN(rst_loc)\n"
            "  );\n"
            "  DFFCNQD1 u_state_reg (\n"
            "    .CP(clk),\n"
            "    .D(d),\n"
            "    .CN(rst_loc),\n"
            "    .Q(q)\n"
            "  );\n"
            "endmodule\n"
        )
        with tempfile.TemporaryDirectory() as td:
            nl_gz = Path(td) / "chip.v.gz"
            with gzip.open(nl_gz, "wt", encoding="utf-8") as fh:
                fh.write(nl_src)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(TRACE_NETLIST_SCRIPT),
                    "trace",
                    "--netlist",
                    str(nl_gz),
                    "--module",
                    "sub_blk",
                    "--inst",
                    "u_state_reg",
                    "--pin",
                    "CN",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["termination"], "top_level_port")
            self.assertEqual(res["total_inversions"], 2)
            self.assertEqual(res["parity"], "even")
            kinds = [h["kind"] for h in res["hops"]]
            self.assertIn("HIER_PORT_UP", kinds)
            self.assertIn("ASSIGN", kinds)
            self.assertEqual(kinds.count("INV"), 2)
            self.assertEqual(kinds.count("BUF"), 1)

    def test_complex_gate_stops_parity_and_scan_flops_catches_issues(self) -> None:
        nl_src = (
            "module blk (input clk, input rst_n, input test_rst_n, input test_mode, input scan_en_live, input d, output q0, output q1, output q2, output q3);\n"
            "  wire rst_muxed;\n"
            "  MUX2D1 u_dft_mux (\n"
            "    .I0(rst_n),\n"
            "    .I1(test_rst_n),\n"
            "    .S(test_mode),\n"
            "    .Z(rst_muxed)\n"
            "  );\n"
            "  SDFCNQD1 u_fl_mux (\n"
            "    .CP(clk), .D(d), .SI(1'b0), .SE(1'b0), .CDN(rst_muxed), .Q(q0)\n"
            "  );\n"
            "  DFD1 u_fl_unreset (\n"
            "    .CP(clk), .D(d), .Q(q1)\n"
            "  );\n"
            "  DFFCNQD1 u_fl_empty_pin (\n"
            "    .CP(clk), .D(d), .CN(), .Q(q2)\n"
            "  );\n"
            "  SDFCNQD1 u_fl_se_live (\n"
            "    .CP(clk), .D(d), .SI(d), .SE(scan_en_live), .CN(rst_n), .Q(q3)\n"
            "  );\n"
            "endmodule\n"
        )
        with tempfile.TemporaryDirectory() as td:
            nl = Path(td) / "blk.v"
            nl.write_text(nl_src, encoding="utf-8")

            # 1) trace must stop at MUX2D1 as COMPLEX_COMB and mark parity indeterminate
            p_tr = subprocess.run(
                [
                    sys.executable,
                    str(TRACE_NETLIST_SCRIPT),
                    "trace",
                    "--netlist",
                    str(nl),
                    "--module",
                    "blk",
                    "--inst",
                    "u_fl_mux",
                    "--pin",
                    "CDN",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            tr = json.loads(p_tr.stdout)
            self.assertEqual(tr["termination"], "complex_comb_gate")
            self.assertEqual(tr["parity"], "indeterminate")
            self.assertEqual(tr["hops"][-1]["cell_type"], "MUX2D1")
            self.assertEqual(tr["hops"][-1]["inputs"]["S"], "test_mode")

            # 2) scan-flops --strict catches unreset, empty .CN(), and live SE
            p_sc = subprocess.run(
                [
                    sys.executable,
                    str(TRACE_NETLIST_SCRIPT),
                    "scan-flops",
                    "--netlist",
                    str(nl),
                    "--module",
                    "blk",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_sc.returncode, 1)
            sc = json.loads(p_sc.stdout)
            st = sc["summary"]
            self.assertEqual(st["total_flops"], 4)
            self.assertEqual(st["unreset_flop_count"], 1)
            self.assertEqual(st["empty_pin_connection_count"], 1)
            self.assertEqual(st["scan_enable_non_zero_count"], 1)
            self.assertEqual(sc["unreset_flops"][0]["inst"], "u_fl_unreset")
            self.assertEqual(sc["empty_pin_connections"][0]["pin"], "CN")
            self.assertEqual(sc["scan_enable_issues"][0]["net"], "scan_en_live")

    def test_lib_check_quotes_module_and_udp(self) -> None:
        lib_src = (
            "primitive udp_dff_c (Q, D, CP, CDN);\n"
            "  output Q; reg Q;\n"
            "  input D, CP, CDN;\n"
            "  table\n"
            "    ? ? 0 : ? : 0;\n"
            "  endtable\n"
            "endprimitive\n\n"
            "module DFFCD1 (Q, D, CP, CD);\n"
            "  output Q;\n"
            "  input D, CP, CD;\n"
            "  not (CD_i, CD);\n"
            "  udp_dff_c u0 (Q, D, CP, CD_i);\n"
            "endmodule\n"
        )
        with tempfile.TemporaryDirectory() as td:
            lib = Path(td) / "stdcell.v"
            lib.write_text(lib_src, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(TRACE_NETLIST_SCRIPT), "lib-check", "--lib", str(lib), "--cell", "DFFCD1"],
                capture_output=True,
                text=True,
                check=True,
            )
            res = json.loads(proc.stdout)
            self.assertEqual(res["found_count"], 1)
            cell = res["cells"][0]
            self.assertEqual(cell["internal_inversions"], [{"internal_net": "CD_i", "from_pin": "CD"}])
            self.assertEqual(cell["referenced_primitives"][0]["primitive"], "udp_dff_c")


class TestCheckResetTiming(unittest.TestCase):
    def test_clean_reset_settle_passes_strict(self) -> None:
        log_src = "\n".join([
            "Command: simv +UVM_TESTNAME=periph_bringup_test +ntb_random_seed=7",
            "UVM_INFO @ 100ns: uvm_test_top [RST] apply_reset asserted",
            "UVM_INFO @ 200ns: uvm_test_top [RST] reset_release done",
            "UVM_INFO @ 520ns: uvm_test_top [RST_SETTLE] reset_settled after 32 clk cycles",
            "UVM_INFO @ 520ns: uvm_test_top [APB] apb_write addr=0x0 data=0x1",
            "UVM_ERROR :    0",
            "UVM_FATAL :    0",
        ])
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "clean.log"
            lp.write_text(log_src, encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(CHECK_RESET_TIMING_SCRIPT),
                    "--log",
                    str(lp),
                    "--clk-period-ns",
                    "10.0",
                    "--min-settle-cycles",
                    "16",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            res = json.loads(proc.stdout)["single"]
            self.assertEqual(res["timing_gaps"]["reset_pulse_cycles"], 10.0)
            self.assertEqual(res["timing_gaps"]["release_to_first_tx_cycles"], 32.0)
            self.assertEqual(res["flags"], [])

    def test_rtl_vs_gls_diff_catches_accel_collision_short_pulse_and_recovery(self) -> None:
        rtl_src = "\n".join([
            "Command: simv +UVM_TESTNAME=qspi_init_test +ntb_random_seed=42",
            "UVM_INFO @ 1000ns: tb [RST] apply_reset",
            "UVM_INFO @ 5000ns: tb [RST] reset_release done",
            "UVM_INFO @ 5500ns: tb [QSPI] qspi_write cmd=0x06",
            "UVM_ERROR :    0",
        ])
        gls_src = "\n".join([
            "Command: simv +UVM_TESTNAME=qspi_init_test +ntb_random_seed=42 +SKIP_DPLL_LOCK +notimingcheck",
            "UVM_INFO @ 100ns: tb [RST] apply_reset",
            "UVM_INFO @ 120ns: tb [RST] reset_release done",
            "UVM_INFO @ 120ns: tb [QSPI] qspi_write cmd=0x06",
            "Warning! Timing violation $recovery( posedge CDN:120.5ns, posedge CP:120.6ns ) @ 120.5ns",
            "UVM_INFO @ 150ns: tb [DBG] uvm_hdl_force applied to internal_rst",
            "UVM_ERROR @ 2000ns: uvm_test_top.scb [READ_ZERO] got 0x0 exp 0xa5",
            "UVM_ERROR :    1",
        ])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rp, gp = root / "rtl.log", root / "gls.log"
            rp.write_text(rtl_src, encoding="utf-8")
            gp.write_text(gls_src, encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(CHECK_RESET_TIMING_SCRIPT),
                    "--rtl-log",
                    str(rp),
                    "--gls-log",
                    str(gp),
                    "--clk-period-ns",
                    "10.0",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            diff = res["rtl_vs_gls_diff"]
            self.assertEqual(diff["gls_only_acceleration_plusargs"], ["+SKIP_DPLL_LOCK"])
            self.assertEqual(diff["rtl_release_to_tx_ns"], 500.0)
            self.assertEqual(diff["gls_release_to_tx_ns"], 0.0)

            gls = res["gls"]
            self.assertEqual(gls["timing_gaps"]["reset_pulse_cycles"], 2.0)
            self.assertEqual(gls["timing_violations"]["near_reset_release_count"], 1)
            flags_str = " | ".join(gls["flags"])
            self.assertIn("zero_timestamp_collision", flags_str)
            self.assertIn("short_reset_pulse", flags_str)
            self.assertIn("dangerous_gls_bypass", flags_str)
            self.assertIn("timing_violations_near_reset_release", flags_str)
            self.assertIn("hdl_force_detected", flags_str)


class TestSimWatch(unittest.TestCase):
    def _run_watch(self, *args: str) -> tuple[int, dict]:
        proc = subprocess.run(
            [sys.executable, str(SIM_WATCH_SCRIPT), *args, "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertTrue(proc.stdout.strip(), msg=f"empty stdout, stderr={proc.stderr}")
        return proc.returncode, json.loads(proc.stdout)

    def test_passed_and_json_with_heartbeat_serializes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "stdout.log").write_text(
                "UVM_ERROR :    0\nUVM_FATAL :    0\n$finish at simulation time 5000ns\n",
                encoding="utf-8",
            )
            (d / "stdout.log.pass").write_text("No Err found\n", encoding="utf-8")
            (d / "heartbeat.log").write_text("1000 1000ns\n1300 5000ns\n", encoding="utf-8")
            rc, res = self._run_watch("--dir", str(d))
            self.assertEqual(rc, 0)
            self.assertEqual(res["verdict"], "PASSED")
            self.assertIsInstance(res["heartbeat"]["path"], str)

    def test_suspect_pass_when_pass_marker_conflicts_with_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d1 = root / "err_in_log"
            d1.mkdir()
            (d1 / "stdout.log").write_text(
                "UVM_ERROR :    2\nUVM_FATAL :    0\n$finish at simulation time 1000ns\n",
                encoding="utf-8",
            )
            (d1 / "stdout.log.pass").write_text("stale pass\n", encoding="utf-8")
            rc1, res1 = self._run_watch("--dir", str(d1))
            self.assertEqual(rc1, 8)
            self.assertEqual(res1["verdict"], "SUSPECT_PASS")
            self.assertIn("UVM_ERROR=2", res1["suspect_reasons"])

            d2 = root / "no_finish"
            d2.mkdir()
            (d2 / "stdout.log").write_text("UVM_INFO booting...\n", encoding="utf-8")
            (d2 / "stdout.log.pass").write_text("bogus pass\n", encoding="utf-8")
            rc2, res2 = self._run_watch("--dir", str(d2))
            self.assertEqual(rc2, 8)
            self.assertEqual(res2["verdict"], "SUSPECT_PASS")
            self.assertIn("missing_vcs_finish_signature", res2["suspect_reasons"])

    def test_zero_delay_delta_plateau_is_stalled(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "stdout.log").write_text("UVM_INFO running...\n", encoding="utf-8")
            # File mtime is fresh (just written), but sim_ns has not moved for 2000s (>= 1800s)
            (d / "heartbeat.log").write_text(
                "10000 10000ns\n10300 50000ns\n11200 50000ns\n12300 50000ns\n",
                encoding="utf-8",
            )
            rc, res = self._run_watch("--dir", str(d), "--stall-s", "1800")
            self.assertEqual(rc, 3)
            self.assertEqual(res["verdict"], "STALLED")
            self.assertEqual(res["heartbeat"]["sim_stall_s"], 2000.0)

    def test_oom_license_and_generic_run_dir_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d_oom = root / "oom_case"
            d_oom.mkdir()
            (d_oom / "sim.log").write_text("VCS running\nCannot allocate memory\n", encoding="utf-8")
            (d_oom / "exit.status").write_text("137\n", encoding="utf-8")
            rc_oom, res_oom = self._run_watch("--dir", str(d_oom))
            self.assertEqual(rc_oom, 9)
            self.assertEqual(res_oom["verdict"], "OOM_KILLED")

            d_lic = root / "lic_case"
            d_lic.mkdir()
            (d_lic / "vcs.log").write_text("Error-[LIC] No license key for VCS\n", encoding="utf-8")
            rc_lic, res_lic = self._run_watch("--dir", str(d_lic))
            self.assertEqual(rc_lic, 10)
            self.assertEqual(res_lic["verdict"], "LICENSE_ERROR")

            # Generic run dir discovery (without __vcs__) still excludes VCOMP build dirs
            reg = root / "reg"
            wt = reg / "wt_demo"
            (wt / "top__VCS_VCOMP_run9").mkdir(parents=True)
            (wt / "top__VCS_VCOMP_run9" / "stdout.log").write_text("compiling\n", encoding="utf-8")
            good = wt / "eth_smoke_run9"
            good.mkdir(parents=True)
            (good / "sim.log").write_text(
                "UVM_ERROR :    0\nUVM_FATAL :    0\n$finish at simulation time 100ns\n",
                encoding="utf-8",
            )
            (good / "sim.log.pass").write_text("ok\n", encoding="utf-8")
            rc_ok, res_ok = self._run_watch(
                "--suffix", "_run9", "--worktree", str(wt), "--regression-root", str(reg)
            )
            self.assertEqual(rc_ok, 0)
            self.assertEqual(res_ok["verdict"], "PASSED")
            self.assertNotIn("VCOMP", res_ok["run_dir"])


class TestExtractTpBrief(unittest.TestCase):
    def test_standard_testplan_md_and_blind_spoiler_stripping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            md = Path(td) / "testplan.md"
            md.write_text(
                "## Data Path\n"
                "| VP ID | Spec Ref | Priority | Method | Category | Verification Objective | Test Target / Seq | Checker / SVA | Coverpoint | Status |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "| VP-001 | Sec 3.2 | P0 | Sim | Positive | Verify 4-lane simultaneous TX/RX traffic | `eth_4lane_test`, `eth_pkg::eth_4lane_seq` | eth_scb | cg::lane_cov | Verified |\n",
                encoding="utf-8",
            )
            # Match by --case in default blind mode
            p1 = subprocess.run(
                [sys.executable, str(EXTRACT_TP_BRIEF_SCRIPT), "--source", str(md), "--case", "eth_4lane_test", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            recs = json.loads(p1.stdout)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["vp_id"], "VP-001")
            self.assertEqual(recs[0]["schema"], "testplan_vp")
            self.assertEqual(recs[0]["checker"], "eth_scb")
            self.assertNotIn("status", recs[0])
            self.assertNotIn("wave_review", recs[0])
            self.assertNotIn("review_ref", recs[0])
            self.assertNotIn("notes", recs[0])

            # Match by --vp-id with --include-review-history
            p2 = subprocess.run(
                [
                    sys.executable,
                    str(EXTRACT_TP_BRIEF_SCRIPT),
                    "--source",
                    str(md),
                    "--vp-id",
                    "VP-001",
                    "--include-review-history",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            recs2 = json.loads(p2.stdout)
            self.assertEqual(recs2[0]["status"], "Verified")

    def test_legacy_cn_md_strips_all_spoilers_and_csv_supported(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            md = root / "legacy_tp.md"
            md.write_text(
                "## Linkup (1)\n"
                "| 行号 | name | detail | Milestone | 随机度 | testcase反标 | status | wave_review | 波形实证链接 | 补充信息 |\n"
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
                "| 1 | tp_demo | check rdi handshake | M1 | directed | `demo_case_test` | pass | TRUE_PASS | reports/demo.md | SECRET_SPOILER |\n",
                encoding="utf-8",
            )
            out = subprocess.run(
                [sys.executable, str(EXTRACT_TP_BRIEF_SCRIPT), "--source", str(md), "--case", "demo_case_test", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            rec = json.loads(out.stdout)[0]
            self.assertEqual(rec["name"], "tp_demo")
            for spoiler_key in ("notes", "wave_review", "review_ref", "status"):
                self.assertNotIn(spoiler_key, rec)

            csv_p = root / "tp.csv"
            csv_p.write_text(
                "VP ID,Spec Ref,Priority,Method,Category,Verification Objective,Test Target / Seq,Checker / SVA,Coverpoint,Status\n"
                "VP-010,Sec 5.1,P0,Sim,Negative,Inject CRC error and recover,crc_err_test,crc_scb,cg::crc,Planned\n",
                encoding="utf-8",
            )
            out_csv = subprocess.run(
                [sys.executable, str(EXTRACT_TP_BRIEF_SCRIPT), "--source", str(csv_p), "--case", "crc_err_test", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            rec_csv = json.loads(out_csv.stdout)[0]
            self.assertEqual(rec_csv["vp_id"], "VP-010")
            self.assertIn("CRC error", rec_csv["detail"])
            self.assertNotIn("status", rec_csv)


class TestCheckEdaEnv(unittest.TestCase):
    def test_aligned_worktree_and_xverif_lsf_passes_strict(self) -> None:
        import os

        env = dict(os.environ)
        env["PROJ_DIR"] = str(REPO_ROOT)
        env["XVERIF_MCP_BACKEND"] = "lsf"
        env["XVERIF_LSF_SESSION_QUEUE"] = "syn"
        env["LSB_JOBID"] = "987654"
        proc = subprocess.run(
            [
                sys.executable,
                str(CHECK_EDA_ENV_SCRIPT),
                "--cwd",
                str(REPO_ROOT),
                "--profile",
                str(REPO_ROOT / "templates" / "project_profile.example.json"),
                "--check-path",
                str(REPO_ROOT),
                "--min-free-gb",
                "0.01",
                "--require-xverif-lsf",
                "--strict",
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        res = json.loads(proc.stdout)
        self.assertTrue(res["ok"])
        self.assertTrue(res["worktree"]["proj_dir_aligned"])
        self.assertTrue(res["lsf"]["on_compute_node"])
        self.assertEqual(res["xverif_env"]["expected_queue"], "syn")

    def test_catches_proj_dir_mismatch_tmp_path_and_missing_xverif(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ)
            env["PROJ_DIR"] = td
            env.pop("XVERIF_MCP_BACKEND", None)
            env.pop("XVERIF_LSF_SESSION_QUEUE", None)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(CHECK_EDA_ENV_SCRIPT),
                    "--cwd",
                    str(REPO_ROOT),
                    "--profile",
                    str(REPO_ROOT / "templates" / "project_profile.example.json"),
                    "--check-path",
                    "/tmp/bad_sim_out",
                    "--require-xverif-lsf",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertFalse(res["ok"])
            errs = " | ".join(res["errors"])
            self.assertIn("proj_dir_mismatch", errs)
            self.assertIn("local_tmp_path", errs)
            self.assertIn("xverif_lsf_not_configured", errs)


class TestPluginManifests(unittest.TestCase):
    def test_plugin_manifest_follows_antigravity_strict_rules(self) -> None:
        manifest = json.loads((REPO_ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["$schema"], "https://antigravity.google/schemas/v1/plugin.json")
        self.assertRegex(manifest["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        logo_rel = manifest.get("logo")
        self.assertTrue(logo_rel and (REPO_ROOT / logo_rel).is_file())
        allowed_antigravity_keys = {
            "$schema", "name", "displayName", "display_name", "description", "version",
            "disabled", "logo", "suggestedPrompts", "suggested_prompts", "skills",
            "author", "homepage", "repository",
        }
        self.assertTrue(set(manifest).issubset(allowed_antigravity_keys))
        self.assertLessEqual(len(manifest.get("suggestedPrompts", [])), 3)

    def test_multi_client_manifests_and_marketplaces_are_aligned(self) -> None:
        portable = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        antigravity = json.loads((REPO_ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8"))
        claude = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))

        self.assertEqual(portable["$schema"], "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json")
        allowed_portable_keys = {
            "$schema", "name", "version", "description", "author",
            "homepage", "repository", "license", "keywords", "extensions",
        }
        self.assertTrue(set(portable).issubset(allowed_portable_keys))

        for meta in (portable, antigravity, claude):
            self.assertEqual(meta["name"], "dv-methodology-kit")
            self.assertEqual(meta["version"], portable["version"])

        for market_rel in (".agents/plugins/marketplace.json", ".claude-plugin/marketplace.json"):
            market = json.loads((REPO_ROOT / market_rel).read_text(encoding="utf-8"))
            self.assertEqual(market["name"], "dv-methodology-kit")
            (entry,) = market["plugins"]
            self.assertEqual(entry["name"], "dv-methodology-kit")
            src = entry["source"]
            self.assertEqual(src["path"] if isinstance(src, dict) else src, "./")

    def test_opencode_and_doctor_cli(self) -> None:
        script = REPO_ROOT / "scripts" / "dv_kit_plugin.py"
        with tempfile.TemporaryDirectory() as td:
            out = subprocess.check_output([sys.executable, str(script), "opencode"], cwd=td, text=True)
            cfg = json.loads(out)
            self.assertEqual(cfg["$schema"], "https://opencode.ai/config.json")
            self.assertEqual(cfg["skills"], [str((REPO_ROOT / "skills").resolve())])
            self.assertEqual(
                cfg["instructions"],
                [
                    str((REPO_ROOT / "rules" / "AGENTS.md").resolve()),
                    str((REPO_ROOT / "rules" / "performance.md").resolve()),
                ],
            )
            self.assertEqual(list(Path(td).iterdir()), [])

        doc_out = subprocess.check_output([sys.executable, str(script), "doctor"], text=True)
        doc = json.loads(doc_out)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["skill_count"], 19)

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "opencode.json"
            cfg_path.write_text(json.dumps({"mcp": {"servers": {"existing": {}}}, "skills": ["/custom/skills"]}), encoding="utf-8")
            inst_out = subprocess.check_output(
                [sys.executable, str(script), "install-opencode", "--config", str(cfg_path)],
                text=True,
            )
            res = json.loads(inst_out)
            self.assertTrue(res["ok"])
            self.assertTrue(res["backup"] and Path(res["backup"]).is_file())
            merged = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertIn("existing", merged["mcp"]["servers"])
            self.assertIn("/custom/skills", merged["skills"])
            self.assertIn(str((REPO_ROOT / "skills").resolve()), merged["skills"])

    def test_clean_standalone_plugin_has_no_xverif_or_project_coupling(self) -> None:
        for name in ("mcp_config.json", "mcp.json", ".mcp.json"):
            self.assertFalse((REPO_ROOT / name).exists())
        for removed_dir in ("adapters", "protocols", "integrations"):
            self.assertFalse((REPO_ROOT / removed_dir).exists())
        self.assertFalse((REPO_ROOT / "scripts" / "install.sh").exists())
        self.assertTrue((REPO_ROOT / "hooks" / "session_env_check.py").is_file())
        self.assertTrue((REPO_ROOT / "hooks" / "pretool_guard.py").is_file())
        self.assertTrue((REPO_ROOT / "templates" / "project_profile.example.json").is_file())

    def test_skill_inventory(self) -> None:
        expected_skills = {
            "dv-triage-debug",
            "dv-regression-triage",
            "dv-dev",
            "dv-review",
            "dv-spec-to-testplan",
            "dv-coverage-closure",
            "dv-perf-plan",
            "dv-perf-implement",
            "dv-perf-review",
            "dv-perf-closure",
            "ral-csr-selfcheck",
            "netlist-structural-check",
            "reset-release-settle-check",
            "sim-heartbeat-monitor",
            "wave-inspector",
            "eda-env",
            "soc-build-bazel",
            "soc-lsp",
            "jira-ticket",
        }
        actual_skills = {p.parent.name for p in (REPO_ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(actual_skills, expected_skills)

    def test_migrated_scripts(self) -> None:
        # Run migrated sim-heartbeat-monitor selftest (uses temp dirs only, no LSF/bkill)
        selftest = REPO_ROOT / "skills" / "sim-heartbeat-monitor" / "scripts" / "selftest.sh"
        env = dict(__import__("os").environ, PYTHON=sys.executable)
        proc = subprocess.run(["bash", str(selftest)], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

        # Smoke-test wave-inspector extract_tp_brief.py hides notes by default
        extract_script = REPO_ROOT / "skills" / "wave-inspector" / "scripts" / "extract_tp_brief.py"
        with tempfile.TemporaryDirectory() as td:
            md = Path(td) / "tp.md"
            md.write_text(
                "## Linkup (1)\n"
                "| 行号 | name | detail | Milestone | 随机度 | testcase反标 | status | wave_review | 波形实证链接 | 补充信息 |\n"
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
                "| 1 | tp_demo | check rdi handshake | M1 | directed | `demo_case_test` | pass | - | - | SECRET_SPOILER |\n",
                encoding="utf-8",
            )
            out = subprocess.run(
                [sys.executable, str(extract_script), "--source", str(md), "--case", "demo_case_test", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            recs = json.loads(out.stdout)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["name"], "tp_demo")
            self.assertNotIn("notes", recs[0])


if __name__ == "__main__":
    unittest.main()
