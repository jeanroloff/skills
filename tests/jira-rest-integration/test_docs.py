"""A documentação confere com o helper, e os exemplos dela funcionam."""
import json
import re
import shutil
import subprocess
import unittest

import harness
from docs import (GUIDE, GUIDES, NEW_ISSUE, REFERENCES, SITE, Tenant, cited, fences, functions,
                  writers)


class Examples(harness.Case):
    """Cada bloco bash dos guias roda sozinho, em um shell novo e contra um Jira fictício novo."""

    def setUp(self):
        super().setUp()
        self.jira = Tenant(self)
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))

    def run_example(self, text):
        text = text.replace('<skill-dir>/references/jira-rest-integration.sh', str(harness.HELPER))
        return self.run_shell('set -euo pipefail\njira_init\n' + text.replace(SITE, self.url))

    def test_every_example_runs(self):
        for path in GUIDES:
            for fence in fences(path, 'bash'):
                with self.subTest(str(fence)):
                    self.jira = Tenant(self)
                    self.assertOk(self.run_example(fence.text))

    # Requisições de escrita que cada exemplo do guia principal precisa fazer, na ordem.
    ISSUE, BOARD = '/rest/api/3/issue', '/rest/agile/1.0'
    MAIN = {
        'jira_search ': [],
        'jira_create_and_place ': [('POST', ISSUE), ('POST', f'{BOARD}/board/7/issue')],
        'jira_edit_issue_file ': [('PUT', f'{ISSUE}/PROJ-123')],
        'jira_link_issues ': [('POST', '/rest/api/3/issueLink')],
        'jira_transition_to ': [('POST', f'{ISSUE}/PROJ-123/transitions')],
        'jira_add_comment ': [('POST', f'{ISSUE}/PROJ-123/comment')],
        'jira_advance_issue ': [('PUT', f'{ISSUE}/PROJ-123/assignee'), ('POST', f'{ISSUE}/PROJ-123/transitions'),
                                ('POST', f'{ISSUE}/PROJ-123/comment')],
        'jira_move_to_board ': [('POST', f'{BOARD}/board/7/issue')],
        'jira_move_to_backlog ': [('POST', f'{BOARD}/backlog/7/issue')],
    }

    def test_main_examples_do_what_they_say(self):
        for call, expected in self.MAIN.items():
            with self.subTest(call):
                example, = [f for f in fences(GUIDE, 'bash') if call in f.text]
                self.jira = Tenant(self)
                self.requests.clear()
                self.assertOk(self.run_example(example.text))
                self.assertEqual([(r.method, r.path) for r in self.writes], expected)
                for report in self.tmpdir.glob('*.json'):
                    data = json.loads(report.read_text())
                    if 'outcome' in data:
                        self.assertEqual((data['outcome'], data['code']), ('completed', 0))
                    report.unlink()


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


class Guide(unittest.TestCase):
    def test_cited_functions_exist(self):
        known = set(functions())
        for path in GUIDES:
            self.assertEqual(cited(path.read_text(encoding='utf-8')) - known, set(), path.name)

    def test_exit_codes_are_those_of_the_helper(self):
        header = harness.HELPER.read_text(encoding='utf-8').split('\nunset ')[0]
        code = r'\d+(?: a \d+)?'
        in_helper = re.findall(rf'(?m)^#   ({code}) {{2,}}\S', header)
        in_guide = [re.sub('`', '', cell) for cell in
                    re.findall(r'(?m)^\| (`\d+`(?: a `\d+`)?) \|', GUIDE.read_text(encoding='utf-8'))]
        self.assertEqual(in_guide, in_helper)
        self.assertIn('40 a 99', in_guide)

    def test_every_reference_is_presented_in_the_guide(self):
        table = GUIDE.read_text(encoding='utf-8').split('## Referências')[1]
        self.assertEqual(sorted(re.findall(r'\| \[[\w-]+\.md\]\(references/([\w-]+\.md)\)', table)),
                         [p.name for p in GUIDES[1:]])

    def test_examples_use_only_fictitious_names(self):
        for path in GUIDES:
            text = path.read_text(encoding='utf-8')
            self.assertEqual(set(re.findall(r'\b([A-Z][A-Z0-9]+)-\d+\b', text)) - {'PROJ', 'UTF'}, set(), path.name)
            self.assertEqual(set(re.findall(r'[\w-]+\.atlassian\.net', text)) - {'empresa.atlassian.net'}, set(), path.name)
            self.assertEqual(set(re.findall(r'[\w.]+@[\w.]+\w', text)) - {'email@empresa.com'}, set(), path.name)
            self.assertNotRegex(text, r'/Users/|/home/|github\.com/(?!org/repo/)')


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
