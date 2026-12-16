"""Onde as issues estão em relação ao board."""
import json
import re
import urllib.parse

from harness import Case
from test_transitions import DOING, DONE, TODO
from test_transport import ISSUE


class Software:
    """Jira Software fictício. Cada issue está em board, backlog, future (sprint futuro), none
    ou sN, o sprint de ID N. Em um board Scrum, board é o sprint ativo 4, e future é o sprint 5.
    Uma issue `hidden` tem status sem coluna: está no sprint, mas não no board. `lag` leituras de listagem ainda mostram o lugar anterior, como faria o índice
    atrasado, e `stale` faz o mesmo só enquanto a leitura não é reconciliada."""

    def __init__(self, case, kind='kanban', keys=()):
        self.case, self.kind, self.issues = case, kind, {}
        self.visible, self.reconcile, self.backlog, self.lag, self.stale = True, True, True, 0, False
        self.page, self.fail, self.ignore_moves, self.board_status = 50, [], False, 200
        self.sprints = [{'id': 4, 'name': 'Sprint 4', 'state': 'active'}, {'id': 5, 'name': 'Sprint 5', 'state': 'future'}]
        for number, key in enumerate(keys, 1):
            self.add(key, 'backlog', number)
        case.receive = self.receive

    def add(self, key, place, number=None, status=TODO, shown=None):
        known = self.issues.get(key)
        number = known['id'] if known else str(1000 + (number or len(self.issues) + 1))
        self.issues[key] = {'key': key, 'id': number, 'place': place, 'shown': shown or place, 'status': status}

    def receive(self, request):
        with self.case.lock:
            self.case.requests.append(request)
            status, body, drop = self.answer(request)
        return status, b'' if body is None else json.dumps(body, ensure_ascii=False).encode(), {}, drop

    def core(self, item):
        project = {'id': '1', 'key': item['key'].split('-')[0]}
        return {**ISSUE, 'id': item['id'], 'key': item['key'],
                'fields': {**ISSUE['fields'], 'status': item['status'], 'project': project}}

    def listed(self, item, kind, query):
        ids = query.get('reconcileIssues', [])
        place = item['shown'] if self.lag > 0 or (self.stale and item['id'] not in ids) else item['place']
        if place == 'none':
            return None
        number = {'future': 5, 'board': 4 if self.kind == 'scrum' else None}.get(place, int(place[1:]) if place[1:].isdigit() else None)
        sprint = next(({**s} for s in self.sprints if s['id'] == number), None)
        if (kind == 'backlog' and place != 'backlog') or (kind.isdigit() and number != int(kind)):
            return None
        if kind == 'issue' and item.get('hidden'):
            return None
        return {'id': item['id'], 'key': item['key'], 'fields': {'status': item['status'], 'sprint': sprint}}

    def answer(self, request):
        path = request.path
        query = urllib.parse.parse_qs(request.raw_query)
        if path == '/rest/agile/1.0/board/7/sprint':
            if self.kind == 'kanban':
                return 400, {'errorMessages': ['The board does not support sprints']}, False
            states = query['state'][0].split(',')
            return 200, {'values': [{**s, 'self': 'x', 'goal': 'meta reservada'} for s in self.sprints if s['state'] in states],
                         'isLast': True}, False
        if path.startswith(('/rest/software/1.0/board/7/', '/rest/software/1.0/sprint/')):
            kind = path.rsplit('/', 1)[1] if '/board/' in path else path.split('/')[5]
            if ('reconcileIssues' in query and not self.reconcile) or (kind == 'backlog' and not self.backlog):
                return 400, {'errorMessages': ['parâmetro recusado']}, False
            assert len(query.get('reconcileIssues', [])) <= 50
            wanted = re.findall(r'"([^"]+)"', query['jql'][0]) if 'jql' in query else list(self.issues)
            items = [self.listed(self.issues[k], kind, query) for k in wanted if k in self.issues] if self.visible else []
            items = [i for i in items if i]
            start = int(query.get('nextPageToken', ['0'])[0])
            end = start + min(self.page, int(query.get('maxResults', ['50'])[0]))
            if kind == 'backlog' and end >= len(items):
                self.lag -= 1
            return 200, {'issues': items[start:end], 'isLast': end >= len(items),
                         **({'nextPageToken': str(end)} if end < len(items) else {})}, False
        if path == '/rest/agile/1.0/board/7':
            return self.board_status, {'id': 7, 'name': 'Board', 'type': self.kind, 'location': {'projectKey': 'D'}}, False
        if path == '/rest/api/3/issue/bulkfetch':
            found = [i for k in request.json['issueIdsOrKeys'] for i in self.issues.values() if k in (i['key'], i['id'])]
            return 200, {'issues': [self.core(i) for i in sorted(found, key=lambda i: int(i['id']))], 'issueErrors': []}, False
        if request.method == 'GET':
            item = self.issues.get(path.rsplit('/', 1)[1])
            return (200, self.core(item), False) if item else (404, {}, False)
        return self.move(request)

    def move(self, request):
        status, applied, body, drop = self.fail.pop(0) if self.fail else (204, None, None, False)
        target = 'board' if '/board/' in request.path else 'backlog'
        if '/sprint/' in request.path:
            number = int(request.path.split('/')[5])
            if all(s['id'] != number or s['state'] == 'closed' for s in self.sprints):
                return 404, {'errorMessages': ['Sprint does not exist']}, False
            target = {4: 'board', 5: 'future'}.get(number, f's{number}')
        for key in request.json['issues']:
            item = self.issues.get(key)
            if item and not self.ignore_moves and (applied is None or key in applied):
                item['shown'], item['place'] = item['place'], target
                if target == 'board' and self.kind == 'kanban':
                    item['status'] = DOING
        return status, body, drop


