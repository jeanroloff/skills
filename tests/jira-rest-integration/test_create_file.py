"""Criação de issue por arquivo."""
import json

from harness import Case

ADF = {'version': 1, 'type': 'doc', 'content': [
    {'type': 'bulletList', 'content': [{'type': 'listItem', 'content': [{'type': 'paragraph', 'content': [
        {'type': 'text', 'text': 'ação "x"', 'marks': [{'type': 'strong'}]}]}]}]},
    {'type': 'codeBlock', 'attrs': {'language': 'sh'}, 'content': [{'type': 'text', 'text': 'echo \\n'}]}]}
FIELDS = {'project': {'key': 'DEMO'}, 'issuetype': {'id': '10'}, 'summary': 'Título "novo" / ação', 'labels': ['api', 'ação'],
          'assignee': {'id': '712020:ab'}, 'description': ADF, 'customfield_10010': {'value': 'Dados'}, 'customfield_2': 1.5,
          'parent': {'key': 'DEMO-7'}}
CREATED = {'id': '10009', 'key': 'DEMO-9', 'self': 'https://exemplo.test/rest/api/3/issue/10009'}


class CreateFile(Case):
    def write(self, data, name='nova issue.json'):
        (self.project / name).write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))

    def create(self, args='"nova issue.json"', code=0):
        result = self.run_shell(f'set -euo pipefail; jira_create_issue_file {args}')
        self.assertFailed(result, code)
        return result

    def test_rich_payload_is_sent_unchanged(self):
        text = json.dumps({'fields': FIELDS, 'update': {}}, ensure_ascii=False, indent=2)
        self.write(text)
        self.respond(201, CREATED)
        result = self.create()
        self.assertEqual(result.json, CREATED)
        self.assertEqual((self.requests[0].method, self.requests[0].path), ('POST', '/rest/api/3/issue'))
        self.assertEqual(self.requests[0].body.decode(), text + '\n')

    def test_from_stdin(self):
        self.write({'fields': FIELDS})
        self.respond(201, CREATED)
        self.assertEqual(self.create('- < "nova issue.json"').json['key'], 'DEMO-9')

    def test_plan_shows_the_payload_and_sends_nothing(self):
        self.write({'fields': FIELDS})
        for args in ('--plan "nova issue.json"', '"nova issue.json" --plan'):
            report = self.create(args).json
            self.assertEqual((report['operation'], report['mode'], report['outcome'], report['site']),
                             ('create-issue', 'plan', 'planned', self.url))
            self.assertEqual(report['target'], {'project': {'key': 'DEMO'}, 'issuetype': {'id': '10'}})
            self.assertEqual(report['steps'], [{'step': 'create', 'state': 'pending', 'code': 0, 'payload': {'fields': FIELDS}}])
        self.assertEqual(self.requests, [])

    def test_refused_files(self):
        def changed(**changes):
            return {'fields': {k: v for k, v in {**FIELDS, **changes}.items() if v != 'remover'}}
        cases = {
            'fields.project': [changed(project='remover'), changed(project={}), changed(project='DEMO'), changed(project={'key': ' '}),
                               {'update': {'labels': []}}],
            'fields.issuetype': [changed(issuetype=None), changed(issuetype='Task')],
            'fields.summary': [changed(summary='remover'), changed(summary='  '), changed(summary=3), changed(summary='a\nb')],
            'documento ADF': [changed(description='texto simples')],
            'texto ADF vazio': [changed(description={'type': 'doc', 'version': 1, 'content': [{'type': 'text', 'text': ''}]})],
            'fields.labels': [changed(labels='api'), changed(labels=['com espaço']), changed(labels=[''])],
            'fields.assignee': [changed(assignee='eu'), changed(assignee={'name': 'x'})],
            'incompatível com a criação': [{**FIELDS}], 'não é JSON': ['{"fields":'], 'vazio': [''], 'único objeto': ['[]'],
        }
        for message, payloads in cases.items():
            for payload in payloads:
                self.write(payload)
                for args in ('', '--plan'):
                    result = self.create(f'{args} "nova issue.json"', 10)
                    self.assertIn(message, result.err, payload)
                    self.assertEqual(result.out, '')
        for args in ('', '--plan', 'nada.json', '"nova issue.json" outro.json', '--planejar "nova issue.json"', '""'):
            self.assertEqual(self.create(args, 10).out, '')
        self.assertEqual(self.requests, [])

    def test_rejection_names_the_missing_field(self):
        self.write({'fields': FIELDS})
        self.respond(400, {'errors': {'customfield_9': 'Área é obrigatória'}})
        self.assertIn('customfield_9: Área', self.create(code=40).err)

    def test_unknown_result_is_never_repeated(self):
        self.write({'fields': FIELDS})
        for reply, code in (({'drop': True}, 12), ({'status': 500}, 100), ({'status': 429, 'headers': {'Retry-After': '1'}}, 69)):
            self.requests.clear()
            self.respond(**reply)
            result = self.create(code=code)
            self.assertEqual((result.out, len(self.requests)), ('', 1))
            self.assertEqual('antes de qualquer nova criação' in result.err, code != 69)

    def test_key_survives_an_answer_that_cannot_be_read(self):
        self.write({'fields': FIELDS})
        body = json.dumps(CREATED)
        self.respond(201, body, {'Content-Length': '900'})  # corpo cortado
        self.assertIn('a issue DEMO-9', self.create(code=12).err)
        self.respond(201, '<proxy>' + body)
        self.assertIn('a issue DEMO-9', self.create(code=12).err)
        # O jq deixa de funcionar depois do envio.
        self.respond(201, body)
        result = self.run_shell('p="$(_jira_payload_file "nova issue.json" create)"; jira_init; u="$(jira_api_url issue)"; '
                                'jq() { return 5; }; _jira_request write .key POST "$u" "$p"')
        self.assertFailed(result, 12)
        self.assertIn('a issue DEMO-9', result.err)
        for other in ('{"key":"nome qualquer"', '{"key":', '{"key":null}x', '{"key":"a-1;b"'):
            self.respond(201, other)
            self.assertNotIn('menciona', self.create(code=12).err)

    def test_simple_creation_is_unchanged(self):
        self.respond(201, CREATED)
        result = self.run_shell('jira_create_issue DEMO "Resumo da issue" Task "Texto"')
        self.assertEqual(result.json, CREATED)
        self.assertEqual(sorted(self.requests[0].json['fields']), ['description', 'issuetype', 'project', 'summary'])
