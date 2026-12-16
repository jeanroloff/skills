"""Criação com destino: uma única criação, mesmo com falha depois ou sem resposta."""
import json

from harness import Case, EMAIL
from test_board import Software

ME = 'eu-1'
FIELDS = {'project': {'key': 'D'}, 'issuetype': {'name': 'Task'}, 'summary': 'Conteúdo reservado "x"'}


class Site(Software):
    """Acrescenta criação e busca ao board fictício. `fail_create` troca a próxima resposta
    de criação, e `hidden` buscas ainda não mostram as issues novas."""

    def __init__(self, case, kind='kanban'):
        super().__init__(case, kind)
        self.fail_create, self.hidden, self.hour, self.reads_fail = [], 0, 0, {}

    def born(self, fields, creator=ME, place='backlog'):
        key = f'D-{len(self.issues) + 1}'
        self.hour += 1
        self.add(key, place)
        self.issues[key].update(summary=fields['summary'], creator=creator, type=fields['issuetype'].get('name', 'Task'),
                                created=f'2026-03-{self.hour:02d}T10:00:00.000-0300', fields=fields)
        return self.issues[key]

    def core(self, item):
        issue = super().core(item)
        issue['fields'].update(summary=item['summary'], creator={'accountId': item['creator']}, created=item['created'],
                               issuetype={'id': '10', 'name': item['type'], 'subtask': False})
        return issue

    def answer(self, request):
        path = request.path
        for part, status in self.reads_fail.items():
            if request.method == 'GET' and path.endswith(part):
                return status, {}, False
        if path == '/rest/api/3/myself':
            return 200, {'accountId': ME, 'displayName': 'Eu', 'emailAddress': EMAIL}, False
        if path == '/rest/api/3/search/jql':
            assert request.query['jql'] == 'project = "D" AND creator = currentUser() ORDER BY created DESC'
            found = sorted((i for i in self.issues.values() if i['creator'] == ME), key=lambda i: i['created'], reverse=True)
            if self.hidden > 0:
                self.hidden -= 1
                found = [i for i in found if not i.get('new')]
            size = int(request.query['maxResults'])
            return 200, {'issues': [self.core(i) for i in found[:size]], 'isLast': len(found) <= size,
                         **({'nextPageToken': 'x'} if len(found) > size else {})}, False
        if path == '/rest/api/3/issue':
            status, applied, drop = self.fail_create.pop(0) if self.fail_create else (201, True, False)
            body = {}
            if applied:
                item = self.born(request.json['fields'])
                item['new'] = True
                body = {'id': item['id'], 'key': item['key'], 'self': f'https://exemplo.test/{item["id"]}'}
            return status, body, drop
        return super().answer(request)


class Flow(Case):
    def setUp(self):
        super().setUp()
        self.jira = Site(self)
        self.write(FIELDS)

    def write(self, fields, **extra):
        (self.project / 'nova.json').write_text(json.dumps({'fields': fields, **extra}, ensure_ascii=False))

    def create(self, args='--board 7', code=0, setup='', **env):
        result = self.run_shell(f'set -euo pipefail\n{setup}\njira_create_and_place nova.json {args}', env=env)
        self.assertFailed(result, code)
        return result

    def resume(self, previous, args='--board 7', **kwargs):
        (self.project / 'anterior.json').write_text(previous if isinstance(previous, str) else json.dumps(previous))
        return self.create(f'{args} --resume anterior.json', **kwargs)

    def states(self, result):
        return tuple(s['state'] for s in result.json['steps'])

    def defaults(self, **changes):
        return json.dumps({'site': self.url, 'project': 'D', 'labels': ['api', 'ação'], 'assignee': 'me',
                           'board': {'id': 7, 'type': 'kanban', 'default_destination': 'board'}, **changes})

    @property
    def creations(self):
        return [r for r in self.requests if r.method == 'POST' and r.path == '/rest/api/3/issue']

    @property
    def moves(self):
        return [r for r in self.requests if r.method == 'POST' and '/agile/' in r.path]


