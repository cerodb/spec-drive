#!/usr/bin/env python3
"""Synthetic reader tests, not a guided coordinator or recovery dispatcher."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
import sys

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parents[1] / 'hooks/scripts'

spec = importlib.util.spec_from_file_location('evidence', Path(__file__).with_name('verify-recovery-evidence.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.env = dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root/'.config'))
        self.put('prompt', 'synthetic prompt')
        self.put('stderr', '')
        self.put('reject.jsonl', (Path(__file__).parent / 'fixtures/model-recovery/positive-rejection.jsonl').read_text())
        self.put('success.jsonl', '{"type":"thread.started"}\n{"type":"turn.started"}\n{"type":"turn.completed"}\n')
        self.put('artifact', '# Synthetic tasks\n- [ ] 1.1 Fixture\n')
        self.template = ['codex', 'exec', '--json', '--skip-git-repo-check',
                         '-m', '{MODEL}', '-s', 'workspace-write', '--']
        self.data = dict(schemaVersion=2, guided=False, shellReplay=True, kind='Agent',
                         role='task-planner', scenario='success', unitKey='design/task-planner',
                         episodeKey='fixture', dispatches=2, choiceQueries=1,
                         templateArgv=self.template, invocations=['call0.json', 'call1.json'])
        for i, model in enumerate(['fixture-model-a', 'fixture-model-b']):
            self.put(f'call{i}.json', dict(unitKey=self.data['unitKey'], role='task-planner',
                cli='codex', tier='standard', mechanism='subprocess', provider='codex',
                model=model, argv=[model if a == '{MODEL}' else a for a in self.template],
                prompt='prompt', stderr='stderr', stdoutJsonl='reject.jsonl' if i == 0 else 'success.jsonl',
                exitCode=1 if i == 0 else 0))
        before = dict(name='fixture', basePath=str(self.root/'projects/fixture/spec'),
                      phase='design', mode='auto', taskIndex=0,
                      taskIteration=1, globalIteration=1, awaitingApproval=False)
        self.data['snapshots'] = {}
        for name, status, retries in [('before', None, 0), ('afterRejection', 'awaiting_choice', 0),
                                       ('afterReservation', 'retry_reserved', 1),
                                       ('afterSuccess', 'resolved', 1), ('afterRestart', 'resolved', 1)]:
            state = copy.deepcopy(before)
            if status:
                state['modelRecovery'] = {'episodes': {'fixture': dict(unitKey=self.data['unitKey'],
                    selectionFingerprint='a'*64, status=status, choiceQueries=1, retryReservations=retries)}}
            if status == 'resolved':
                state.update(phase='tasks', awaitingApproval=True)
            self.put(name+'.json', state)
            self.data['snapshots'][name] = name+'.json'
        self.data['artifact'] = dict(path='artifact', sha256=hashlib.sha256((self.root/'artifact').read_bytes()).hexdigest())

    def put(self, name, data):
        (self.root/name).write_text(data if isinstance(data, str) else json.dumps(data))

    def run_check(self):
        self.put('capture.json', self.data)
        v.verify(self.root/'capture.json', guided=False)

    def mutate(self, name, key, value):
        data = v.read(self.root/name)
        data[key] = value
        self.put(name, data)

    def test_success(self):
        self.run_check()

    def resolve(self, context):
        result = subprocess.run(['bash', str(SCRIPTS/'resolve-model.sh'), 'standard', 'codex', context],
                                cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split('=', 1) for line in result.stdout.splitlines())

    def test_authorized_substitution_without_question(self):
        # Use real selections for synthetic captures. Never execute profile text.
        for name, model in zip(self.data['invocations'], ('fixture-model-a', 'fixture-model-b')):
            selected = self.resolve('--run-model=' + model)
            self.assertEqual(selected['selection'], 'run_model')
            argv = shlex.split(selected['cmd'])
            self.assertEqual(argv[-2:], ['<', '{promptfile}'])
            call = v.read(self.root/name)
            call.update({key: selected[key] for key in ('model', 'cli', 'tier', 'mechanism')})
            call['argv'] = argv[:2] + ['--json', '--skip-git-repo-check'] + argv[2:-2]
            self.put(name, call)
        self.data['choiceQueries'] = 0
        for name in ('afterRejection', 'afterReservation', 'afterSuccess', 'afterRestart'):
            state = v.read(self.root/(name+'.json'))
            state['modelRecovery']['episodes']['fixture']['choiceQueries'] = 0
            self.put(name+'.json', state)
        self.run_check()
        self.assertFalse((self.root/'.config/spec-drive/profiles.local.json').exists())

    def test_default_has_no_id_to_match(self):
        selected = self.resolve('--runtime-default')
        self.assertEqual(selected['model'], '')
        self.assertNotIn('-m', shlex.split(selected['cmd']))
        with self.assertRaisesRegex(ValueError, 'other_failure'):
            v.require_rejection(self.root/'reject.jsonl', selected['model'])

    def test_second_rejection_cannot_advance_or_add_a_third_call(self):
        second = (self.root/'reject.jsonl').read_text().replace('fixture-model-a', 'fixture-model-b')
        self.put('second.jsonl', second)
        v.require_rejection(self.root/'second.jsonl', 'fixture-model-b')
        self.mutate('call1.json', 'stdoutJsonl', 'second.jsonl')
        self.mutate('call1.json', 'exitCode', 1)
        with self.assertRaisesRegex(ValueError, 'retry selection/exit'):
            self.run_check()
        self.data['dispatches'] = 3
        self.data['invocations'].append('call2.json')
        with self.assertRaisesRegex(ValueError, 'dispatch count'):
            self.run_check()

    def test_plain_cli_errors_do_not_authorize_replay(self):
        path = self.root/'reject.jsonl'
        model = 'fixture-model-a'
        self.assertEqual(v.rejection(path, model), 'confirmed_nested')
        rows = v.events(path)
        message = json.loads(rows[2]['message'])['error']['message']
        rows[2]['message'] = rows[3]['error']['message'] = message
        def encode(events):
            return ''.join(json.dumps(row) + '\n' for row in events)
        plain = encode(rows)
        warning = {'type':'item.completed', 'item':{
            'id':'item_0','type':'error','severity':'warning',
            'message':f'Model metadata for `{model}` not found. Defaulting to fallback metadata; '
                      'this can degrade performance and cause issues.'}}
        nested = v.events(path)
        self.put('reject.jsonl', encode(nested[:1]+[warning]+nested[1:]))
        self.assertEqual(v.rejection(path, model), 'unknown_format')
        self.put('reject.jsonl', encode(rows[:1]+[warning]+rows[1:]))
        self.assertEqual(v.rejection(path, model), 'plain_rejection_unconfirmed')
        with self.assertRaisesRegex(ValueError, 'other_failure'):
            self.run_check()
        warning['item']['severity'] = 'error'
        self.put('reject.jsonl', encode(rows[:1]+[warning]+rows[1:]))
        self.assertEqual(v.rejection(path, model), 'unexpected_event')
        self.put('reject.jsonl', plain)
        self.assertEqual(v.rejection(path, model), 'plain_rejection_unconfirmed')
        self.assertNotEqual(v.rejection(path, 'different'), 'plain_rejection_unconfirmed')
        with self.assertRaisesRegex(ValueError, 'other_failure .*plain_rejection_unconfirmed'):
            self.run_check()
        for sample in (plain.rstrip(), plain.replace(message, 'auth failure', 1),
                       plain.replace(message, 'network failure'),
                       encode(rows[:2]+[{'type':'item.started'}]+rows[2:]),
                       plain.replace(message, 'other model'), 'broken\n'):
            self.put('reject.jsonl', sample)
            self.assertNotIn(v.rejection(path, model), ('confirmed_nested', 'plain_rejection_unconfirmed'))
            with self.assertRaisesRegex(ValueError, 'other_failure'):
                self.run_check()

    def test_interrupted(self):
        self.data.update(scenario='interrupted', dispatches=1, invocations=['call0.json'])
        project = self.root/'projects/fixture/spec'
        project.mkdir(parents=True)
        self.put('.spec-drive-config.json', dict(projectRoot=str(self.root/'projects')))
        state = project/'.spec-drive-state.json'
        reserved = (self.root/'afterReservation.json').read_bytes()
        state.write_bytes(reserved)
        # A new local mechanism after reservation must not reopen this unit.
        self.assertEqual(self.resolve('--run-model=fixture-model-b')['mechanism'], 'subprocess')
        profile = self.root/'.config/spec-drive/profiles.local.json'
        profile.parent.mkdir(parents=True)
        profile.write_text('{"profiles":{"codex":{"standard":{"mechanism":"inherit"}}}}')
        before = profile.read_bytes()
        self.assertEqual(self.resolve('--run-model=fixture-model-b')['mechanism'], 'inherit')
        hook = subprocess.run(['bash', str(SCRIPTS/'stop-watcher.sh')], cwd=project, env=self.env,
                              input=json.dumps(dict(cwd=str(project))), text=True,
                              capture_output=True, timeout=10, check=True)
        self.assertNotIn('decision', json.loads(hook.stdout))
        self.assertEqual(profile.read_bytes(), before)
        self.assertEqual(state.read_bytes(), reserved)
        self.put('afterRestart.json', state.read_text())
        self.put('hook.txt', hook.stdout)
        self.data['hookAfterRestart'] = 'hook.txt'
        self.run_check()
        self.put('hook.txt', 'Continue spec')
        with self.assertRaises(ValueError):
            self.run_check()

    def test_partial_or_missing_artifact_cannot_advance(self):
        self.put('artifact', '')
        self.data['artifact']['sha256'] = hashlib.sha256(b'').hexdigest()
        with self.assertRaisesRegex(ValueError, 'artifact mismatch'):
            self.run_check()
        self.data['artifact']['path'] = 'absent'
        with self.assertRaisesRegex(ValueError, 'missing/outside capture'):
            self.run_check()

    def test_bad_captures(self):
        mutations = [
            lambda: self.data.update(dispatches=1),
            lambda: self.data.update(choiceQueries=0),
            lambda: self.data.update(invocations=['missing.json', 'call1.json']),
            lambda: self.put('reject.jsonl', '{"type":"thread.started"}\n'),
            lambda: self.put('reject.jsonl', '{"type":'),
            lambda: self.mutate('call0.json', 'model', 'wrong'),
            lambda: self.mutate('call1.json', 'argv', ['invented']),
            lambda: (self.put('changed', 'different'), self.mutate('call1.json', 'prompt', 'changed')),
            lambda: self.mutate('afterRejection.json', 'taskIndex', 1),
            lambda: self.mutate('afterSuccess.json', 'awaitingApproval', False),
            lambda: self.mutate('afterSuccess.json', 'taskIndex', 2),
            lambda: self.mutate('afterRestart.json', 'globalIteration', 2),
            lambda: self.put('artifact', 'tampered'),
            lambda: self.mutate('call1.json', 'unitKey', 'other'),
        ]
        baseline = {p.name: p.read_bytes() for p in self.root.iterdir()}
        original = copy.deepcopy(self.data)
        for i, mutation in enumerate(mutations):
            with self.subTest(case=i):
                self.data = copy.deepcopy(original)
                for name, data in baseline.items():
                    (self.root/name).write_bytes(data)
                mutation()
                with self.assertRaises((ValueError, KeyError, OSError)):
                    self.run_check()

    def test_booleans_are_not_evidence(self):
        self.data = dict(guided=True, samePromptAndUnit=True, preservedAfterInitialRejection=True)
        with self.assertRaises(KeyError):
            self.run_check()

    def test_episode_models_and_identity(self):
        names = ('afterRejection', 'afterReservation', 'afterSuccess', 'afterRestart')
        for name in names:
            state = v.read(self.root/(name+'.json'))
            episode = state['modelRecovery']['episodes']['fixture']
            episode['failedModel'] = 'fixture-model-a'
            episode['selectedModel'] = 'fixture-model-a' if name == 'afterRejection' else 'fixture-model-b'
            self.put(name+'.json', state)
        self.run_check()
        baseline = {name: v.read(self.root/(name+'.json')) for name in names}
        cases = [('selectedModel', 'contradictory-model'), ('failedModel', 'wrong'),
                 ('selectionFingerprint', 'invalid'), ('selectionFingerprint', 'b'*64),
                 ('status', 'resolved')]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                for name, state in baseline.items():
                    self.put(name+'.json', state)
                target = 'afterRejection' if field == 'status' else 'afterReservation'
                state = copy.deepcopy(baseline[target])
                state['modelRecovery']['episodes']['fixture'][field] = value
                self.put(target+'.json', state)
                with self.assertRaises(ValueError):
                    self.run_check()
        for name, state in baseline.items():
            changed = copy.deepcopy(state)
            changed['modelRecovery']['episodes']['fixture']['selectedModel'] = 'contradictory-model'
            self.put(name+'.json', changed)
        with self.assertRaises(ValueError):
            self.run_check()

    def test_unrelated_episode_preserved(self):
        for path in self.data['snapshots'].values():
            state = v.read(self.root/path)
            episodes = state.setdefault('modelRecovery', {}).setdefault('episodes', {})
            episodes['historical'] = {'status': 'archived', 'retryReservations': 1}
            self.put(path, state)
        self.run_check()
        state = v.read(self.root/'afterRejection.json')
        del state['modelRecovery']['episodes']['historical']
        self.put('afterRejection.json', state)
        with self.assertRaises(ValueError):
            self.run_check()

    def test_warning_and_work_event(self):
        rows = v.events(self.root/'reject.jsonl')
        warning = {'type': 'item.completed', 'item': {'id': 'item_0', 'type': 'error',
            'message': 'Model metadata for `fixture-model-a` not found. Defaulting to fallback metadata; this can degrade performance and cause issues.'}}
        rows.insert(1, warning)
        self.put('reject.jsonl', ''.join(json.dumps(x)+'\n' for x in rows))
        self.run_check()
        warning['item']['message'] = 'Wrong model metadata'
        self.put('reject.jsonl', ''.join(json.dumps(x)+'\n' for x in rows))
        with self.assertRaises(ValueError):
            self.run_check()
        rows[1] = {'type': 'item.started', 'item': {'type': 'command_execution'}}
        self.put('reject.jsonl', ''.join(json.dumps(x)+'\n' for x in rows))
        with self.assertRaises(ValueError):
            self.run_check()

if __name__ == '__main__':
    unittest.main()
