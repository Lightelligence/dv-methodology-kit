#!/usr/bin/env python3
"""Unit tests for dv_skills_config core parser and RHEL/LSF hooks."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
PARSE_SCRIPT = REPO_ROOT / "skills" / "dv-triage-debug" / "scripts" / "parse_vcs_log.py"
PRETOOL_SCRIPT = REPO_ROOT / "adapters" / "xinanriver" / "pretool_guard.py"
SESSION_SCRIPT = REPO_ROOT / "adapters" / "xinanriver" / "session_env_check.py"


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


class TestSessionStartHook(unittest.TestCase):
    def test_emits_valid_protojson(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT)],
            input=json.dumps({"cwd": "/nfs/workspace/XinAnRiver/lwang/x3", "workspacePaths": ["/nfs/workspace/XinAnRiver/lwang/x3"]}),
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertIn("injectSteps", data)
        self.assertTrue(data["injectSteps"][0]["systemMessage"]["systemMessage"].startswith("[dv_skills_config env snapshot]"))


if __name__ == "__main__":
    unittest.main()