class Create(Flow):
    def test_create_and_move(self):
        result = self.create()
        report = result.json
        self.assertEqual(self.states(result), ('done', 'done'))
        self.assertEqual((report['operation'], report['outcome'], report['target']['key'], report['target']['id']),
                         ('create-and-place', 'completed', 'D-1', '1001'))
        self.assertEqual(report['steps'][0], {'step': 'create', 'state': 'done', 'code': 0, 'key': 'D-1', 'id': '1001'})
        self.assertEqual(report['steps'][1]['issues'][0]['place'], 'board')
        self.assertEqual((len(self.creations), self.moves[0].json), (1, {'issues': ['D-1']}))
        self.assertIn('"key": "D-1"', result.err)
        self.assertNotIn('reservado', result.out)

    def test_without_destination_or_in_the_backlog(self):
        for args, reason in (('', 'notRequested'), ('--backlog', 'leftInBacklog'),
                             ('--backlog --defaults "$DEFAULTS"', 'leftInBacklog')):
            self.requests.clear()
            result = self.create(args, DEFAULTS=self.defaults())
            self.assertEqual((self.states(result), result.json['steps'][1]['reason']), (('done', 'skipped'), reason))
            self.assertEqual([r for r in self.requests if '/agile/' in r.path or '/software/' in r.path], [])

    def test_issue_that_is_born_on_the_board(self):
        born = self.jira.born
        self.jira.born = lambda fields: born(fields, place='board')
        self.assertEqual((self.states(self.create()), self.moves), (('done', 'skipped'), []))

    def test_defaults_fill_only_what_was_not_asked(self):
        self.create('--defaults "$DEFAULTS"', DEFAULTS=self.defaults())
        sent = self.creations[0].json['fields']
        self.assertEqual((sent['labels'], sent['assignee'], len(self.moves)), (['api', 'ação'], {'id': ME}, 1))
        for explicit in ({'labels': ['outra'], 'assignee': {'id': 'conta-2'}}, {'labels': [], 'assignee': None}):
            self.requests.clear()
            self.write({**FIELDS, **explicit})
            self.create('--defaults "$DEFAULTS"', DEFAULTS=self.defaults())
            self.assertEqual({k: self.creations[0].json['fields'][k] for k in explicit}, explicit)

    def test_default_destination(self):
        for board, moved in (({'id': 7}, 1), ({'id': 7, 'default_destination': 'backlog'}, 0), (None, 0)):
            self.requests.clear()
            self.create('--defaults "$DEFAULTS"', DEFAULTS=self.defaults(board=board))
            self.assertEqual(len(self.moves), moved)
        # O board pedido prevalece sobre o da memória.
        self.requests.clear()
        self.create('--board 7 --defaults "$DEFAULTS"', DEFAULTS=self.defaults(board={'id': 99, 'default_destination': 'backlog'}))
        self.assertEqual(self.moves[0].path, '/rest/agile/1.0/board/7/issue')

    def test_defaults_from_another_context_are_refused(self):
        for changes in ({'site': 'https://outro.atlassian.net'}, {'project': 'OUTRO'}, {'site': None}, {'label': ['x']},
                        {'labels': ['a b']}, {'assignee': 'conta-2'}, {'board': {'id': 'x'}}, {'board': {'id': 7, 'nome': 'x'}},
                        {'board': {'id': 7, 'default_destination': 'sprint'}}):
            self.assertEqual(self.create('--defaults "$DEFAULTS"', 10, DEFAULTS=self.defaults(**changes)).out, '')
        self.write({**FIELDS, 'project': {'id': '1'}})
        self.assertIn('fields.project.key', self.create('--defaults "$DEFAULTS"', 10, DEFAULTS=self.defaults()).err)
        self.assertEqual(self.requests, [])

    def test_plan_only_reads(self):
        result = self.create('--plan --defaults "$DEFAULTS"', DEFAULTS=self.defaults())
        self.assertEqual((self.states(result), result.json['outcome'], self.writes), (('pending', 'pending'), 'planned', []))
        steps = result.json['steps']
        self.assertEqual(steps[0]['payload']['fields'], {**FIELDS, 'labels': ['api', 'ação'], 'assignee': {'id': ME}})
        self.assertIn('primeira coluna', steps[1]['effects'][0])
        self.assertEqual(result.json['target']['board']['name'], 'Board')

    def test_unreachable_board_stops_before_the_creation(self):
        self.jira.board_status = 404
        self.assertEqual((self.create(code=44).out, self.writes), ('', []))
        self.jira.board_status = 200
        self.assertFailed(self.run_shell('jira_create_and_place nova.json --board "$B"', env={'B': json.dumps(
            {'id': 7, 'type': 'scrum', 'site': self.url, 'project': 'D'})}), 16)
        self.assertEqual(self.writes, [])

    def test_reading_failure_before_the_creation(self):
        for part in ('/board/7', '/search/jql'):
            for status, code in ((403, 43), (500, 11)):
                self.jira.reads_fail = {part: status}
                self.assertEqual(self.create(code=code).out, '')
        self.assertEqual(self.writes, [])

    def test_rejected_creation(self):
        self.jira.fail_create = [(400, False, False)]
        first = self.create(code=40)
        self.assertEqual((self.states(first), len(self.creations)), (('failed', 'pending'), 1))
        # Corrigida a causa no Jira, a retomada procura e só então cria.
        second = self.resume(first.out)
        self.assertEqual((self.states(second), len(self.creations)), (('done', 'done'), 2))

    def test_invalid_arguments(self):
        for args in ('--board', '--board ""', '--board x', '--board 7 --backlog', '--backlog --board 7', 'outro.json', '--defaults x',
                     '--resend create', '--resume nada.json', '--resume /dev/null --resend comment', '--plana'):
            self.assertEqual(self.create(args, 10).out, '')
        self.assertFailed(self.run_shell('set -u; jira_create_and_place --board 7'), 10)
        self.write({**FIELDS, 'summary': ''})
        self.create(code=10)
        self.assertEqual(self.requests, [])


