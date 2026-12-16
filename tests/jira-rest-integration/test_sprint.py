"""Sprints: leitura dos ativos e futuros e entrada de issues em um deles."""
import json

from harness import Case
from test_board import Software, numbered
from test_create_flow import FIELDS, Site
from test_move import Move

ACTIVE, FUTURE = {'id': 4, 'name': 'Sprint 4', 'state': 'active'}, {'id': 5, 'name': 'Sprint 5', 'state': 'future'}
SPRINT = '/rest/agile/1.0/sprint'


class Listing(Case):
    def sprints(self, args='7', code=0):
        result = self.run_shell(f'set -euo pipefail; jira_board_sprints {args}')
        self.assertFailed(result, code)
        self.assertEqual(self.writes, [])
        return result

    def test_active_and_future(self):
        jira = Software(self, 'scrum')
        jira.sprints.append({'id': 3, 'name': 'Sprint 3', 'state': 'closed'})
        result = self.sprints()
        self.assertEqual(result.json, {
            'board': {'id': 7, 'name': 'Board', 'type': 'scrum', 'project': 'D'},
            'sprints': [{**s, 'startDate': None, 'endDate': None} for s in (ACTIVE, FUTURE)], 'complete': True})
        self.assertNotIn('meta reservada', result.out)
        self.assertEqual(self.requests[-1].query['state'], 'active,future')
        jira.sprints = []
        self.assertEqual(self.sprints().json['sprints'], [])

    def test_board_without_sprints(self):
        Software(self, 'kanban')
        result = self.sprints(code=16)
        self.assertEqual(result.out, '')
        self.assertIn('não aceita sprints', result.err)

    def test_failures(self):
        for args in ('', 'x', "'{\"id\":7}'"):
            self.assertEqual(self.sprints(args, 10).out, '')
        self.assertEqual(self.requests, [])
        jira = Software(self, 'scrum')
        jira.board_status = 404
        self.assertEqual(self.sprints(code=44).out, '')


