"""Fluxo de desenvolvimento: plano, resultado por etapa e retomada sem repetir escritas."""
import json

from harness import Case
from test_comment_recovery import comment
from test_transitions import DOING, DONE, REVIEW, SCREEN, TODO, transition
from test_transport import ISSUE

ME = 'eu-1'
TEXT = 'Pronto para revisão.\nPR: https://git.exemplo.test/x/pull/12'
FULL = '--assign me --to "Em andamento" --comment "$TEXT"'
OPTIONS = [transition(21, 'Iniciar', DOING), transition(41, 'Concluir', DONE)]


class Jira:
    """Jira fictício com estado. `fail` troca a resposta da próxima escrita de um tipo e diz
    se ela foi aplicada apesar disso."""

    def __init__(self, case):
        self.case, self.status, self.assignee, self.comments = case, TODO, None, []
        self.options, self.fail, self.reads_fail = OPTIONS, {}, {}
        case.receive = self.receive

    def receive(self, request):
        with self.case.lock:
            self.case.requests.append(request)
            status, body, drop = self.answer(request)
        return status, b'' if body is None else json.dumps(body, ensure_ascii=False).encode(), {}, drop

    def answer(self, request):
        kind = request.path.rsplit('/', 1)[1]
        if request.method == 'GET':
            if kind in self.reads_fail:
                return self.reads_fail[kind], {}, False
            if kind == 'myself':
                return 200, {'accountId': ME, 'displayName': 'Eu'}, False
            if kind == 'transitions':
                return 200, {'transitions': self.options}, False
            if kind == 'comment':
                items = self.comments[::-1] if request.query['orderBy'] == '-created' else self.comments
                start = int(request.query['startAt'])
                return 200, {'comments': items[start:start + int(request.query['maxResults'])], 'total': len(items)}, False
            if kind == 'DEMO-1':
                person = self.assignee and {'accountId': self.assignee, 'displayName': 'Pessoa Reservada'}
                return 200, {**ISSUE, 'fields': {**ISSUE['fields'], 'status': self.status, 'assignee': person}}, False
            found = [c for c in self.comments if c['id'] == kind]
            return (200, found[0], False) if found else (404, {}, False)
        status, applied, drop = self.fail.pop(kind, (None, True, False))
        body = None
        if applied and kind == 'assignee':
            self.assignee = request.json['accountId']
        elif applied and kind == 'transitions':
            self.status = next(o['to'] for o in self.options if o['id'] == request.json['transition']['id'])
        elif applied and kind == 'comment':
            body = {**comment(len(self.comments) + 1, '', ME), 'body': request.json['body']}
            self.comments.append(body)
        return status or (201 if kind == 'comment' else 204), body, drop


class Advance(Case):
    def setUp(self):
        super().setUp()
        self.jira = Jira(self)

    def advance(self, args=FULL, code=0, key='DEMO-1', setup='', **env):
        result = self.run_shell(f'set -euo pipefail\n{setup}\njira_advance_issue {key} {args}', env={'TEXT': TEXT, **env})
        self.assertFailed(result, code)
        return result

    def resume(self, previous, args=FULL, **kwargs):
        (self.project / 'anterior.json').write_text(previous if isinstance(previous, str) else json.dumps(previous))
        return self.advance(f'{args} --resume anterior.json', **kwargs)

    def states(self, result):
        return {s['step']: s['state'] for s in result.json['steps']}

    def kinds(self):
        return [r.path.rsplit('/', 1)[1] for r in self.writes]

    def check(self, result, assign, transition_, comment_, sent):
        self.assertEqual(self.states(result), {'assign': assign, 'transition': transition_, 'comment': comment_}, result)
        self.assertEqual(self.kinds(), sent)


