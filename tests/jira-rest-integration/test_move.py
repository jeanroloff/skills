"""Movimentação entre backlog e board."""
import json

from harness import Case
from test_board import Software, numbered


class Move(Case):
    function = 'jira_move_to_board'

    def setUp(self):
        super().setUp()
        self.jira = Software(self, keys=numbered(3))

    def move(self, args, code=0, setup='', **env):
        result = self.run_shell(f'set -euo pipefail\n{setup}\n{self.function} {args}', env=env)
        self.assertFailed(result, code)
        return result

    def resume(self, previous, args, **kwargs):
        (self.project / 'anterior.json').write_text(previous if isinstance(previous, str) else json.dumps(previous))
        return self.move(f'{args} --resume anterior.json', **kwargs)

    def step(self, result):
        return result.json['steps'][0]

    def states(self, result):
        return {i['key']: (i['state'], i['code']) for i in self.step(result)['issues']}

    @property
    def lots(self):
        return [r.json['issues'] for r in self.writes]


class ToBoard(Move):
    def test_move_and_verify(self):
        result = self.move('7 d-2,D-1,D-2')
        self.assertEqual(self.lots, [['D-2', 'D-1']])
        self.assertEqual((self.writes[0].path, list(self.writes[0].json)), ('/rest/agile/1.0/board/7/issue', ['issues']))
        report = result.json
        self.assertEqual((report['operation'], report['outcome'], report['target']['board']['id']), ('move-to-board', 'completed', 7))
        self.assertEqual(report['request'], {'board': '7', 'issues': ['D-2', 'D-1']})
        step = self.step(result)
        self.assertEqual((step['state'], step['lots']), ('done', [{'lot': 1, 'code': 0, 'issues': ['D-2', 'D-1']}]))
        self.assertTrue(step['reconciled'])
        # O Kanban mudou o status, e o relatório mostra os dois.
        first = step['issues'][0]
        self.assertEqual((first['key'], first['place'], first['previousStatus']['name'], first['status']['name']),
                         ('D-2', 'board', 'A fazer', 'Em andamento'))

    def test_already_there_sends_nothing(self):
        self.jira.add('D-1', 'board')
        result = self.move('7 D-1')
        self.assertEqual((self.states(result), self.step(result)['state'], self.lots), ({'D-1': ('skipped', 0)}, 'skipped', []))

    def test_zero_keys(self):
        for args in ('7', '7 ""', '7 " ,"', '', '"" D-1', '7 D-1 D-2', '7 D-1 --plana', '7 D-1 --resend move', '7 D-1 --resume',
                     'x D-1', '7 D-1 --resend create --resume x'):
            self.assertEqual(self.move(args, 10).out, '')
        self.assertEqual(self.requests, [])

    def test_lots_of_fifty(self):
        for count, sizes in ((1, [1]), (50, [50]), (51, [50, 1])):
            self.requests.clear()
            self.jira = Software(self, keys=numbered(count))
            result = self.move(f'7 "{" ".join(numbered(count) + ["D-1"])}"')
            self.assertEqual([len(lot) for lot in self.lots], sizes)
            self.assertEqual(sum(self.lots, []), numbered(count))
            self.assertEqual(set(self.states(result).values()), {('done', 0)})

    def test_partial_failure_by_lot(self):
        self.jira = Software(self, keys=numbered(101))
        self.jira.fail = [(204, None, None, False), (403, [], {'errorMessages': ['negado']}, False)]
        keys = ','.join(numbered(101))
        first = self.move(f'7 {keys}', 43)
        states = self.states(first)
        self.assertEqual([states[k] for k in ('D-1', 'D-50', 'D-51', 'D-100', 'D-101')],
                         [('done', 0)] * 2 + [('failed', 43)] * 2 + [('pending', 0)])
        self.assertEqual([lot['code'] for lot in self.step(first)['lots']], [0, 43, None])
        self.assertEqual((first.json['outcome'], len(self.lots)), ('failed', 2))
        self.requests.clear()
        second = self.resume(first.out, f'7 {keys}')
        self.assertEqual([len(lot) for lot in self.lots], [50, 1])
        self.assertEqual(sum(self.lots, []), numbered(101)[50:])
        self.assertEqual(self.states(second)['D-1'], ('skipped', 0))

    def test_answer_by_issue(self):
        entries = [{'issueId': 1001, 'issueKey': 'D-1', 'status': 200},
                   {'issueId': 1002, 'issueKey': 'D-2', 'status': 403, 'errors': ['sem\x1b permissão']}]
        self.jira.fail = [(207, ['D-1'], {'entries': entries}, False)]
        result = self.move('7 D-1,D-2,D-3', 15)
        # D-3 não veio na resposta nem apareceu no board: não se presume nada.
        self.assertEqual(self.states(result), {'D-1': ('done', 0), 'D-2': ('failed', 43), 'D-3': ('uncertain', 15)})
        self.assertEqual(self.step(result)['issues'][1]['errors'], ['sem  permissão'])

    def test_rejected_lot_reports_the_real_place(self):
        # O servidor recusou, mas parte do lote já tinha sido aplicada.
        self.jira.fail = [(400, ['D-1'], {}, False)]
        result = self.move('7 D-1,D-2', 40)
        self.assertEqual(self.states(result), {'D-1': ('done', 0), 'D-2': ('failed', 40)})
        self.assertEqual(self.sleeps, [])

    def test_accepted_but_never_seen(self):
        self.jira.ignore_moves = True
        result = self.move('7 D-1', 15)
        self.assertEqual((self.states(result), result.json['outcome']), ({'D-1': ('uncertain', 15)}, 'uncertain'))
        self.assertEqual((len(self.lots), self.sleeps), (1, [1, 2, 4]))

    def test_slow_index_does_not_repeat_the_move(self):
        answer = self.jira.answer

        def lagging(request):
            if request.method == 'POST' and '/agile/' in request.path:
                self.jira.lag = 2
            return answer(request)
        self.jira.answer = lagging
        result = self.move('7 D-1')
        self.assertEqual((self.states(result), len(self.lots), self.sleeps), ({'D-1': ('done', 0)}, 1, [1, 2]))

    def test_unknown_result(self):
        for reply, code in (((200, [], None, True), 12), ((502, [], {}, False), 102)):
            self.jira = Software(self, keys=numbered(51))
            self.requests.clear()
            self.jira.fail = [reply]
            keys = ','.join(numbered(51))
            first = self.move(f'7 {keys}', code)
            self.assertEqual((self.states(first)['D-1'], self.states(first)['D-51']), (('uncertain', code), ('pending', 0)))
            self.assertEqual(len(self.lots), 1)
            self.requests.clear()
            # Sem decisão, só o que nunca foi enviado segue.
            second = self.resume(first.out, f'7 {keys}', code=12)
            self.assertEqual(self.lots, [['D-51']])
            self.assertEqual(self.states(second)['D-1'], ('uncertain', 12))
            self.requests.clear()
            self.resume(second.out, f'7 {keys} --resend move')
            self.assertEqual([len(lot) for lot in self.lots], [50])
        # Aplicada apesar da falta de resposta: a leitura resolve.
        self.jira = Software(self, keys=numbered(1))
        self.jira.fail = [(200, None, None, True)]
        self.assertEqual(self.states(self.move('7 D-1')), {'D-1': ('done', 0)})

    def test_only_backlog_issues_are_eligible(self):
        self.jira.add('D-4', 'none')
        self.jira.add('D-5', 'future')
        result = self.move('7 D-1,D-4,D-5,D-99', 16)
        self.assertEqual(self.lots, [['D-1']])
        self.assertEqual(self.states(result), {'D-1': ('done', 0), 'D-4': ('failed', 16), 'D-5': ('failed', 16), 'D-99': ('failed', 44)})
        self.assertEqual([i.get('reason') for i in self.step(result)['issues']], [None, 'absent', 'sprint', None])

    def test_invisible_board_blocks(self):
        self.jira.visible = False
        result = self.move('7 D-1', 16)
        self.assertEqual((self.step(result)['issues'][0]['reason'], self.lots), ('visibility', []))

    def test_plan_only_reads(self):
        self.jira = Software(self, keys=numbered(51))
        self.jira.add('D-52', 'board')
        for args in ('--plan 7 {}', '7 {} --plan'):
            result = self.move(args.format(','.join(numbered(52))))
            step = self.step(result)
            self.assertEqual((result.json['mode'], result.json['outcome'], step['state']), ('plan', 'planned', 'pending'))
            self.assertEqual([(lot['code'], len(lot['issues'])) for lot in step['lots']], [(None, 50), (None, 1)])
            self.assertIn('primeira coluna', step['effects'][0])
            self.assertEqual(self.states(result)['D-52'], ('skipped', 0))
        self.jira.kind = 'scrum'
        self.assertIn('Scrum', self.step(self.move('7 D-1 --plan'))['effects'][0])
        self.assertEqual(self.lots, [])

    def test_board_from_memory(self):
        board = {'id': '7', 'type': 'kanban', 'site': self.url, 'project': 'D'}
        self.jira.add('E-1', 'backlog')
        result = self.move('"$BOARD" D-1,E-1', 16, BOARD=json.dumps(board))
        self.assertEqual((self.lots, self.step(result)['issues'][1]['reason']), ([['D-1']], 'project'))
        for changes, code in (({'site': 'https://outro.atlassian.net'}, 10), ({'type': 'scrum'}, 16)):
            self.assertEqual(self.move('"$BOARD" D-2', code, BOARD=json.dumps({**board, **changes})).out, '')
        self.assertEqual(len(self.lots), 1)

    def test_evidence(self):
        first = self.move('7 D-1,D-2').json
        self.requests.clear()
        for wrong, args in (({**first, 'site': 'https://outro.test'}, '7 D-1,D-2'), ({**first, 'operation': 'move-to-backlog'}, '7 D-1,D-2'),
                            (first, '7 D-1'), (first, '7 D-1,D-2,D-3'), (first, '8 D-1,D-2')):
            self.assertEqual(self.resume(wrong, args, code=10).out, '')
        self.assertEqual(self.requests, [])
        # Alguém devolveu a issue ao backlog: a retomada não desfaz essa decisão.
        self.jira.issues['D-1']['place'] = 'backlog'
        result = self.resume(first, '7 D-1,D-2', code=16)
        self.assertEqual((self.states(result), self.lots), ({'D-1': ('failed', 16), 'D-2': ('skipped', 0)}, []))
        # Relatório que não registrou as issues: a incerteza da etapa vale para todas.
        lost = {**first, 'steps': [{'step': 'move', 'state': 'uncertain', 'code': 15, 'lots': []}]}
        self.assertEqual(self.states(self.resume(lost, '7 D-1,D-2', code=12))['D-1'], ('uncertain', 12))
        self.assertEqual(self.lots, [])

    def test_blocked_resume_does_not_unlock_the_next_one(self):
        result = self.move('7 D-1')
        self.jira.issues['D-1']['place'] = 'backlog'
        self.requests.clear()
        for _ in range(2):
            result = self.resume(result.out, '7 D-1', code=16)
            self.assertEqual(self.step(result)['issues'][0]['priorState'], 'done')
        # Um reenvio autorizado e recusado não apaga a incerteza do primeiro envio.
        self.jira.fail = [(502, [], {}, False), (403, [], {}, False)]
        first = self.move('7 D-2', 102)
        second = self.resume(first.out, '7 D-2 --resend move', code=43)
        self.requests.clear()
        self.assertEqual(self.states(self.resume(second.out, '7 D-2', code=12)), {'D-2': ('uncertain', 12)})
        self.assertEqual(self.lots, [])

    def test_lots_survive_a_jq_failure_after_the_write(self):
        setup = '''eval "$(declare -f _jira_request | sed '1s/_jira_request/original/')"
            _jira_request() { local c=0; original "$@" || c=$?; [ "$1" != write ] || touch "$TMPDIR/quebrado"; return $c; }
            jq() { if [ -e "$TMPDIR/quebrado" ]; then return 5; fi; command jq "$@"; }'''
        result = self.move('7 D-1,D-2', 15, setup)
        self.assertEqual((self.step(result)['state'], self.step(result)['lots'][0]['issues']), ('uncertain', ['D-1', 'D-2']))

    def test_read_failure_before_the_move(self):
        answer = self.jira.answer
        self.jira.answer = lambda r: (500, {}, False) if '/software/' in r.path else answer(r)
        self.assertEqual(self.move('7 D-1', 11).out, '')
        self.assertEqual(self.lots, [])
        for part in ('/board/7', '/bulkfetch'):
            self.jira.answer = lambda r, part=part: (503, {}, False) if r.path.endswith(part) else answer(r)
            self.assertEqual(self.move('7 D-1', 11).out, '')

    def test_reading_that_could_not_be_reconciled(self):
        self.jira.reconcile = False
        for args in ('7 D-1 --plan', '7 D-1', '7 D-1'):
            self.assertFalse(self.step(self.move(args))['reconciled'])
        self.assertEqual(len(self.lots), 1)


