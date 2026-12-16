"""Extração de texto legível de documentos ADF."""
import json

from harness import Case


def text(value, *marks):
    marks = [m if isinstance(m, dict) else {'type': m} for m in marks]
    return {'type': 'text', 'text': value, **({'marks': marks} if marks else {})}


def link(href):
    return {'type': 'link', 'attrs': {'href': href}}


def node(kind, *content, **attrs):
    return {'type': kind, **({'attrs': attrs} if attrs else {}), **({'content': list(content)} if content else {})}


def p(*content):
    return node('paragraph', *[text(c) if isinstance(c, str) else c for c in content])


def item(*content):
    return node('listItem', *[p(c) if isinstance(c, str) else c for c in content])


def doc(*content):
    return {'version': 1, 'type': 'doc', 'content': list(content)}


class Reading(Case):
    def convert(self, document):
        result = self.run_shell('set -euo pipefail; jira_adf_to_text', stdin=json.dumps(document).encode())
        self.assertOk(result)
        self.assertEqual(result.err, '')
        return result.out

    def check(self, expected, *content):
        self.assertEqual(self.convert(doc(*content)), expected + '\n')

    def test_paragraphs_headings_and_breaks(self):
        self.check('## Título\n\nOlá, "ação" \\ 🚀\nsegunda linha\n\n---\n\nfim',
                   node('heading', text('Título'), level=2), p('Olá, "ação" \\ 🚀', node('hardBreak'), 'segunda linha'),
                   p(), node('rule'), p('fim'))

    def test_nested_lists(self):
        self.check('- um\n- dois\n  3. três\n  4. quatro\n     segunda linha\n     - cinco\n- \n- seis',
                   node('bulletList', item('um'), item('dois', node(
                       'orderedList', item('três'),
                       item(p('quatro', node('hardBreak'), 'segunda linha'), node('bulletList', item('cinco'))),
                       order=3)), item(), item('seis')))

    def test_links_and_nested_marks(self):
        url = 'https://exemplo.test/a?b=c&d'
        self.check(
            f'ver [o ]({url})[`código`]({url}) {url} [`a`]({url}) negrito [~~`tudo`~~]({url})',
            p('ver ', text('o ', 'strong', link(url)), text('código', link(url), 'code'), ' ', text(url, link(url)), ' ',
              text('a', 'em', 'code', link(url)), ' ', text('negrito', 'strong', 'em', 'underline',
                                                           {'type': 'textColor', 'attrs': {'color': '#fff'}}),
              ' ', text('tudo', link(url), 'strike', {'type': 'desconhecida'}, 'code')))

    def test_mentions_and_inline_nodes(self):
        self.check('@Pessoa @abc:1 😀 :ok: 2026-01-02 2020-02-19 [EM ANÁLISE] https://exemplo.test/x @desconhecido',
                   p(node('mention', id='1', text='@Pessoa'), ' ', node('mention', id='abc:1', text=''), ' ',
                     node('emoji', shortName=':x:', text='😀'), ' ', node('emoji', shortName=':ok:'), ' ',
                     node('date', timestamp='1767312000000'), ' ', node('date', timestamp='1582152559'), ' ',
                     node('status', text='EM ANÁLISE', color='blue'), ' ',
                     node('inlineCard', url='https://exemplo.test/x'), ' ', node('mention')))
        self.check('sem data', p(node('date', timestamp='sem data')))

    def test_code_blocks_are_literal(self):
        self.check('```bash\nif x; then\n\techo "a\\nb" | cat\n\nfi\n```',
                   node('codeBlock', text('if x; then\n\techo "a\\nb" | cat\n\nfi'), language='bash'))
        self.check('````\n```\nx\n````', node('codeBlock', text('```\nx')))
        self.check('- passo\n  ```\n  a\n    b\n  ```', node('bulletList', item('passo', node('codeBlock', text('a\n  b')))))

    def test_containers(self):
        self.check('> citação\n> \n> - x', node('blockquote', p('citação'), node('bulletList', item('x'))))
        self.check('> [warning]\n> cuidado', node('panel', p('cuidado'), panelType='warning'))
        self.check('▸ Detalhes\n\ndentro', node('expand', p('dentro'), title='Detalhes'))
        self.check('esquerda\n\ndireita', node('layoutSection', node('layoutColumn', p('esquerda')),
                                               node('layoutColumn', p('direita'))))

    def test_tasks_and_decisions(self):
        self.check('- [x] feito\n- [ ] aberto\n  - [ ] filho',
                   node('taskList', node('taskItem', text('feito'), state='DONE'), node('taskItem', text('aberto'), state='TODO'),
                        node('taskList', node('taskItem', text('filho'), state='TODO'))))
        self.check('- Decisão: usar shell', node('decisionList', node('decisionItem', text('usar shell'), state='DECIDED')))

    def test_tables(self):
        self.check('| A | B |\n| 1 \\| 2 | x / - y |  |',
                   node('table', node('tableRow', node('tableHeader', p('A')), node('tableHeader', p('B'))),
                        node('tableRow', node('tableCell', p('1 | 2')),
                             node('tableCell', p('x'), node('bulletList', item('y'))), node('tableCell'))))

    def test_media(self):
        self.check('[mídia: tela.png]\nlegenda\n\n[mídia: id-1]\n[[mídia: foto https://exemplo.test/i.png]](https://exemplo.test)',
                   node('mediaSingle', node('media', id='id-0', type='file', alt='tela.png'), node('caption', text('legenda'))),
                   node('mediaGroup', node('media', id='id-1', type='file'),
                        {**node('media', type='external', url='https://exemplo.test/i.png', alt='foto'),
                         'marks': [link('https://exemplo.test')]}))

    def test_unknown_nodes_keep_their_text(self):
        self.check('antes\n\nTítulo novo\ncorpo\n\n- item\n\n[conteúdo não exibido: misterioso]\n\nperdido',
                   p('antes'), node('blocoNovo', p('corpo'), node('bulletList', item('item')), title='Título novo'),
                   node('misterioso', localId='1'),
                   {'type': 'unsupportedBlock', 'attrs': {'originalValue': p('perdido')}})
        self.check('a novo b', p('a ', node('linhaNova', text='novo'), ' b'))
        self.check('[extensão: macro]\nresumo\ncorpo', node('bodiedExtension', p('corpo'), extensionKey='macro', text='resumo'))
        self.check('Título https://exemplo.test/y', node('blockCard', data={'name': 'Título', '@id': 'https://exemplo.test/y'}))

    def test_irregular_structure(self):
        self.check('solto [x](https://exemplo.test)\n\ntexto\n\nobjeto\n\n7', text('solto '), text('x', link('https://exemplo.test')),
                   node('paragraph', 'texto'), {'type': 'paragraph', 'content': text('objeto')}, 7, None,
                   {'type': 'paragraph', 'attrs': [], 'marks': 'x'})
        self.check('- a\n- 1\n- b\n\n- [ ] c\n- [ ] d',
                   node('bulletList', 'a', 1, text('b')),
                   node('taskList', 'c', {'type': 'taskItem', 'attrs': [], 'content': [text('d')]}))
        self.check('# x', {'type': 'heading', 'attrs': {'level': 'a'}, 'content': [text('x')]})

    def test_every_text_survives_deep_nesting(self):
        tree, words = p('nível 0'), ['nível 0']
        for level, kind in enumerate(('listItem', 'bulletList', 'tableCell', 'tableRow', 'table', 'novoA', 'panel',
                                      'expand', 'novoB', 'blockquote', 'layoutColumn', 'bodiedExtension') * 3, 1):
            words.append(f'nível {level}')
            tree = node(kind, p(words[-1]), tree)
        output = self.convert(doc(tree))
        for word in words:
            self.assertIn(word, output)

    def test_absent_content(self):
        for document in (None, '', doc(), {'type': 'doc'}, {'type': 'doc', 'content': None}, doc(p())):
            self.assertEqual(self.convert(document), '', document)
        self.assertEqual(self.convert('texto simples'), 'texto simples\n')

    def test_control_characters_are_removed(self):
        self.check('a[31mb\tc\nd', p('a\x1b[31mb\x07\tc\r\nd\x9b'))

    def test_invalid_input(self):
        for raw in (b'', b'{', b'{}', b'[]', b'{"fields":{}}', b'{"type":"doc"}{"type":"doc"}'):
            result = self.run_shell('jira_adf_to_text', stdin=raw)
            self.assertFailed(result, 10)
            self.assertEqual(result.out, '')
        self.assertFailed(self.run_shell('jira_adf_to_text inexistente.json'), 10)

    def test_file_and_round_trip(self):
        (self.project / '-descrição.json').write_text(json.dumps(doc(p('do arquivo'))))
        self.assertEqual(self.run_shell('jira_adf_to_text "-descrição.json"').out, 'do arquivo\n')
        sample = 'Um\nDois "ação" \\n\n\nTrês'
        result = self.run_shell('jira_adf_text "$TEXT" | jira_adf_to_text', env={'TEXT': sample})
        self.assertEqual(result.out, sample + '\n')

    def test_original_document_stays_available(self):
        original = doc(p(node('mention', id='abc', text='@Pessoa'), text(' negrito', 'strong')))
        self.respond(200, {'id': '1', 'key': 'D-1', 'fields': {'description': original}})
        result = self.run_shell('issue="$(jira_issue_fields D-1 description)"; printf "%s" "$issue" | jq -c .fields.description; '
                                'printf "%s" "$issue" | jq .fields.description | jira_adf_to_text')
        self.assertOk(result)
        first, second = result.out.splitlines()
        self.assertEqual((json.loads(first), second), (original, '@Pessoa negrito'))

    def test_large_document(self):
        block = [p('ação ' * 50), node('bulletList', *[item(f'item {n}') for n in range(10)])]
        output = self.convert(doc(*(block * 1000)))
        self.assertEqual(output.count('item 9'), 1000)
        self.assertGreater(len(output.encode()), 300_000)
