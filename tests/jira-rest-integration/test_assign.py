"""Atribuição: comparação prévia, envio único e conferência."""
from harness import Case
from test_transport import ISSUE

PATH = '/rest/api/3/issue/DEMO-1/assignee'


def issue(account=None):
    person = account and {'accountId': account, 'displayName': 'Pessoa', 'emailAddress': 'x@exemplo.test'}
    return {**ISSUE, 'fields': {**ISSUE['fields'], 'assignee': person}}


class Assign(Case):
    def test_assign_and_verify(self):
        self.respond(200, issue())
        self.respond(204)
        self.respond(200, issue('712020:ab-c'))
        result = self.run_shell('set -euo pipefail; jira_assign DEMO-1 712020:ab-c')
        self.assertOk(result)
        self.assertEqual(result.json, {'step': 'assign', 'state': 'done', 'code': 0, 'key': 'DEMO-1',
                                       'accountId': '712020:ab-c', 'previous': None})
        self.assertEqual([r.method for r in self.requests], ['GET', 'PUT', 'GET'])
        self.assertEqual((self.requests[1].path, self.requests[1].json), (PATH, {'accountId': '712020:ab-c'}))

    def test_already_assigned_sends_nothing(self):
        self.respond(200, issue('conta-1'))
        result = self.run_shell('jira_assign DEMO-1 conta-1')
        self.assertOk(result)
        self.assertEqual((result.json['state'], result.json['previous']), ('skipped', 'conta-1'))
        self.assertEqual(self.writes, [])

    def test_current_user_is_resolved_once(self):
        self.respond(200, {'accountId': 'eu-1', 'displayName': 'Eu'})
        for _ in range(2):
            self.respond(200, issue('outra'))
            self.respond(204)
            self.respond(200, issue('eu-1'))
        result = self.run_shell('jira_assign DEMO-1 me >/dev/null && jira_assign DEMO-1 me')
        self.assertOk(result)
        self.assertEqual(result.json['previous'], 'outra')
        self.assertEqual([r.path.rsplit('/', 1)[1] for r in self.requests],
                         ['myself'] + ['DEMO-1', 'assignee', 'DEMO-1'] * 2)

    def test_current_user_without_permission_stops(self):
        self.respond(401, {})
        self.assertFailed(self.run_shell('jira_assign DEMO-1 me'), 41)
        self.assertEqual(len(self.requests), 1)

    def test_missing_or_special_account_never_unassigns(self):
        for value in ('', '""', '" "', 'null', 'None', '-1', '"a b"', "'x\",\"y'", 'pessoa@exemplo.test'):
            result = self.run_shell(f'set -u; jira_assign DEMO-1 {value}')
            self.assertFailed(result, 10)
            self.assertEqual(result.out, '')
        self.assertFailed(self.run_shell('jira_assign "" me'), 10)
        self.assertEqual(self.requests, [])

    def test_rejection_is_final(self):
        for status in (400, 403, 404, 429):
            self.requests.clear()
            self.respond(200, issue())
            self.respond(status, {'errorMessages': ['x']}, {'Retry-After': '1'})
            result = self.run_shell('jira_assign DEMO-1 conta-1')
            self.assertFailed(result, status - 360)
            self.assertEqual(result.out, '')
            self.assertEqual(len(self.requests), 2)

    def test_failed_first_reading_sends_nothing(self):
        # 5xx aqui não é resultado incerto: a escrita nem saiu.
        for status, code in ((404, 44), (503, 11)):
            self.respond(status, {})
            self.assertFailed(self.run_shell('jira_assign DEMO-1 conta-1'), code)
            self.respond(status, {})
            self.assertFailed(self.run_shell('jira_transition_to DEMO-1 Feito'), code)
        self.assertEqual(self.writes, [])

    def test_reading_that_disagrees(self):
        for after in ((200, issue('outra')), (200, issue()), (500, {}), (200, '')):
            self.requests.clear()
            self.respond(200, issue())
            self.respond(204)
            self.respond(*after)
            result = self.run_shell('jira_assign DEMO-1 conta-1')
            self.assertFailed(result, 15)
            self.assertEqual(result.out, '')
            self.assertIn('não confirmou', result.err)
            self.assertEqual(len(self.writes), 1)

    def test_unknown_result_is_settled_by_reading(self):
        for drop, code in ((True, 12), (False, 103)):
            for after, expected in ((issue('conta-1'), 0), (issue(), code)):
                self.requests.clear()
                self.respond(200, issue())
                self.respond(503, {}, drop=drop)
                self.respond(200, after)
                result = self.run_shell('jira_assign DEMO-1 conta-1')
                self.assertFailed(result, expected)
                self.assertEqual(bool(result.out), expected == 0)
                self.assertEqual(len(self.writes), 1)

    def test_result_survives_a_jq_failure_after_the_write(self):
        # O jq deixa de funcionar depois da última leitura: a etapa concluída ainda sai.
        result = self.run_shell('_jira_step assign done 0; _jira_step x failed 43 \'{"a":{"b":"}"}}\'')
        self.assertEqual(result.out, '{"step":"assign","state":"done","code":0}\n'
                                     '{"step":"x","state":"failed","code":43,"a":{"b":"}"}}\n')