class Flow(Advance):
    def test_whole_flow_in_order(self):
        report = self.advance().json
        self.assertEqual(self.kinds(), ['assignee', 'transitions', 'comment'])
        self.assertEqual({k: report[k] for k in ('format', 'operation', 'mode', 'site', 'outcome', 'code', 'target')}, {
            'format': 'jira-rest-integration/1', 'operation': 'advance-issue', 'mode': 'run', 'site': self.url,
            'outcome': 'completed', 'code': 0, 'target': {'key': 'DEMO-1', 'id': '10001'}})
        self.assertEqual([s['state'] for s in report['steps']], ['done'] * 3)
        self.assertEqual(report['steps'][2]['id'], '1')
        # O destino é relido entre a transição e o comentário.
        kinds = [(r.method, r.path.rsplit('/', 1)[1]) for r in self.requests]
        self.assertEqual(kinds[kinds.index(('POST', 'transitions')) + 1:][:2], [('GET', 'DEMO-1'), ('POST', 'comment')])

    def test_report_has_no_private_text(self):
        result = self.advance()
        self.assertNotIn('revisão', result.out)
        self.assertNotIn('git.exemplo', result.out)
        self.assertNotIn('Pessoa Reservada', result.out)

    def test_every_action_is_optional(self):
        for args, step, kind in (('--assign conta-9', 'assign', 'assignee'), ('--to 3', 'transition', 'transitions'),
                                 ('--comment oi', 'comment', 'comment')):
            self.requests.clear()
            result = self.advance(args)
            self.assertEqual(self.states(result), {step: 'done'})
            self.assertEqual(self.kinds(), [kind])

    def test_nothing_to_do(self):
        self.jira.status, self.jira.assignee = DOING, ME
        result = self.advance('--assign me --to "Em andamento"')
        self.assertEqual(self.states(result), {'assign': 'skipped', 'transition': 'skipped'})
        self.assertEqual((result.json['outcome'], self.kinds()), ('completed', []))

    def test_plan_only_reads(self):
        (self.project / 'f.json').write_text('{"fields":{"resolution":{"id":"1"}}}')
        for args in (f'--plan {FULL}', f'{FULL} --plan --fields f.json'):
            result = self.advance(args)
            self.check(result, 'pending', 'pending', 'pending', [])
            self.assertEqual((result.json['mode'], result.json['outcome']), ('plan', 'planned'))
            steps = result.json['steps']
            self.assertEqual(steps[0]['accountId'], ME)
            self.assertEqual((steps[1]['from']['name'], steps[1]['to']['name'], steps[1]['transition']['id']),
                             ('A fazer', 'Em andamento', '21'))
            self.assertEqual(steps[2]['text'], TEXT)

    def test_plan_shows_what_is_missing(self):
        self.jira.options = [transition(41, 'Concluir', DONE, fields=SCREEN)]
        result = self.advance('--plan --assign me --to "Concluído" --comment x', 16)
        self.check(result, 'pending', 'failed', 'pending', [])
        self.assertEqual(result.json['outcome'], 'blocked')
        self.assertIn('resolution', result.err)

    def test_plan_checks_the_known_transition(self):
        known = {'site': self.url, 'project': 'DEMO', 'type': 'Task', 'from': 'A fazer', 'to': 'Em andamento', 'id': '21'}
        result = self.advance('--plan --to "Em andamento" --known "$KNOWN"', KNOWN=json.dumps(known))
        self.assertEqual(result.json['steps'][0]['source'], 'memory')
        result = self.advance('--plan --to "Em andamento" --known "$KNOWN"', KNOWN=json.dumps({**known, 'id': '41'}))
        self.assertEqual((result.json['steps'][0]['source'], result.json['steps'][0]['transition']['id']), ('listing', '21'))
        self.assertIn('obsoleto', result.err)

    def test_request_layer_refuses_writes_in_a_plan(self):
        result = self.run_shell('f() { local _jira_mode=plan; "$@"; }; f jira_add_comment DEMO-1 x; echo $?; '
                                'f jira_transition_issue DEMO-1 21; echo $?')
        self.assertEqual(result.out, '10\n10\n')
        self.assertEqual(self.requests, [])

    def test_failed_transition_never_comments(self):
        for status in (400, 403, 409):
            self.jira.fail['transitions'] = (status, False, False)
            self.requests.clear()
            self.jira.assignee = None
            result = self.advance(code=status - 360)
            self.check(result, 'done', 'failed', 'pending', ['assignee', 'transitions'])
            self.assertEqual((result.json['outcome'], result.json['code']), ('failed', status - 360))

    def test_unconfirmed_transition_never_comments(self):
        self.jira.fail['transitions'] = (204, False, False)
        result = self.advance(code=15)
        self.check(result, 'done', 'uncertain', 'pending', ['assignee', 'transitions'])
        self.assertEqual(result.json['outcome'], 'uncertain')

    def test_failed_assignment_stops_the_flow(self):
        self.jira.fail['assignee'] = (403, False, False)
        self.check(self.advance(code=43), 'failed', 'pending', 'pending', ['assignee'])

    def test_read_failure_before_a_write_is_not_uncertain(self):
        self.jira.reads_fail['transitions'] = 500
        self.check(self.advance(code=11), 'done', 'failed', 'pending', ['assignee'])

    def test_first_reading_failure_has_no_report(self):
        for kind in ('DEMO-1', 'myself', 'comment'):
            for status, code in ((403, 43), (500, 11)):
                self.jira.reads_fail = {kind: status}
                self.assertEqual(self.advance(code=code).out, '')
        self.assertEqual(self.kinds(), [])

    def test_report_survives_a_jq_failure_after_the_writes(self):
        # O jq para de funcionar assim que o comentário é publicado.
        setup = '''jq() { if [ -e "$TMPDIR/quebrado" ]; then return 5; fi; command jq "$@"; }
            eval "$(declare -f jira_add_comment 2>/dev/null | sed '1s/jira_add_comment/original/')"
            jira_add_comment() { original "$@"; touch "$TMPDIR/quebrado"; }'''
        result = self.advance(setup=setup)
        self.check(result, 'done', 'done', 'done', ['assignee', 'transitions', 'comment'])
        self.assertEqual(result.json['steps'][2]['response']['id'], '1')

    def test_invalid_arguments(self):
        for args in ('', '--assign', '--assign null', '--to ""', '--comment " "', '--known "{}"', '--transition 21',
                     '--to 3 --transition x', '--to 3 --plana', '--to 3 DEMO-2', '--to 3 --resend transition',
                     '--to 3 --resume nada.json', '--to 3 --resume /dev/null --resend create', '--to 3 --resume .'):
            result = self.advance(args, 10)
            self.assertEqual(result.out, '')
        self.assertFailed(self.run_shell('set -u; jira_advance_issue --to 3'), 10)
        self.assertEqual(self.requests, [])


