"""Contrato HTTP e JSON dos wrappers."""
from harness import Case, BASIC, EMAIL, TOKEN
from test_transport import ISSUE

READS = {
    'jira_myself': {'accountId': 'conta-1', 'displayName': 'Pessoa'},
    'jira_get_issue D-1': {'id': '1', 'key': 'D-1', 'fields': {}},
    'jira_issue_summary D-1': {'id': '1', 'key': 'D-1', 'fields': {}},
    'jira_issue_fields D-1 summary': {'id': '1', 'key': 'D-1', 'fields': {}},
    'jira_issue_state D-1': ISSUE,
    'jira_issue_context D-1 0': ISSUE,
    'jira_issues_context DEMO-1 0': {'issues': [ISSUE]},
    'jira_search "project = D"': {'issues': []},
    'jira_search_all "project = D"': {'issues': []},
    'jira_get_comments D-1': {'comments': []},
    'jira_recent_comments D-1': {'comments': [], 'total': 0},
    'jira_comments_all D-1': {'comments': [], 'total': 0},
    'jira_comment_mark D-1': {'comments': [], 'total': 0},
    'jira_list_transitions D-1': {'transitions': []},
    'jira_transition_names D-1': {'transitions': []},
    'jira_transition_options D-1': {'transitions': []},
    'jira_fields': [],
}
WRITES = {
    'jira_add_comment D-1 texto': (201, {'id': '1'}),
    'jira_transition_issue D-1 21': (204, None),
    'jira_create_issue D resumo': (201, {'id': '1', 'key': 'D-2', 'self': 'x'}),
    'jira_create_issue_file nova.json': (201, {'id': '1', 'key': 'D-2', 'self': 'x'}),
    'jira_edit_issue_file D-1 edit.json': (204, None),
    'jira_link_issues D-1 D-2': (201, None),
}
HTML = '<!DOCTYPE html><html><body>Entrar</body></html>'


