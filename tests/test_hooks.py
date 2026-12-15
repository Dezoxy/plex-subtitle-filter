import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"


class HookWiringTest(unittest.TestCase):
    def test_both_clients_reference_the_same_four_hooks(self):
        for config in (".claude/settings.json", ".codex/hooks.json"):
            with self.subTest(config=config):
                hooks = json.loads((ROOT / config).read_text())["hooks"]
                for event, expected in {
                    "PreToolUse": {"guard-bash.sh"},
                    "PostToolUse": {"check-docs.sh", "check-iac.sh", "check-py.sh"},
                }.items():
                    commands = [
                        hook["command"]
                        for group in hooks[event]
                        for hook in group["hooks"]
                    ]
                    self.assertEqual(len(commands), len(expected))
                    for command in commands:
                        self.assertIn("/.claude/hooks/", command)
                    names = {
                        re.search(r'/([^/]+\.sh)"', command)[1] for command in commands
                    }
                    self.assertEqual(names, expected)
                    self.assertTrue(all((HOOKS / name).is_file() for name in names))


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq")
class ShellHookTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.project = self.scratch / "project with spaces"
        self.hooks = self.project / ".claude" / "hooks"
        shutil.copytree(HOOKS, self.hooks, dirs_exist_ok=True)
        self.bin = self.scratch / "bin"
        self.bin.mkdir()
        for tool in ("cat", "dirname", "head", "jq", "wc"):
            installed = shutil.which(tool)
            if installed:
                (self.bin / tool).symlink_to(installed)
        self.env = {**os.environ, "PATH": str(self.bin)}

    def run_hook(self, script, payload, *args):
        result = subprocess.run(
            [shutil.which("bash"), str(self.hooks / script), *args],
            input=json.dumps({"cwd": str(self.project), **payload}),
            text=True,
            capture_output=True,
            check=True,
            cwd=self.project,
            env=self.env,
            timeout=10,
        )
        self.assertEqual(result.stderr, "")
        if result.stdout:
            return json.loads(result.stdout)["hookSpecificOutput"]
        return {}

    def run_guard(self, command, *args):
        return self.run_hook(
            "guard-bash.sh", {"tool_input": {"command": command}}, *args
        )

    def stub_linter(self, name):
        tool = self.bin / name
        tool.write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            "print(f'local lint for {sys.argv[-1]}', file=sys.stderr)\n"
            "sys.exit(1)\n"
        )
        tool.chmod(0o700)

    def test_guard_blocks_destructive_forms_and_allows_routine_pr_commands(self):
        blocked = (
            "rm -rf /important",
            "git push --force-with-lease origin feature",
            "git commit --no-verify",
            "cat .env",
        )
        for command in blocked:
            with self.subTest(command=command):
                self.assertEqual(self.run_guard(command)["permissionDecision"], "deny")
        for command in (
            "git status --short",
            "git push origin feature",
            "gh pr create --draft --body-file /tmp/draft.md",
            "gh pr merge 37 --squash",
            "rm -f -- generated/example",
            "cat .env.example",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.run_guard(command), {})

    def test_guard_uses_supported_decision_for_each_client(self):
        command = "gh release delete v1"
        self.assertEqual(self.run_guard(command)["permissionDecision"], "ask")
        self.assertEqual(self.run_guard(command, "codex")["permissionDecision"], "deny")

    def test_docs_handles_claude_and_codex_edit_payloads(self):
        hooks = [
            {"tool_input": {"file_path": "README.md"}},
            {
                "tool_name": "apply_patch",
                "tool_input": {
                    "command": "*** Begin Patch\n*** Update File: README.md\n*** End Patch\n"
                },
            },
        ]
        for payload in hooks:
            with self.subTest(payload=payload):
                output = self.run_hook("check-docs.sh", payload)
                self.assertEqual(output["hookEventName"], "PostToolUse")
                self.assertIn("make docs", output["additionalContext"])

    def test_python_uses_only_installed_ruff(self):
        target = self.project / "example name.py"
        target.touch()
        payload = {"tool_input": {"file_path": str(target)}}
        self.stub_linter("uvx")
        self.assertEqual(self.run_hook("check-py.sh", payload), {})
        self.stub_linter("ruff")
        result = self.run_hook("check-py.sh", payload)
        self.assertIn(f"local lint for {target}", result["additionalContext"])

    def test_workflow_lint_is_scoped_to_project_files(self):
        self.stub_linter("actionlint")
        target = self.project / ".github" / "workflows" / "sample.yml"
        target.parent.mkdir(parents=True)
        target.touch()
        payload = {"tool_input": {"file_path": str(target)}}
        result = self.run_hook("check-iac.sh", payload)
        self.assertIn(f"local lint for {target}", result["additionalContext"])

        outside = self.scratch / "outside" / ".github" / "workflows" / "sample.yml"
        outside.parent.mkdir(parents=True)
        outside.touch()
        payload["tool_input"]["file_path"] = str(outside)
        self.assertEqual(self.run_hook("check-iac.sh", payload), {})
        escaped = target.with_name("escaped.yml")
        escaped.symlink_to(outside)
        payload["tool_input"]["file_path"] = str(escaped)
        self.assertEqual(self.run_hook("check-iac.sh", payload), {})


if __name__ == "__main__":
    unittest.main()
