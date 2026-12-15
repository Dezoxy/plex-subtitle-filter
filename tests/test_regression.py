import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REGRESSION = Path(__file__).resolve().parents[1] / "scripts" / "regression.sh"


class RegressionTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.log = self.root / "calls"
        self.env = {
            **os.environ,
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
            "PSF_REGRESSION_TEST_LOG": str(self.log),
            "PSF_DOCKER_CONTEXT": "unused-context",
        }
        self.script = self.root / "scripts" / "regression.sh"
        self.script.parent.mkdir()
        shutil.copy2(REGRESSION, self.script)
        self.stub("bin/make", 'printf "make %s\n" "$*"')
        self.stub("scripts/build.sh", 'printf "build %s\n" "$PSF_DOCKER_CONTEXT"')
        self.stub(
            "tests/unit/runtime.sh",
            'printf "runtime %s <%s>\n" "$PSF_DOCKER_CONTEXT" "$1"',
        )
        self.stub("bin/python3", 'printf "python <%s> <%s> <%s> <%s> <%s>\n" "$@"')

    def stub(self, name, line):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'#!/bin/sh\n{line} >> "$PSF_REGRESSION_TEST_LOG"\n')
        path.chmod(0o755)

    def run_matrix(self, *args):
        return subprocess.run(
            [self.script, *args],
            env=self.env,
            cwd=self.root.parent,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_fast_runs_only_docs_and_unit_tests(self):
        result = self.run_matrix()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().splitlines(), ["make docs test"])

    def test_full_passes_context_and_qemu_and_checks_layout_last(self):
        result = self.run_matrix(
            "full", "--context", "a-local-context", "--qemu", "/tmp/emu path"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        options = "<--context> <a-local-context> <--qemu> </tmp/emu path>"
        self.assertEqual(
            self.log.read_text().splitlines(),
            [
                "make docs test",
                "build a-local-context",
                f"runtime a-local-context <{self.root.resolve() / 'build' / 'bundle'}>",
                f"python <tests/integration/run.py> {options}",
                f"python <tests/integration/layout.py> {options}",
            ],
        )

    def test_fast_rejects_docker_args_before_running_any_check(self):
        result = self.run_matrix("fast", "--context", "other")
        self.assertEqual(result.returncode, 64)
        self.assertFalse(self.log.exists())

    def test_full_stops_after_first_failed_gate(self):
        self.stub("scripts/build.sh", "exit 23")
        result = self.run_matrix("full")
        self.assertEqual(result.returncode, 23)
        self.assertEqual(self.log.read_text().splitlines(), ["make docs test"])
