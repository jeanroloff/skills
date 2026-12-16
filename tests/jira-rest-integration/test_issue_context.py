"""Contexto de desenvolvimento de uma ou várias issues, contra um Jira fictício que
aplica fields, expand, ordem e paginação como descritos na documentação da Atlassian."""
import re

from harness import Case

SITE = 'https://exemplo.test/rest/api/3'
BASE_FIELDS = ('project,issuetype,status,assignee,updated,summary,description,priority,labels,'
               'parent,subtasks,issuelinks,attachment')
# ((chamadas, bytes) antes, (chamadas, bytes) depois), ver Cost.
ONE = ((2, 144106), (2, 16072))
ONE_WITHOUT_COMMENTS = ((2, 144106), (1, 8772))
TEN = ((20, 680051), (3, 287414))
EMBEDDED = 20  # comentários que a busca fictícia inclui no campo comment


def person(n):
    return {'self': f'{SITE}/user?accountId=conta-{n}', 'accountId': f'conta-{n}', 'displayName': f'Pessoa {n}',
            'avatarUrls': {s: f'https://avatar.exemplo.test/{n}?size={s}' for s in ('16x16', '24x24', '32x32', '48x48')},
            'active': True, 'timeZone': 'America/Sao_Paulo', 'accountType': 'atlassian'}


def adf(*paragraphs):
    return {'version': 1, 'type': 'doc', 'content': [
        {'type': 'paragraph', 'content': [{'type': 'text', 'text': t}]} for t in paragraphs]}


def status(name='Em análise'):
    return {'self': f'{SITE}/status/3', 'description': '', 'iconUrl': f'{SITE}/icon.png', 'name': name, 'id': '3',
            'statusCategory': {'self': f'{SITE}/statuscategory/4', 'id': 4, 'key': 'indeterminate', 'name': 'Em andamento'}}


def related(key, name='Concluído'):
    return {'id': key[2:], 'key': key, 'self': f'{SITE}/issue/{key}', 'fields': {
        'summary': f'Relacionada {key}', 'status': status(name), 'issuetype': {'id': '10', 'name': 'Task', 'subtask': False}}}


