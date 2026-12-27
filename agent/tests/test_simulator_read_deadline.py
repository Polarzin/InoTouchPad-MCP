"""Finite read cancellation and serial-service recovery, without native attach."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import native_editor
import simulator


class CancelledError(RuntimeError):
    pass


class FakeFrida:
    def __init__(self, blocked=None, require_token=True):
        self.blocked = blocked
        self.require_token = require_token
        self.current = None
        self.calls = []
        self.tokens = []
        owner = self

        class Cancellable:
            def __init__(self):
                self.cancelled = threading.Event()
                owner.tokens.append(self)

            @property
            def is_cancelled(self):
                return self.cancelled.is_set()

            def cancel(self):
                self.cancelled.set()

            def raise_if_cancelled(self):
                if self.is_cancelled:
                    raise CancelledError('operation was cancelled')

            def __enter__(self):
                owner.current = self
                return self

            def __exit__(self, *args):
                owner.current = None

        self.Cancellable = Cancellable

    def phase(self, name):
        self.calls.append(name)
        if self.require_token and self.current is None:
            raise AssertionError('Read API called without current Cancellable')
        if name == self.blocked:
            if not self.current.cancelled.wait(1):
                raise AssertionError('Existing API was not cancelled')
            self.current.raise_if_cancelled()

    def attach(self, pid):
        self.phase('attach')
        owner = self

        class Session:
            def create_script(self, source):
                owner.phase('create_script')
                request = json.loads(source.split('const REQUEST=', 1)[1].split(';\n', 1)[0])

                class Script:
                    def on(self, name, callback):
                        self.callback = callback

                    def load(self):
                        owner.phase('load')
                        if owner.blocked != 'result':
                            payload = dict(widget=dict(value='1')) if request['action'] in simulator.READ_ACTIONS else dict(queued=True)
                            self.callback(dict(type='send', payload=payload), None)

                return Script()

            def detach(self):
                owner.phase('detach')

        return Session()


class ReadDeadlineTests(unittest.TestCase):
    def test_read_success_covers_all_calls_and_cleanup_in_one_budget(self):
        frida = FakeFrida()
        with patch.dict(sys.modules, frida=frida):
            result = simulator.execute(42, dict(action='simulator-read', object_name='Recover'))
        self.assertEqual(result['widget'], dict(value='1'))
        self.assertEqual(result['native_operation'], 'finished')
        self.assertEqual(result['native_read']['budget_s'], 5)
        self.assertEqual(result['native_read']['completed_stages'],
                         ['attach', 'create_script', 'load', 'result', 'detach'])
        self.assertEqual(result['native_read']['cleanup'], 'detached')
        self.assertEqual(frida.calls, ['attach', 'create_script', 'load', 'detach'])

    def test_each_read_stage_can_return_on_the_same_cancellation(self):
        for phase in ('attach', 'create_script', 'load', 'result', 'detach'):
            with self.subTest(phase=phase):
                frida = FakeFrida(blocked=phase)
                began = time.monotonic()
                with patch.dict(sys.modules, frida=frida), patch.object(simulator, 'READ_BUDGET_S', .04):
                    with self.assertRaises(simulator.NativeReadTimeout) as raised:
                        simulator.execute(42, dict(action='simulator-read', object_name='Recover'))
                self.assertLess(time.monotonic()-began, 1)
                self.assertEqual(raised.exception.native_read['stage'], phase)
                self.assertEqual(raised.exception.native_operation, 'unknown')
                self.assertTrue(frida.tokens[0].is_cancelled)
                self.assertNotEqual(raised.exception.native_read['cleanup'], 'detached')

    def test_read_cancellation_cannot_be_applied_to_click(self):
        with self.assertRaisesRegex(ValueError, 'writes or clicks'):
            simulator.execute_read(42, dict(action='simulator-click', object_name='Start'))
        frida = FakeFrida(require_token=False)
        with patch.dict(sys.modules, frida=frida):
            result = simulator.execute(42, dict(action='simulator-click', object_name='Start'))
        self.assertTrue(result['queued'])
        self.assertEqual(frida.tokens, [])

    def test_known_read_error_is_preserved_after_finite_cleanup(self):
        frida = FakeFrida()
        phase = frida.phase

        def known_failure(name):
            phase(name)
            if name == 'load':
                raise RuntimeError('known native read error')

        with patch.dict(sys.modules, frida=frida), patch.object(frida, 'phase', known_failure):
            with self.assertRaisesRegex(RuntimeError, '^known native read error$') as raised:
                simulator.execute(42, dict(action='simulator-read', object_name='Recover'))
        self.assertFalse(hasattr(raised.exception, 'native_operation'))
        self.assertEqual(frida.calls[-1], 'detach')

    def test_immediate_detach_error_keeps_unknown_and_original_error(self):
        frida = FakeFrida()
        phase = frida.phase

        def detach_failure(name):
            phase(name)
            if name == 'detach':
                raise RuntimeError('original detach error')

        with patch.dict(sys.modules, frida=frida), patch.object(frida, 'phase', detach_failure):
            with self.assertRaises(simulator.NativeReadCleanupError) as raised:
                simulator.execute(42, dict(action='simulator-read', object_name='Recover'))
        self.assertEqual(raised.exception.native_operation, 'unknown')
        self.assertEqual(raised.exception.native_read['cleanup_error'], 'original detach error')
        self.assertEqual(str(raised.exception.__cause__), 'original detach error')

    def test_cancelled_read_unblocks_existing_stop_without_replaying_read(self):
        class Finished(BaseException):
            pass

        class Process:
            stopped = False

            def poll(self):
                return 0 if self.stopped else None

            def terminate(self):
                self.stopped = True

        with tempfile.TemporaryDirectory(prefix='hmi-read-') as directory:
            root = Path(directory)
            args = types.SimpleNamespace(ipc_dir=root, workspace=root, pid=123)
            native_editor.atomic_json(root/'001.request.json',
                                      dict(action='simulator-read', simulator_pid=42, object_name='Recover'))
            native_editor.atomic_json(root/'002.request.json', dict(action='stop-simulator'))
            process = Process()
            handler = native_editor.handle_request

            def current_handler():
                # Use the real fixed handler, but keep this finite owned-process fixture.
                def run(session, arguments, request, event_path, simulators):
                    simulators.setdefault(42, process)
                    return handler(session, arguments, request, event_path, simulators)
                run.__globals__['REQUEST_ACTIONS'] = native_editor.REQUEST_ACTIONS
                run.__globals__['RECOVERY_ACTIONS'] = native_editor.RECOVERY_ACTIONS
                return run

            original_atomic = native_editor.atomic_json

            def atomic(path, value):
                original_atomic(path, value)
                if path.name == 'status.json' and (root/'002.response.json').exists():
                    raise Finished()

            frida = FakeFrida(blocked='attach')
            with patch.dict(sys.modules, frida=frida), patch.object(simulator, 'READ_BUDGET_S', .04), \
                    patch.object(native_editor, 'current_handler', current_handler), \
                    patch.object(native_editor.importlib, 'reload', lambda module: module), \
                    patch.object(native_editor, 'atomic_json', atomic):
                with self.assertRaises(Finished):
                    native_editor.serve(None, args)
            failed = json.loads((root/'001.response.json').read_text(encoding='utf-8'))
            stopped = json.loads((root/'002.response.json').read_text(encoding='utf-8'))
            self.assertEqual(failed['native_operation'], 'unknown')
            self.assertEqual(failed['native_read']['stage'], 'attach')
            self.assertEqual(stopped['stopped_owned_pids'], [42])
            self.assertTrue(process.stopped)
            self.assertEqual(frida.calls, ['attach'])
            self.assertEqual(len(list(root.glob('*.request.accepted'))), 2)


if __name__ == '__main__':
    unittest.main()
