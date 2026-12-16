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
