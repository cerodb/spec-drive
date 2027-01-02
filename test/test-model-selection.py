"""Offline checks of per-dispatch routing, including a local model replacement."""
import json
import os
import runpy
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'hooks/scripts'
NATIVE = '--interactive-native'


class ModelSelection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.root / 'private config'))
        self.profile = Path(self.env['XDG_CONFIG_HOME']) / 'spec-drive/profiles.local.json'
        self.profile.parent.mkdir(parents=True)

    def invoke(self, *args, script='resolve-model.sh', fail=False):
        result = subprocess.run(['bash', str(SCRIPTS / script), *args], env=self.env,
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        if fail:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split('=', 1) for line in result.stdout.splitlines())

    def test_context_and_precedence(self):
        args = ('standard', 'codex')
        default = self.invoke(*args)
        self.assertEqual(default['mechanism'], 'subprocess')
        self.assertEqual(self.invoke(*args, NATIVE)['mechanism'], 'inherit')
        self.assertEqual(default, self.invoke(*args))
        for tier, cli in [('advanced', 'codex'), ('standard', 'claude-code'), ('', 'codex')]:
            self.assertEqual(self.invoke(tier, cli), self.invoke(tier, cli, NATIVE))
        self.profile.write_text(json.dumps({'standard': {'mechanism':'agent', 'model':'legacy'}}))
        self.assertEqual(self.invoke(*args, NATIVE)['model'], 'legacy')
        self.profile.write_text(json.dumps({'standard': {'mechanism':'inherit'}}))
        self.assertEqual(self.invoke('codex','standard',script='doctor.sh')['model'], 'session')
        for bad in ('{', '{}\n{}', '{"profiles":{"codex":{"standard":null}}}'):
            self.profile.write_text(bad)
            self.invoke(*args, NATIVE, fail=True)
            self.invoke('codex', 'standard', NATIVE, script='doctor.sh', fail=True)

    def test_replace_without_changing_project(self):
        spec = self.root/'spec'
        spec.mkdir()
        (spec/'tasks.md').write_text('- [x] 1.1 Done\n  - model_used: old\n- [ ] 1.2 Pending\n')
        (spec/'.spec-drive-state.json').write_text(json.dumps(dict(
            phase='execution', taskIndex=1, totalTasks=2, awaitingApproval=False,
            taskResults={'0': {'status':'success'}})))
        snapshot = {p:p.read_bytes() for p in spec.iterdir()}
        config = {'profiles':{'codex':{'standard':{'model':'old'}, 'light':{'model':'unchanged'}}}}
        self.profile.write_text(json.dumps(config))
        before = self.invoke('standard', 'codex', NATIVE)
        light = self.invoke('light', 'codex')
        config['profiles']['codex']['standard']['model'] = 'replacement'
        self.profile.write_text(json.dumps(config))
        after = self.invoke('standard', 'codex', NATIVE)
        self.assertEqual(after['model'], 'replacement')
        self.assertEqual(after['cmd'], before['cmd'].replace(' -m old ', ' -m replacement '))
        self.assertEqual(after, self.invoke('standard', 'codex'))
        self.assertEqual(light, self.invoke('light', 'codex'))
        self.assertEqual(snapshot, {p:p.read_bytes() for p in spec.iterdir()})
        # Run the actual selection reference against the interrupted plan.
        select = runpy.run_path(str(ROOT/'test/test-task-selection.py'))['select']
        self.assertEqual(select((spec/'tasks.md').read_text()), (1, 2))

    def test_doctor_is_local_and_redacts_commands(self):
        report = self.invoke('codex', 'standard', NATIVE, script='doctor.sh')
        self.assertEqual(report['model'], 'session')
        self.assertEqual(report['account_access'], 'unchecked')
        self.assertFalse(self.profile.exists())
        setting = {'mechanism':'subprocess', 'cmd':'touch CALL_MARKER -- < {promptfile}'}
        self.profile.write_text(json.dumps({'profiles':{'codex':{'standard':setting}}}))
        before = self.profile.read_bytes()
        report = self.invoke('codex', 'standard', NATIVE, script='doctor.sh')
        self.assertEqual(report['mechanism'], 'subprocess')
        self.assertNotIn('CALL_MARKER', str(report))
        self.assertNotIn(str(self.root), str(report))
        self.assertFalse((self.root/'CALL_MARKER').exists())
        self.assertEqual(before, self.profile.read_bytes())


if __name__ == '__main__':
    unittest.main()