class ToSprint(Move):
    function = 'jira_move_to_sprint'

    def setUp(self):
        super().setUp()
        self.jira = Software(self, 'scrum', numbered(3))

    def test_move_to_the_active_sprint(self):
        result = self.move('7 active d-2,D-1,D-2')
        self.assertEqual((self.writes[0].path, self.writes[0].json), (f'{SPRINT}/4/issue', {'issues': ['D-2', 'D-1']}))
        report = result.json
        self.assertEqual((report['operation'], report['outcome'], report['target']['sprint']), ('move-to-sprint', 'completed', ACTIVE))
        self.assertEqual(report['request'], {'board': '7', 'sprint': 'active', 'issues': ['D-2', 'D-1']})
        first = self.step(result)['issues'][0]
        self.assertEqual((first['state'], first['place'], first['sprint']), ('done', 'board', ACTIVE))
        self.assertNotIn('previousSprint', first)

    def test_sprint_by_id(self):
        result = self.move('7 5 D-1')
        self.assertEqual((self.writes[0].path, result.json['target']['sprint'], result.json['request']['sprint']),
                         (f'{SPRINT}/5/issue', FUTURE, '5'))
        self.assertEqual((self.states(result), self.step(result)['issues'][0]['place']), ({'D-1': ('done', 0)}, 'sprint'))

    def test_already_there_sends_nothing(self):
        self.jira.add('D-1', 'board')
        result = self.move('7 active D-1')
        self.assertEqual((self.states(result), self.step(result)['state'], self.lots), ({'D-1': ('skipped', 0)}, 'skipped', []))

    def test_zero_keys_and_bad_arguments(self):
        for args in ('7 active', '7 active ""', '7 D-1', '7 ativo D-1', '7 -4 D-1', '7 active D-1 D-2', 'x active D-1', '',
                     '7 active D-1 --resend move', '7 active D-1 --resume', '7 active D-1 --plana'):
            self.assertEqual(self.move(args, 10).out, '')
        self.assertEqual(self.requests, [])

    def test_lots_of_fifty(self):
        for count, sizes in ((1, [1]), (50, [50]), (51, [50, 1])):
            self.requests.clear()
            self.jira = Software(self, 'scrum', numbered(count))
            result = self.move(f'7 active "{" ".join(numbered(count) + ["D-1"])}"')
            self.assertEqual([len(lot) for lot in self.lots], sizes)
            self.assertEqual(sum(self.lots, []), numbered(count))
            self.assertEqual(set(self.states(result).values()), {('done', 0)})
            self.assertEqual({r.path for r in self.writes}, {f'{SPRINT}/4/issue'})

    def test_no_active_sprint(self):
        self.jira.sprints = [FUTURE]
        for mode in ('', '--plan '):
            result = self.move(f'{mode}7 active D-1', 16)
            self.assertEqual(result.out, '')
            self.assertIn('5 (Sprint 5, future)', result.err)
        self.jira.sprints = []
        self.assertIn('nenhum', self.move('7 active D-1', 16).err)
        self.assertEqual(self.lots, [])

    def test_two_active_sprints(self):
        self.jira.sprints = [ACTIVE, {'id': 6, 'name': 'Sprint\x1b 6', 'state': 'active'}, FUTURE]
        result = self.move('7 active D-1', 16)
        self.assertEqual((result.out, self.lots), ('', []))
        self.assertIn('4 (Sprint 4, active); 6 (Sprint  6, active); 5 (Sprint 5, future)', result.err)
        # A escolha do usuário resolve.
        chosen = self.move('7 6 D-1')
        self.assertEqual((self.writes[0].path, self.states(chosen), chosen.json['target']['sprint']['id']),
                         (f'{SPRINT}/6/issue', {'D-1': ('done', 0)}, 6))

    def test_sprint_that_cannot_receive(self):
        self.jira.sprints.append({'id': 3, 'name': 'Sprint 3', 'state': 'closed'})
        for number in ('3', '99'):
            result = self.move(f'7 {number} D-1', 16)
            self.assertEqual(result.out, '')
            self.assertIn('não é um sprint ativo ou futuro', result.err)
        self.jira.kind = 'kanban'
        self.assertIn('não aceita sprints', self.move('7 active D-1', 16).err)
        self.assertEqual(self.lots, [])

    def test_leaving_another_sprint_needs_authorization(self):
        self.jira.add('D-1', 'future')
        for mode in ('', '--plan '):
            result = self.move(f'{mode}7 active D-1,D-2', 16)
            self.assertEqual([i.get('reason') for i in self.step(result)['issues']], ['sprintRemoval', None])
            self.assertIn('--allow-sprint-removal', result.err)
            self.assertEqual(self.step(result)['issues'][0]['sprint'], FUTURE)
        # Sem a autorização, só a que não sai de sprint nenhum foi movida.
        self.assertEqual(self.lots, [['D-2']])
        plan = self.move('--plan 7 active D-1,D-3 --allow-sprint-removal')
        self.assertIn('saem dele', self.step(plan)['effects'][0])
        result = self.move('7 active D-1,D-3 --allow-sprint-removal')
        first = self.step(result)['issues'][0]
        self.assertEqual((first['state'], first['sprint'], first['previousSprint']), ('done', ACTIVE, FUTURE))
        self.assertEqual(self.lots[-1], ['D-1', 'D-3'])

    def test_plan_only_reads(self):
        self.jira = Software(self, 'scrum', numbered(51))
        for args in ('--plan 7 active {}', '7 active {} --plan'):
            result = self.move(args.format(','.join(numbered(51))))
            step = self.step(result)
            self.assertEqual((result.json['mode'], result.json['outcome'], result.json['target']['sprint']), ('plan', 'planned', ACTIVE))
            self.assertEqual([(lot['code'], len(lot['issues'])) for lot in step['lots']], [(None, 50), (None, 1)])
            self.assertIn('escopo', step['effects'][0])
        self.assertEqual(self.lots, [])

    def test_issue_in_a_status_without_column(self):
        # Está no sprint, mas o board não a mostra: a leitura do sprint é a prova.
        self.jira.issues['D-2']['hidden'] = True
        result = self.move('7 active D-2')
        moved = self.step(result)['issues'][0]
        self.assertEqual((moved['state'], moved['place'], moved['sprint']), ('done', 'absent', ACTIVE))
        self.assertEqual(self.sleeps, [])
        self.jira.issues['D-3']['place'] = 'board'
        self.jira.issues['D-3']['hidden'] = True
        self.assertEqual(self.states(self.move('7 active D-3')), {'D-3': ('skipped', 0)})

    def test_ineligible_issues(self):
        self.jira.add('D-4', 'none')
        self.jira.add('E-1', 'backlog')
        board = {'id': '7', 'type': 'scrum', 'site': self.url, 'project': 'D'}
        result = self.move('"$BOARD" active D-1,D-4,E-1,D-99', 16, BOARD=json.dumps(board))
        self.assertEqual(self.lots, [['D-1']])
        self.assertEqual(self.states(result), {'D-1': ('done', 0), 'D-4': ('failed', 16), 'E-1': ('failed', 16), 'D-99': ('failed', 44)})
        self.assertEqual([i.get('reason') for i in self.step(result)['issues']][1:3], ['absent', 'project'])

    def test_partial_failure_by_lot(self):
        self.jira = Software(self, 'scrum', numbered(101))
        self.jira.fail = [(204, None, None, False), (403, [], {'errorMessages': ['negado']}, False)]
        keys = ','.join(numbered(101))
        first = self.move(f'7 active {keys}', 43)
        states = self.states(first)
        self.assertEqual([states[k] for k in ('D-1', 'D-51', 'D-101')], [('done', 0), ('failed', 43), ('pending', 0)])
        self.requests.clear()
        second = self.resume(first.out, f'7 active {keys}')
        self.assertEqual(([len(lot) for lot in self.lots], self.states(second)['D-1']), ([50, 1], ('skipped', 0)))

    def test_lost_answer_and_resume(self):
        for reply, code in (((200, [], None, True), 12), ((502, [], {}, False), 102)):
            self.jira = Software(self, 'scrum', numbered(51))
            self.requests.clear()
            self.jira.fail = [reply]
            keys = ','.join(numbered(51))
            first = self.move(f'7 active {keys}', code)
            self.assertEqual((self.states(first)['D-1'], self.states(first)['D-51']), (('uncertain', code), ('pending', 0)))
            self.assertEqual((len(self.lots), first.json['target']['sprint']['id']), (1, 4))
            self.requests.clear()
            # Sem decisão, só o que nunca foi enviado segue.
            second = self.resume(first.out, f'7 active {keys}', code=12)
            self.assertEqual((self.lots, self.states(second)['D-1']), ([['D-51']], ('uncertain', 12)))
            self.requests.clear()
            self.assertEqual(self.resume(second.out, f'7 active {keys} --resend move').json['outcome'], 'completed')
            self.assertEqual([len(lot) for lot in self.lots], [50])
        # Aplicada apesar da falta de resposta: a leitura resolve, sem novo envio.
        self.jira = Software(self, 'scrum', numbered(1))
        self.jira.fail = [(200, None, None, True)]
        self.requests.clear()
        self.assertEqual(self.states(self.move('7 active D-1')), {'D-1': ('done', 0)})
        self.assertEqual(len(self.lots), 1)

    def test_accepted_but_never_seen(self):
        self.jira.ignore_moves = True
        result = self.move('7 active D-1', 15)
        self.assertEqual((self.states(result), len(self.lots), self.sleeps), ({'D-1': ('uncertain', 15)}, 1, [1, 2, 4]))

    def test_resume_never_goes_to_another_sprint(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.move('7 active D-1', 43)
        self.requests.clear()
        # O sprint 4 terminou e o 5 começou.
        self.jira.sprints = [{**FUTURE, 'state': 'active'}]
        result = self.resume(first.out, '7 active D-1', code=16)
        self.assertEqual((result.out, self.lots), ('', []))
        self.assertIn('não está mais ativo', result.err)
        # Um relatório alterado não escolhe um sprint futuro nem fica sem sprint.
        self.jira.sprints = [ACTIVE, FUTURE]
        for sprint in (FUTURE, None, {'id': 'x'}):
            forged = {**first.json, 'target': {**first.json['target'], 'sprint': sprint}}
            self.assertEqual(self.resume(forged, '7 active D-1', code=16 if sprint is FUTURE else 10).out, '')
        self.assertEqual(self.lots, [])
        # Com o sprint ainda ativo, a retomada conclui nele, mesmo que outro tenha começado.
        self.jira.sprints = [ACTIVE, {'id': 6, 'name': 'Sprint 6', 'state': 'active'}]
        done = self.resume(first.out, '7 active D-1')
        self.assertEqual((self.writes[0].path, done.json['target']['sprint']['id']), (f'{SPRINT}/4/issue', 4))

    def test_evidence(self):
        first = self.move('7 active D-1,D-2').json
        self.requests.clear()
        for wrong, args in (({**first, 'operation': 'move-to-board'}, '7 active D-1,D-2'), (first, '7 4 D-1,D-2'),
                            (first, '7 active D-1'), (first, '8 active D-1,D-2')):
            self.assertEqual(self.resume(wrong, args, code=10).out, '')
        self.assertEqual(self.requests, [])
        # Alguém tirou a issue do sprint: a retomada não desfaz essa decisão.
        self.jira.issues['D-1']['place'] = 'backlog'
        result = self.resume(first, '7 active D-1,D-2', code=16)
        self.assertEqual((self.states(result), self.lots), ({'D-1': ('failed', 16), 'D-2': ('skipped', 0)}, []))

    def test_read_failure_before_the_move(self):
        answer = self.jira.answer
        for part in ('/board/7', '/board/7/sprint', '/bulkfetch', '/sprint/4/issue'):
            self.jira.answer = lambda r, part=part: (503, {}, False) if r.path.endswith(part) and (
                r.method == 'GET' or 'bulk' in part) else answer(r)
            self.assertEqual(self.move('7 active D-1', 11).out, '', part)
        self.assertEqual(self.lots, [])


class CreateInSprint(Case):
    def setUp(self):
        super().setUp()
        self.jira = Site(self, 'scrum')
        (self.project / 'nova.json').write_text(json.dumps({'fields': FIELDS}, ensure_ascii=False))

    def create(self, args='--active-sprint 7', code=0, **env):
        result = self.run_shell(f'set -euo pipefail\njira_create_and_place nova.json {args}', env=env)
        self.assertFailed(result, code)
        return result

    def resume(self, previous, args='--active-sprint 7', **kwargs):
        (self.project / 'anterior.json').write_text(previous if isinstance(previous, str) else json.dumps(previous))
        return self.create(f'{args} --resume anterior.json', **kwargs)

    def states(self, result):
        return tuple(s['state'] for s in result.json['steps'])

    @property
    def creations(self):
        return [r for r in self.requests if r.method == 'POST' and r.path == '/rest/api/3/issue']

    @property
    def moves(self):
        return [(r.path, r.json['issues']) for r in self.writes if '/agile/' in r.path]

    def test_create_and_enter_the_active_sprint(self):
        result = self.create()
        report = result.json
        self.assertEqual((self.states(result), report['outcome'], report['target']['sprint']), (('done', 'done'), 'completed', ACTIVE))
        self.assertEqual((report['request']['destination'], report['request']['board']), ('active_sprint', '7'))
        self.assertEqual((len(self.creations), self.moves), (1, [(f'{SPRINT}/4/issue', ['D-1'])]))
        self.assertEqual(report['steps'][1]['issues'][0]['sprint'], ACTIVE)

    def test_destination_from_the_defaults(self):
        defaults = {'site': self.url, 'project': 'D', 'board': {'id': 7, 'type': 'scrum', 'default_destination': 'active_sprint'}}
        self.create('--defaults "$DEFAULTS"', DEFAULTS=json.dumps(defaults))
        self.assertEqual(self.moves, [(f'{SPRINT}/4/issue', ['D-1'])])
        # O pedido explícito prevalece sobre o padrão.
        self.requests.clear()
        self.create('--defaults "$DEFAULTS" --backlog', DEFAULTS=json.dumps(defaults))
        self.create('--defaults "$DEFAULTS" --board 7', DEFAULTS=json.dumps(defaults))
        self.assertEqual(self.moves, [('/rest/agile/1.0/board/7/issue', ['D-3'])])
        bad = {**defaults, 'board': {**defaults['board'], 'default_destination': 'sprint'}}
        self.assertEqual(self.create('--defaults "$DEFAULTS"', 10, DEFAULTS=json.dumps(bad)).out, '')

    def test_nothing_is_created_without_a_single_active_sprint(self):
        for sprints in ([FUTURE], [ACTIVE, {'id': 6, 'name': 'Sprint 6', 'state': 'active'}]):
            self.jira.sprints = sprints
            result = self.create(code=16)
            self.assertEqual((result.out, self.writes), ('', []))
        self.jira.kind = 'kanban'
        self.assertIn('não aceita sprints', self.create(code=16).err)
        for args in ('--active-sprint 7 --board 7', '--active-sprint 7 --backlog', '--active-sprint', '--active-sprint x'):
            self.assertEqual(self.create(args, 10).out, '')
        self.assertEqual(self.writes, [])

    def test_plan(self):
        result = self.create('--plan --active-sprint 7')
        self.assertEqual((self.states(result), result.json['target']['sprint'], self.writes), (('pending', 'pending'), ACTIVE, []))
        self.assertIn('sprint ativo', result.json['steps'][1]['effects'][0])

    def test_move_failure_never_creates_again(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.create(code=43)
        self.assertEqual((self.states(first), first.json['target']['key']), (('done', 'failed'), 'D-1'))
        second = self.resume(first.out)
        self.assertEqual((self.states(second), len(self.creations)), (('skipped', 'done'), 1))
        self.assertEqual(self.moves[-1], (f'{SPRINT}/4/issue', ['D-1']))

    def test_lost_answers(self):
        # A resposta da movimentação se perdeu, mas ela foi aplicada.
        self.jira.fail = [(200, None, None, True)]
        self.assertEqual(self.states(self.create()), ('done', 'done'))
        # A da criação se perdeu: a issue é procurada, e não criada de novo.
        self.jira = Site(self, 'scrum')
        self.requests.clear()
        self.jira.fail_create = [(201, True, True)]
        first = self.create(code=12)
        self.assertEqual((self.states(first), first.json['target']['sprint']['id']), (('uncertain', 'pending'), 4))
        second = self.resume(first.out)
        self.assertEqual((self.states(second), len(self.creations), self.moves), (('done', 'done'), 1, [(f'{SPRINT}/4/issue', ['D-1'])]))

    def test_resume_after_the_sprint_ended(self):
        self.jira.fail = [(403, [], {}, False)]
        first = self.create(code=43)
        self.jira.sprints = [{**FUTURE, 'state': 'active'}]
        self.requests.clear()
        result = self.resume(first.out, code=16)
        self.assertEqual((result.out, self.writes), ('', []))
        self.assertIn('não está mais ativo', result.err)
