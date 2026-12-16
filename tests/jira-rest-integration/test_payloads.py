"""Nenhuma escrita sai sem um payload completo e válido."""
import os

from harness import Case

WRITES = ('jira_add_comment D-1 texto', 'jira_transition_issue D-1 21', 'jira_create_issue D resumo Task texto',
          'jira_edit_issue_file D-1 edit.json', 'jira_link_issues D-1 D-2 Blocks')
EDIT = {'fields': {'summary': 'Título "novo" / ação'}, 'update': {'labels': [{'add': 'x'}]}}


class Payloads(Case):
    def setUp(self):
        super().setUp()
        (self.project / 'edit.json').write_text('{"fields":{"summary":"novo"}}')

    def refused(self, call, message='Nada foi enviado', setup=''):
        result = self.run_shell(f'{setup}\njira_init\n{call}')
        self.assertFailed(result, 10)
        self.assertEqual(result.out, '')
        self.assertIn(message, result.err)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.curl_args, [])
        return result

    def test_jq_failures_send_nothing(self):
        builders = {
            'falha': 'jq() { [ "$1" = -n ] && return 2; command jq "$@"; }',
            'vazio': 'jq() { [ "$1" = -n ] && return 0; command jq "$@"; }',
            'lixo': 'jq() { [ "$1" = -n ] && { echo "{"; return 0; }; command jq "$@"; }',
            'lista': 'jq() { [ "$1" = -n ] && { echo "[]"; return 0; }; command jq "$@"; }',
            'total': 'jq() { return 2; }',
        }
        for name, setup in builders.items():
            for call in WRITES:
                if name == 'total':
                    # Sem jq, a falha aparece antes, na montagem da URL ou na validação.
                    self.refused(call, message='', setup=setup)
                elif 'edit' not in call:
                    self.refused(call, message='payload JSON válido', setup=setup)

    def test_missing_required_arguments(self):
        for setup in ('', 'set -u'):
            for call in ('jira_add_comment', 'jira_add_comment ""', 'jira_transition_issue', 'jira_transition_issue D-1',
                         'jira_transition_issue D-1 ""', 'jira_transition_issue D-1 Concluir', 'jira_create_issue',
                         'jira_create_issue D', 'jira_create_issue D "  "', 'jira_create_issue "" resumo',
                         'jira_create_issue D resumo " "', 'jira_edit_issue_file', 'jira_edit_issue_file D-1',
                         'jira_edit_issue_file "" edit.json', 'jira_link_issues', 'jira_link_issues D-1',
                         'jira_link_issues D-1 D-2 " "', 'jira_get_issue', 'jira_issue_summary', 'jira_get_comments',
                         'jira_issue_fields', 'jira_issue_fields D-1', 'jira_issue_fields D-1 "a b"',
                         'jira_issue_fields "" summary', 'jira_issue_state', 'jira_issue_state D-1 "a b"',
                         'jira_recent_comments', 'jira_recent_comments D-1 0', 'jira_recent_comments D-1 x',
                         'jira_comments_all', 'jira_comments_all D-1 x', 'jira_comments_all D-1 5 0',
                         'jira_issue_state D-1 "*all"', 'jira_issue_state D-1 "labels,-summary"',
                         'jira_list_transitions', 'jira_transition_names', 'jira_search', 'jira_search " "',
                         'jira_search "project = D" dez', 'jira_assign', 'jira_assign D-1', 'jira_assign D-1 ""'):
                self.refused(call, setup=setup)

    def test_issue_reference_cannot_change_the_path(self):
        for key in ('D-1/../../x', 'D-1?x=1', 'D 1', 'D-1#', '../field'):
            for call in ('jira_get_issue', 'jira_add_comment', 'jira_transition_issue', 'jira_edit_issue_file'):
                self.refused(f'{call} "{key}" 21', 'inválido')

    def test_edit_files_that_are_refused(self):
        files = {
            'inexistente.json': (None, 'não encontrado'),
            'vazio.json': ('', 'vazio'),
            'espacos.json': (' \n\t\n', 'vazio'),
            'malformado.json': ('{"fields": {"summary": ', 'não é JSON válido'),
            'lista.json': ('[{"fields":{}}]', 'único objeto JSON'),
            'texto.json': ('"fields"', 'único objeto JSON'),
            'dois.json': ('{"fields":{"a":1}}{"fields":{"a":2}}', 'único objeto JSON'),
            'solto.json': ('{"summary":"x","labels":[]}', 'incompatível com a edição de issue: labels, summary'),
            'criacao.json': ('{"fields":{"summary":"x"},"issuetype":{"name":"Task"}}', 'incompatível'),
            'nada.json': ('{}', 'não altera nada'),
            'tipo.json': ('{"fields":["summary"]}', 'devem ser objetos'),
        }
        for name, (content, message) in files.items():
            if content is not None:
                (self.project / name).write_text(content)
            self.refused(f'jira_edit_issue_file D-1 {name}', message)
        self.refused('jira_edit_issue_file D-1 .', 'diretório')
        self.refused('jira_edit_issue_file D-1 -', 'vazio')
        if os.geteuid() != 0:
            (self.project / 'edit.json').chmod(0)
            self.refused('jira_edit_issue_file D-1 edit.json', 'permissão')

    def test_edit_file_is_sent_unchanged(self):
        text = '{\n  "fields": {"summary": "Título \\"novo\\" / ação", "customfield_1": 1.50},\n  "update": {}\n}\n'
        folder = self.project / 'pasta com espaço'
        folder.mkdir()
        (folder / 'payload de edição.json').write_text(text)
        (self.project / '-payload.json').write_text(text)
        calls = ('jira_edit_issue_file D-1 "pasta com espaço/payload de edição.json"',
                 'jira_edit_issue_file D-1 -payload.json', 'jira_edit_issue_file D-1 - < -payload.json',
                 'jira_edit_issue_file D-1 <(cat ./-payload.json)')
        for call in calls:
            self.respond(204)
            self.assertOk(self.run_shell(f'set -euo pipefail; {call}'))
        for request in self.requests:
            self.assertEqual((request.method, request.path), ('PUT', '/rest/api/3/issue/D-1'))
            self.assertEqual(request.body.decode(), text)

    def test_payloads_that_reach_the_server(self):
        for status, body in ((201, {'id': '1'}), (204, None), (201, {'id': '1', 'key': 'D-9'}), (204, None), (201, None)):
            self.respond(status, body)
        self.assertOk(self.run_shell('set -euo pipefail; ' + ' && '.join(WRITES)))
        bodies = [r.json for r in self.requests]
        self.assertEqual(bodies[1], {'transition': {'id': '21'}})
        self.assertEqual(bodies[2]['fields']['project'], {'key': 'D'})
        self.assertEqual(bodies[2]['fields']['issuetype'], {'name': 'Task'})
        self.assertEqual(bodies[3], {'fields': {'summary': 'novo'}})
        self.assertEqual(bodies[4], {'type': {'name': 'Blocks'}, 'inwardIssue': {'key': 'D-1'},
                                     'outwardIssue': {'key': 'D-2'}})

    def test_empty_body_is_refused_by_the_request_layer(self):
        self.refused('_jira_request write empty POST "$(jira_api_url x)" ""', 'vazio')

    def test_no_temporary_files_are_left(self):
        self.respond(204)
        self.respond(400, {'errorMessages': ['x']})
        self.respond(drop=True)
        self.respond(201, {'id': '1'})
        self.run_shell('jira_edit_issue_file D-1 edit.json; jira_edit_issue_file D-1 edit.json; '
                       'jira_edit_issue_file D-1 edit.json; jira_edit_issue_file D-1 nada.json; '
                       'jira_add_comment D-1 "conteúdo privado"; :')
        self.simulate_curl(28)
        self.run_shell('jira_add_comment D-1 "conteúdo privado"')
        self.assertEqual(list(self.tmpdir.rglob('*')), [])
        self.assertEqual(len(self.requests), 4)
