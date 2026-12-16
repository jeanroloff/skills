"""Documentos ADF gerados a partir de texto simples."""
from harness import Case

SAMPLES = (
    'uma linha', 'Olá, "ação" \\ / <b>&amp;</b> \'x\' $HOME `id` %s 🚀 日本語', 'a\nb', 'a\n\nb', 'a\r\nb\r\n\r\nc',
    '\n\n  a  \n\n\n\nb\n', 'a\n \t \nb', '\ta\n  b', 'linha\n', '{"type":"doc"}', '-n', 'a\\nb',
    '', ' ', '\n', ' \n\t\r\n ',
)
RICH = {'version': 1, 'type': 'doc', 'content': [
    {'type': 'bulletList', 'content': [{'type': 'listItem', 'content': [{'type': 'paragraph', 'content': [
        {'type': 'text', 'text': 'item com ', 'marks': [{'type': 'strong'}]},
        {'type': 'text', 'text': 'link', 'marks': [{'type': 'link', 'attrs': {'href': 'https://exemplo.test/a?b=c&d'}}]},
        {'type': 'mention', 'attrs': {'id': 'abc', 'text': '@Pessoa'}}, {'type': 'hardBreak'}]}]}]},
    {'type': 'codeBlock', 'attrs': {'language': 'bash'}, 'content': [{'type': 'text', 'text': 'echo "a\\nb"\n\tok'}]}]}


def text_nodes(node):
    if isinstance(node, dict):
        if node.get('type') == 'text':
            yield node
        for value in node.values():
            yield from text_nodes(value)
    elif isinstance(node, list):
        for value in node:
            yield from text_nodes(value)


def plain(doc):
    """Reconstrói o texto: hardBreak vira quebra e parágrafos são separados por linha em branco."""
    return '\n\n'.join(''.join('\n' if n['type'] == 'hardBreak' else n['text'] for n in p['content'])
                       for p in doc['content'])


class Adf(Case):
    def adf(self, text):
        result = self.run_shell('set -euo pipefail; jira_adf_text "$TEXT"', env={'TEXT': text})
        self.assertOk(result)
        return result.json

    def test_structure(self):
        self.assertEqual(self.adf('a\nb\n\nc'), {'version': 1, 'type': 'doc', 'content': [
            {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'a'}, {'type': 'hardBreak'},
                                              {'type': 'text', 'text': 'b'}]},
            {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'c'}]}]})

    def test_text_is_preserved_and_never_empty(self):
        for sample in SAMPLES:
            doc = self.adf(sample)
            self.assertEqual((doc['version'], doc['type']), (1, 'doc'))
            for node in text_nodes(doc):
                self.assertTrue(node['text'].strip(), (sample, doc))
            for paragraph in doc['content']:
                self.assertTrue(paragraph['content'])
                self.assertNotEqual(paragraph['content'][0]['type'], 'hardBreak')
                self.assertNotEqual(paragraph['content'][-1]['type'], 'hardBreak')
            lines = sample.replace('\r\n', '\n').split('\n')
            expected, block = [], []
            for line in lines + ['']:
                if line.strip():
                    block.append(line)
                elif block:
                    expected.append('\n'.join(block))
                    block = []
            self.assertEqual(plain(doc), '\n\n'.join(expected))

    def test_without_argument(self):
        result = self.run_shell('set -u; jira_adf_text')
        self.assertEqual(result.json, {'version': 1, 'type': 'doc', 'content': []})

    def test_comment_body(self):
        self.respond(201, {'id': '1'})
        text = 'Implementação concluída.\nPR: https://exemplo.test/pr/1?a=b&c="d"\n\nTestes: \\o/'
        self.assertOk(self.run_shell('jira_add_comment D-1 "$TEXT"', env={'TEXT': text}))
        body = self.requests[0].json['body']
        self.assertEqual(plain(body), text)
        self.assertEqual(len(body['content']), 2)

    def test_blank_comment_is_refused(self):
        for text in ('', ' ', '\n\n', ' \t\r\n '):
            result = self.run_shell('jira_add_comment D-1 "$TEXT"', env={'TEXT': text})
            self.assertFailed(result, 10)
            self.assertIn('comentário', result.err)
        self.assertEqual(self.requests, [])

    def test_optional_description(self):
        for description in (None, '', '  \n '):
            self.respond(201, {'id': '1', 'key': 'D-2'})
            extra = '' if description is None else ' Task "$TEXT"'
            self.assertOk(self.run_shell('jira_create_issue D "Título"' + extra, env={'TEXT': description or ''}))
            self.assertEqual(self.requests[-1].json, {'fields': {
                'project': {'key': 'D'}, 'summary': 'Título', 'issuetype': {'name': 'Task'}}})
        self.respond(201, {'id': '1', 'key': 'D-2'})
        self.assertOk(self.run_shell('jira_create_issue D "Título" Bug "$TEXT"', env={'TEXT': 'Passo 1\nPasso 2'}))
        fields = self.requests[-1].json['fields']
        self.assertEqual(plain(fields['description']), 'Passo 1\nPasso 2')
        self.assertEqual(fields['issuetype'], {'name': 'Bug'})

    def test_structured_adf_is_sent_unchanged(self):
        import json
        payload = {'fields': {'description': RICH}, 'update': {'comment': [{'add': {'body': RICH}}]}}
        text = json.dumps(payload, ensure_ascii=False, indent=1)
        (self.project / 'rico.json').write_text(text)
        self.respond(204)
        self.assertOk(self.run_shell('jira_edit_issue_file D-1 rico.json'))
        self.assertEqual(self.requests[0].body.decode().rstrip('\n'), text)
        self.assertEqual(self.requests[0].json, payload)

    def test_structured_adf_with_empty_text_is_refused(self):
        import copy
        import json
        broken = copy.deepcopy(RICH)
        broken['content'][1]['content'][0]['text'] = ''
        for payload in ({'fields': {'description': broken}}, {'update': {'comment': [{'add': {'body': broken}}]}}):
            (self.project / 'rico.json').write_text(json.dumps(payload))
            result = self.run_shell('jira_edit_issue_file D-1 rico.json')
            self.assertFailed(result, 10)
            self.assertIn('nó de texto ADF vazio', result.err)
        # Um campo de texto comum vazio não é ADF e continua permitido.
        (self.project / 'rico.json').write_text('{"fields":{"environment":null,"customfield_1":{"type":"text","text":""}}}')
        self.respond(204)
        self.assertOk(self.run_shell('jira_edit_issue_file D-1 rico.json'))
