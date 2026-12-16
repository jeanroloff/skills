"""Verificações estáticas do helper. Rodam uma vez, sem depender do shell do caso."""
import shutil
import subprocess
import unittest

import harness


class StaticChecks(unittest.TestCase):
    def check(self, *command):
        process = subprocess.run([*command, str(harness.HELPER)], capture_output=True, text=True)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)

    def test_bash_syntax(self):
        self.check('/bin/bash', '-n')

    def test_zsh_syntax(self):
        self.check('/bin/zsh', '-n')

    def test_shellcheck(self):
        tool = shutil.which('shellcheck') or shutil.which('shellcheck', path='/opt/homebrew/bin:/usr/local/bin')
        if not tool:
            self.skipTest('ShellCheck não instalado')
        self.check(tool)