class ToBacklog(Move):
    function = 'jira_move_to_backlog'

    def test_kanban_issue_returns_to_the_backlog(self):
        self.jira.add('D-1', 'board')
        result = self.move('7 D-1,D-2')
        self.assertEqual((self.writes[0].path, self.lots), ('/rest/agile/1.0/backlog/7/issue', [['D-1']]))
        self.assertEqual(self.states(result), {'D-1': ('done', 0), 'D-2': ('skipped', 0)})
        self.assertEqual((result.json['operation'], self.step(result)['issues'][0]['place']), ('move-to-backlog', 'backlog'))

    def test_leaving_a_sprint_needs_authorization(self):
        self.jira.kind = 'scrum'
        self.jira.add('D-1', 'board')
        self.jira.add('D-2', 'future')
        for mode in ('', '--plan'):
            result = self.move(f'{mode} 7 D-1,D-2,D-3', 16)
            self.assertEqual([i.get('reason') for i in self.step(result)['issues']], ['sprintRemoval', 'sprintRemoval', None])
            self.assertIn('--allow-sprint-removal', result.err)
        plan = self.move('--plan 7 D-1,D-2 --allow-sprint-removal')
        self.assertIn('saem dele', self.step(plan)['effects'][0])
        self.assertEqual(self.step(plan)['issues'][0]['sprint'], {'id': 4, 'name': 'Sprint 4', 'state': 'active'})
        self.assertEqual(self.lots, [])
        result = self.move('7 D-1,D-2 --allow-sprint-removal')
        self.assertEqual((self.lots, set(self.states(result).values())), ([['D-1', 'D-2']], {('done', 0)}))

    def test_authorization_is_only_for_this_operation(self):
        result = self.run_shell('jira_move_to_board 7 D-1 --allow-sprint-removal')
        self.assertFailed(result, 10)
        self.assertEqual(self.requests, [])

    def test_plan_has_no_sprint_warning_without_sprints(self):
        self.jira.add('D-1', 'board')
        self.assertIn('pode mudar o status', self.step(self.move('--plan 7 D-1'))['effects'][0])
        self.assertEqual(self.step(self.move('--plan 7 D-2'))['effects'], [])

    def test_issue_outside_the_board_is_not_eligible(self):
        self.jira.add('D-4', 'none')
        result = self.move('7 D-4', 16)
        self.assertEqual((self.states(result), self.lots), ({'D-4': ('failed', 16)}, []))

    def test_lots_and_resume(self):
        self.jira = Software(self)
        for number in range(1, 52):
            self.jira.add(f'D-{number}', 'board', number)
        self.jira.fail = [(204, None, None, False), (200, [], None, True)]
        keys = ','.join(numbered(51))
        first = self.move(f'7 {keys}', 12)
        self.assertEqual(([len(lot) for lot in self.lots], self.states(first)['D-51']), ([50, 1], ('uncertain', 12)))
        self.requests.clear()
        self.assertEqual(self.states(self.resume(first.out, f'7 {keys}', code=12))['D-51'], ('uncertain', 12))
        self.assertEqual(self.lots, [])
        self.assertEqual(self.resume(first.out, f'7 {keys} --resend move').json['outcome'], 'completed')
        self.assertEqual(self.lots, [['D-51']])
