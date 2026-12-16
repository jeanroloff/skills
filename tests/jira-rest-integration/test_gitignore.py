"""Diagnóstico de .jira-integration em relação ao Git."""
from harness import Case


class GitState(Case):
    def check(self, root, state, message=None):
        before = {p: p.read_bytes() for p in (root / '.gitignore', root / '.jira-integration') if p.exists()}
        result = self.run_shell('_jira_config_git_state; if jira_gitignore_covers_config; then echo sim; fi', cwd=root)
        self.assertEqual(result.out, state + '\n' + ('sim\n' if state == 'ignored' else ''))
        result = self.run_shell('jira_init', cwd=root)
        if state != 'missing':
            self.assertOk(result)
        if message:
            self.assertIn(message, result.err)
        else:
            self.assertEqual(result.err, '')
        self.assertNoSecret(result)
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)

    def test_ignored(self):
        self.check(self.make_project('r', git=True), 'ignored')

    def test_ignored_by_private_exclude(self):
        root = self.make_project('r', git=True, ignore=False)
        (root / '.git' / 'info' / 'exclude').write_text('.jira-integration\n')
        self.check(root, 'ignored')

    def test_not_ignored(self):
        self.check(self.make_project('r', git=True, ignore=False), 'not-ignored', 'não está coberto')

    def test_tracked_even_when_listed_in_gitignore(self):
        root = self.make_project('r', git=True)
        self.git(root, 'add', '-f', '.jira-integration')
        self.check(root, 'tracked', 'git rm --cached')
        self.git(root, 'commit', '-qm', 'x')
        self.check(root, 'tracked', 'revogue o token')

    def test_missing(self):
        self.check(self.make_project('r', git=True, config=False), 'missing', 'não encontrado')

    def test_outside_git(self):
        self.check(self.make_project('com'), 'ignored')
        self.check(self.make_project('sem', ignore=False), 'not-ignored', 'não está coberto')
        comment = self.make_project('comentado', ignore=False)
        (comment / '.gitignore').write_text('# ver x/.jira-integration\nsub/.jira-integration\n')
        self.check(comment, 'not-ignored', 'não está coberto')
