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
RUNTIME = '--runtime-default'
TEMPLATE = 'codex exec -m {MODEL} -s workspace-write -- < {promptfile}'
REPLACEMENT = 'provider/fixture-v2.0:alt_1'
RUN = '--run-model=' + REPLACEMENT


class ModelSelection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.root / 'private config'))
        self.profile = Path(self.env['XDG_CONFIG_HOME']) / 'spec-drive/profiles.local.json'
        self.profile.parent.mkdir(parents=True)

    def invoke(self, *args, script='resolve-model.sh', fail=0):
        before = self.profile.read_bytes() if self.profile.exists() else None
        result = subprocess.run(['bash', str(SCRIPTS / script), *args], env=self.env,
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(before, self.profile.read_bytes() if self.profile.exists() else None)
        self.assertEqual(result.returncode, int(fail), (args, result.stderr))
        if script == 'doctor.sh':
            for marker in (str(self.root), str(ROOT), 'CALL_MARKER', 'PRIVATE', 'cmd='):
                self.assertNotIn(marker, result.stdout + result.stderr)
        elif fail:
            self.assertEqual(result.stdout, '')
        if fail:
            return result.stderr
        return dict(line.split('=', 1) for line in result.stdout.splitlines())

    def test_dispatch_contracts_match_the_selector(self):
        # These Markdown files are the coordinator and adapter instructions.
        heading = '## Paso 2 - Traducir delegación a subagente'
        adapter, protocol = [(ROOT/path).read_text().split(heading, 1)[1] for path in
                             ('review/adapter-codex/SKILL.md', 'review/codex-adapter-protocol-es.md')]
        self.assertEqual(adapter, protocol)
        default = self.invoke('standard', 'codex', RUNTIME)
        for template in (TEMPLATE, default['cmd']):
            self.assertIn(template, adapter)
        for contract in (adapter, (ROOT/'agents/coordinator.md').read_text(),
                         (ROOT/'commands/implement.md').read_text()):
            for token in (NATIVE, RUNTIME, '--run-model=ID', '--json',
                          '--skip-git-repo-check', 'codex-0.156.1-chatgpt-model-rejection-v1',
                          'plain_rejection_unconfirmed', 'awaitingApproval=true', 'choiceQueries=0',
                          'choiceQueries=1', 'retry_reserved', 'retryReservations=1'):
                self.assertIn(token, contract)
            self.assertRegex(contract, r'--run-model=[A-Z]+,[A-Z]+')
            self.assertNotIn('profiles[cli][tier].model', contract)

    def test_dispatch_context_is_temporary(self):
        shipped = ROOT / 'profiles/codex.json'
        before = shipped.read_bytes()
        args = ('standard', 'codex')
        base = self.invoke(*args)
        self.assertEqual(self.invoke(*args, RUNTIME), dict(
            base, selection='runtime_default', model='', mechanism='subprocess',
            cmd='codex exec -s workspace-write -- < {promptfile}'))
        for tier in ('light', 'standard', 'advanced', 'frontier'):
            regular = self.invoke(tier, 'codex')
            self.assertEqual(self.invoke(tier, 'codex', RUN), dict(
                regular, selection='run_model', model=REPLACEMENT,
                cmd=TEMPLATE.replace('{MODEL}', REPLACEMENT)))
            self.assertEqual(regular, self.invoke(tier, 'codex'))
        self.assertEqual(shipped.read_bytes(), before)
        for context, selection, model in (('', 'profile', base['model']),
                                          (RUNTIME, 'runtime_default', 'unspecified'),
                                          (RUN, 'run_model', REPLACEMENT),
                                          (NATIVE, 'interactive_native', 'session')):
            report = self.invoke('codex', 'standard', context, '0.1.0', script='doctor.sh')
            self.assertEqual(report['selection'], selection)
            self.assertEqual(report['model'], model)
            self.assertEqual(report['cli_version'], '0.1.0')
            for key in ('account_access', 'quality', 'cost'):
                self.assertEqual(report[key], 'unchecked')

    def test_reject_invalid_or_combined_contexts(self):
        args = ('standard', 'codex')
        shipped_id = self.invoke(*args)['model']
        for contexts in ((NATIVE, RUN), (RUN, RUNTIME), (RUNTIME, NATIVE), (RUN, '', 'extra')):
            self.invoke(*args, *contexts, fail=1)
            self.invoke('codex', 'standard', *contexts, script='doctor.sh', fail=2)
        for bad in ('', ',', 'old,', ',new', 'a,b,c', '-bad', 'bad,id\n', 'bad id,new',
                    '$(touch CALL_MARKER)', shipped_id, shipped_id + ',new'):
            self.invoke(*args, '--run-model=' + bad, fail=1)
        for tier, cli, context in (('advanced', 'codex', RUNTIME), ('standard', 'claude-code', RUN),
                                   ('standard', 'coda', RUNTIME), ('', 'codex', RUN),
                                   ('unknown', 'codex', RUN), ('standard', 'codex\n', RUN)):
            self.invoke(tier, cli, context, fail=1)
        self.invoke('codex', '', RUN, script='doctor.sh', fail=2)
        self.invoke('codex', 'standard', '--run-model=PRIVATE;bad', script='doctor.sh', fail=1)
        self.assertFalse((self.root / 'CALL_MARKER').exists())

    def test_exception_matches_effective_local_pin_only(self):
        args = ('standard', 'codex')
        legacy = dict(mechanism='subprocess', model='legacy', cmd=TEMPLATE)
        scoped = {'codex': {'standard': {'model': 'scoped'}}}
        for config, pin in ((dict(standard=legacy), 'legacy'), (dict(profiles=scoped), 'scoped'),
                            (dict(standard=legacy, profiles=scoped), 'scoped')):
            self.profile.write_text(json.dumps(config))
            base = self.invoke(*args)
            self.assertEqual(base['model'], pin)
            for context in (RUN, RUNTIME, NATIVE):
                self.assertEqual(self.invoke(*args, context), base)
            report = self.invoke('codex', 'standard', RUN, script='doctor.sh')
            self.assertEqual((report['context'], report['selection']), ('run_model', 'profile'))
            self.assertEqual(report['model'], pin)
            self.assertTrue(report['source'].startswith('profiles.local.json#'))
            other = 'legacy' if pin == 'scoped' else 'scoped'
            self.invoke(*args, '--run-model=' + other + ',new', fail=1)
            self.invoke(*args, '--run-model=' + pin + ',' + pin, fail=1)
            exception = '--run-model=' + pin + ',new'
            self.assertEqual(self.invoke(*args, exception), dict(
                base, model='new', cmd=TEMPLATE.replace('{MODEL}', 'new'), selection='run_model'))
            self.assertEqual(self.invoke(*args), base)
        report = self.invoke('codex', 'standard', exception, script='doctor.sh')
        self.assertEqual(report['selection'], 'run_model')
        self.assertEqual(report['base_source'], 'profiles.local.json#standard')
        self.assertEqual(report['warning'], 'legacy_global_override')

    def test_opaque_and_invalid_bases(self):
        args = ('standard', 'codex')
        for entry in (dict(mechanism='subprocess', cmd='touch CALL_MARKER < {promptfile}'),
                      dict(mechanism='subprocess', model='old', cmd=TEMPLATE + ' '),
                      dict(mechanism='subprocess', model='old', cmd=TEMPLATE.replace('{MODEL}', 'old')),
                      dict(mechanism='agent', model='old'), dict(mechanism='inherit')):
            self.profile.write_text(json.dumps({'standard': entry}))
            base = self.invoke(*args)
            for context in (RUNTIME, RUN):
                self.assertEqual(self.invoke(*args, context), base)
            self.invoke(*args, '--run-model=old,new', fail=1)
            self.invoke('codex', 'standard', '--run-model=old,new', script='doctor.sh', fail=1)
        for bad in ('bad id', 'PRIVATE\n', None):
            config = dict(standard=dict(mechanism='subprocess', model=bad, cmd=TEMPLATE),
                          profiles={'codex': {'standard': {'model': 'old'}}})
            self.profile.write_text(json.dumps(config))
            for context in (RUNTIME, RUN, '--run-model=old,new'):
                self.invoke(*args, context, fail=1)
            self.invoke('codex', 'standard', RUN, script='doctor.sh', fail=1)
        self.assertFalse((self.root / 'CALL_MARKER').exists())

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
            for context in (NATIVE, RUNTIME, RUN):
                self.invoke(*args, context, fail=1)
                self.invoke('codex', 'standard', context, script='doctor.sh', fail=1)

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
