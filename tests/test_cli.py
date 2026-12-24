"""CLI behaviour, driven through a real fetch against a local loopback server."""
from __future__ import annotations

import http.server
import io
import json
import pathlib
import tempfile
import threading
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

import support

from paperdrop.cli import main
from paperdrop.util import sha256_hex

IMAGE = support.make_image((800, 450))


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.startswith('/desk.json'):
            manifest = {'date': '2030-01-02', 'published_at': '2030-01-02T04:30:00+08:00',
                        'timezone': 'Asia/Shanghai', 'photo_id': 'abcdefghijk',
                        'image_url': self.server.base + '/desk.jpg',
                        'sha256': sha256_hex(IMAGE), 'width': 800, 'height': 450,
                        'size_bytes': len(IMAGE)}
            return self._send(200, json.dumps(manifest).encode(), 'application/json')
        if self.path.startswith('/desk.jpg'):
            return self._send(200, IMAGE, 'image/jpeg')
        if self.path.startswith('/repo'):
            return self._send(200, b'<html>a repository page</html>', 'text/html')
        return self._send(404, b'', 'text/plain')


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.base = 'http://127.0.0.1:%d' % cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = pathlib.Path(self.directory.name)
        self.config_path = self.root / 'config.json'
        self.platform = support.FakePlatform()
        self.patcher = patch('paperdrop.cli.detect_platform', return_value=self.platform)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def write_config(self, url=None, mode='manifest', **extra):
        payload = {
            'source': {'mode': mode, 'url': url or self.server.base + '/desk.json',
                       'image_mode_acknowledged': mode == 'image'},
            'cache_dir': str(self.root / 'cache'),
            'state_file': str(self.root / 'state' / 'state.json'),
            'log': {'path': str(self.root / 'state' / 'paperdrop.log')},
            'http': {'allow_http': True, 'retries': 1},
        }
        payload.update(extra)
        self.config_path.write_text(json.dumps(payload), encoding='utf-8')
        return payload

    def invoke(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['--config', str(self.config_path), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_watch_hands_off_exact_lock_after_offline_apply_releases_it(self):
        from paperdrop.lock import FileLock
        from paperdrop.paths import Paths
        from paperdrop.config import validate
        from paperdrop.state import State
        self.write_config(schedule={'screen_poll_seconds': 0})   # polling has its own test
        code, _, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        config = validate(json.loads(self.config_path.read_text()))
        paths = Paths.from_config(config, self.config_path)
        calls = []
        def watch(path, lock_file=None):
            self.assertEqual(lock_file, paths.lock_file)
            with FileLock(lock_file):  # no nested lock/deadlock at resident handoff
                calls.append(path)
            return 0
        self.platform.supports_screen_watch = True
        self.platform.watch = watch
        code, _, _ = self.invoke('watch')
        self.assertEqual(code, 0)
        # The resident helper is handed the cache directory: it re-reads the role
        # index itself, so the offline apply above is best-effort, not a handoff.
        self.assertEqual(calls, [str(paths.cache_dir)])
        self.assertTrue(State(paths.state_file).load().last_success['cache_path'])

    def test_watch_starts_even_when_an_updater_holds_the_lock(self):
        """Both agents start at login: a busy lock must not kill the watcher.

        Exiting here makes launchd record a failure and relaunch on a ten-second
        throttle, so screen-change and wake protection is off during the gap — and
        the helper applies the active image inside the same lock on its first event
        anyway, so the initial Python-side apply is not needed for the handoff.
        """
        from paperdrop.lock import FileLock
        from paperdrop.paths import Paths
        from paperdrop.config import validate
        self.write_config()
        code, _, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        config = validate(json.loads(self.config_path.read_text()))
        paths = Paths.from_config(config, self.config_path)
        seen = []
        self.platform.supports_screen_watch = True
        self.platform.watch = lambda cache_dir, lock_file=None: (seen.append(cache_dir), 0)[1]
        self.write_config(schedule={'screen_poll_seconds': 0})   # polling has its own test
        holder = FileLock(paths.lock_file)
        holder.acquire()                       # an updater is mid-run
        try:
            code, out, err = self.invoke('watch')
        finally:
            holder.release()
        self.assertEqual(code, 0, err)
        self.assertEqual(seen, [str(paths.cache_dir)])

    def test_the_native_watcher_runs_beside_the_poll_and_sets_the_exit_code(self):
        """macOS never delivered the screen-change notification: the poll is the net.

        The helper keeps running for the events it does receive — in the main thread,
        so launchd still sees its exit code — while the poll runs beside it.
        """
        from paperdrop.paths import Paths
        from paperdrop.config import validate
        self.write_config()
        code, _, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        config = validate(json.loads(self.config_path.read_text()))
        paths = Paths.from_config(config, self.config_path)
        native = []

        def watch(cache_dir, lock_file=None):
            native.append((cache_dir, threading.current_thread() is threading.main_thread()))
            return 3

        self.platform.supports_screen_watch = True
        self.platform.watch = watch
        polled = threading.Event()
        polls = []

        def poll(config_arg, paths_arg, platform_arg, **kwargs):
            polls.append((kwargs.get('interval'), platform_arg is self.platform,
                          threading.current_thread() is threading.main_thread()))
            polled.set()
            return 0

        with patch('paperdrop.cli.screen_poll_loop', side_effect=poll):
            code, _, err = self.invoke('watch')
        self.assertEqual(code, 3, "launchd must see the native watcher's exit code")
        self.assertTrue(polled.wait(5), 'the poll must run beside the native watcher')
        self.assertEqual(native, [(str(paths.cache_dir), True)],
                         'the native watcher owns the main thread')
        self.assertEqual(polls, [(30, True, False)], 'the poll runs beside it')

    def test_screen_polling_can_be_turned_off(self):
        """schedule.screen_poll_seconds = 0 leaves the native events alone."""
        from paperdrop.pipeline import apply_cached
        from paperdrop.paths import Paths
        from paperdrop.config import validate
        self.write_config(schedule={'screen_poll_seconds': 0})
        code, _, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        config = validate(json.loads(self.config_path.read_text()))
        paths = Paths.from_config(config, self.config_path)
        native = []
        self.platform.supports_screen_watch = True
        self.platform.watch = lambda cache_dir, lock_file=None: (native.append(cache_dir), 0)[1]
        with patch('paperdrop.cli.screen_poll_loop',
                   side_effect=AssertionError('polling is off')), \
                patch('paperdrop.cli.apply_cached', wraps=apply_cached) as applied:
            code, _, err = self.invoke('watch')
        self.assertEqual(code, 0, err)
        self.assertEqual(native, [str(paths.cache_dir)])
        self.assertEqual(applied.call_count, 1, 'the initial offline apply still happens')

    def test_print_example_config_needs_no_config_file(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(['--print-example-config'])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload['source']['mode'], 'manifest')
        self.assertIn('_comment', payload)

    def test_missing_config_exits_two_with_a_pointer(self):
        missing = self.root / 'nope.json'
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(['--config', str(missing), 'run'])
        self.assertEqual(code, 2)
        self.assertIn('nope.json', err.getvalue())

    def test_run_then_repeat(self):
        self.write_config()
        code, out, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        first = json.loads(out)
        self.assertEqual(first['outcome'], 'updated')
        self.assertTrue(first['downloaded'])
        self.assertEqual(pathlib.Path(first['cache_path']).read_bytes(), IMAGE)
        self.assertEqual(len(self.platform.applied), 1)

        code, out, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['outcome'], 'unchanged')
        self.assertEqual(len(self.platform.applied), 1, 'must not re-apply the same day')

    def test_update_forces_a_new_run(self):
        self.write_config()
        self.invoke('run')
        code, out, _ = self.invoke('update', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['outcome'], 'updated')

    def test_status_shows_that_a_scheduled_run_checked_and_did_nothing(self):
        # This is what answers "did my timer fire?" on a day when the wallpaper was
        # already correct — otherwise the run leaves no trace anywhere.
        self.write_config()
        self.invoke('run')
        self.invoke('run')                      # the same-day no-op
        code, out, _ = self.invoke('status')
        self.assertEqual(code, 0)
        self.assertIn('last ok:', out)
        self.assertIn('last check:', out)
        self.assertIn('already up to date', out)

        code, out, _ = self.invoke('status', '--json')
        payload = json.loads(out)
        self.assertEqual(payload['last_attempt']['outcome'], 'unchanged')
        self.assertTrue(payload['last_attempt']['ok'])

    def test_update_in_image_mode_exits_zero_and_flags_the_weak_guarantee(self):
        self.write_config(url=self.server.base + '/desk.jpg', mode='image')
        code, out, _ = self.invoke('run', '--json')
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['outcome'], 'updated')
        self.assertTrue(any('no consistency guarantee' in w for w in payload['warnings']))

    def test_a_repository_page_is_refused_with_advice(self):
        self.write_config(url=self.server.base + '/repo')
        code, out, err = self.invoke('run')
        self.assertEqual(code, 1)
        self.assertIn('manifest', out + err)

    def test_status_reports_source_cache_and_verification_level(self):
        self.write_config()
        self.invoke('run')
        code, out, _ = self.invoke('status', '--json')
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['manifest_consistency'], 'sha256 verified')
        self.assertTrue(pathlib.Path(payload['current_image']).name == 'image-' + sha256_hex(IMAGE) + '.jpg')
        self.assertEqual(payload['source']['mode'], 'manifest')

    def test_status_in_image_mode_says_the_guarantee_is_weak(self):
        self.write_config(url=self.server.base + '/desk.jpg', mode='image')
        code, out, _ = self.invoke('status', '--json')
        self.assertEqual(code, 0)
        self.assertIn('NONE', json.loads(out)['manifest_consistency'])

    def test_commands_keep_the_log_budget_in_place(self):
        # Whatever the command, the files the OS writes for us stay capped.
        self.write_config()
        self.invoke('status')
        self.assertGreaterEqual(self.platform.log_cap_calls, 1)
        self.assertEqual(self.platform.log_cap_limit, 1048576,
                         'the shipped cap is 1 MB per file')

    def test_install_and_uninstall_report_and_keep_the_cache(self):
        self.write_config()
        self.invoke('run')
        with patch.object(type(self.platform), 'install', create=True,
                          return_value=['/tmp/fake/unit']):
            code, out, _ = self.invoke('install', '--json')
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)['installed'], ['/tmp/fake/unit'])
        with patch.object(type(self.platform), 'uninstall', create=True,
                          return_value=['/tmp/fake/unit']):
            code, out, _ = self.invoke('uninstall', '--json')
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)['purged'], [])
        self.assertTrue((self.root / 'cache' / ('image-' + sha256_hex(IMAGE) + '.jpg')).exists(),
                        'uninstall must keep the cached wallpaper by default')

    def test_uninstall_purge_deletes_the_cache(self):
        self.write_config()
        self.invoke('run')
        with patch.object(type(self.platform), 'uninstall', create=True, return_value=[]):
            code, out, _ = self.invoke('uninstall', '--purge', '--json')
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)['purged'])
        self.assertFalse((self.root / 'cache' / ('image-' + sha256_hex(IMAGE) + '.jpg')).exists())

    def test_doctor_reports_a_valid_config_as_ok_not_as_the_path(self):
        """The detail column is the path on success and the message on failure.

        `_load` returns (config, path), and doctor used to read that second element
        as an error object: a perfectly good config file was reported FAIL and
        doctor always exited 1, silently breaking any chain that joined it with
        `&&` (the documented upgrade path did exactly that).
        """
        self.write_config()
        code, out, _ = self.invoke('doctor', '--json')
        rows = {row['check']: row for row in json.loads(out)}
        self.assertTrue(rows['configuration']['ok'], rows['configuration'])
        self.assertIn('config.json', rows['configuration']['detail'])

        broken = self.root / 'broken-config.json'
        broken.write_text('{"source": {"url": "https://example.test/d.json"}, "nope": 1}')
        out = io.StringIO()
        with redirect_stdout(out):
            # `--config` is a global option: it must precede the verb.
            main(['--config', str(broken), 'doctor', '--json'])
        rows = {row['check']: row for row in json.loads(out.getvalue())}
        self.assertFalse(rows['configuration']['ok'])
        self.assertIn('Unknown configuration key', rows['configuration']['detail'])

    def test_doctor_runs_and_reports_each_check(self):
        self.write_config()
        code, out, _ = self.invoke('doctor', '--json')
        rows = json.loads(out)
        names = [row['check'] for row in rows]
        self.assertIn('Pillow (image verification)', names)
        self.assertIn('cache directory writable', names)
        self.assertTrue(all(row['ok'] for row in rows if row['check'] == 'cache directory writable'))

    def test_old_pillow_blocks_operations_but_doctor_explains_why(self):
        from unittest.mock import patch
        from paperdrop.cli import main
        errors = io.StringIO()
        with patch('paperdrop.cli.installed_pillow_version', return_value='12.3.0'), \
             redirect_stderr(errors):
            code = main(['update'])
        self.assertEqual(code, 1)
        self.assertIn('Pillow 13.0.0 or newer', errors.getvalue())
        self.assertFalse(self.config_path.exists())
        output = io.StringIO()
        with patch('paperdrop.cli.installed_pillow_version', return_value='12.3.0'), \
             redirect_stdout(output):
            code = main(['doctor', '--json'])
        rows = {row['check']: row for row in json.loads(output.getvalue())}
        self.assertEqual(code, 1)
        self.assertFalse(rows['Pillow (image verification)']['ok'])

    def test_status_remains_available_on_an_old_pillow_installation(self):
        from unittest.mock import patch
        from paperdrop.cli import main
        errors = io.StringIO()
        with patch('paperdrop.cli.installed_pillow_version', return_value='12.3.0'), \
             redirect_stderr(errors):
            code = main(['status'])
        self.assertEqual(code, 2)
        self.assertIn('No configuration file', errors.getvalue())
        self.assertNotIn('requires Pillow', errors.getvalue())

    def test_help_is_shown_when_no_command_is_given(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main([])
        self.assertEqual(code, 0)
        self.assertIn('run', out.getvalue())


if __name__ == '__main__':
    unittest.main(verbosity=2)
