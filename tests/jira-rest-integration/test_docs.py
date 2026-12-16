"""A documentação confere com o helper, e os exemplos dela funcionam."""
import json
import re
import shutil
import subprocess
import unittest

import harness
from docs import GUIDES, NEW_ISSUE, REFERENCES, SITE, Tenant, fences


class Examples(harness.Case):
    """Cada bloco bash das referências roda sozinho, em um shell novo e contra um Jira fictício novo."""

    def setUp(self):
        super().setUp()
        self.jira = Tenant(self)
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))

    def run_example(self, text):
        text = text.replace('<skill-dir>/references/jira-rest-integration.sh', str(harness.HELPER))
        return self.run_shell('set -euo pipefail\njira_init\n' + text.replace(SITE, self.url))

    def test_every_example_runs(self):
        for path in sorted(REFERENCES.glob('*.md')):
            for fence in fences(path, 'bash'):
                with self.subTest(str(fence)):
                    self.jira = Tenant(self)
                    self.assertOk(self.run_example(fence.text))


class Text(unittest.TestCase):
    def test_example_syntax(self):
        for path in GUIDES:
            for fence in fences(path, 'bash'):
                for shell in ('/bin/bash', '/bin/zsh'):
                    done = subprocess.run([shell, '-n'], input=fence.text.encode(), capture_output=True)
                    self.assertEqual((done.returncode, done.stderr), (0, b''), f'{shell} {fence}')

    def test_data_examples_are_valid(self):
        ruby = shutil.which('ruby')
        for path in GUIDES:
            for fence in fences(path, 'json'):
                with self.subTest(str(fence)):
                    json.loads(fence.text)
            for fence in fences(path, 'yaml') if ruby else []:
                done = subprocess.run([ruby, '-ryaml', '-e', 'YAML.safe_load(STDIN.read)'], input=fence.text.encode(),
                                      capture_output=True)
                self.assertEqual(done.returncode, 0, f'{fence}: {done.stderr.decode()}')

    def test_links_lead_to_files(self):
        for path in GUIDES:
            for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
                if not target.startswith('https://'):
                    self.assertTrue((path.parent / target.split('#')[0]).is_file(), f'{path.name}: {target}')
