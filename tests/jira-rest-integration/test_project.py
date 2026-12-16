"""Leituras da configuração inicial: metadados do projeto, detalhe do board e transições."""
import json

from docs import NEW_ISSUE, REFERENCES, SITE, TYPES as PROJ_TYPES, Tenant, fences, yaml
from harness import Case

PROJECT, AGILE, SOFTWARE = '/rest/api/3/project', '/rest/agile/1.0/board', '/rest/software/1.0/board'


def status(number, name, category='new'):
    return {'id': str(number), 'name': name, 'description': 'x', 'statusCategory': {'id': 2, 'key': category}}


TODO, DOING, DONE = status(1, 'A fazer'), status(3, 'Em: andamento', 'indeterminate'), status(5, 'Feito', 'done')
TYPES = [{'id': '10', 'name': 'Task', 'subtask': False, 'self': 'x', 'statuses': [TODO, DOING, DONE]},
         {'id': '11', 'name': 'Sub', 'subtask': True, 'self': 'x', 'statuses': [TODO, DONE]}]


def shown(item):
    return {'id': item['id'], 'name': item['name'], 'category': item['statusCategory']['key']}


def brief(item):
    return {'id': item['id'], 'name': item['name']}


SHOWN_TYPES = [{'id': t['id'], 'name': t['name'], 'subtask': t['subtask'], 'statuses': [shown(s) for s in t['statuses']]}
               for t in TYPES]


def board(number, kind='kanban', project='DEMO'):
    return {'id': number, 'self': 'x', 'name': f'Board {number}', 'type': kind, 'location': {'projectKey': project, 'projectId': 1}}


def shown_board(number, kind='kanban', project='DEMO'):
    return {'id': number, 'name': f'Board {number}', 'type': kind, 'project': project}


class Reading(Case):
    def call(self, command, code=0):
        result = self.run_shell(f'set -euo pipefail; {command}')
        self.assertFailed(result, code)
        self.assertEqual(self.writes, [])
        return result

    def project_replies(self, types=TYPES):
        self.respond(200, types)
        self.respond(200, {'id': '1', 'key': 'DEMO', 'name': 'Demonstração', 'lead': {'displayName': 'Pessoa Fictícia'}})

    def boards(self, items, last=True, **extra):
        self.respond(200, {'values': items, 'isLast': last, 'maxResults': 50, 'startAt': 0, **extra})

    def columns(self, *columns):
        self.respond(200, {'columnConfig': {'columns': [{'name': n, 'statuses': [{'id': i} for i in ids]} for n, ids in columns]}})