class Issue:
    def __init__(self, number, comments=3):
        self.key, self.id = f'D-{number}', str(1000 + number)
        self.comments = [{
            'self': f'{SITE}/issue/{self.id}/comment/{n}', 'id': str(n), 'author': person(n % 3), 'updateAuthor': person(n % 3),
            'body': adf(f'Comentário {n} com tela.png' if n == 1 else f'Comentário {n}', 'Detalhe. ' * 20),
            'created': f'2026-01-{n // 24 + 1:02d}T{n % 24:02d}:00:00.000-0300',
            'updated': f'2026-02-{n // 24 + 1:02d}T{n % 24:02d}:00:00.000-0300', 'jsdPublic': True} for n in range(1, comments + 1)]
        self.fields = {
            'summary': f'Issue {number}', 'project': {'self': f'{SITE}/project/1', 'id': '1', 'key': 'D', 'name': 'Demonstração'},
            'issuetype': {'self': f'{SITE}/issuetype/10', 'id': '10', 'name': 'Task', 'subtask': False, 'description': 'Tarefa'},
            'status': status(), 'priority': {'self': f'{SITE}/priority/3', 'iconUrl': f'{SITE}/p.svg', 'name': 'Média', 'id': '3'},
            'labels': ['api'], 'assignee': person(1), 'reporter': person(2), 'creator': person(2),
            'updated': '2026-02-03T04:05:06.000-0300', 'created': '2026-01-01T00:00:00.000-0300',
            'description': adf('Requisito em espec.pdf', *['Texto do requisito. ' * 10] * 10),
            'parent': related('D-900', 'Aberto'), 'subtasks': [related('D-901')],
            'issuelinks': [
                {'id': '1', 'type': {'id': '1', 'name': 'Blocks', 'inward': 'é bloqueada por', 'outward': 'bloqueia'},
                 'inwardIssue': related('D-902')},
                {'id': '2', 'type': {'id': '1', 'name': 'Blocks', 'inward': 'é bloqueada por', 'outward': 'bloqueia'},
                 'outwardIssue': related('D-903')}],
            'attachment': [{'self': f'{SITE}/attachment/{n}', 'id': n, 'filename': name, 'author': person(1), 'size': 10 * n,
                            'created': '2026-01-01T00:00:00.000-0300', 'mimeType': 'application/octet-stream',
                            'content': f'{SITE}/attachment/content/{n}', 'thumbnail': f'{SITE}/attachment/thumbnail/{n}'}
                           for n, name in enumerate(('espec.pdf', 'tela.png', 'outro.zip'), 1)],
            'comment': {'comments': self.comments, 'self': f'{SITE}/issue/{self.id}/comment', 'maxResults': comments,
                        'total': comments, 'startAt': 0},
            'worklog': {'startAt': 0, 'maxResults': 20, 'total': 0, 'worklogs': []},
            **{f'customfield_{10000 + n}': None if n % 3 else {'self': f'{SITE}/customFieldOption/{n}', 'value': f'Opção {n}',
                                                             'id': str(n)} for n in range(60)}}

    def view(self, query, search=False):
        wanted = query.get('fields')
        names = wanted.split(',') if wanted else list(self.fields)
        fields = {n: self.fields[n] for n in names if n in self.fields}
        if search and 'comment' in fields:
            fields['comment'] = {**fields['comment'], 'comments': self.comments[:EMBEDDED], 'maxResults': EMBEDDED}
        issue = {'expand': 'renderedFields,names,schema,operations,editmeta,changelog', 'id': self.id,
                 'self': f'{SITE}/issue/{self.id}', 'key': self.key, 'fields': fields}
        expand = query.get('expand', '').split(',')
        if 'renderedFields' in expand:
            issue['renderedFields'] = {n: f'<p>{self.fields["description"]}</p>' if n == 'description' else None for n in fields}
        if 'names' in expand:
            issue['names'] = {n: f'Nome de {n}' for n in fields}
        if 'schema' in expand:
            issue['schema'] = {n: {'type': 'option', 'custom': f'com.exemplo:{n}', 'customId': 1} for n in fields}
        return issue

    def comment_page(self, query):
        ordered = self.comments[::-1] if query.get('orderBy') == '-created' else self.comments
        start, size = int(query.get('startAt', 0)), int(query.get('maxResults', 100))
        return {'self': f'{SITE}/issue/{self.id}/comment', 'startAt': start, 'maxResults': size, 'total': len(ordered),
                'comments': ordered[start:start + size]}


class Context(Case):
    def jira(self, *issues, replies):
        """Prepara `replies` respostas do Jira fictício."""
        by_key = {i.key: i for i in issues}

        def answer(request):
            if request.path.endswith('/search/jql'):
                query = request.query or {**request.json, 'fields': ','.join(request.json['fields'])}
                keys = re.findall(r'"([^"]+)"', query['jql'])
                return {'issues': [by_key[k].view(query, search=True) for k in sorted(keys) if k in by_key], 'isLast': True}
            issue = by_key[request.path.split('/')[5]]
            return issue.comment_page(request.query) if request.path.endswith('/comment') else issue.view(request.query)
        for _ in range(replies):
            self.respond(200, answer)

    def measure(self, script):
        self.requests.clear()
        self.sent.clear()
        result = self.run_shell(f'set -euo pipefail\n{script}')
        self.assertOk(result)
        return len(self.requests), sum(self.sent), result


