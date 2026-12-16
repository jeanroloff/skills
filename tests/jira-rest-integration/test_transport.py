"""Contrato básico: transporte bruto, autenticação, corpo e respostas de sucesso."""
import json

from harness import Case, EMAIL, TOKEN

ISSUE = {'id': '10001', 'key': 'DEMO-1', 'fields': {
    'summary': 'Exemplo com acentuação', 'project': {'id': '100', 'key': 'DEMO', 'name': 'Demonstração'},
    'status': {'id': '1', 'name': 'A fazer', 'statusCategory': {'id': 2, 'key': 'new', 'name': 'Itens'}},
    'issuetype': {'id': '10', 'name': 'Task', 'subtask': False}, 'updated': '2026-01-02T03:04:05.000+0000',
    'priority': {'name': 'Média'}, 'assignee': None, 'labels': ['demo'], 'description': None}}


class Transport(Case):
    def test_authentication_reaches_server(self):
        self.respond(200, ISSUE)
        result = self.run_shell('jira_init && jira_get_issue DEMO-1')
        self.assertOk(result)
        self.assertEqual(result.json, ISSUE)
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:{TOKEN}')
        self.assertEqual(self.requests[0].path, '/rest/api/3/issue/DEMO-1')

    def test_raw_post_reads_body_from_stdin(self):
        self.respond(201, {'id': '1'})
        result = self.run_shell(
            'jira_init && printf %s \'{"texto":"ação \\"ok\\""}\' | '
            'jira_curl -X POST -H "Content-Type: application/json" --data @- "$(jira_api_url issue)"')
        self.assertOk(result)
        self.assertEqual(self.requests[0].json, {'texto': 'ação "ok"'})
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:{TOKEN}')

    def test_raw_keeps_body_status_and_caller_options(self):
        self.respond(404, {'errorMessages': ['x']})
        result = self.run_shell('jira_init && jira_curl -w "\\nHTTP %{http_code}\\n" "$(jira_api_url field)"')
        self.assertOk(result)
        self.assertEqual(result.out, '{"errorMessages": ["x"]}\nHTTP 404\n')
        self.respond(404, {})
        self.assertFailed(self.run_shell('jira_init && jira_curl --fail "$(jira_api_url field)"'), 22)

    def test_raw_download_is_byte_exact(self):
        blob = bytes(range(256)) * 20
        self.respond(200, blob)
        result = self.run_shell('jira_init && jira_curl -o "saida com espaço.bin" "$JIRA_URL/anexo"')
        self.assertOk(result)
        self.assertEqual((self.project / 'saida com espaço.bin').read_bytes(), blob)

    def test_documented_agile_call_through_raw_transport(self):
        # Forma usada em chamadas manuais anteriores a jira_move_to_board. Continua válida.
        self.respond(204)
        result = self.run_shell(
            'jira_init && jira_curl -X POST -H "Accept: application/json" -H "Content-Type: application/json" '
            '--data \'{"issues":["DEMO-1"]}\' -w "\\nHTTP %{http_code}\\n" "${JIRA_URL}/rest/agile/1.0/board/7/issue"')
        self.assertOk(result)
        self.assertEqual(result.out, '\nHTTP 204\n')
        self.assertEqual((self.requests[0].path, self.requests[0].json),
                         ('/rest/agile/1.0/board/7/issue', {'issues': ['DEMO-1']}))
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:{TOKEN}')

    def test_summary_fields(self):
        self.respond(200, ISSUE)
        result = self.run_shell('jira_init && jira_issue_summary DEMO-1')
        self.assertOk(result)
        self.assertEqual(result.json, {
            'key': 'DEMO-1', 'summary': 'Exemplo com acentuação', 'status': 'A fazer', 'type': 'Task',
            'priority': 'Média', 'assignee': None, 'labels': ['demo'], 'description': None})

    def test_transition_204(self):
        self.respond(204)
        result = self.run_shell('jira_init && jira_transition_issue DEMO-1 21')
        self.assertOk(result)
        self.assertEqual(result.out, '')
        self.assertEqual(self.requests[0].method, 'POST')
        self.assertEqual(self.requests[0].json, {'transition': {'id': '21'}})

    def test_comment_201_utf8(self):
        self.respond(201, {'id': '77'})
        result = self.run_shell('jira_init && jira_add_comment DEMO-1 "Olá, \\"ação\\" concluída ✅"')
        self.assertOk(result)
        self.assertIn('Olá, "ação" concluída ✅', json.dumps(self.requests[0].json, ensure_ascii=False).replace('\\"', '"'))

    def test_responses_are_served_in_sequence(self):
        self.respond(200, {'transitions': [{'id': '21', 'name': 'Iniciar'}]})
        self.respond(204)
        self.respond(201, {'id': '9'})
        result = self.run_shell('jira_init && jira_transition_names DEMO-1 && '
                                'jira_transition_issue DEMO-1 21 && jira_add_comment DEMO-1 feito')
        self.assertOk(result)
        self.assertEqual([r.method for r in self.requests], ['GET', 'POST', 'POST'])


class Isolation(Case):
    """O próprio simulador não deixa passar rede externa nem certificado desconhecido."""

    def test_external_address_is_blocked(self):
        result = self.run_shell('curl https://exemplo.invalid/', source=False)
        self.assertFailed(result, 97)
        (self.log / 'violations').unlink()

    def test_untrusted_certificate_is_rejected(self):
        result = self.run_shell('jira_init && jira_curl "$(jira_api_url field)"',
                                env={'CURL_CA_BUNDLE': '/etc/ssl/cert.pem'})
        self.assertFailed(result, 60)
        self.assertEqual(self.requests, [])
