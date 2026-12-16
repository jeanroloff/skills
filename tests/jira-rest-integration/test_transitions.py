"""Descoberta de transições e transição por status de destino."""
from harness import Case

PATH = '/rest/api/3/issue/DEMO-1/transitions'


def status(number, name):
    return {'self': 'x', 'id': str(number), 'name': name, 'description': '',
            'statusCategory': {'id': 4, 'key': 'indeterminate', 'name': 'Em andamento'}}


def transition(number, name, to, **extra):
    return {'id': str(number), 'name': name, 'to': to, 'hasScreen': bool(extra), 'isAvailable': True, **extra}


def brief(number, name):
    return {'id': str(number), 'name': name, 'category': 'indeterminate'}


TODO, DOING, REVIEW, DONE = status(1, 'A fazer'), status(3, 'Em andamento'), status(4, 'Revisão'), status(5, 'Concluído')
SCREEN = {
    'resolution': {'required': True, 'hasDefaultValue': False, 'name': 'Resolução', 'key': 'resolution',
                   'operations': ['set'], 'schema': {'type': 'resolution'},
                   'allowedValues': [{'self': 'x', 'id': '1', 'name': 'Feito'}]},
    'customfield_1': {'required': False, 'hasDefaultValue': True, 'name': 'Área', 'operations': ['set'],
                      'schema': {}, 'allowedValues': [{'id': '7', 'value': 'Dados'}]},
    'summary': {'required': True, 'name': 'Resumo', 'operations': ['set'], 'schema': {}}}


class Options(Case):
    def test_transition_and_status_ids_are_separate(self):
        # Duas transições para o mesmo status, e duas de mesmo nome para status diferentes.
        self.respond(200, {'transitions': [
            transition(21, 'Iniciar', DOING), transition(22, 'Retomar', DOING),
            transition(5, 'Avançar', REVIEW), transition(41, 'Avançar', DONE)]})
        result = self.run_shell('set -euo pipefail; jira_transition_options DEMO-1')
        self.assertOk(result)
        self.assertEqual(result.json, {'transitions': [
            {'id': '21', 'name': 'Iniciar', 'to': brief(3, 'Em andamento'), 'hasScreen': False},
            {'id': '22', 'name': 'Retomar', 'to': brief(3, 'Em andamento'), 'hasScreen': False},
            {'id': '5', 'name': 'Avançar', 'to': brief(4, 'Revisão'), 'hasScreen': False},
            {'id': '41', 'name': 'Avançar', 'to': brief(5, 'Concluído'), 'hasScreen': False}]})
        self.assertEqual((self.requests[0].path, self.requests[0].raw_query), (PATH, ''))

    def test_fields_on_demand(self):
        self.respond(200, {'transitions': [transition(41, 'Concluir', DONE, fields=SCREEN)]})
        result = self.run_shell('set -euo pipefail; jira_transition_options DEMO-1 fields')
        self.assertOk(result)
        self.assertEqual(self.requests[0].query, {'expand': 'transitions.fields'})
        self.assertEqual(result.json['transitions'][0]['fields'], [
            {'id': 'resolution', 'name': 'Resolução', 'required': True, 'hasDefault': False,
             'allowed': [{'id': '1', 'name': 'Feito'}]},
            {'id': 'customfield_1', 'name': 'Área', 'required': False, 'hasDefault': True,
             'allowed': [{'id': '7', 'name': 'Dados'}]},
            {'id': 'summary', 'name': 'Resumo', 'required': True, 'hasDefault': False}])

    def test_no_transition_is_not_an_error(self):
        self.respond(200, {'transitions': []})
        result = self.run_shell('jira_transition_options DEMO-1')
        self.assertOk(result)
        self.assertEqual(result.json, {'transitions': []})

    def test_simple_listing_is_unchanged(self):
        self.respond(200, {'transitions': [transition(21, 'Iniciar', DOING)]})
        result = self.run_shell('jira_transition_names DEMO-1')
        self.assertEqual(result.json, {'id': '21', 'name': 'Iniciar'})
        self.assertEqual(self.requests[0].raw_query, '')

    def test_failures(self):
        self.assertFailed(self.run_shell('jira_transition_options DEMO-1 campos'), 10)
        self.assertEqual(self.requests, [])
        self.respond(404, {})
        result = self.run_shell('jira_transition_options DEMO-1')
        self.assertFailed(result, 44)
        self.assertEqual(result.out, '')
