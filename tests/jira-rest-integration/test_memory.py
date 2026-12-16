"""Cenários de .jira-memories que o helper confere. O que só o agente interpreta está em references/memory.md."""
import json
import shutil
import subprocess

from docs import NEW_ISSUE, REFERENCES, REVIEW, SITE, TODO, Tenant, fences
from harness import Case


class Memory(Case):
    """Faz o papel do agente: lê o exemplo do contrato e monta os parâmetros como o guia manda."""

    def setUp(self):
        super().setUp()
        ruby = shutil.which('ruby')
        if not ruby:
            self.skipTest('Ruby não instalado: o exemplo em YAML não pode ser lido')
        text = fences(REFERENCES / 'memory.md', 'yaml')[0].text.replace(SITE, self.url)
        done = subprocess.run([ruby, '-ryaml', '-rjson', '-e', 'puts JSON.dump(YAML.safe_load(STDIN.read))'],
                              input=text.encode(), capture_output=True, check=True)
        self.memory = json.loads(done.stdout)
        self.jira = Tenant(self)
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))

    def known(self, **changes):
        entry = self.memory['transitions']['Task']['In Progress']['send_to_review']
        return {'site': self.memory['site'], 'project': self.memory['project']['key'], 'type': 'Task',
                'from': 'In Progress', 'to': entry['to'], 'id': entry['id'], **changes}

    def board(self, **changes):
        board = self.memory['board']
        return {'id': board['id'], 'type': board['type'], 'site': self.memory['site'],
                'project': self.memory['project']['key'], **changes}

    def defaults(self, **changes):
        project = self.memory['project']
        return {'site': self.memory['site'], 'project': project['key'], 'labels': project['default_labels'],
                'assignee': project['default_assignee'], 'board': self.memory['board'], **changes}

    def call(self, command, code=0, **env):
        result = self.run_shell(f'set -euo pipefail; {command}', env={k: json.dumps(v) for k, v in env.items()})
        self.assertFailed(result, code)
        return result

    def transition(self, code=0, **env):
        option = ' --known "$KNOWN"' if env else ''
        return self.call('jira_transition_to PROJ-123 "Code Review"' + option, code, **env)

    @property
    def listings(self):
        return [r for r in self.requests if r.method == 'GET' and r.path.endswith('/transitions')]

    def test_absent(self):
        self.assertEqual(self.transition().json['source'], 'listing')
        result = self.call('jira_create_and_place nova-issue.json')
        self.assertEqual([s['state'] for s in result.json['steps']], ['done', 'skipped'])

    def test_valid(self):
        self.assertEqual((self.transition(KNOWN=self.known()).json['source'], self.listings), ('memory', []))
        self.call('jira_create_and_place nova-issue.json --defaults "$DEFAULTS"', DEFAULTS=self.defaults())
        created = [r for r in self.requests if r.method == 'POST' and r.path == '/rest/api/3/issue'][0].json['fields']
        self.assertEqual((created['labels'], created['assignee']), (['minha-tag', 'backend'], {'id': 'eu-1'}))
        moved = self.call('jira_move_to_board "$BOARD" PROJ-124', BOARD=self.board()).json
        self.assertEqual(moved['outcome'], 'completed')

    def test_obsolete_transition(self):
        self.jira.flow['10001'] = [(35, 'Send to review', REVIEW)]
        step = self.transition(KNOWN=self.known()).json
        self.assertEqual((step['source'], step['transition']['id']), ('refreshed', '35'))

    def test_transition_that_now_leads_elsewhere(self):
        self.jira.flow['10001'] = [(31, 'Back', TODO), (35, 'Send to review', REVIEW)]
        plan = self.call('jira_advance_issue PROJ-123 --plan --to "Code Review" --known "$KNOWN"', KNOWN=self.known())
        self.assertEqual((plan.json['steps'][0]['transition']['id'], self.writes), ('35', []))
        self.assertIn('obsoleto', plan.err)
        # Sem o plano, a transição errada acontece, e o código avisa.
        self.assertEqual(self.transition(15, KNOWN=self.known()).out, '')
        self.assertEqual(self.jira.issues['PROJ-123']['status'], TODO)

    def test_other_site(self):
        other = 'https://outra-empresa.atlassian.net'
        result = self.transition(KNOWN=self.known(site=other))
        self.assertEqual(result.json['source'], 'listing')
        self.assertIn('outro contexto', result.err)
        before = len(self.writes)
        self.call('jira_create_and_place nova-issue.json --defaults "$DEFAULTS"', 10, DEFAULTS=self.defaults(site=other))
        self.call('jira_move_to_board "$BOARD" PROJ-124', 10, BOARD=self.board(site=other))
        self.assertEqual(len(self.writes), before)

    def test_other_context(self):
        for change in ({'project': 'OUTRO'}, {'type': 'Bug'}, {'from': 'To Do'}):
            self.jira = Tenant(self)
            self.assertEqual(self.transition(KNOWN=self.known(**change)).json['source'], 'listing', change)
        before = len(self.writes)
        self.call('jira_create_and_place nova-issue.json --defaults "$DEFAULTS"', 10, DEFAULTS=self.defaults(project='OUTRO'))
        moved = self.call('jira_move_to_board "$BOARD" PROJ-124', 16, BOARD=self.board(project='OUTRO'))
        self.assertEqual(moved.json['steps'][0]['issues'][0]['reason'], 'project')
        self.call('jira_move_to_board "$BOARD" PROJ-124', 16, BOARD=self.board(type='scrum'))
        self.assertEqual(len(self.writes), before)

    def test_legacy_names_need_conversion(self):
        legacy = self.defaults()
        legacy['project_key'] = legacy.pop('project')
        result = self.call('jira_create_and_place nova-issue.json --defaults "$DEFAULTS"', 10, DEFAULTS=legacy)
        self.assertIn('project_key', result.err)
        self.assertEqual(self.requests, [])

    def test_request_prevails(self):
        fields = {**NEW_ISSUE['fields'], 'labels': ['pedido'], 'assignee': None}
        (self.project / 'nova-issue.json').write_text(json.dumps({'fields': fields}))
        result = self.call('jira_create_and_place nova-issue.json --backlog --defaults "$DEFAULTS"', DEFAULTS=self.defaults())
        self.assertEqual(self.writes[0].json['fields'], fields)
        self.assertEqual((len(self.writes), result.json['steps'][1]['reason']), (1, 'leftInBacklog'))
