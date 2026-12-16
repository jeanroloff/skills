"""Leitura seletiva de issues."""
from harness import Case
from test_transport import ISSUE

SUMMARY_FIELDS = 'summary,status,issuetype,priority,assignee,labels,description'


class Fields(Case):
    def test_only_requested_fields_are_asked(self):
        reply = {'id': '1', 'key': 'D-1', 'fields': {'status': {'name': 'A fazer'}, 'customfield_10010': None}}
        self.respond(200, reply)
        result = self.run_shell('set -euo pipefail; jira_issue_fields D-1 "status, customfield_10010"')
        self.assertOk(result)
        self.assertEqual(result.json, reply)
        self.assertEqual(self.requests[0].path, '/rest/api/3/issue/D-1')
        self.assertEqual(self.requests[0].raw_query, 'fields=status%2Ccustomfield_10010')

    def test_summary_asks_only_what_it_shows(self):
        self.respond(200, ISSUE)
        result = self.run_shell('jira_issue_summary DEMO-1')
        self.assertOk(result)
        self.assertEqual(self.requests[0].query, {'fields': SUMMARY_FIELDS})
        self.assertEqual(result.json, {
            'key': 'DEMO-1', 'summary': 'Exemplo com acentuação', 'status': 'A fazer', 'type': 'Task',
            'priority': 'Média', 'assignee': None, 'labels': ['demo'], 'description': None})

    def test_second_argument_of_get_issue_is_still_expand(self):
        for args, expand in (('', 'renderedFields,names,schema'), ('changelog', 'changelog')):
            self.respond(200, ISSUE)
            self.assertOk(self.run_shell(f'jira_get_issue DEMO-1 {args}'))
            self.assertEqual(self.requests[-1].query, {'expand': expand})


class State(Case):
    EXPECTED = {'key': 'DEMO-1', 'id': '10001', 'project': {'id': '100', 'key': 'DEMO'},
                'type': {'id': '10', 'name': 'Task', 'subtask': False},
                'status': {'id': '1', 'name': 'A fazer', 'category': 'new'}, 'assignee': None,
                'updated': '2026-01-02T03:04:05.000+0000'}

    def issue(self, **fields):
        return {**ISSUE, 'fields': {**ISSUE['fields'], **fields}}

    def test_minimal_state(self):
        self.respond(200, ISSUE)
        result = self.run_shell('set -euo pipefail; jira_issue_state DEMO-1')
        self.assertOk(result)
        self.assertEqual(result.json, self.EXPECTED)
        self.assertEqual(self.requests[0].query, {'fields': 'project,issuetype,status,assignee,updated'})

    def test_assignee(self):
        person = {'accountId': 'abc:123', 'displayName': 'Pessoa Fictícia', 'emailAddress': 'x@exemplo.test', 'active': True}
        self.respond(200, self.issue(assignee=person))
        result = self.run_shell('jira_issue_state DEMO-1')
        self.assertEqual(result.json['assignee'], {'accountId': 'abc:123', 'displayName': 'Pessoa Fictícia'})
        absent = self.issue()
        del absent['fields']['assignee']
        self.respond(200, absent)
        self.assertEqual(self.run_shell('jira_issue_state DEMO-1').json, self.EXPECTED)

    def test_changed_fields_after_a_write(self):
        self.respond(204)
        self.respond(200, self.issue(labels=['api', 'ação'], customfield_1={'value': 1.5}, duedate=None))
        (self.project / 'e.json').write_text('{"fields":{"labels":["api","ação"]}}')
        result = self.run_shell('jira_edit_issue_file DEMO-1 e.json && '
                                'jira_issue_state DEMO-1 "labels,customfield_1, duedate,customfield_9"')
        self.assertOk(result)
        # summary veio na resposta simulada sem ter sido pedido e não é repassado.
        # customfield_9 não foi devolvido: fica ausente, o que é diferente de null.
        self.assertEqual(result.json, {**self.EXPECTED, 'fields': {
            'labels': ['api', 'ação'], 'customfield_1': {'value': 1.5}, 'duedate': None}})
        self.assertEqual(self.requests[1].query['fields'],
                         'project,issuetype,status,assignee,updated,labels,customfield_1,duedate,customfield_9')

    def test_incomplete_response_is_an_error(self):
        for name in ('project', 'issuetype', 'status'):
            self.respond(200, self.issue(**{name: None}))
            result = self.run_shell('jira_issue_state DEMO-1')
            self.assertFailed(result, 13)
            self.assertEqual(result.out, '')