class Resume(Advance):
    def test_only_the_comment_failed(self):
        self.jira.fail['comment'] = (403, False, False)
        first = self.advance(code=43)
        self.check(first, 'done', 'done', 'failed', ['assignee', 'transitions', 'comment'])
        self.requests.clear()
        second = self.resume(first.out)
        self.check(second, 'skipped', 'skipped', 'done', ['comment'])
        self.requests.clear()
        # O relatório antigo, usado de novo, não publica outra vez.
        self.check(self.resume(first.out), 'skipped', 'skipped', 'done', [])
        self.check(self.resume(second.out), 'skipped', 'skipped', 'skipped', [])
        self.assertEqual(len(self.jira.comments), 1)

    def test_failed_transition_is_resumed(self):
        self.jira.fail['transitions'] = (403, False, False)
        first = self.advance(code=43)
        self.requests.clear()
        self.check(self.resume(first.out), 'skipped', 'done', 'done', ['transitions', 'comment'])

    def test_lost_answer_settled_in_the_same_run(self):
        for kind in ('assignee', 'transitions', 'comment'):
            self.jira.fail[kind] = (200, True, True)
        result = self.advance()
        self.check(result, 'done', 'done', 'done', ['assignee', 'transitions', 'comment'])
        self.assertEqual((result.json['steps'][2]['id'], result.json['steps'][2]['source']), ('1', 'history'))

    def test_uncertain_comment_is_never_resent_alone(self):
        self.jira.fail['comment'] = (200, False, True)
        first = self.advance(code=12)
        self.check(first, 'done', 'done', 'uncertain', ['assignee', 'transitions', 'comment'])
        self.requests.clear()
        second = self.resume(first.out, code=12)
        self.check(second, 'skipped', 'skipped', 'uncertain', [])
        self.assertEqual(second.json['steps'][2]['verdict'], 'absent')
        self.assertIn('--resend comment', second.err)
        # O envio original chega atrasado: a retomada reconhece, mesmo com autorização.
        late = {**comment(1, '', ME), 'body': comment(1, 'x')['body']}
        late['body']['content'][0]['content'] = [
            {'type': 'text', 'text': TEXT.split('\n')[0]}, {'type': 'hardBreak'}, {'type': 'text', 'text': TEXT.split('\n')[1]}]
        self.jira.comments.append(late)
        self.check(self.resume(second.out, f'{FULL} --resend comment'), 'skipped', 'skipped', 'done', [])

    def test_resend_needs_an_explicit_decision(self):
        self.jira.fail['comment'] = (200, False, True)
        first = self.advance(code=12)
        self.requests.clear()
        self.check(self.resume(first.out, f'{FULL} --resend comment'), 'skipped', 'skipped', 'done', ['comment'])

    def test_uncertain_transition_is_never_resent_alone(self):
        self.jira.fail['transitions'] = (502, False, False)
        first = self.advance(code=102)
        self.requests.clear()
        self.check(self.resume(first.out, code=12), 'skipped', 'uncertain', 'pending', [])
        self.check(self.resume(first.out, f'{FULL} --resend transition'), 'skipped', 'done', 'done', ['transitions', 'comment'])

    def test_similar_comment_blocks_even_with_resend(self):
        args = f'{FULL} --reference https://git.exemplo.test/x/pull/12'
        self.jira.fail['comment'] = (200, False, True)
        first = self.advance(args, 12)
        self.jira.comments.append(comment(1, 'Ver https://git.exemplo.test/x/pull/12', ME))
        self.requests.clear()
        result = self.resume(first.out, f'{args} --resend comment', code=12)
        self.check(result, 'skipped', 'skipped', 'uncertain', [])
        self.assertEqual(result.json['steps'][2]['similar'], ['1'])

    def test_older_identical_comment_does_not_count(self):
        self.advance('--comment oi')
        self.jira.fail['comment'] = (200, False, True)
        first = self.advance('--comment oi', 12)
        self.requests.clear()
        self.assertEqual(self.states(self.resume(first.out, '--comment oi', code=12)), {'comment': 'uncertain'})
        self.assertEqual(self.kinds(), [])

    def test_jira_changed_after_the_previous_run(self):
        first = self.advance()
        self.requests.clear()
        self.jira.status = REVIEW
        self.check(self.resume(first.out, code=16), 'skipped', 'failed', 'done', [])
        self.jira.status, self.jira.assignee = DOING, 'outra'
        self.check(self.resume(first.out, code=16), 'failed', 'done', 'done', [])
        self.jira.assignee, self.jira.comments = ME, []
        self.check(self.resume(first.out, code=16), 'skipped', 'skipped', 'failed', [])

    def test_status_moved_by_someone_else_before_the_resume(self):
        self.jira.fail['transitions'] = (403, False, False)
        first = self.advance(code=43)
        self.requests.clear()
        self.jira.status = REVIEW
        self.check(self.resume(first.out, code=16), 'skipped', 'failed', 'pending', [])

    def test_blocked_resume_does_not_unlock_the_next_one(self):
        # O relatório de uma retomada bloqueada ou interrompida guarda a situação anterior.
        def again(result, code, *states):
            self.requests.clear()
            for _ in range(2):
                result = self.resume(result.out, code=code)
                self.check(result, *states, [])
            return result
        done = self.advance()
        self.jira.status = REVIEW
        result = again(done, 16, 'skipped', 'failed', 'done')
        self.assertEqual(result.json['steps'][1]['priorState'], 'done')
        self.jira.status, self.jira.assignee = DOING, 'outra'
        again(done, 16, 'failed', 'done', 'done')
        self.jira.assignee, kept, self.jira.comments = ME, self.jira.comments, []
        again(done, 16, 'skipped', 'skipped', 'failed')
        self.jira.comments = kept
        self.jira.reads_fail = {'1': 500}
        again(done, 11, 'skipped', 'skipped', 'failed')
        self.jira.reads_fail = {}
        self.check(self.resume(done.out), 'skipped', 'skipped', 'skipped', [])

    def test_original_status_is_kept_between_resumes(self):
        self.jira.fail['transitions'] = (403, False, False)
        result = self.advance(code=43)
        self.requests.clear()
        self.jira.status = REVIEW
        for _ in range(2):
            result = self.resume(result.out, code=16)
            self.check(result, 'skipped', 'failed', 'pending', [])
            self.assertEqual(result.json['steps'][1]['from']['name'], 'A fazer')

    def test_uncertainty_survives_a_rejected_resend(self):
        self.jira.fail['transitions'] = (502, False, False)
        first = self.advance(code=102)
        self.jira.fail['transitions'] = (403, False, False)
        second = self.resume(first.out, f'{FULL} --resend transition', code=43)
        self.requests.clear()
        self.check(self.resume(second.out, code=12), 'skipped', 'uncertain', 'pending', [])

    def test_evidence_must_match_the_request(self):
        first = self.advance().json
        self.requests.clear()
        wrong = [{**first, 'site': 'https://outro.atlassian.net'}, {**first, 'operation': 'create-issue'},
                 {**first, 'mode': 'plan'}, {**first, 'format': 'x'}, {**first, 'steps': {}}, [first], 'texto', '',
                 {**first, 'steps': [{'step': 'comment', 'state': 'ok'}]}, {**first, 'steps': first['steps'] * 2},
                 {**first, 'steps': [{'step': 'comment', 'state': 'failed', 'priorState': 'x'}]},
                 {**first, 'request': {**first['request'], 'to': 'Concluído'}}]
        for evidence in wrong:
            result = self.resume(evidence, code=10)
            self.assertEqual((result.out, self.requests), ('', []))
        for args in (f'{FULL} --reference x', '--assign me', '--assign me --to "Em andamento" --comment outro'):
            self.assertEqual(self.resume(first, args, code=10).out, '')
        self.assertEqual(self.requests, [])
        result = self.resume({**first, 'target': {'key': 'DEMO-1', 'id': '999'}}, code=10)
        self.assertIn('outra issue', result.err)
        self.assertEqual(self.kinds(), [])

    def test_forged_evidence_cannot_skip_checks(self):
        self.jira.fail['transitions'] = (403, False, False)
        first = self.advance(code=43).json
        self.requests.clear()
        # Diz que tudo terminou, mas o Jira mostra o contrário.
        forged = {**first, 'steps': [{'step': n, 'state': 'done', 'code': 0, 'id': '1'} for n in ('assign', 'transition', 'comment')]}
        self.check(self.resume(forged, code=16), 'skipped', 'failed', 'done', [])
        # Sem a etapa do comentário, ela conta como pendente e o histórico é conferido.
        self.jira.status = DOING
        self.jira.comments.append({**comment(1, TEXT.replace('\n', '\n\n'), ME)})
        self.check(self.resume({**first, 'steps': []}, code=12), 'skipped', 'skipped', 'uncertain', [])
        # Um ID que aponta para o comentário de outra pessoa não vale.
        self.jira.comments = [comment(1, TEXT, 'outra')]
        forged['steps'][2]['id'] = '1'
        self.check(self.resume(forged, code=16), 'skipped', 'skipped', 'failed', [])

    def test_evidence_from_stdin(self):
        self.jira.fail['comment'] = (403, False, False)
        first = self.advance(code=43)
        self.requests.clear()
        result = self.advance(f'{FULL} --resume - <<< "$PREVIOUS"', PREVIOUS=first.out)
        self.check(result, 'skipped', 'skipped', 'done', ['comment'])
        self.assertNoSecret(result)

    def test_plan_of_a_resume(self):
        self.jira.fail['comment'] = (403, False, False)
        first = self.advance(code=43)
        self.requests.clear()
        self.check(self.resume(first.out, f'{FULL} --plan'), 'skipped', 'skipped', 'pending', [])