class Metadata(Reading):
    def test_several_types_and_boards(self):
        self.project_replies()
        self.boards([board(7), board(8, 'scrum', 'OUTRO')])
        result = self.call('jira_project_metadata DEMO')
        self.assertEqual(result.json, {
            'site': self.url, 'project': {'id': '1', 'key': 'DEMO', 'name': 'Demonstração'}, 'issueTypes': SHOWN_TYPES,
            'boards': [shown_board(7), shown_board(8, 'scrum', 'OUTRO')], 'board': None, 'incomplete': [], 'complete': True})
        self.assertNotIn('Pessoa', result.out)
        self.assertEqual([r.path for r in self.requests], [f'{PROJECT}/DEMO/statuses', f'{PROJECT}/DEMO', AGILE])
        self.assertEqual(self.requests[2].query, {'projectKeyOrId': '1', 'maxResults': '50', 'startAt': '0'})

    def test_boards_by_page(self):
        # Com total e sem ele: a API Agile só garante isLast.
        for extra in ({}, {'total': 60}):
            self.requests.clear()
            self.project_replies()
            self.boards([board(n) for n in range(1, 51)], False, **extra)
            self.boards([board(n) for n in range(51, 61)], True, **extra)
            result = self.call('jira_project_metadata DEMO')
            self.assertEqual([b['id'] for b in result.json['boards']], list(range(1, 61)))
            self.assertEqual([r.query['startAt'] for r in self.requests[2:]], ['0', '50'])

    def test_missing_or_hidden_project(self):
        # O Jira dá a mesma resposta para os dois casos.
        self.respond(404, {'errorMessages': ['No project could be found with key DEMO.']})
        result = self.call('jira_project_metadata DEMO', 44)
        self.assertEqual(result.out, '')
        self.assertIn('não existe ou esta conta não pode vê-lo', result.err)

    def test_failures(self):
        for args in ('', '"DE MO"', 'DEMO/x', 'DEMO abc', "DEMO '{\"id\":7}'"):
            self.assertEqual(self.call(f'jira_project_metadata {args}', 10).out, '')
        self.assertEqual(self.requests, [])
        for status_code, body, code in ((401, {}, 41), (403, {}, 43), (500, {}, 100), (200, {}, 13), (200, [{'id': '1'}], 13)):
            self.respond(status_code, body)
            self.assertEqual(self.call('jira_project_metadata DEMO', code).out, '')
        # Uma falha passageira não vira resultado parcial.
        for status_code, code in ((500, 100), (401, 41)):
            self.project_replies()
            self.respond(status_code, {})
            self.assertEqual(self.call('jira_project_metadata DEMO', code).out, '')
        self.project_replies()
        self.boards([board(n) for n in range(1, 51)], False)
        self.respond(500, {})
        self.assertEqual(self.call('jira_project_metadata DEMO', 100).out, '')

    def test_without_boards(self):
        self.project_replies()
        self.boards([])
        result = self.call('jira_project_metadata DEMO').json
        self.assertEqual((result['boards'], result['board'], result['complete']), ([], None, True))

    def test_partial_result(self):
        for status_code in (400, 403, 404):
            self.project_replies()
            self.respond(status_code, {})
            result = self.call('jira_project_metadata DEMO', 14)
            self.assertEqual((result.json['boards'], result.json['incomplete'], result.json['complete']), (None, ['boards'], False))
            self.assertEqual(result.json['issueTypes'], SHOWN_TYPES)
            self.assertIn('Resultado parcial', result.err)
        # O servidor diz que há mais, mas não entrega. Com a lista cortada, não há board único.
        self.project_replies()
        self.boards([board(7)], False)
        self.boards([], False)
        result = self.call('jira_project_metadata DEMO', 14).json
        self.assertEqual((len(result['boards']), result['board'], result['incomplete']), (1, None, ['boards']))

    def test_the_only_board_is_detailed(self):
        self.project_replies()
        self.boards([board(7)])
        self.columns(('Backlog', []), ('Fazendo', [1, 3, 99]))
        self.respond(200, {'issues': [{'id': '1', 'key': 'DEMO-9', 'fields': {}}]})
        result = self.call('jira_project_metadata DEMO')
        self.assertEqual(result.json['board'], {
            **shown_board(7), 'columns': [{'name': 'Backlog', 'statuses': []}, {'name': 'Fazendo', 'statuses': [brief(TODO), brief(DOING)]}],
            'unmapped': [brief(DONE)], 'sprints': {'enabled': False, 'active': None, 'future': None}, 'backlog': True})
        self.assertNotIn('DEMO-9', result.out)
        self.assertEqual([r.path for r in self.requests[3:]], [f'{AGILE}/7/configuration', f'{SOFTWARE}/7/backlog'])
        self.assertEqual(self.requests[4].query['maxResults'], '1')

    def detail(self, kind, *replies, code=0):
        self.requests.clear()
        self.project_replies()
        self.boards([board(7, kind), board(8)])
        self.respond(200, board(7, kind))
        self.columns(('Tudo', [1, 3, 5]))
        for reply in replies:
            self.respond(*reply)
        return self.call('jira_project_metadata DEMO 7', code).json

    def test_scrum_board(self):
        sprints = {'values': [{'id': 4, 'name': 'S4', 'state': 'active'}, {'id': 5, 'name': 'S5', 'state': 'future'}], 'isLast': True}
        result = self.detail('scrum', (200, sprints))
        self.assertEqual((result['board']['sprints'], result['board']['backlog'], result['board']['unmapped']),
                         ({'enabled': True, 'active': 1, 'future': 1}, True, []))
        self.assertEqual((self.requests[-1].path, self.requests[-1].query['state']), (f'{AGILE}/7/sprint', 'active,future'))
        empty = {'values': [], 'isLast': True}
        self.assertEqual(self.detail('scrum', (200, empty))['board']['sprints'], {'enabled': True, 'active': 0, 'future': 0})

    def test_simple_board_does_not_guess(self):
        # O tipo simple não diz se há sprints nem backlog, e uma lista vazia também não.
        active = {'values': [{'id': 4, 'state': 'active'}], 'isLast': True}
        empty, issue = {'values': [], 'isLast': True}, {'issues': [{'id': '1'}]}
        for sprints, back, enabled, backlog in (((200, active), (200, issue), True, True), ((400, {}), (400, {}), False, False),
                                                ((200, empty), (200, {'issues': []}), None, None)):
            result = self.detail('simple', sprints, back)
            self.assertEqual((result['board']['sprints']['enabled'], result['board']['backlog'], result['complete']),
                             (enabled, backlog, True))

    def test_partial_board(self):
        self.project_replies()
        self.boards([board(7)])
        self.respond(403, {})
        self.respond(200, {'issues': []})
        result = self.call('jira_project_metadata DEMO', 14).json
        self.assertEqual((result['board']['columns'], result['board']['unmapped'], result['incomplete']), (None, None, ['board']))
        self.assertEqual(self.detail('simple', (403, {}), (403, {}), code=14)['incomplete'], ['board'])
        # O board pedido não existe: é erro, não recorte.
        self.project_replies()
        self.boards([board(7)])
        self.respond(404, {})
        self.assertEqual(self.call('jira_project_metadata DEMO 9', 44).out, '')


