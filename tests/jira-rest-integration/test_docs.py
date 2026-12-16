"""A documentação confere com o helper, e os exemplos dela funcionam."""
import json
import re
import subprocess
import unittest

import harness
from docs import (AGENT, GUIDE, GUIDES, NEW_ISSUE, README, REFERENCES, REPO_README, SITE, Tenant, cited, fences, functions,
                  writers, yaml)


class Examples(harness.Case):
    """Cada bloco bash dos guias roda sozinho, em um shell novo e contra um Jira fictício novo."""

    def setUp(self):
        super().setUp()
        self.jira = Tenant(self)
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))

    def tenant(self, fence):
        """Só um board Scrum aceita os exemplos de sprint."""
        return Tenant(self, 'scrum' if 'sprint 7' in fence.text or 'sprints 7' in fence.text or 'sprint --plan' in fence.text else 'kanban')

    def run_example(self, text):
        text = text.replace('<skill-dir>/references/jira-rest-integration.sh', str(harness.HELPER))
        return self.run_shell('set -euo pipefail\njira_init\n' + text.replace(SITE, self.url))

    def test_every_example_runs(self):
        for path in GUIDES:
            for fence in fences(path, 'bash'):
                with self.subTest(str(fence)):
                    self.jira = self.tenant(fence)
                    self.assertOk(self.run_example(fence.text))

    def test_readme_example_runs(self):
        example, = [f for f in fences(README, 'bash') if 'jira_init' in f.text]
        self.assertOk(self.run_example(example.text))
        self.assertEqual(self.writes, [])

    def test_initial_setup_writes_the_memory_and_never_the_jira(self):
        setup = REFERENCES / 'setup.md'
        for fence in fences(setup, 'bash'):
            self.jira = Tenant(self)
            self.assertOk(self.run_example(fence.text))
            self.assertEqual(self.writes, [], fence)
        # O exemplo de gravação cria o arquivo e se recusa a sobrescrevê-lo.
        memory = self.project / '.jira-memories'
        self.assertIn('auto_update: true', memory.read_text())
        memory.write_text('conteúdo anterior\n')
        saving, = [f for f in fences(setup, 'bash') if 'set -C' in f.text]
        self.assertFailed(self.run_example(saving.text))
        self.assertEqual(memory.read_text(), 'conteúdo anterior\n')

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
        'jira_move_to_sprint ': [('POST', f'{BOARD}/sprint/4/issue')],
        'jira_move_to_backlog ': [('POST', f'{BOARD}/backlog/7/issue')],
    }

    def test_main_examples_do_what_they_say(self):
        for call, expected in self.MAIN.items():
            with self.subTest(call):
                example, = [f for f in fences(GUIDE, 'bash') if call in f.text]
                self.jira = self.tenant(example)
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
        for path in (README, REPO_README, *GUIDES):
            for fence in fences(path, 'bash'):
                for shell in ('/bin/bash', '/bin/zsh'):
                    done = subprocess.run([shell, '-n'], input=fence.text.encode(), capture_output=True)
                    self.assertEqual((done.returncode, done.stderr), (0, b''), f'{shell} {fence}')

    def test_data_examples_are_valid(self):
        for path in (README, *GUIDES):
            for fence in fences(path, 'json'):
                with self.subTest(str(fence)):
                    json.loads(fence.text)
            for fence in fences(path, 'yaml'):
                with self.subTest(str(fence)):
                    yaml(fence.text)

    def test_links_lead_to_files(self):
        for path in (README, REPO_README, *GUIDES):
            for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
                if not target.startswith('https://'):
                    file, _, anchor = target.partition('#')
                    self.assertTrue((path.parent / file).exists(), f'{path}: {target}')
                    if anchor:
                        titles = re.findall(r'(?m)^#+ (.+)$', (path.parent / file).read_text(encoding='utf-8'))
                        self.assertIn(anchor, [re.sub(r'[^\w -]', '', t).lower().replace(' ', '-') for t in titles])


class Guide(unittest.TestCase):
    def test_cited_functions_exist(self):
        known = set(functions())
        for path in (README, REPO_README, AGENT, *GUIDES):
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
        for path in (README, *GUIDES):
            # O README cita o próprio repositório, para a instalação.
            text = path.read_text(encoding='utf-8')
            if path == README:
                text = text.replace('https://github.com/jeanroloff/skills ', '')
            self.assertEqual(set(re.findall(r'\b([A-Z][A-Z0-9]+)-\d+\b', text)) - {'PROJ', 'UTF'}, set(), path.name)
            self.assertEqual(set(re.findall(r'[\w-]+\.atlassian\.net', text)) - {'empresa.atlassian.net'}, set(), path.name)
            self.assertEqual(set(re.findall(r'[\w.]+@[\w.]+\w', text)) - {'email@empresa.com'}, set(), path.name)
            self.assertNotRegex(text, r'/Users/|/home/|github\.com/(?!org/repo/)')