class Json(Case):
    def setUp(self):
        super().setUp()
        (self.project / 'edit.json').write_text('{"fields":{"summary":"novo"}}')
        (self.project / 'nova.json').write_text(
            '{"fields":{"summary":"nova","project":{"key":"D"},"issuetype":{"name":"Task"}}}')

    def codes(self, calls, setup=''):
        """Roda cada chamada e devolve os códigos. Qualquer stdout delas é proibido."""
        script = '\n'.join(f'{call} > "$TMPDIR/saida"; echo "$?"; cat "$TMPDIR/saida"' for call in calls)
        result = self.run_shell(f'{setup}\njira_init\n{script}')
        self.last = result
        return [int(line) for line in result.out.split('\n')[:-1]]

    def check_everywhere(self, reply, read_code, write_code, **kwargs):
        for _ in (*READS, *WRITES):
            self.respond(*reply, **kwargs)
        self.assertEqual(self.codes(READS), [read_code] * len(READS))
        self.assertEqual(self.codes(WRITES), [write_code] * len(WRITES))

    def test_success_of_every_operation(self):
        for body in READS.values():
            self.respond(200, body)
        for reply in WRITES.values():
            self.respond(*reply)
        result = self.run_shell('set -euo pipefail; jira_init\n' + '\n'.join((*READS, *WRITES)))
        self.assertOk(result)
        self.assertEqual(result.err, '')
        self.assertEqual([r.method for r in self.requests], ['GET'] * len(READS) + ['POST'] * 4 + ['PUT', 'POST'])
        for request in self.requests[len(READS):]:
            self.assertEqual(request.headers['Content-Type'], 'application/json')
            self.assertIsInstance(request.json, dict)

    def test_http_errors_in_every_operation(self):
        self.check_everywhere((404, {'errorMessages': ['Motivo útil'], 'errors': {'campo': 'inválido'}}), 44, 44)
        self.assertIn('HTTP 404: Motivo útil; campo: inválido', self.last.err)
        self.check_everywhere((500, HTML), 100, 100)
        self.assertNotIn('html', self.last.err)
        self.assertEqual(self.last.err.count('pode ter sido aplicada'), len(WRITES))

    def test_http_error_statuses(self):
        for status in (400, 401, 403, 410, 429):
            self.respond(status, {'errorMessages': ['x']})
            self.respond(status, {'errorMessages': ['x']})
            self.assertEqual(self.codes(['jira_issue_summary D-1', 'jira_transition_issue D-1 21']),
                             [status - 360] * 2)

    def test_redirect_is_not_followed(self):
        self.check_everywhere((302, None, {'Location': f'{self.other_url}/login'}), 30, 30)

    def test_unexpected_success_bodies(self):
        self.check_everywhere((200, HTML), 13, 12)
        self.check_everywhere((200, '{"key": "D-1", '), 13, 12)

    def test_missing_body_and_wrong_structure(self):
        for body in ('', '[]x', '{}', 'null', '{"key":null,"issues":{},"comments":"","transitions":1}', '{}{}'):
            for _ in READS:
                self.respond(200, body)
            self.assertEqual(self.codes(READS), [13] * len(READS))
        for _ in range(2):
            self.respond(201, '')
        self.assertEqual(self.codes(['jira_add_comment D-1 x', 'jira_create_issue D x']), [12, 12])

    def test_summary_requires_fields(self):
        self.respond(200, {'key': 'D-1'})
        self.assertEqual(self.codes(['jira_issue_summary D-1']), [13])

    def test_transport_failure_before_sending(self):
        for _ in (*READS, *WRITES):
            self.simulate_curl(6, '\n000', 'curl: (6) Could not resolve host\n')
        self.assertEqual(self.codes((*READS, *WRITES)), [11] * len((*READS, *WRITES)))

    def test_overridden_transport_failure_is_propagated(self):
        self.assertEqual(self.codes((*READS, *WRITES), 'jira_curl() { return 6; }'), [11] * len((*READS, *WRITES)))

    def test_connection_lost_after_sending(self):
        self.check_everywhere((200,), 11, 12, drop=True)
        self.assertIn('pode ter sido aplicada', self.last.err)

    def test_truncated_bodies(self):
        # O status chegou, mas a conexão caiu no meio do corpo (curl 18).
        self.respond(404, '{"errorMessages":["x"]}', {'Content-Length': '900'})
        self.respond(200, '{"key":"D-1"}', {'Content-Length': '900'})
        self.respond(201, '{"id":"1"}', {'Content-Length': '900'})
        self.assertEqual(self.codes(['jira_get_issue D-1', 'jira_get_issue D-1', 'jira_add_comment D-1 x']),
                         [44, 11, 12])

    def test_local_failure_has_its_own_code(self):
        project = self.make_project('vazio', config=False)
        for call in (*READS, *WRITES):
            self.assertFailed(self.run_shell(call, cwd=project), 10)
        self.assertEqual(self.requests, [])

    def test_and_chain_stops(self):
        self.respond(403, {'errorMessages': ['negado']})
        result = self.run_shell('jira_transition_issue D-1 21 && jira_add_comment D-1 concluído')
        self.assertFailed(result, 43)
        self.assertEqual(len(self.requests), 1)

    def test_write_accepts_200_with_json_body(self):
        self.respond(200, {'key': 'D-1'})
        result = self.run_shell('jira_edit_issue_file D-1 edit.json')
        self.assertOk(result)
        self.assertEqual(result.json, {'key': 'D-1'})

    def test_transition_names_output(self):
        self.respond(200, {'transitions': [{'id': '1', 'name': 'Início', 'to': {}}, {'id': '2', 'name': 'Fim'}]})
        result = self.run_shell('jira_transition_names D-1 | jq -sc .')
        self.assertEqual(result.json, [{'id': '1', 'name': 'Início'}, {'id': '2', 'name': 'Fim'}])

    def test_error_text_is_sanitized(self):
        self.respond(400, {'errorMessages': [f'\x1b[31mtoken {TOKEN} de {EMAIL} Basic {BASIC}\nfim ' + 'x' * 900]})
        result = self.run_shell('jira_get_issue D-1')
        self.assertFailed(result, 40)
        self.assertNoSecret(result)
        self.assertNotIn(EMAIL, result.err)
        self.assertNotIn('\x1b', result.err)
        self.assertLess(len(result.err), 600)
        self.assertIn('fim', result.err)
        self.respond(401, 'Client must be authenticated to access this resource.')
        self.assertIn('HTTP 401: Client must be authenticated', self.run_shell('jira_get_issue D-1').err)

    def test_exit_code_mapping(self):
        result = self.run_shell('for s in 302 400 408 429 459 499 500 525 599; do _jira_http_exit $s; echo $?; done;'
                                'for c in 12 15 48 100 125 10 11 13 14 44 69; do _jira_exit_is_uncertain $c && echo $c; done; :')
        self.assertEqual(result.out.split(), '30 40 48 69 99 99 100 125 125 12 15 48 100 125'.split())
