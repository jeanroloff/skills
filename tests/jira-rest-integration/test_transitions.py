"""Descoberta de transições e transição por status de destino."""
import json

from harness import Case
from test_transport import ISSUE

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


class TransitionTo(Case):
    """Cada caso conta os POST: só um ID de memória comprovadamente obsoleto gera o segundo."""

    def issue(self, at=TODO, **fields):
        return {**ISSUE, 'fields': {**ISSUE['fields'], 'status': at, **fields}}

    def state(self, at=TODO, **fields):
        self.respond(200, self.issue(at, **fields))

    def options(self, *transitions):
        self.respond(200, {'transitions': list(transitions)})

    def known(self, **changes):
        data = {'site': self.url, 'project': 'DEMO', 'type': 'Task', 'from': 'A fazer', 'to': 'Em andamento', 'id': '21'}
        return json.dumps({**data, **changes}, ensure_ascii=False)

    def to(self, target, *args, env=None, code=0, sent=0):
        before = len(self.writes)
        extra = ' '.join(args)
        result = self.run_shell(f'set -euo pipefail; jira_transition_to DEMO-1 "{target}" {extra}', env=env)
        self.assertFailed(result, code)
        self.assertEqual(bool(result.out), code == 0)
        self.assertEqual(len(self.writes) - before, sent, result)
        return result

    def test_by_destination(self):
        # O nome da transição Em andamento engana: ela leva a outro status.
        for target in ('Em andamento', ' em ANDAMENTO', '3'):
            self.requests.clear()
            self.state()
            self.options(transition(21, 'Iniciar', DOING), transition(3, 'Em andamento', DONE))
            self.respond(204)
            self.state(DOING)
            result = self.to(target, sent=1)
            self.assertEqual(result.json, {
                'step': 'transition', 'state': 'done', 'code': 0, 'key': 'DEMO-1', 'from': {'id': '1', 'name': 'A fazer'},
                'to': {'id': '3', 'name': 'Em andamento'}, 'transition': {'id': '21', 'name': 'Iniciar'}, 'source': 'listing'})
            self.assertEqual([r.method for r in self.requests], ['GET', 'GET', 'POST', 'GET'])
            self.assertEqual(self.requests[2].json, {'transition': {'id': '21'}})

    def test_accented_names_ignore_case(self):
        self.state(REVIEW)
        self.assertEqual(self.to('REVISÃO').json['state'], 'skipped')

    def test_already_there(self):
        self.state(DOING)
        result = self.to('Em andamento', '--known', "'" + self.known() + "'")
        self.assertEqual(result.json, {'step': 'transition', 'state': 'skipped', 'code': 0, 'key': 'DEMO-1',
                                       'to': {'id': '3', 'name': 'Em andamento'}})
        self.assertEqual(len(self.requests), 1)

    def test_ambiguous_or_unavailable_destination(self):
        twins = (transition(21, 'Iniciar', DOING), transition(22, 'Retomar', DOING))
        same_name = (transition(21, 'Iniciar', DOING), transition(22, 'Outro', status(9, 'Em andamento')))
        for options, message in ((twins, '21 (Iniciar → Em andamento, status 3); 22'), (same_name, 'status 9'),
                                 ((transition(41, 'Concluir', DONE),), 'Disponíveis: 41'), ((), 'pode faltar permissão')):
            self.state()
            self.options(*options)
            self.assertIn(message, self.to('Em andamento', code=16).err)

    def test_explicit_choice(self):
        twins = (transition(21, 'Iniciar', DOING), transition(22, 'Retomar', DOING), transition(41, 'Concluir', DONE))
        self.state()
        self.options(*twins)
        self.respond(204)
        self.state(DOING)
        self.assertEqual(self.to('3', '--transition 22', sent=1).json['transition'], {'id': '22', 'name': 'Retomar'})
        for chosen, message in (('41', 'leva a Concluído'), ('99', 'não está disponível')):
            self.state()
            self.options(*twins)
            self.assertIn(message, self.to('3', f'--transition {chosen}', code=16).err)

    def test_required_fields(self):
        option = transition(41, 'Concluir', DONE, fields=SCREEN)
        self.state()
        self.options(option)
        self.state(summary='preenchido', resolution=None)
        result = self.to('Concluído', code=16)
        self.assertIn('resolution (Resolução), aceita Feito', result.err)
        self.assertNotIn('summary', result.err)
        self.assertTrue(self.requests[2].query['fields'].endswith('resolution,summary'))

        (self.project / 'campos com espaço.json').write_text(
            '{"fields":{"resolution":{"name":"Feito"}},"update":{"labels":[{"add":"ação"}]}}')
        self.state()
        self.options(option)
        self.state(summary='preenchido')
        self.respond(204)
        self.state(DONE)
        self.to('Concluído', '--fields "campos com espaço.json"', sent=1)
        self.assertEqual(self.writes[-1].json, {'transition': {'id': '41'}, 'fields': {'resolution': {'name': 'Feito'}},
                                                'update': {'labels': [{'add': 'ação'}]}})

    def test_known_id_skips_the_listing(self):
        for changes in ({}, {'type': {'id': '10'}, 'from': '1', 'to': {'id': 3, 'name': 'em andamento'}, 'id': 21},
                        {'site': self.url.replace('https://localhost', 'HTTPS://LOCALHOST') + '/'}):
            self.requests.clear()
            self.state()
            self.respond(204)
            self.state(DOING)
            result = self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known(**changes)}, sent=1)
            self.assertEqual((result.json['source'], result.json['transition']), ('memory', {'id': '21'}))
            self.assertEqual(len(self.requests), 3)

    def test_known_id_from_another_context_is_ignored(self):
        for changes in ({'site': 'https://outro.atlassian.net'}, {'site': self.url + 'x'}, {'site': None}, {'project': 'OUTRO'},
                        {'type': 'Bug'}, {'from': 'Revisão'}, {'to': 'Concluído'}, {'from': None}, {'to': {'id': '5'}},
                        {'type': {}}):
            self.state()
            self.options(transition(31, 'Iniciar', DOING))
            self.respond(204)
            self.state(DOING)
            result = self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known(**changes)}, sent=1)
            self.assertEqual((result.json['source'], self.writes[-1].json), ('listing', {'transition': {'id': '31'}}), changes)
            self.assertIn('outro contexto', result.err)

    def test_obsolete_id_is_replaced_once(self):
        self.state()
        self.respond(400, {'errorMessages': ['Transition id 21 is not valid for this issue.']})
        self.state()
        self.options(transition(31, 'Iniciar', DOING))
        self.respond(204)
        self.state(DOING)
        result = self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, sent=2)
        self.assertEqual((result.json['source'], result.json['transition']['id']), ('refreshed', '31'))
        self.assertEqual([r.json['transition']['id'] for r in self.writes], ['21', '31'])

    def test_second_rejection_is_final(self):
        self.state()
        self.respond(400, {})
        self.state()
        self.options(transition(31, 'Iniciar', DOING))
        self.respond(400, {})
        self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, code=40, sent=2)

    def test_rejection_that_is_not_about_the_id(self):
        # O ID continua na lista: a recusa é de validação, e repetir não resolve.
        self.state()
        self.respond(400, {'errors': {'resolution': 'obrigatório'}})
        self.state()
        self.options(transition(21, 'Iniciar', DOING))
        result = self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, code=40, sent=1)
        self.assertIn('outro motivo', result.err)

    def test_issue_that_changed_meanwhile(self):
        for fields in ({'at': REVIEW}, {'issuetype': {'id': '11', 'name': 'Bug', 'subtask': False}}):
            self.state()
            self.respond(400, {})
            self.state(**fields)
            self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, code=16, sent=1)
        self.state()
        self.respond(400, {})
        self.state(DOING)
        result = self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, sent=1)
        self.assertEqual(result.json['state'], 'skipped')

    def test_other_rejections_are_never_repeated(self):
        for status_code in (401, 403, 404, 409, 429):
            self.state()
            self.respond(status_code, {}, {'Retry-After': '1'})
            self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, code=status_code - 360, sent=1)
        self.state()
        self.options(transition(21, 'Iniciar', DOING))
        self.respond(400, {})
        self.to('Em andamento', code=40, sent=1)
        self.assertEqual(self.sleeps, [])

    def test_unknown_result_is_settled_by_reading(self):
        for reply, code in (({'drop': True}, 12), ({'status': 500}, 100), ({'status': 408}, 48)):
            for after, expected in ((DOING, 0), (TODO, code)):
                self.state()
                self.respond(**reply)
                self.state(after)
                self.to('Em andamento', "--known \"$KNOWN\"", env={'KNOWN': self.known()}, code=expected, sent=1)

    def test_accepted_but_not_confirmed(self):
        for after in ((200, self.issue(REVIEW)), (200, self.issue()), (500, {})):
            self.state()
            self.options(transition(21, 'Iniciar', DOING))
            self.respond(204)
            self.respond(*after)
            self.assertIn('não confirmou', self.to('Em andamento', code=15, sent=1).err)

    def test_invalid_arguments(self):
        (self.project / 'ruim.json').write_text('{"transition":{"id":"9"},"fields":{}}')
        for args in ('', 'DEMO-1', 'DEMO-1 " "', 'DEMO-1 --known x', 'DEMO-1 3 --transition Iniciar', 'DEMO-1 3 --known',
                     'DEMO-1 3 --known texto', 'DEMO-1 3 --known "{}"', "DEMO-1 3 --known '{\"id\":\"x\"}'",
                     'DEMO-1 3 --fields ruim.json', 'DEMO-1 3 --fields nada.json', 'DEMO-1 3 --plano x', 'DEMO-1 3 x'):
            for setup in ('', 'set -u;'):
                result = self.run_shell(f'{setup} jira_transition_to {args}')
                self.assertFailed(result, 10)
                self.assertEqual(result.out, '')
        self.assertEqual(self.requests, [])