class One(Context):
    def test_context(self):
        self.jira(Issue(1), replies=2)
        _, _, result = self.measure('jira_issue_context D-1 2')
        data = result.json
        self.assertTrue(data.pop('descriptionText').startswith('Requisito em espec.pdf\n\nTexto do requisito.'))
        items = data['comments'].pop('items')
        self.assertEqual([(c['id'], c['author'], c['text'].split('\n')[0]) for c in items],
                         [('3', {'accountId': 'conta-0', 'displayName': 'Pessoa 0'}, 'Comentário 3'),
                          ('2', {'accountId': 'conta-2', 'displayName': 'Pessoa 2'}, 'Comentário 2')])
        small = {'created': '2026-01-01T00:00:00.000-0300', 'mimeType': 'application/octet-stream'}
        link = {'status': 'Concluído', 'type': 'Task'}
        self.assertEqual(data, {
            'key': 'D-1', 'id': '1001', 'project': {'id': '1', 'key': 'D'}, 'type': {'id': '10', 'name': 'Task', 'subtask': False},
            'status': {'id': '3', 'name': 'Em análise', 'category': 'indeterminate'},
            'assignee': {'accountId': 'conta-1', 'displayName': 'Pessoa 1'}, 'updated': '2026-02-03T04:05:06.000-0300',
            'summary': 'Issue 1', 'priority': 'Média', 'labels': ['api'],
            'parent': {'key': 'D-900', 'summary': 'Relacionada D-900', 'status': 'Aberto', 'type': 'Task'},
            'subtasks': [{'key': 'D-901', 'summary': 'Relacionada D-901', **link}],
            'links': [{'relation': 'é bloqueada por', 'key': 'D-902', 'summary': 'Relacionada D-902', **link},
                      {'relation': 'bloqueia', 'key': 'D-903', 'summary': 'Relacionada D-903', **link}],
            # tela.png só é citada no comentário 1, que ficou fora do recorte.
            'attachments': [{'id': '1', 'filename': 'espec.pdf', 'size': 10, 'mentioned': True, **small},
                            {'id': '2', 'filename': 'tela.png', 'size': 20, 'mentioned': False, **small},
                            {'id': '3', 'filename': 'outro.zip', 'size': 30, 'mentioned': False, **small}],
            'comments': {'count': 2, 'total': 3, 'complete': False, 'stoppedBy': 'limit'}})
        self.assertEqual(self.requests[0].query, {'fields': BASE_FIELDS})
        self.assertEqual(self.requests[1].query, {'orderBy': '-created', 'maxResults': '2', 'startAt': '0'})

    def test_without_comments_and_with_extra_fields(self):
        self.jira(Issue(1), replies=1)
        calls, _, result = self.measure('jira_issue_context D-1 0 "customfield_10003, duedate"')
        self.assertEqual(calls, 1)
        self.assertIsNone(result.json['comments'])
        self.assertEqual(list(result.json['fields']), ['customfield_10003'])
        self.assertEqual(self.requests[0].query['fields'], BASE_FIELDS + ',customfield_10003,duedate')

    def test_default_quantity_and_mentioned_attachment(self):
        self.jira(Issue(1), replies=2)
        _, _, result = self.measure('jira_issue_context D-1')
        self.assertEqual((result.json['comments']['count'], result.json['comments']['complete']), (3, True))
        self.assertEqual([a['mentioned'] for a in result.json['attachments']], [True, True, False])

    def test_sparse_issue(self):
        issue = Issue(1, comments=0)
        issue.fields = {**{n: None for n in ('assignee', 'priority', 'description', 'parent')},
                        **{n: issue.fields[n] for n in ('project', 'issuetype', 'status')}, 'attachment': []}
        self.jira(issue, replies=2)
        _, _, result = self.measure('jira_issue_context D-1')
        self.assertEqual({k: result.json[k] for k in ('descriptionText', 'assignee', 'parent', 'links', 'attachments', 'subtasks')},
                         {'descriptionText': '', 'assignee': None, 'parent': None, 'links': [], 'attachments': [], 'subtasks': []})
        self.assertEqual(result.json['comments'], {'items': [], 'count': 0, 'total': 0, 'complete': True, 'stoppedBy': 'end'})

    def test_failures(self):
        self.respond(404, {})
        self.assertFailed(self.run_shell('jira_issue_context D-1'), 44)
        self.jira(Issue(1), replies=1)
        self.respond(500, {})
        result = self.run_shell('jira_issue_context D-1')
        self.assertFailed(result, 100)
        self.assertEqual(result.out, '')

    def test_partial_comments_are_signalled(self):
        self.jira(Issue(1), replies=1)
        self.respond(200, {'comments': [], 'total': 4})
        result = self.run_shell('jira_issue_context D-1')
        self.assertFailed(result, 14)
        self.assertEqual(result.json['comments']['stoppedBy'], 'server')

    def test_invalid_arguments_send_nothing(self):
        for call in ('jira_issue_context', 'jira_issue_context D-1 x', 'jira_issue_context D-1 5 "*all"',
                     'jira_issues_context', 'jira_issues_context " , "', 'jira_issues_context "D-1,D/2"',
                     'jira_issues_context D-1 -1', 'jira_issues_context D-1 1 "a b"',
                     'jira_issues_context "$(seq -f D-%g 101)"'):
            self.assertFailed(self.run_shell(call), 10)
        self.assertEqual(self.curl_args, [])


