import unittest
from check_git_safety import blocked_path, content_findings


class GitSafetyTests(unittest.TestCase):
    def test_private_artifacts_and_env_are_blocked_anywhere(self):
        for name in ['data/file.csv', 'copied.twbx', 'extract.hyper', 'demo.ipynb', '.env.local', 'reports/note.txt']:
            self.assertTrue(blocked_path(name), name)
        self.assertFalse(blocked_path('.env.example'))
        self.assertFalse(blocked_path('python/crmls_listed.py'))

    def test_secret_literal_is_reported_without_value(self):
        value = 'synthetic-' + 'credential-for-test'
        result = content_findings('example.py', 'AUTH_KEY = ' + repr(value))
        self.assertIn('credential-named literal', result)
        self.assertNotIn(value, str(result))

    def test_environment_lookup_and_synthetic_email_are_allowed(self):
        self.assertFalse(content_findings('safe.py', 'auth_key = os.environ.get("KEY")'))
        self.assertFalse(content_findings('safe.py', 'email = "agent@example.com"'))
        self.assertIn('non-example email requires review', content_findings('note.txt', 'person@' + 'private.test'))


if __name__ == '__main__':
    unittest.main()