def found(key, kind, at):
    return {'id': '1', 'key': key, 'fields': {'issuetype': {'id': kind}, 'status': {'id': at['id']}}}


def option(number, name, to, screen=False):
    return {'id': str(number), 'name': name, 'to': to, 'hasScreen': screen}


class Transitions(Reading):
    def test_sample_covers_each_situation_once(self):
        self.respond(200, TYPES)
        self.respond(200, {'issues': [found('DEMO-1', '10', TODO), found('DEMO-2', '10', TODO), found('DEMO-3', '11', TODO),
                                      found('DEMO-4', '10', DOING)], 'nextPageToken': 'x'})
        self.respond(200, {'issues': [found('DEMO-5', '10', DONE)]})
        for options in ([option(21, 'Iniciar', DOING)], [option(31, 'Concluir', DONE, True)], [], [option(41, 'Fechar', DONE)]):
            self.respond(200, {'transitions': options})
        result = self.call('jira_project_transitions DEMO')
        task, sub = {'id': '10', 'name': 'Task'}, {'id': '11', 'name': 'Sub'}
        line = lambda kind, at, number, name, to, screen=False: {
            'type': kind, 'from': brief(at), 'id': str(number), 'name': name, 'to': shown(to), 'hasScreen': screen}
        self.assertEqual(result.json, {
            'project': 'DEMO',
            'transitions': [line(task, TODO, 21, 'Iniciar', DOING), line(task, DOING, 31, 'Concluir', DONE, True),
                            line(sub, TODO, 41, 'Fechar', DONE)],
            'unknown': [{'type': task, 'status': brief(DONE), 'reason': 'empty'},
                        {'type': sub, 'status': brief(DONE), 'reason': 'noIssue'}],
            'read': 4, 'complete': False})
        # Primeiro um de cada status, depois os outros tipos.
        self.assertEqual([r.path.split('/')[5] for r in self.requests[3:]], ['DEMO-1', 'DEMO-4', 'DEMO-5', 'DEMO-3'])
        self.assertNotRegex(result.out, r'DEMO-\d')
        self.assertEqual([r.query['jql'] for r in self.requests[1:3]],
                         ['project = "DEMO" ORDER BY updated DESC', 'project = "DEMO" AND status in (5) ORDER BY updated DESC'])
        self.assertEqual(self.requests[1].query['fields'], 'status,issuetype')

    def test_limit_and_unreadable(self):
        everything = [found('DEMO-1', '10', TODO), found('DEMO-2', '10', DOING), found('DEMO-3', '10', DONE)]
        self.respond(200, TYPES[:1])
        self.respond(200, {'issues': everything, 'isLast': True})
        self.respond(404, {})
        self.respond(200, {'transitions': [option(31, 'Concluir', DONE)]})
        result = self.call('jira_project_transitions 1 2')
        self.assertEqual([(u['status']['id'], u['reason']) for u in result.json['unknown']], [('1', 'unreadable'), ('5', 'limit')])
        self.assertEqual((result.json['read'], self.requests[1].query['jql']), (2, 'project = 1 ORDER BY updated DESC'))

    def test_empty_project_and_full_coverage(self):
        self.respond(200, TYPES[:1])
        self.respond(200, {'issues': [], 'isLast': True})
        result = self.call('jira_project_transitions DEMO').json
        self.assertEqual((result['transitions'], len(result['unknown']), result['read']), ([], 3, 0))
        self.respond(200, [{**TYPES[0], 'statuses': [TODO]}])
        self.respond(200, {'issues': [found('DEMO-1', '10', TODO)], 'isLast': True})
        self.respond(200, {'transitions': [option(21, 'Iniciar', DOING)]})
        self.assertTrue(self.call('jira_project_transitions DEMO').json['complete'])

    def test_failures(self):
        for args in ('', '"a b"', 'DEMO 0', 'DEMO 51', 'DEMO x'):
            self.assertEqual(self.call(f'jira_project_transitions {args}', 10).out, '')
        self.assertEqual(self.requests, [])
        self.respond(404, {})
        self.assertIn('não existe ou', self.call('jira_project_transitions DEMO', 44).err)
        self.respond(200, TYPES)
        self.respond(403, {})
        self.assertEqual(self.call('jira_project_transitions DEMO', 43).out, '')
        self.respond(200, TYPES)
        self.respond(200, {'issues': [found('DEMO-1', '10', TODO)], 'isLast': True})
        self.respond(500, {})
        self.assertEqual(self.call('jira_project_transitions DEMO', 100).out, '')