class Many(Context):
    def keys(self, data):
        return [i['key'] for i in data['issues']]

    def test_one_search_is_enough(self):
        self.jira(Issue(1), Issue(2, comments=0), Issue(3, comments=8), replies=1)
        _, _, result = self.measure('jira_issues_context "D-3, D-1 D-2,D-1" 2')
        self.assertEqual(self.keys(result.json), ['D-3', 'D-1', 'D-2'])
        self.assertEqual((result.json['count'], result.json['complete'], result.json['notFound']), (3, True, []))
        self.assertEqual([[c['id'] for c in i['comments']['items']] for i in result.json['issues']], [['8', '7'], ['3', '2'], []])
        self.assertEqual(self.requests[0].query, {'jql': 'key in ("D-3","D-1","D-2")', 'maxResults': '3',
                                                  'fields': BASE_FIELDS + ',comment'})

    def test_same_content_as_the_individual_reading(self):
        issue = Issue(1, comments=8)
        self.jira(issue, replies=3)
        one = self.measure('jira_issue_context D-1 3 customfield_10003')[2].json
        many = self.measure('jira_issues_context D-1 3 customfield_10003')[2].json
        self.assertEqual(many['issues'], [one])

    def test_only_missing_comments_are_read_individually(self):
        self.jira(Issue(1), Issue(2, comments=EMBEDDED + 5), replies=2)
        _, _, result = self.measure('jira_issues_context D-1,D-2 2')
        self.assertEqual([r.path.split('/')[-2:] for r in self.requests], [['search', 'jql'], ['D-2', 'comment']])
        self.assertEqual([c['id'] for c in result.json['issues'][1]['comments']['items']], ['25', '24'])
        self.jira(Issue(1), Issue(2, comments=EMBEDDED + 5), replies=1)
        self.measure('jira_issues_context D-1,D-2 0')
        self.assertEqual(self.requests[0].query['fields'], BASE_FIELDS)

    def test_unproven_embedded_comments_are_read_individually(self):
        # A documentação mostra comment como lista simples, sem total.
        good = Issue(1).comments
        for value in (good, None, {'comments': good}, {'comments': [{'id': '1', 'created': 'ontem'}], 'total': 1}):
            issue = Issue(1)
            view = issue.view({'fields': BASE_FIELDS})
            view['fields']['comment'] = value
            self.respond(200, {'issues': [view]})
            self.jira(issue, replies=1)
            calls, _, result = self.measure('jira_issues_context D-1 2')
            self.assertEqual(calls, 2)
            self.assertEqual(result.json['issues'][0]['comments']['total'], 3)

    def test_embedded_comments_are_ordered_by_instant(self):
        issue = Issue(1)
        for comment, created in zip(issue.comments, ('2026-01-01T10:00:00.000-0300', '2026-01-01T12:30:00.000+0000',
                                                     '2026-01-01T13:00:00.500+0000')):
            comment['created'] = created
        self.jira(issue, replies=1)
        _, _, result = self.measure('jira_issues_context D-1 3')
        self.assertEqual([c['id'] for c in result.json['issues'][0]['comments']['items']], ['3', '1', '2'])

    def trail(self):
        return [r.path.split('/', 4)[-1] for r in self.requests]

    def test_issue_missing_from_the_search(self):
        # D-2 existe, mas o índice ainda não a mostra. D-9 não existe.
        self.jira(Issue(1), replies=1)
        self.jira(Issue(2), replies=2)
        self.respond(404, {'errorMessages': ['x']})
        result = self.run_shell('set -euo pipefail; jira_issues_context D-2,D-9,D-1 1')
        self.assertFailed(result, 14)
        self.assertEqual(self.trail(), ['search/jql', 'issue/D-2', 'issue/D-2/comment', 'issue/D-9'])
        self.assertEqual(self.keys(result.json), ['D-2', 'D-1'])
        self.assertEqual({k: result.json[k] for k in ('notFound', 'complete', 'stoppedBy', 'count')},
                         {'notFound': ['D-9'], 'complete': False, 'stoppedBy': 'server', 'count': 2})
        self.assertIn('Resultado parcial', result.err)

    def test_refused_search_falls_back_to_individual_reads(self):
        self.respond(400, {'errorMessages': ["An issue with key 'D-9' does not exist for field 'key'."]})
        self.jira(Issue(1), replies=1)
        self.respond(404, {})
        result = self.run_shell('jira_issues_context D-1,D-9 0')
        self.assertFailed(result, 14)
        self.assertEqual(self.trail(), ['search/jql', 'issue/D-1', 'issue/D-9'])
        self.assertEqual((self.keys(result.json), result.json['notFound']), (['D-1'], ['D-9']))

    def test_search_cut_by_the_server_is_completed(self):
        self.respond(200, {'issues': [Issue(1).view({'fields': BASE_FIELDS})], 'isLast': False})
        self.jira(Issue(2), replies=1)
        result = self.run_shell('jira_issues_context D-1,D-2 0')
        self.assertOk(result)
        self.assertEqual((self.keys(result.json), result.json['complete']), (['D-1', 'D-2'], True))

    def test_comments_cut_by_the_server_are_signalled(self):
        self.jira(Issue(1, comments=EMBEDDED + 5), replies=1)
        self.respond(200, {'comments': [], 'total': EMBEDDED + 5})
        result = self.run_shell('jira_issues_context D-1')
        self.assertFailed(result, 14)
        self.assertEqual((result.json['complete'], result.json['stoppedBy'], result.json['notFound']), (False, 'server', []))

    def test_moved_issue_and_other_references(self):
        moved = Issue(1).view({'fields': BASE_FIELDS})
        self.respond(200, {'issues': [moved]})
        self.respond(200, moved)
        result = self.run_shell('jira_issues_context ANTIGA-7,d-1,1001 0')
        self.assertOk(result)
        self.assertEqual([(i['key'], i.get('requestedKey')) for i in result.json['issues']],
                         [('D-1', 'ANTIGA-7'), ('D-1', None), ('D-1', None)])
        self.assertEqual(self.trail(), ['search/jql', 'issue/ANTIGA-7'])

    def test_failures(self):
        for replies, code in (([(500, {})], 100), ([(200, {'issues': []}), (401, {})], 41)):
            for reply in replies:
                self.respond(*reply)
            result = self.run_shell('jira_issues_context D-1')
            self.assertFailed(result, code)
            self.assertEqual(result.out, '')


