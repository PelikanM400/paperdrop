"""Windows scheduler contract tests without registering Linux/CI user tasks.

The frozen EXE's --schedule-smoke-report is the real Windows integration gate.
"""
import base64
import contextlib
import datetime as dt
import http.client
import json
import os
from pathlib import Path, PureWindowsPath
import shlex
import subprocess
import tempfile
import threading
from unittest import TestCase, mock
from urllib.parse import urlsplit
import xml.etree.ElementTree as et

from support import FakeFetcher, FakePlatform, make_image, manifest_for
from paperdrop import ui
from paperdrop.lock import FileLock
from paperdrop.platforms import windows_runtime as runtime, windows_scheduler as win

USER = 'S-1-5-21-101-102-103-1001'
EXE = PureWindowsPath('C:/PaperDrop 程序 & 数据/PaperDrop.exe')
TASK = win.Task('PaperDrop-user-fixture', USER, EXE)
NOW = dt.datetime(2030, 1, 2, 7, 30)
BOUNDARY = '2030-01-02T08:00:00'
SOURCE = 'https://example.test/desk.json'
IMAGE = 'https://example.test/image.jpg'


class BridgeFixture:
    def __init__(self):
        self.task = None
        self.calls = []
        self.after = {}
        self.behavior = 'success'

    def write(self, xml):
        root = et.fromstring(xml)
        enabled = win._get(root, 'Settings/Enabled') == 'true'
        self.task = {'xml': xml, 'enabled': enabled, 'state': 3 if enabled else 1,
                     'principal_sid': win._get(root, 'Principals/Principal/UserId'),
                     'logon_sid': win._get(root, 'Triggers/LogonTrigger/UserId'),
                     'next_run': win._get(root, 'Triggers/CalendarTrigger/StartBoundary'),
                     'last_run': '1899-12-30T00:00:00', 'last_result': 0x41303, 'running': 0}

    def __call__(self, op, **args):
        self.calls.append((op, args))
        if op == 'read':
            return {'task': self.task.copy() if self.task is not None else None}
        if op == 'create':
            if self.task is not None:
                raise AssertionError('fixture refused overwrite')
            self.write(args['xml'])
        else:
            assert self.task is not None and self.task['xml'] == args['previous']
            if op == 'update':
                self.write(args['xml'])
            elif op == 'enabled':
                before, after = ('false', 'true') if args['enabled'] else ('true', 'false')
                xml = self.task['xml'].replace('<Enabled>' + before, '<Enabled>' + after)
                self.write(xml)
            elif op == 'remove':
                self.task = None
            elif op == 'run-smoke':
                if not self.task['enabled']:
                    raise win.SchedulerAPIError('disabled', win.DISABLED_HRESULT)
                if self.behavior != 'never-ran':
                    self.task.update(last_run='2030-01-02T07:30:00', last_result=0 if self.behavior != 'bad-exit' else 23)
                    if self.behavior in ('success', 'bad-sid'):
                        _, path, nonce = shlex.split(win._get(et.fromstring(self.task['xml']), 'Actions/Exec/Arguments'))
                        Path(path).write_text(json.dumps({'nonce': nonce, 'session': 1,
                                                         'sid': USER if self.behavior == 'success' else 'wrong'}),
                                              encoding='utf-8')
            else:
                raise AssertionError(op)
        after = self.after.pop(op, None)
        if after:
            after()
        return {'ok': True}

    def mutations(self):
        return [op for op, _ in self.calls if op != 'read']


