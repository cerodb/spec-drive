"""Run the actual watcher in an isolated workspace and check Stop semantics."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HOOK = Path(__file__).resolve().parents[1] / "hooks/scripts/stop-watcher.sh"


class StopOutput(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / ".spec-drive-config.json").write_text('{"projectRoot":"projects"}')
        self.name = 'Señal "A" con espacios'
        self.project = self.root / "projects" / self.name
        (self.project / "spec").mkdir(parents=True)
        self.file = self.project / "spec/.spec-drive-state.json"
        self.base = dict(name=self.name, phase="execution", mode="normal", taskIndex=22,
                         totalTasks=23, globalIteration=24, taskIteration=2,
                         awaitingApproval=False, coordinator={"active": False})

    def check_hook(self, *, cwd=None, active=False, changes=None, raw=None, resume=False):
        data = {**self.base, **(changes or {})}
        self.file.write_text(json.dumps(data) if raw is None else raw)
        before = self.file.read_bytes()
        result = subprocess.run(["/bin/bash", str(HOOK)], cwd=self.root, timeout=20,
                                env={"HOME": str(self.root), "PATH": os.environ["PATH"]},
                                input=json.dumps(dict(hook_event_name="Stop", cwd=str(cwd or self.project),
                                                      stop_hook_active=active)),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.file.read_bytes(), before)
        out = json.loads(result.stdout)
        self.assertIsInstance(out, dict)
        if resume:
            self.assertEqual(set(out), {"decision", "reason"})
            self.assertEqual(out["decision"], "block")
            self.assertIn(self.name, out["reason"])
            self.assertIn(str(self.project), out["reason"])
        else:
            self.assertLessEqual(set(out), {"systemMessage"})
            self.assertIsInstance(out.get("systemMessage", ""), str)
        return out

    def test_once_from_workspace_or_project(self):
        for cwd in (self.root, self.project):
            self.check_hook(cwd=cwd, resume=True)
            self.assertEqual(self.check_hook(cwd=cwd, active=True), {})
        auto = dict(mode="auto", phase="design")
        self.check_hook(changes=auto, resume=True)
        self.check_hook(changes=auto, active=True)

    def test_pauses(self):
        failed = {"22": {"status": "failed", "error": "Missing independent evidence"}}
        for changes in [dict(awaitingApproval=True), dict(phase="completed"),
                        dict(taskIndex=23), dict(globalIteration=100),
                        dict(taskIteration=6, maxTaskIterations=5), dict(taskResults=failed),
                        dict(taskResults=failed, awaitingApproval=True),
                        dict(taskIndex=-1), dict(taskIteration=None),
                        dict(awaitingApproval="false"), dict(mode="auto", awaitingApproval=True)]:
            with self.subTest(changes=changes):
                self.check_hook(changes=changes)
        self.check_hook(cwd=self.root, changes=dict(taskResults=failed))
        self.check_hook(changes=dict(taskIteration=5, maxTaskIterations=5), resume=True)
        for raw in ("{", "{}", "[]", "{}\n{}"):
            self.check_hook(raw=raw)

    def test_ambiguous(self):
        other = self.root / "projects/other/spec"
        other.mkdir(parents=True)
        for phase in ("execution", "research"):
            changes = dict(mode="auto", phase=phase)
            (other / self.file.name).write_text(json.dumps({**self.base, **changes, "name": "other"}))
            self.assertIn("Ambiguous", self.check_hook(cwd=self.root, changes=changes)["systemMessage"])
        # One execution plus one auto project is just as ambiguous.
        self.assertIn("Ambiguous", self.check_hook(cwd=self.root)["systemMessage"])
        self.check_hook(resume=True)


if __name__ == "__main__":
    unittest.main()