class Readme(unittest.TestCase):
    """O README da skill acompanha o que a instalação e a configuração fazem."""

    text = README.read_text(encoding='utf-8')

    def test_install_commands_name_this_skill(self):
        for path in (README, REPO_README):
            commands = re.findall(r'npx skills? (?:add|update) [^\n`]+', path.read_text(encoding='utf-8'))
            self.assertTrue(commands, path)
            for command in commands:
                self.assertRegex(command, rf'^npx skills (add (https://github\.com/)?jeanroloff/skills --skill |update ){harness.SKILL.name}')

    def test_quoted_messages_are_those_of_the_helper(self):
        helper = harness.HELPER.read_text(encoding='utf-8')
        table = self.text.split('## Solução de problemas')[1].split('\n## ')[0]
        quoted = [m for m in re.findall(r'(?m)^\| `([^`]+)` \|', table) if not m.startswith('HTTP ')]
        self.assertGreaterEqual(len(quoted), 6)
        for message in quoted:
            self.assertIn(message.rstrip('.'), helper)

    def test_memory_excerpt_follows_the_setup_example(self):
        def within(part, whole, where=''):
            for key, value in part.items():
                self.assertIn(key, whole, where)
                if isinstance(value, dict):
                    within(value, whole[key], f'{where}/{key}')
                else:
                    self.assertEqual(value, whole[key], f'{where}/{key}')
        excerpt, = [yaml(f.text) for f in fences(README, 'yaml')]
        if excerpt is None:
            self.skipTest('Ruby não instalado')
        within(excerpt, yaml(fences(REFERENCES / 'setup.md', 'yaml')[0].text))

    def test_invocation_matches_the_setup_guide(self):
        self.assertIn('`configurar`', (REFERENCES / 'setup.md').read_text(encoding='utf-8'))
        for call in ('/', '$'):
            self.assertIn(f'`{call}{harness.SKILL.name} configurar PROJ`', self.text)


class Distribution(unittest.TestCase):
    """Nome, descrição e cobertura são os mesmos em todos os pontos de entrada."""

    def test_frontmatter(self):
        head = re.match(r'---\n(.*?)\n---\n\n# ', GUIDE.read_text(encoding='utf-8'), re.S).group(1)
        # Só pares chave: valor em uma linha, sem nada que mude de sentido em YAML.
        pairs = dict(line.split(': ', 1) for line in head.split('\n'))
        self.assertEqual(list(pairs), ['name', 'description'])
        self.assertEqual(pairs['name'], harness.SKILL.name)
        self.assertNotRegex(pairs['description'], r': | #|[<>]|^["\'\[{&*!|>%@`]')
        self.assertLessEqual(len(pairs['description']), 1024)
        self.assertIn(yaml(head), (pairs, None))

    def test_agent_interface(self):
        data = yaml(AGENT.read_text(encoding='utf-8'))
        if data is None:
            self.skipTest('Ruby não instalado')
        interface = data['interface']
        self.assertEqual((list(data), sorted(interface)),
                         (['interface'], ['default_prompt', 'display_name', 'short_description']))
        self.assertIn(f'${harness.SKILL.name}', interface['default_prompt'])
        self.assertTrue(25 <= len(interface['short_description']) <= 64)

    def test_same_coverage_everywhere(self):
        texts = {p.name: p.read_text(encoding='utf-8') for p in (README, AGENT, GUIDE, REFERENCES / 'configuration.md')}
        texts['helper'] = harness.HELPER.read_text(encoding='utf-8').split('\nunset ')[0]
        for name in ('README.md', 'configuration.md', 'helper'):
            for api in ('/rest/api/3', '/rest/agile/1.0', '/rest/software/1.0'):
                self.assertIn(api, texts[name], name)
        for name in ('README.md', 'openai.yaml', 'SKILL.md', 'helper'):
            for word in ('Jira Cloud', 'board', 'backlog', '.jira-integration'):
                self.assertIn(word, texts[name], name)

    def test_operational_settings_match_the_helper(self):
        helper = harness.HELPER.read_text(encoding='utf-8')
        table = (REFERENCES / 'configuration.md').read_text(encoding='utf-8')
        self.assertEqual(dict(re.findall(r'(?m)^\| `(JIRA_\w+)` \| (\d+) \|', table)),
                         dict(re.findall(r'_jira_setting (JIRA_\w+) (\d+) ', helper)))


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
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))
        for call in ('jira_advance_issue PROJ-123 --plan --assign me --to "Code Review" --comment texto',
                     'jira_create_issue_file --plan nova-issue.json', 'jira_create_and_place --plan nova-issue.json --board 7',
                     'jira_move_to_board --plan 7 PROJ-123', 'jira_move_to_backlog --plan 7 PROJ-130',
                     'jira_move_to_sprint --plan 7 active PROJ-123', 'jira_create_and_place --plan nova-issue.json --active-sprint 7'):
            Tenant(self, 'scrum' if 'sprint' in call else 'kanban')
            result = self.run_shell(f'set -euo pipefail; {call}')
            self.assertOk(result)
            self.assertEqual((result.json['outcome'], self.writes), ('planned', []))