def numbered(count):
    return [f'D-{n}' for n in range(1, count + 1)]


class Places(Case):
    def places(self, args, code=0, **env):
        result = self.run_shell(f'set -euo pipefail; jira_board_places {args}', env=env)
        self.assertFailed(result, code)
        self.assertEqual(self.writes, [])
        return result

    def where(self, result):
        return {i['key']: i['place'] for i in result.json['issues']}

    def test_board_listing_alone_is_not_proof(self):
        # A listagem do board também traz o que está no backlog.
        jira = Software(self)
        for key, place in (('D-1', 'board'), ('D-2', 'backlog'), ('D-3', 'future')):
            jira.add(key, place)
        result = self.places('7 "d-1, D-2 D-3,D-1"')
        self.assertEqual(self.where(result), {'D-1': 'board', 'D-2': 'backlog', 'D-3': 'sprint'})
        self.assertEqual(result.json['board'], {'id': 7, 'name': 'Board', 'type': 'kanban', 'project': 'D'})
        self.assertEqual((result.json['complete'], result.json['notFound']), (True, []))
        self.assertEqual(result.json['issues'][1]['status'], {'id': '1', 'name': 'A fazer', 'category': 'indeterminate'})
        listing = [r for r in self.requests if '/software/' in r.path]
        self.assertEqual([r.path.rsplit('/', 1)[1] for r in listing], ['issue', 'backlog'])
        query = urllib.parse.parse_qs(listing[0].raw_query)
        self.assertEqual(query['jql'], ['key in ("D-1","D-2","D-3")'])
        self.assertEqual(query['reconcileIssues'], ['1001', '1002', '1003'])
        self.assertEqual(query['fields'], ['status,sprint'])

    def test_scrum_needs_an_active_sprint(self):
        jira = Software(self, 'scrum')
        jira.add('D-1', 'board')
        jira.add('D-2', 'fora', status=DONE)
        self.assertEqual(self.where(self.places('7 D-1,D-2')), {'D-1': 'board', 'D-2': 'outside'})

    def test_four_kinds_of_empty_answer(self):
        # Ausência comprovada: outra issue do board aparece, a leitura é reconciliada.
        jira = Software(self)
        jira.add('D-1', 'none')
        jira.add('D-2', 'board')
        self.assertEqual(self.where(self.places('7 D-1')), {'D-1': 'absent'})
        # Falta de visibilidade: o board não mostra nenhuma issue para esta conta.
        jira.visible = False
        issue = self.places('7 D-2', 14).json['issues'][0]
        self.assertEqual((issue['place'], issue['reason']), ('unknown', 'visibility'))
        # Índice possivelmente atrasado: sem reconcileIssues não há prova.
        jira.visible, jira.reconcile = True, False
        result = self.places('7 D-1', 14)
        self.assertEqual((result.json['issues'][0]['reason'], result.json['reconciled']), ('indexing', False))
        # Issue inexistente ou sem permissão.
        jira.reconcile = True
        result = self.places('7 D-99,D-2', 14)
        self.assertEqual((result.json['notFound'], self.where(result), result.json['complete']), (['D-99'], {'D-2': 'board'}, False))

    def test_lag_is_awaited_for_a_limited_time(self):
        jira = Software(self)
        jira.add('D-1', 'board', shown='backlog')
        jira.add('D-2', 'board')
        jira.lag = 2
        result = self.places('7 D-1,D-2 board')
        self.assertEqual((self.where(result), result.json['reads']), ({'D-1': 'board', 'D-2': 'board'}, 3))
        self.assertEqual(self.sleeps, [1, 2])
        # Só a issue pendente é relida.
        self.assertEqual(self.requests[-1].query['jql'], 'key in ("D-1")')
        jira.lag = 99
        result = self.places('7 D-1 board', 14)
        self.assertEqual((self.where(result), result.json['reads'], result.json['complete']), ({'D-1': 'backlog'}, 4, False))
        self.assertEqual(self.sleeps[2:], [1, 2, 4])

    def test_reconciled_reading_avoids_the_wait(self):
        jira = Software(self)
        jira.add('D-1', 'board', shown='none')
        jira.stale = True
        self.assertEqual(self.where(self.places('7 D-1 board')), {'D-1': 'board'})
        self.assertEqual(self.sleeps, [])

    def test_attempts_setting(self):
        jira = Software(self)
        jira.add('D-1', 'backlog')
        self.places('7 D-1 board', 14, JIRA_VERIFY_ATTEMPTS='1')
        self.assertEqual(self.sleeps, [])
        self.places('7 D-1 board', 14, JIRA_VERIFY_ATTEMPTS='900')
        self.assertEqual(self.sleeps, [1, 2, 4] + [8] * 6)
        self.assertEqual(self.places('7 D-1 board', 10, JIRA_VERIFY_ATTEMPTS='x').out, '')

    def test_pages_and_lots(self):
        jira = Software(self, keys=numbered(51))
        jira.page = 20
        result = self.places(f'7 {",".join(numbered(51))} backlog')
        self.assertEqual(list(self.where(result)), numbered(51))
        sizes = [len(urllib.parse.parse_qs(r.raw_query)['reconcileIssues']) for r in self.requests if '/software/' in r.path]
        self.assertEqual(sizes, [50] * 6 + [1] * 2)

    def test_cut_listing_proves_nothing(self):
        jira = Software(self)
        jira.add('D-1', 'board')
        answer = jira.answer

        def cut(request):
            status, body, drop = answer(request)
            return status, {**body, 'issues': [], 'isLast': False} if '/software/' in request.path else body, drop
        jira.answer = cut
        issue = self.places('7 D-1', 14, JIRA_VERIFY_ATTEMPTS='1').json['issues'][0]
        self.assertEqual((issue['place'], issue['reason']), ('unknown', 'incomplete'))

    def test_unreadable_backlog_proves_nothing(self):
        jira = Software(self)
        jira.add('D-1', 'board')
        jira.backlog = False
        issue = self.places('7 D-1', 14, JIRA_VERIFY_ATTEMPTS='1').json['issues'][0]
        self.assertEqual((issue['place'], issue['reason']), ('unknown', 'backlog'))

    def test_issue_that_changed_key(self):
        jira = Software(self)
        jira.add('NOVO-8', 'board')
        jira.issues['D-1'] = jira.issues['NOVO-8']
        result = self.places('7 D-1')
        self.assertEqual((result.json['issues'][0]['key'], result.json['issues'][0]['asked']), ('NOVO-8', 'D-1'))

    def test_board_from_memory(self):
        Software(self).add('D-1', 'board')
        board = {'id': 7, 'type': 'Kanban', 'site': self.url + '/', 'project': 'D'}
        self.places('"$BOARD" D-1', BOARD=json.dumps(board))
        self.requests.clear()
        for changes in ({'site': 'https://outro.atlassian.net'}, {'site': None}, {'project': None}, {'id': 'x'}, {'id': None}):
            self.assertEqual(self.places('"$BOARD" D-1', 10, BOARD=json.dumps({**board, **changes})).out, '')
        self.assertEqual(self.requests, [])
        result = self.places('"$BOARD" D-1', 16, BOARD=json.dumps({**board, 'type': 'scrum'}))
        self.assertIn('memória', result.err)

    def test_failures(self):
        for args in ('', '7', '7 ""', '7 " , "', 'sete D-1', '7 "D-1;x"', '7 D-1 sprint', '"[7]" D-1', '7/8 D-1'):
            self.assertEqual(self.places(args, 10).out, '')
        self.assertEqual(self.requests, [])
        Software(self).board_status = 404
        self.assertEqual(self.places('7 D-1', 44).out, '')