class GeneratedMemory(Case):
    """O que as leituras devolvem serve às funções que usam a memória."""

    def setUp(self):
        super().setUp()
        self.jira = Tenant(self)
        (self.project / 'nova-issue.json').write_text(json.dumps(NEW_ISSUE))

    def run_json(self, command, **env):
        result = self.run_shell(f'set -euo pipefail; {command}', env={k: json.dumps(v) for k, v in env.items()})
        self.assertOk(result)
        return result.json

    def test_readings_feed_the_helper(self):
        data = self.run_json('jira_project_metadata PROJ')
        flow = self.run_json('jira_project_transitions PROJ')
        context = {'site': data['site'], 'project': data['project']['key']}
        place = {'id': data['board']['id'], 'type': data['board']['type']}
        defaults = {**context, 'labels': ['minha-tag'], 'assignee': 'me', 'board': {**place, 'default_destination': 'board'}}
        created = self.run_json('jira_create_and_place nova-issue.json --defaults "$DEFAULTS"', DEFAULTS=defaults)
        self.assertEqual([s['state'] for s in created['steps']], ['done', 'done'])
        moved = self.run_json('jira_move_to_board "$BOARD" PROJ-124', BOARD={**place, **context})
        self.assertEqual(moved['outcome'], 'completed')
        entry, = [t for t in flow['transitions'] if t['to']['name'] == 'Code Review']
        known = {**context, 'type': entry['type']['name'], 'from': entry['from']['name'], 'to': entry['to']['name'], 'id': entry['id']}
        before = len(self.requests)
        step = self.run_json('jira_transition_to PROJ-123 "Code Review" --known "$KNOWN"', KNOWN=known)
        self.assertEqual((step['state'], step['source']), ('done', 'memory'))
        self.assertEqual([r for r in self.requests[before:] if r.method == 'GET' and r.path.endswith('/transitions')], [])

    def test_documented_memory_is_what_the_readings_say(self):
        example, *_ = fences(REFERENCES / 'setup.md', 'yaml')
        memory = yaml(example.text.replace(SITE, self.url))
        if memory is None:
            self.skipTest('Ruby não instalado: o exemplo em YAML não pode ser lido')
        data, flow = self.run_json('jira_project_metadata PROJ'), self.run_json('jira_project_transitions PROJ')
        self.assertEqual((memory['site'], {k: memory['project'][k] for k in ('id', 'key', 'name')}), (data['site'], data['project']))
        self.assertEqual((memory['board']['id'], memory['board']['type'], memory['board']['sprints']),
                         (data['board']['id'], data['board']['type'], data['board']['sprints']['enabled']))
        self.assertEqual(memory['board']['columns'],
                         [{'name': c['name'], 'statuses': [s['name'] for s in c['statuses']]} for c in data['board']['columns']])
        self.assertEqual(list(memory['issue_types'].values()),
                         [{'id': t['id'], 'name': t['name'], 'statuses': [s['name'] for s in t['statuses']]} for t in data['issueTypes']])
        self.assertEqual(list(memory['task_statuses'].values()), data['issueTypes'][0]['statuses'])
        listed = [(kind, at, t['id'], t['name'], t['to']) for kind, origins in memory['transitions'].items()
                  for at, options in origins.items() for t in options.values()]
        self.assertEqual(listed, [(t['type']['name'], t['from']['name'], t['id'], t['name'], t['to']['name']) for t in flow['transitions']])
        self.assertEqual(len(PROJ_TYPES), len(memory['issue_types']))
