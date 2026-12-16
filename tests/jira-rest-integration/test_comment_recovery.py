"""Reconhecer um comentário depois de um envio sem resposta, sem publicar de novo."""
import json

from harness import Case

ME, OTHER = 'eu-1', 'outra-2'
PR = 'https://git.exemplo.test/x/pull/12'


def comment(number, text, author=ME, created=None):
    content = [{'type': 'paragraph', 'content': [{'type': 'text', 'text': line}]} for line in text.split('\n\n')]
    return {'id': str(number), 'author': {'accountId': author, 'displayName': 'Pessoa'},
            'created': created or f'2026-01-{number:02d}T10:00:00.000-0300',
            'body': {'version': 1, 'type': 'doc', 'content': content}}


def mark(*comments):
    last = comments[-1] if comments else {}
    return json.dumps({'total': len(comments), 'lastId': last.get('id'), 'lastCreated': last.get('created')})


class Find(Case):
    def history(self, *comments, total=None):
        self.respond(200, {'comments': list(comments), 'total': len(comments) if total is None else total})

    def find(self, text, reference='', since='', me=True):
        if me:
            self.respond(200, {'accountId': ME, 'displayName': 'Eu'})
            self.replies.insert(0, self.replies.pop())
        result = self.run_shell('set -euo pipefail; jira_find_comment D-1 "$TEXT" "$REF" "$MARK"',
                                env={'TEXT': text, 'REF': reference, 'MARK': since})
        self.assertEqual(self.writes, [])
        return result

    def check(self, result, verdict, matches=(), similar=()):
        self.assertFailed(result, 14 if verdict == 'ambiguous' else 0)
        self.assertEqual((result.json['verdict'], result.json['matches'], result.json['similar']),
                         (verdict, [str(n) for n in matches], [str(n) for n in similar]))

    def test_mark(self):
        self.respond(200, {'comments': [comment(9, 'conteúdo privado')], 'total': 4})
        result = self.run_shell('jira_comment_mark D-1')
        self.assertOk(result)
        self.assertEqual(result.json, {'total': 4, 'lastId': '9', 'lastCreated': '2026-01-09T10:00:00.000-0300'})
        self.assertEqual(self.requests[0].query['maxResults'], '1')
        self.respond(200, {'comments': [], 'total': 0})
        self.assertEqual(self.run_shell('jira_comment_mark D-1').json, {'total': 0, 'lastId': None, 'lastCreated': None})
        self.respond(403, {})
        self.assertFailed(self.run_shell('jira_comment_mark D-1'), 43)

    def test_new_comment_after_the_mark(self):
        old, new = comment(1, 'Início.'), comment(2, 'Feito.\n\nAção: "ok"')
        self.history(old, new)
        self.check(self.find('Feito.  \n\n\nAção: "ok"', since=mark(old)), 'published', [2])
        self.history(new)
        self.check(self.find('Feito.\n\nAção: "ok"', since=mark()), 'published', [2])

    def test_identical_older_comment_is_not_the_new_one(self):
        # O mesmo texto publicado em outro ciclo é legítimo e não conta como este envio.
        old, last = comment(1, 'Iniciando.'), comment(3, 'Outro assunto', OTHER)
        self.history(old, last)
        self.check(self.find('Iniciando.', since=mark(old, last)), 'absent')
        self.history(old)
        self.check(self.find('Iniciando.', since=mark(old)), 'absent')
        self.history(old)
        self.check(self.find('Iniciando.'), 'ambiguous', [1])

    def test_mark_compares_instants_across_time_zones(self):
        last = comment(1, 'x', OTHER, '2026-01-01T12:00:00.000+0000')
        self.history(last, comment(2, 'Feito.', created='2026-01-01T09:30:00.000-0300'))
        self.check(self.find('Feito.', since=mark(last)), 'published', [2])
        self.history(last, comment(2, 'Feito.', created='2026-01-01T08:30:00.000-0300'))
        self.check(self.find('Feito.', since=mark(last)), 'absent')

    def test_author_matters(self):
        self.history(comment(2, f'Feito. PR: {PR}', OTHER))
        self.check(self.find(f'Feito. PR: {PR}', PR), 'absent')

    def test_reference_identifies_the_delivery(self):
        self.history(comment(1, f'Feito. PR: {PR}'))
        self.check(self.find(f'Feito. PR: {PR}', PR), 'published', [1])
        self.history(comment(1, f'Pronto, ver {PR}.'))
        self.check(self.find(f'Feito. PR: {PR}', PR), 'ambiguous', similar=[1])
        self.history(comment(1, f'Feito. PR: {PR}3'), comment(2, 'Feito.'))
        self.check(self.find(f'Feito. PR: {PR}', PR), 'absent')

    def test_reference_inside_a_link_or_card(self):
        for node in ({'type': 'text', 'text': 'PR', 'marks': [{'type': 'link', 'attrs': {'href': PR}}]},
                     {'type': 'inlineCard', 'attrs': {'url': PR}}):
            item = comment(1, 'x')
            item['body']['content'][0]['content'] = [node]
            self.history(item)
            self.check(self.find(f'Feito. PR: {PR}', PR), 'ambiguous', similar=[1])

    def test_every_page_is_read(self):
        self.history(comment(1, 'a'), comment(2, 'b'), total=3)
        self.history(comment(3, 'Feito.'), total=3)
        self.check(self.find('Feito.', since=mark(comment(1, 'a'))), 'published', [3])
        self.assertEqual([r.query.get('startAt') for r in self.requests], [None, '0', '2'])

    def test_incomplete_history_proves_nothing(self):
        self.history(comment(1, 'a'), total=5)
        self.history(total=5)
        result = self.find('Feito.', since=mark(comment(1, 'a')))
        self.check(result, 'ambiguous')
        self.assertFalse(result.json['complete'])

    def test_failures(self):
        self.respond(500, {})
        self.assertFailed(self.find('x'), 100)
        for args in ('', 'D-1', 'D-1 " "', 'D-1 x "" texto', 'D-1 x "" "[]"', 'D-1 x "" "{}"'):
            self.requests.clear()
            self.assertFailed(self.run_shell(f'set -u; jira_find_comment {args}'), 10)
            self.assertEqual(self.requests, [])


class Publish(Case):
    def test_returned_id_is_kept(self):
        self.respond(201, comment(77, 'Feito.'))
        result = self.run_shell('jira_add_comment D-1 Feito.')
        self.assertOk(result)
        self.assertEqual(result.json['id'], '77')

    def test_repeated_text_is_still_published(self):
        for number in (1, 2):
            self.respond(201, comment(number, 'Iniciando.'))
        self.assertOk(self.run_shell('jira_add_comment D-1 Iniciando. && jira_add_comment D-1 Iniciando.'))
        self.assertEqual(len(self.writes), 2)

    def test_unknown_result_points_to_the_search(self):
        for reply, code in (({'drop': True}, 12), ({'status': 502}, 102)):
            self.requests.clear()
            self.respond(**reply)
            result = self.run_shell('jira_add_comment D-1 Feito.')
            self.assertFailed(result, code)
            self.assertIn('jira_find_comment D-1', result.err)
            self.assertEqual(len(self.writes), 1)
        self.respond(403, {})
        self.assertNotIn('jira_find_comment', self.run_shell('jira_add_comment D-1 Feito.').err)
