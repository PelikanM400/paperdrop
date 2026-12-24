"""Security floors for the interpreter and image decoder."""
import unittest

import support  # noqa: F401

from paperdrop.compatibility import pillow_version_tuple, runtime_issue


class CompatibilityTests(unittest.TestCase):
    def test_installed_version_matches_the_pil_module_used_for_decoding(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from paperdrop.compatibility import installed_pillow_version
        with patch.dict(sys.modules, {'PIL': SimpleNamespace(__version__='12.3.0')}):
            self.assertEqual(installed_pillow_version(), '12.3.0')
        with patch.dict(sys.modules, {'PIL': None}):
            self.assertIsNone(installed_pillow_version())

    def test_doctor_can_run_when_pillow_is_missing(self):
        import os
        import pathlib
        import subprocess
        import sys
        code = '''
import io, json, sys
from contextlib import redirect_stdout
sys.modules['PIL'] = None
from paperdrop.cli import main
output = io.StringIO()
with redirect_stdout(output):
    result = main(['doctor', '--json'])
rows = {row['check']: row for row in json.loads(output.getvalue())}
assert result == 1
assert rows['Pillow (image verification)']['ok'] is False
'''
        # No installed Pillow import is possible; verify.py must not import it
        # eagerly before the doctor command can run.
        root = pathlib.Path(__file__).resolve().parents[1]
        env = dict(os.environ, PYTHONPATH=str(root / 'src'))
        result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                                env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_supported_runtime_is_accepted(self):
        self.assertIsNone(runtime_issue((3, 11, 0), '13.0.0'))
        self.assertIsNone(runtime_issue((3, 14, 1), '13.1.2'))

    def test_old_python_is_rejected_before_pillow_is_considered(self):
        issue = runtime_issue((3, 10, 99), '13.0.0')
        self.assertIn('Python 3.11 or newer', issue)
        self.assertIn('3.10', issue)
        self.assertIn('configuration and schedule are unchanged', issue)

    def test_old_missing_or_unparseable_pillow_is_rejected(self):
        for version in ('12.3.0', 'not-a-version', None):
            with self.subTest(version=version):
                issue = runtime_issue((3, 14, 0), version)
                self.assertIn('Pillow 13.0.0 or newer', issue)
                self.assertIn('configuration and schedule are unchanged', issue)

    def test_version_parser_accepts_only_final_numeric_releases(self):
        self.assertEqual(pillow_version_tuple('13.0.0'), (13, 0, 0))
        for version in ('13.0.0rc1', '13.0.0-rc1', '13.0.0.dev1',
                        '13.0.0+vendor', 'v13.0.0', ''):
            with self.subTest(version=version):
                self.assertIsNone(pillow_version_tuple(version))
                issue = runtime_issue((3, 14, 0), version)
                self.assertIsNotNone(issue)
                self.assertIn('Pillow 13.0.0 or newer', issue or '')


if __name__ == '__main__':
    unittest.main()