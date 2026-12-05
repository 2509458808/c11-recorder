import json
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import runpy
from unittest.mock import patch

from server.accounts import create_record, verify_password


class CarPanelTests(unittest.TestCase):
    def test_account_list_shows_names_and_waits_before_returning_to_menu(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            record = create_record('Password123')
            path.write_text(json.dumps({'car2': record, 'car1': record}), encoding='utf-8')
            result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', str(path)],
                                    input='2\n\n0\n', capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONUTF8': '1'}, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('车辆账户名列表（共 2 个）', result.stdout)
            self.assertIn('1. car1\n2. car2', result.stdout)
            self.assertIn('按回车返回菜单', result.stdout)
            self.assertNotIn(str(path), result.stdout)
            self.assertNotIn(record['hash'], result.stdout)
            result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', str(path), 'list'],
                                    capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONUTF8': '1'}, timeout=10)
            self.assertEqual(result.stdout, 'car1\ncar2\n')

    def test_menu_create_list_change_cancel_delete_and_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            commands = '\n'.join(['9', '1', 'car1', 'Password123', 'Password123',
                                   '1', 'car1', '2', '', '3', 'car1', ' New password ', ' New password ',
                                   '4', 'car1', 'cancel', '0', ''])
            result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', str(path)],
                                    input=commands, capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONUTF8': '1'}, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('车辆管理面板', result.stdout)
            self.assertIn('car1', result.stdout)
            self.assertNotIn('Password123', result.stdout + result.stderr)
            self.assertNotIn(' New password ', result.stdout + result.stderr)
            self.assertTrue(verify_password(' New password ', json.loads(path.read_text())['car1']))
            result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', str(path), 'panel'],
                                    input='4\ncar1\ncar1\n0\n', capture_output=True, text=True,
                                    encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'}, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(path.read_text()), {})

    def test_eof_exits_without_creating_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', str(path)],
                                    input='', capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONUTF8': '1'}, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(path.exists())

    def test_invalid_account_and_mismatched_password_return_to_menu(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', str(path)],
                                    input='1\n../bad\n1\ncar1\nPassword123\nDifferent123\n2\n\n0\n',
                                    capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONUTF8': '1'}, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('暂无车辆账户', result.stdout)
            self.assertNotIn('Password123', result.stdout + result.stderr)
            self.assertFalse(path.exists())

    def test_service_choices_use_configured_backend_without_shell(self):
        for backend in ('systemd', 'docker-http', 'docker-https'):
            with self.subTest(backend=backend), patch.object(sys, 'argv', ['accounts', '--backend', backend]), \
                    patch('builtins.input', side_effect=['5', '6', '0']), \
                    patch('subprocess.run') as run, contextlib.redirect_stdout(io.StringIO()):
                run.return_value.returncode = 0
                runpy.run_module('server.accounts', run_name='__main__')
                self.assertEqual(run.call_count, 2)
                status, restart = [call.args[0] for call in run.call_args_list]
                if backend == 'systemd':
                    self.assertEqual(status, ['systemctl', 'status', 'c11-recorder', '--no-pager', '--full'])
                    self.assertEqual(restart, ['systemctl', 'restart', 'c11-recorder'])
                else:
                    self.assertEqual(status[:2], ['docker', 'compose'])
                    self.assertEqual(status[-2:], ['ps', 'recorder'])
                    self.assertEqual(restart[-2:], ['restart', 'recorder'])
                    self.assertIn('compose.http.yaml' if backend == 'docker-http' else 'compose.yaml', status[5])
