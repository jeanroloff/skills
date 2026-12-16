"""A documentação confere com o helper, e os exemplos dela funcionam."""
import json
import re
import shutil
import subprocess
import unittest

import harness
from docs import GUIDES, NEW_ISSUE, REFERENCES, SITE, Tenant, fences, functions, writers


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


class Authorization(unittest.TestCase):
    """A classificação do guia é a do código."""

    def test_every_function_is_classified_as_the_code_behaves(self):
        text = (REFERENCES / 'authorization.md').read_text(encoding='utf-8')
        sections = dict(re.findall(r'(?ms)^### (.+?)\n(.*?)(?=^##|\Z)', text))
        names = {title: re.findall(r'(?<![`\w])`(jira_\w+)`', sections[title].split('\n\n`jira_search`')[0])
                 for title in ('Sem acesso ao Jira', 'Leituras', 'Escritas')}
        listed = sum(names.values(), ['jira_curl'])
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(set(listed), {n for n in functions() if not n.startswith('_')})
        self.assertEqual(set(names['Escritas']), writers())
        for name in names['Sem acesso ao Jira']:
            self.assertNotRegex(functions()[name], r'_jira_request|jira_curl')


class Plans(harness.Case):
    def test_plan_never_writes(self):
        text = (REFERENCES / 'authorization.md').read_text(encoding='utf-8')
        listed = set(re.findall(r'`(jira_\w+)`', re.search(r'`--plan` existe em .*', text).group().split('. Nas')[0]))
        self.assertEqual(listed, {n for n, body in functions().items() if not n.startswith('_') and '--plan) ' in body}
                         | {n for n, body in functions().items() if '_jira_move_flow ' in body and not n.startswith('_')})
        Tenant(self)
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))
        for call in ('jira_advance_issue PROJ-123 --plan --assign me --to "Code Review" --comment texto',
                     'jira_create_issue_file --plan nova-issue.json', 'jira_create_and_place --plan nova-issue.json --board 7',
                     'jira_move_to_board --plan 7 PROJ-123', 'jira_move_to_backlog --plan 7 PROJ-130'):
            result = self.run_shell(f'set -euo pipefail; {call}')
            self.assertOk(result)
            self.assertEqual((result.json['outcome'], self.writes), ('planned', []))
