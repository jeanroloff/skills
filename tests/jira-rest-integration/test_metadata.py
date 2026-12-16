"""Campos das telas de criação e edição, lidos só para o contexto pedido."""
from harness import Case

META = '/rest/api/3/issue/createmeta/DEMO/issuetypes'
TYPES = [{'id': '10', 'name': 'Task', 'subtask': False}, {'id': '11', 'name': 'História', 'subtask': False}]


def field(name, required=False, **extra):
    return {'fieldId': name, 'key': name, 'name': name.title(), 'required': required, 'hasDefaultValue': False,
            'operations': ['set'], 'schema': {'type': 'string'}, **extra}


AREA = field('customfield_1', True, schema={'type': 'option', 'custom': 'x'},
             allowedValues=[{'self': 'x', 'id': '7', 'value': 'Dados'}, {'id': '8', 'value': 'Produto'}])
LABELS = field('labels', schema={'type': 'array', 'items': 'string'}, operations=['add', 'set', 'remove'])
PRIORITY = field('priority', hasDefaultValue=True, schema={'type': 'priority'}, allowedValues=[{'id': '1', 'name': 'Alta'}])
SHOWN_AREA = {'id': 'customfield_1', 'name': 'Customfield_1', 'required': True, 'hasDefault': False, 'type': 'option',
              'operations': ['set'], 'allowed': [{'id': '7', 'name': 'Dados'}, {'id': '8', 'name': 'Produto'}]}
SHOWN_LABELS = {'id': 'labels', 'name': 'Labels', 'required': False, 'hasDefault': False, 'type': 'array', 'items': 'string',
                'operations': ['add', 'set', 'remove']}
SHOWN_PRIORITY = {'id': 'priority', 'name': 'Priority', 'required': False, 'hasDefault': True, 'type': 'priority',
                  'operations': ['set']}


class Metadata(Case):
    def call(self, command, code=0):
        result = self.run_shell(f'set -euo pipefail; {command}')
        self.assertFailed(result, code)
        self.assertEqual(self.writes, [])
        return result

    def page(self, name, items, total=None, start=0):
        self.respond(200, {name: items, 'startAt': start, 'maxResults': 50, 'total': len(items) if total is None else total})

    def test_create_fields_by_type_name(self):
        self.page('issueTypes', TYPES)
        self.page('fields', [AREA, LABELS, PRIORITY])
        result = self.call('jira_create_fields DEMO história')
        self.assertEqual(result.json, {
            'project': 'DEMO', 'type': {'id': '11', 'name': 'História'},
            'fields': [SHOWN_AREA, SHOWN_LABELS, {**SHOWN_PRIORITY, 'allowedCount': 1}], 'notFound': [], 'complete': True})
        self.assertEqual([r.path for r in self.requests], [META, META + '/11'])

    def test_type_id_skips_the_type_listing(self):
        self.page('fields', [AREA, LABELS, PRIORITY])
        result = self.call('jira_create_fields DEMO 10 "priority, labels"')
        self.assertEqual((result.json['type'], result.json['fields']),
                         ({'id': '10'}, [SHOWN_LABELS, {**SHOWN_PRIORITY, 'allowed': [{'id': '1', 'name': 'Alta'}]}]))
        self.assertEqual([r.path for r in self.requests], [META + '/10'])

    def test_every_page_is_read(self):
        fields = [field(f'customfield_{n}') for n in range(1, 61)]
        self.page('fields', fields[:50], 60)
        self.page('fields', fields[50:], 60, 50)
        self.assertEqual(len(self.call('jira_create_fields DEMO 10').json['fields']), 60)
        self.assertEqual([r.query['startAt'] for r in self.requests], ['0', '50'])

    def test_field_outside_the_screen(self):
        self.page('fields', [LABELS])
        result = self.call('jira_create_fields DEMO 10 labels,customfield_9', 14)
        self.assertEqual((result.json['notFound'], result.json['complete'], len(result.json['fields'])),
                         (['customfield_9'], False, 1))
        # Uma listagem cortada também não prova que o campo falta.
        self.page('fields', [LABELS], 3)
        self.page('fields', [], 3)
        self.assertFalse(self.call('jira_create_fields DEMO 10', 14).json['complete'])

    def test_type_that_cannot_be_chosen(self):
        twins = TYPES + [{'id': '12', 'name': 'task'}]
        for types, message in ((TYPES, '10 (Task); 11 (História)'), (twins, '12 (task)'), ([], 'faltar permissão')):
            self.page('issueTypes', types)
            result = self.call(f'jira_create_fields DEMO "{"Task" if types is twins else "Bug"}"', 16)
            self.assertIn(message, result.err)
            self.assertEqual(result.out, '')

    def test_edit_fields(self):
        answer = {'fields': {m['key']: {k: v for k, v in m.items() if k != 'fieldId'} for m in (AREA, LABELS)}}
        self.respond(200, answer)
        self.assertEqual(self.call('jira_edit_fields DEMO-1').json, {
            'key': 'DEMO-1', 'fields': [SHOWN_AREA, SHOWN_LABELS], 'notFound': [], 'complete': True})
        self.assertEqual(self.requests[0].path, '/rest/api/3/issue/DEMO-1/editmeta')
        self.respond(200, answer)
        self.assertEqual(self.call('jira_edit_fields DEMO-1 summary', 14).json['notFound'], ['summary'])
        self.respond(200, {'fields': {}})
        self.assertEqual(self.call('jira_edit_fields DEMO-1').json['fields'], [])

    def test_failures(self):
        for args in ('jira_create_fields', 'jira_create_fields DEMO', 'jira_create_fields "DE MO" Task', 'jira_create_fields DEMO " "',
                     'jira_create_fields DEMO Task "*all"', 'jira_edit_fields', 'jira_edit_fields "a/b"', 'jira_edit_fields D-1 -x'):
            self.assertEqual(self.call(args, 10).out, '')
        self.assertEqual(self.requests, [])
        for command in ('jira_create_fields DEMO 10', 'jira_create_fields DEMO Task', 'jira_edit_fields DEMO-1'):
            for status, body, code in ((403, {}, 43), (200, {'values': []}, 13)):
                self.respond(status, body)
                self.assertEqual(self.call(command, code).out, '')