class Cost(Context):
    """Chamadas e bytes de corpo recebidos nas mesmas fixtures sintéticas.

    "Antes" é o fluxo anterior à Etapa 2: jira_get_issue, com as expansões que o resumo
    antigo também pedia, mais jira_get_comments, por issue. Os números descrevem estas
    fixtures e servem para detectar regressão. Não estimam ganho em um Jira real.
    """
    BEFORE = 'jira_get_issue {0} >/dev/null; jira_get_comments {0} >/dev/null\n'

    def compare(self, issues, after, calls, recorded):
        self.jira(*issues, replies=calls[0])
        before = self.measure(''.join(self.BEFORE.format(i.key) for i in issues))[:2]
        self.jira(*issues, replies=calls[1])
        now = self.measure(after)[:2]
        self.assertEqual((before, now), recorded)
        self.assertEqual((before[0], now[0]), calls)
        self.assertLess(now[1], before[1])

    def test_one_issue_with_a_long_history(self):
        self.compare([Issue(1, comments=40)], 'jira_issue_context D-1', (2, 2), ONE)

    def test_one_issue_without_comments(self):
        self.compare([Issue(1, comments=40)], 'jira_issue_context D-1 0', (2, 1), ONE_WITHOUT_COMMENTS)

    def test_ten_issues(self):
        # Duas das dez têm mais comentários do que a busca inclui.
        issues = [Issue(n, comments=n * 5 // 2) for n in range(1, 11)]
        keys = ','.join(i.key for i in issues)
        self.compare(issues, f'jira_issues_context {keys}', (20, 3), TEN)