class ScheduleTests(TestCase):
    def setUp(self):
        self.bridge = BridgeFixture()
        self.scheduler = win.Scheduler(TASK, call=self.bridge)

    def test_only_explicit_create_and_actual_readback_and_pause_survive_new_controller(self):
        self.assertEqual(self.scheduler.status(), {'kind': 'missing'})
        self.assertEqual(self.bridge.mutations(), [])
        enabled = self.scheduler.change('enable', daily_time='08:00', now=NOW)
        self.assertEqual(enabled['kind'], 'enabled')
        self.assertEqual(enabled['next_run'], BOUNDARY)
        self.assertEqual(self.bridge.mutations(), ['create', 'enabled'])
        creation = next(args['xml'] for op, args in self.bridge.calls if op == 'create')
        self.assertIn('<Enabled>false</Enabled>', creation)
        self.assertNotIn('powershell', creation.lower())
        self.assertEqual(self.scheduler.change('pause')['kind'], 'paused')
        reopened = win.Scheduler(TASK, call=self.bridge)  # no Python state carries pause
        self.assertEqual(reopened.status()['kind'], 'paused')
        with self.assertRaisesRegex(ValueError, 'time changed'):
            reopened.change('set_time', daily_time='11:28', expected_time='09:00', now=NOW)
        paused = reopened.change('set_time', daily_time='11:28', expected_time='08:00', now=NOW)
        self.assertEqual((paused['kind'], paused['daily_time'], paused['next_run']), ('paused', '11:28', None))
        with self.assertRaisesRegex(ValueError, 'existing task'):
            reopened.change('enable', daily_time='08:00', now=NOW)
        self.assertEqual(reopened.change('resume')['next_run'], '2030-01-02T11:28:00')
        reopened.remove()
        reopened.remove()
        self.assertEqual(self.bridge.mutations().count('remove'), 1)
        self.assertEqual(reopened.status()['kind'], 'missing')

    def test_foreign_task_is_never_changed_or_removed(self):
        original = TASK.definition(BOUNDARY, True)
        for foreign in (original.replace(TASK.marker, 'Third-party'),
                        original.replace('PaperDrop.exe', 'Wrong.exe'),
                        original.replace(USER, USER + '2'),
                        original.replace('</Actions>', '<Exec><Command>other</Command></Exec></Actions>')):
            with self.subTest(foreign=foreign):
                self.bridge.write(foreign)
                for operation in ('enable', 'pause', 'resume', 'set_time'):
                    with self.assertRaisesRegex(win.ScheduleError, 'not owned'):
                        self.scheduler.change(operation, daily_time='08:00')
                with self.assertRaisesRegex(win.ScheduleError, 'not owned'):
                    self.scheduler.remove()
                self.assertEqual(self.bridge.task['xml'], foreign)
        self.assertEqual(self.bridge.mutations(), [])

    def test_writes_that_lose_the_reply_roll_back_and_verify(self):
        def timeout():
            raise win.SchedulerAPIError('test RPC timeout', uncertain=True)

        self.bridge.after['enabled'] = timeout
        with self.assertRaisesRegex(win.ScheduleError, 'outcome is unknown; previous task state verified'):
            self.scheduler.change('enable', daily_time='08:00', now=NOW)
        self.assertIsNone(self.bridge.task)
        self.bridge.write(TASK.definition(BOUNDARY, False))
        original = self.bridge.task.copy()
        self.bridge.after['update'] = timeout
        with self.assertRaisesRegex(win.ScheduleError, 'previous task state verified'):
            self.scheduler.change('set_time', daily_time='11:00', now=NOW)
        self.assertEqual(original, self.bridge.task)

    def test_failed_staged_validation_never_enables_and_rolls_back(self):
        def change_readback():
            self.bridge.task['xml'] = self.bridge.task['xml'].replace('LeastPrivilege', 'HighestAvailable')

        self.bridge.after['create'] = change_readback
        with self.assertRaisesRegex(win.ScheduleError, 'registered task did not match'):
            self.scheduler.change('enable', daily_time='08:00', now=NOW)
        self.assertEqual(self.bridge.mutations(), ['create', 'remove'])
        self.assertIsNone(self.bridge.task)

    def test_rollback_does_not_delete_foreign_replacement(self):
        foreign = TASK.definition(BOUNDARY, False).replace(TASK.marker, 'Other')
        self.bridge.after['create'] = lambda: self.bridge.write(foreign)
        with self.assertRaisesRegex(win.ScheduleError, 'rollback incomplete:.*not owned'):
            self.scheduler.change('enable', daily_time='08:00', now=NOW)
        self.assertEqual(self.bridge.mutations(), ['create'])
        self.assertEqual(self.bridge.task['xml'], foreign)

    def test_readback_validates_local_time_identity_triggers_and_privilege(self):
        xml = TASK.definition(BOUNDARY, True)
        for old, new in ((BOUNDARY, BOUNDARY + 'Z'), ('<DaysInterval>1', '<DaysInterval>2'),
                         ('InteractiveToken', 'Password'), ('LeastPrivilege', 'HighestAvailable'),
                         ('WakeToRun>false', 'WakeToRun>true'), ('StartWhenAvailable>false', 'StartWhenAvailable>true'),
                         ('</LogonTrigger>', '<Delay>PT1M</Delay></LogonTrigger>'),
                         (USER + '</UserId></LogonTrigger>', USER + '0</UserId></LogonTrigger>'),
                         ('</Triggers>', '<RegistrationTrigger/></Triggers>')):
            with self.subTest(old=old):
                self.assertIn(old, xml)
                self.bridge.write(xml.replace(old, new, 1))
                with self.assertRaises(win.ScheduleError):
                    self.scheduler.status()

    def test_readback_accepts_equivalent_schema_formats_without_changing_local_time(self):
        xml = TASK.definition(BOUNDARY, True).replace(BOUNDARY, BOUNDARY + '.000')
        self.bridge.write(xml.replace('PT30M', 'PT1800S').replace('<WakeToRun>false', '<WakeToRun>0'))
        self.assertEqual(self.scheduler.status()['daily_time'], '08:00')
        self.assertEqual(self.bridge.mutations(), [])

    def test_remove_refuses_an_inflight_production_task(self):
        self.bridge.write(TASK.definition(BOUNDARY, True))
        self.bridge.task.update(state=4, running=1)
        with self.assertRaisesRegex(win.ScheduleError, 'queued or running'):
            self.scheduler.remove()
        self.assertEqual(self.bridge.mutations(), [])

    def test_local_minute_boundaries_dst_fold_and_imminent_midnight(self):
        for offset, fold in ((-4, 0), (-5, 1)):
            first_hour = NOW.replace(hour=1, minute=29, tzinfo=dt.timezone(dt.timedelta(hours=offset)), fold=fold)
            self.assertFalse(win.due(first_hour, '01:30'))
            self.assertTrue(win.due(first_hour.replace(minute=30), '01:30'))
            self.assertEqual(win.first_boundary(first_hour, '02:35'), '2030-01-02T02:35:00')
        self.assertEqual(win.first_boundary(NOW.replace(hour=23, minute=59, second=30), '00:00'),
                         '2030-01-04T00:00:00')
        for bad in (None, '9:15', '24:00', '07:60', '０７:３５', '07:35\n'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                win.first_boundary(NOW, bad)

    def test_path_is_drive_absolute_without_scheduler_expansion_syntax(self):
        self.assertEqual(win.require_path(EXE), EXE)
        for path in ('PaperDrop.exe', r'C:PaperDrop.exe', r'\PaperDrop.exe', r'\\server\share\PaperDrop.exe',
                     r'C:\%EXE%\PaperDrop.exe', r'C:\$(Arg0)\PaperDrop.exe', 'C:/' + 'a' * 261):
            with self.subTest(path=path), self.assertRaises(win.ScheduleError):
                win.require_path(PureWindowsPath(path))

    def test_bridge_encodes_only_fixed_code_and_uses_absolute_executable(self):
        ps = PureWindowsPath('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
        xml = TASK.definition(BOUNDARY, True)
        with mock.patch.object(win, '_powershell', return_value=ps), mock.patch.object(win.subprocess, 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, b'{"ok":true}', b'')
            win._bridge('create', xml=xml, sid=USER)
            args, kwargs = run.call_args
            self.assertEqual(args[0][0], str(ps))
            self.assertEqual(kwargs['executable'], str(ps))
            self.assertFalse(kwargs['shell'])
            self.assertIn('-NonInteractive', args[0])
            self.assertEqual(base64.b64decode(args[0][-1]).decode('utf-16-le'), win._BRIDGE)
            self.assertEqual(json.loads(kwargs['input']), {'xml': xml, 'sid': USER, 'op': 'create'})
            run.side_effect = subprocess.TimeoutExpired('private', 15)
            with self.assertRaisesRegex(win.SchedulerAPIError, 'outcome is unknown'):
                win._bridge('enabled')


class SmokeTests(TestCase):
    def test_reports_only_real_child_receipt_and_exit_and_always_cleans_up(self):
        for behavior in ('success', 'never-ran', 'no-receipt', 'bad-exit', 'bad-sid'):
            with self.subTest(behavior=behavior), tempfile.TemporaryDirectory(prefix='paperdrop smoke 测试 ') as temp:
                bridge = BridgeFixture()
                bridge.behavior = behavior
                scheduler = win.Scheduler
                with mock.patch.object(win, 'bundle_exe', return_value=EXE), \
                        mock.patch.object(win, 'current_sid', return_value=USER), \
                        mock.patch.object(win, 'require_path', side_effect=lambda path: path), \
                        mock.patch.object(win, 'Scheduler', side_effect=lambda task: scheduler(task, call=bridge)), \
                        mock.patch.object(runtime, 'run_wallpaper', side_effect=AssertionError('no wallpaper')), \
                        mock.patch.object(win, 'installed_config', side_effect=AssertionError('no config')):
                    report = dict.fromkeys(('registered', 'executed', 'pause_verified', 'resume_verified', 'removed'), False)
                    if behavior == 'success':
                        win.smoke(report, temp, timeout=0.04)
                        self.assertTrue(all(report.values()))
                    else:
                        with self.assertRaisesRegex(win.ScheduleError, 'execution|child failed|receipt'):
                            win.smoke(report, temp, timeout=0.04)
                        self.assertFalse(report.pop('executed'))
                        self.assertTrue(all(report.values()))
                    self.assertIsNone(bridge.task)
                    self.assertEqual(list(Path(temp).iterdir()), [])
                    self.assertEqual(bridge.mutations(), ['create', 'enabled', 'run-smoke', 'enabled', 'run-smoke', 'remove'])

    def test_child_uses_exclusive_receipt_in_isolation(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(win, 'current_sid', return_value=USER), \
                mock.patch.object(win, 'interactive_session', return_value=7):
            nonce = 'a' * 32
            isolation = Path(temp) / ('PaperDrop-Smoke-' + nonce)
            isolation.mkdir()
            receipt = isolation / 'child.json'
            self.assertEqual(win.smoke_child(receipt, 'b' * 32), 2)
            self.assertFalse(receipt.exists())
            self.assertEqual(win.smoke_child(receipt, nonce), 0)
            self.assertEqual(json.loads(receipt.read_text(encoding='utf-8')), {'session': 7, 'nonce': nonce, 'sid': USER})
            with self.assertRaises(FileExistsError):
                win.smoke_child(receipt, nonce)


class ScheduledRunTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home / 'config.json'
        self.enterContext(mock.patch.object(win, 'local_app_dir', return_value=self.home))
        self.enterContext(mock.patch.object(win, 'installed_config', return_value=self.file))
        self.session = self.enterContext(mock.patch.object(win, 'interactive_session', return_value=1))
        self.bridge = BridgeFixture()
        self.controller = win.Scheduler(TASK, call=self.bridge)
        self.enterContext(mock.patch.object(win, 'production_scheduler', return_value=self.controller))

    def test_before_local_time_or_paused_or_missing_never_loads_source(self):
        with mock.patch.object(runtime, 'run_wallpaper', side_effect=AssertionError('no update')) as run:
            self.assertEqual(runtime.scheduled_run(now=NOW), 0)
            self.bridge.write(TASK.definition(BOUNDARY, True))
            self.assertEqual(runtime.scheduled_run(now=NOW), 0)
            self.assertIn('Before today', runtime.last_diagnostic()['detail'])
            self.controller.change('pause')
            self.assertEqual(runtime.scheduled_run(now=NOW.replace(hour=10)), 0)
            run.assert_not_called()

    def test_due_repeat_reuses_pipeline_and_keeps_lock_and_verification(self):
        image = make_image()
        fetcher = FakeFetcher({SOURCE: manifest_for(image), IMAGE: image})
        display = FakePlatform()
        self.file.write_text(json.dumps({'source': {'url': SOURCE}, 'cache_dir': str(self.home / 'cache'),
                                         'state_file': str(self.home / 'state.json'),
                                         'log': {'path': str(self.home / 'paperdrop.log')}}), encoding='utf-8')
        self.bridge.write(TASK.definition(BOUNDARY, True))
        stamp = NOW.replace(hour=8, minute=0)
        with mock.patch('paperdrop.fetch.Fetcher.from_config', return_value=fetcher), \
                mock.patch('paperdrop.platforms.detect_platform', return_value=display):
            with FileLock(self.home / 'paperdrop.lock'):
                self.assertEqual(runtime.scheduled_run(now=stamp), 0)
                self.assertIn('update lock', runtime.last_diagnostic()['detail'])
                self.assertEqual(fetcher.requests, [])
            self.assertEqual(runtime.scheduled_run(now=stamp), 0)
            self.assertEqual(runtime.last_diagnostic()['outcome'], 'updated')
            self.assertEqual(runtime.scheduled_run(now=stamp), 0)
            self.assertEqual(runtime.last_diagnostic()['outcome'], 'unchanged')
        self.assertEqual(fetcher.requests, [('GET', SOURCE), ('GET', IMAGE)])
        self.assertEqual(display.apply_calls, 1)

    def test_windowless_preflight_failure_leaves_diagnostic_and_no_update(self):
        self.session.side_effect = win.ScheduleError('not an interactive session')
        with mock.patch.object(runtime, 'run_wallpaper', side_effect=AssertionError('no wallpaper')) as run, \
                mock.patch.object(runtime.sys, 'stderr', None):
            self.assertEqual(runtime.scheduled_run(now=NOW), 1)
            self.assertIn('not an interactive session', runtime.last_diagnostic()['detail'])
            run.assert_not_called()

    def test_remover_does_not_read_or_remove_config(self):
        self.file.write_bytes(b'not even valid JSON')
        self.bridge.write(TASK.definition(BOUNDARY, False))
        with mock.patch.object(runtime, 'load_config', side_effect=AssertionError('no config load')):
            self.assertEqual(runtime.remove_schedule(), 0)
            self.assertEqual(runtime.remove_schedule(), 0)
            self.bridge.write(TASK.definition(BOUNDARY, True).replace(TASK.marker, 'foreign'))
            self.assertEqual(runtime.remove_schedule(), 1)
        self.assertIsNotNone(self.bridge.task)
        self.assertEqual(self.file.read_bytes(), b'not even valid JSON')
        self.assertIn('not owned', (self.home / 'schedule-remove-last.json').read_text(encoding='utf-8'))


class WindowsScheduleHTTPTests(TestCase):
    def test_only_confirmed_schedule_route_mutates_and_preview_upgrade_stays_opted_out(self):
        with contextlib.ExitStack() as stack:
            home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            file = home / 'config.json'
            file.write_text(json.dumps({'source': {'url': SOURCE}, 'schedule': {'daily_time': '08:05'}}), encoding='utf-8')
            bridge = BridgeFixture()
            stack.enter_context(mock.patch.dict(os.environ, {'HOME': str(home), 'PAPERDROP_HOME': str(home)}))
            stack.enter_context(mock.patch.object(win, 'installed_config', return_value=file))
            stack.enter_context(mock.patch.object(win, 'local_app_dir', return_value=home))
            stack.enter_context(mock.patch.object(win, 'production_scheduler',
                                                 side_effect=lambda: win.Scheduler(TASK, call=bridge)))
            stack.enter_context(mock.patch.object(ui, 'classify_source', side_effect=lambda url, _:
                                                 {'kind': 'manifest', 'url': url, 'rows': [], 'error': None}))
            never = stack.enter_context(mock.patch.object(runtime, 'run_wallpaper', side_effect=AssertionError('no wallpaper')))
            server, url = ui.make_server(file, 0, windows_schedule=True)
            target = urlsplit(url)
            worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
            worker.start()
            stack.callback(server.server_close)
            stack.callback(worker.join, 3)
            stack.callback(server.shutdown)

            def request(path, body=None, *, token=True, origin=None):
                connection = http.client.HTTPConnection(target.hostname, target.port, timeout=3)
                try:
                    headers = {'Content-Type': 'application/json'}
                    if origin:
                        headers['Origin'] = origin
                    connection.request('GET' if body is None else 'POST', path + ('?' + target.query if token else ''),
                                       json.dumps(body) if body is not None else None, headers)
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    connection.close()

            status = request('/api/status')[1]
            self.assertEqual(status['windows_task']['kind'], 'missing')
            self.assertEqual(status['schedule'], {'daily_time': '08:05'})
            self.assertFalse(status['onboarding'])
            enable = {'action': 'enable', 'daily_time': '09:00', 'confirm': True, 'source_url': SOURCE}
            self.assertEqual(request('/api/schedule', enable, token=False)[0], 403)
            self.assertEqual(request('/api/schedule', enable, origin='http://127.0.0.1:1')[0], 403)
            self.assertEqual(request('/api/schedule', dict(enable, confirm=False))[0], 400)
            self.assertEqual(request('/api/schedule', dict(enable, source_url=IMAGE))[0], 400)
            self.assertEqual(request('/api/schedule', dict(enable, action='resume'))[0], 500)
            self.assertEqual(request('/api/apply', {'source_url': SOURCE, **enable})[0], 200)
            self.assertEqual(bridge.mutations(), [])
            self.assertEqual(request('/api/schedule', enable)[1]['task']['kind'], 'enabled')
            self.assertEqual(request('/api/schedule', {'action': 'pause', 'confirm': True})[1]['task']['kind'], 'paused')
            self.assertEqual(request('/api/apply', {'source_url': IMAGE, 'daily_time': '12:00', 'confirm': True})[0], 200)
            task = request('/api/status')[1]['windows_task']
            self.assertEqual((task['kind'], task['daily_time']), ('paused', '09:00'))
            edit = {'action': 'set_time', 'confirm': True, 'daily_time': '10:30', 'expected_time': '09:00'}
            self.assertEqual(request('/api/schedule', edit)[1]['task']['kind'], 'paused')
            self.assertEqual(request('/api/status')[1]['schedule'], {'daily_time': '10:30'})
            self.assertEqual(json.loads(file.read_text(encoding='utf-8'))['schedule']['daily_time'], '08:05')
            self.assertEqual(request('/api/schedule', dict(enable, action='resume', source_url=IMAGE))[1]['task']['kind'], 'enabled')
            never.assert_not_called()