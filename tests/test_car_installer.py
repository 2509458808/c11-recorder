"""Run installer in an isolated prefix with fake id/python, never /usr/local."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class CarInstallerTests(unittest.TestCase):
    def test_wrapper_paths_and_unrelated_command_preservation(self):
        bash = 'C:/Program Files/Git/bin/bash.exe' if os.name == 'nt' else shutil.which('bash')
        if not bash or not Path(bash).exists():
            self.skipTest('Bash unavailable')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'project with spaces'
            (root / 'server').mkdir(parents=True)
            (root / 'server/accounts.py').write_text('# fixture', encoding='utf-8')
            prefix, fakebin = Path(directory)/'prefix', Path(directory)/'fakebin'
            prefix.mkdir()
            fakebin.mkdir()
            target = prefix / 'car'
            original = Path('server/install-car.sh').read_text(encoding='utf-8')
            posix_prefix = prefix.as_posix()
            if os.name == 'nt':
                posix_prefix = '/' + posix_prefix[0].lower() + posix_prefix[2:]
            script = root / 'server/install-car.sh'
            script.write_text(original.replace('target=/usr/local/bin/car', f'target="{posix_prefix}/car"')
                              .replace('install -d -m 755 /usr/local/bin', f'install -d -m 755 "{posix_prefix}"'), encoding='utf-8', newline='\n')
            (fakebin/'id').write_text('#!/usr/bin/env bash\necho 0\n', encoding='ascii', newline='\n')
            (fakebin/'python3').write_text('#!/usr/bin/env bash\npwd\nprintf "%s\\n" "$@"\n', encoding='ascii', newline='\n')
            for p in fakebin.iterdir():
                p.chmod(0o755)
            posix_bin = fakebin.as_posix()
            if os.name == 'nt':
                posix_bin = '/' + posix_bin[0].lower() + posix_bin[2:]
            env = {**os.environ, 'PYTHONUTF8': '1'}
            result = subprocess.run([bash, '-c', 'export PATH="$1:$PATH"; bash "$2" docker-http', '--',
                                     posix_bin, script.as_posix()], capture_output=True, text=True, encoding='utf-8', env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(target.exists())
            result = subprocess.run([bash, '-c', 'export PATH="$1:$PATH"; bash "$2" list', '--',
                                     posix_bin, target.as_posix()], cwd=directory,
                                    capture_output=True, text=True, encoding='utf-8', env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('project with spaces', result.stdout)
            self.assertIn('-m\nserver.accounts\n--backend\ndocker-http\nlist', result.stdout)
            target.write_text('unrelated command\n', encoding='ascii')
            result = subprocess.run([bash, '-c', 'export PATH="$1:$PATH"; bash "$2"', '--',
                                     posix_bin, script.as_posix()], capture_output=True, text=True, encoding='utf-8', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(target.read_text(), 'unrelated command\n')