class Resume(Flow):
    def test_created_then_board_failure_then_resume(self):
        """Critério de aceite da etapa: um único POST de criação do começo ao fim."""
        self.jira.fail = [(500, [], {}, False)]
        first = self.create(code=100)
        self.assertEqual((self.states(first), first.json['target']['key']), (('done', 'uncertain'), 'D-1'))
        self.jira.fail = []
        second = self.resume(first.out, code=12)
        self.assertEqual((self.states(second), len(self.moves)), (('skipped', 'uncertain'), 1))
        third = self.resume(second.out, '--board 7 --resend move')
        self.assertEqual((self.states(third), third.json['target']['key']), (('skipped', 'done'), 'D-1'))
        self.assertEqual((len(self.creations), len(self.moves), len(self.jira.issues)), (1, 2, 1))

    def test_rejected_move_is_resumed_directly(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.create(code=43)
        self.assertEqual(self.states(first), ('done', 'failed'))
        self.assertEqual(self.states(self.resume(first.out)), ('skipped', 'done'))
        self.assertEqual((len(self.creations), len(self.moves)), (1, 2))

    def test_board_reading_failure_after_the_creation(self):
        self.jira.reads_fail = {'/board/7/backlog': 503}
        first = self.create(code=11)
        self.assertEqual((self.states(first), first.json['target']['key'], self.moves), (('done', 'failed'), 'D-1', []))
        self.jira.reads_fail = {}
        self.assertEqual(self.states(self.resume(first.out)), ('skipped', 'done'))
        self.assertEqual(len(self.creations), 1)

    def test_unknown_creation_is_found_and_continued(self):
        for reply in ((201, True, True), (502, True, False)):
            self.jira = Site(self)
            self.requests.clear()
            self.jira.fail_create = [reply]
            first = self.create(code=12 if reply[2] else 102)
            self.assertEqual((self.states(first), self.moves), (('uncertain', 'pending'), []))
            self.assertIn('antes de qualquer nova criação', first.err)
            self.jira.hidden = 2
            second = self.resume(first.out)
            self.assertEqual((self.states(second), second.json['target']['key']), (('done', 'done'), 'D-1'))
            self.assertEqual((len(self.creations), len(self.moves)), (1, 1))

    def test_unknown_creation_not_found_is_never_repeated_alone(self):
        self.jira.fail_create = [(201, False, True)]
        result = self.create(code=12)
        for _ in range(2):
            result = self.resume(result.out, code=12)
            self.assertEqual(self.states(result), ('uncertain', 'pending'))
            self.assertIn('--resend create', result.err)
        self.assertEqual(len(self.creations), 1)
        self.assertEqual(self.states(self.resume(result.out, '--board 7 --resend create')), ('done', 'done'))
        self.assertEqual(len(self.creations), 2)

    def test_any_doubt_blocks_a_new_creation(self):
        self.jira.fail_create = [(201, True, True)]
        first = self.create(code=12)
        self.jira.born(FIELDS)  # outra igual, feita à mão
        for args in ('--board 7', '--board 7 --resend create'):
            result = self.resume(first.out, args, code=12)
            self.assertEqual(self.states(result), ('uncertain', 'pending'))
            self.assertEqual([c['key'] for c in result.json['steps'][0]['candidates']], ['D-2', 'D-1'])
        del self.jira.issues['D-2']
        self.jira.issues['D-1']['type'] = 'Bug'
        self.resume(first.out, '--board 7 --resend create', code=12)
        self.assertEqual((len(self.creations), self.moves), (1, []))

    def test_older_issue_with_the_same_summary(self):
        self.jira.born(FIELDS)
        for _ in range(3):
            self.jira.born({**FIELDS, 'summary': 'outra'})
        self.jira.fail_create = [(201, False, True)]
        first = self.create(code=12)
        # Criada dias antes: não é a desta execução, e nada indica que esta exista.
        self.assertEqual(self.states(self.resume(first.out, code=12)), ('uncertain', 'pending'))
        # Criada no mesmo dia da marca: pode ser a de outro pedido, e a dúvida bloqueia.
        self.jira.issues['D-1']['created'] = self.jira.issues['D-4']['created'].replace('T10', 'T09')
        result = self.resume(first.out, '--board 7 --resend create', code=12)
        self.assertEqual(result.json['steps'][0]['candidates'], [{'key': 'D-1', 'id': '1001'}])
        self.assertEqual(len(self.creations), 1)

    def test_outdated_report_does_not_create_again(self):
        self.jira.fail_create = [(403, False, False)]
        first = self.create(code=43)
        self.assertEqual(self.states(self.resume(first.out)), ('done', 'done'))
        self.assertEqual(self.states(self.resume(first.out)), ('done', 'skipped'))
        self.assertEqual((len(self.creations), len(self.jira.issues)), (2, 1))

    def test_created_issue_is_checked_before_the_move(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.create(code=43)
        self.jira.issues['D-1']['place'] = 'backlog'
        other = self.jira.born({**FIELDS, 'summary': 'de outra pessoa'}, creator='outra')
        self.requests.clear()
        # Evidência adulterada apontando para outra issue.
        forged = json.loads(first.out)
        forged['steps'][0].update(key=other['key'], id=other['id'])
        self.assertEqual(self.states(self.resume(forged, code=16)), ('failed', 'failed'))
        # A issue mudou de resumo ou a leitura falhou: nem criar, nem mover, em retomadas seguidas.
        result, self.jira.issues['D-1']['summary'] = first, 'editado'
        for _ in range(2):
            result = self.resume(result.out, code=16)
            self.assertEqual((result.json['steps'][0]['key'], result.json['steps'][0]['priorState']), ('D-1', 'done'))
        self.jira.reads_fail = {'/issue/D-1': 500}
        for _ in range(2):
            result = self.resume(result.out, code=11)
        self.assertEqual(self.writes, [])
        # Restabelecida, a retomada continua de onde parou.
        self.jira.reads_fail, self.jira.issues['D-1']['summary'] = {}, FIELDS['summary']
        self.assertEqual(self.states(self.resume(result.out)), ('skipped', 'done'))
        self.assertEqual(self.creations, [])

    def test_deleted_issue_is_not_recreated(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.create(code=43)
        self.jira.issues.clear()
        self.requests.clear()
        result = first
        for _ in range(2):
            result = self.resume(result.out, code=16)
        self.assertEqual((result.json['steps'][0]['key'], self.writes), ('D-1', []))

    def test_evidence_of_another_request(self):
        first = self.create().json
        self.requests.clear()
        for wrong, args in (({**first, 'site': 'https://outro.test'}, '--board 7'), (first, '--backlog'), (first, '--board 8'),
                            ({**first, 'operation': 'create-issue'}, '--board 7')):
            self.assertEqual(self.resume(wrong, args, code=10).out, '')
        self.write({**FIELDS, 'summary': 'outro'})
        self.assertEqual(self.resume(first, code=10).out, '')
        self.assertEqual(self.writes, [])

    def test_key_is_kept_when_nothing_else_runs(self):
        # O jq deixa de funcionar assim que a criação responde.
        setup = '''eval "$(declare -f _jira_create_send | sed '1s/_jira_create_send/original/')"
            _jira_create_send() { local c=0; original "$@" || c=$?; touch "$TMPDIR/quebrado"; return $c; }
            jq() { if [ -e "$TMPDIR/quebrado" ]; then return 5; fi; command jq "$@"; }'''
        first = self.create(code=10, setup=setup)
        self.assertIn('"key": "D-1"', first.err)
        self.assertEqual((self.states(first), first.json['steps'][0]['response']['key']), (('done', 'pending'), 'D-1'))
        (self.tmpdir / 'quebrado').unlink()
        self.assertEqual(self.states(self.resume(first.out)), ('skipped', 'done'))
        self.assertEqual(len(self.creations), 1)

    def test_plan_of_a_resume(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.create(code=43)
        self.requests.clear()
        result = self.resume(first.out, '--board 7 --plan')
        self.assertEqual((self.states(result), self.writes), (('skipped', 'pending'), []))
        self.assertNoSecret(result)
