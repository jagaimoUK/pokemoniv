import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from pvpoke_tournament_gemini_sdk import GeminiSession, ProviderFailure
from pvpoke_tournament_vertex_sdk import vertex_session


class Credentials:
    def __init__(self, project=None):
        self.quota_project_id = project


class VertexFactoryTests(unittest.TestCase):
    def setUp(self):
        google = ModuleType("google")
        self.client = Mock()
        self.types = SimpleNamespace(HttpOptions=SimpleNamespace, HttpRetryOptions=SimpleNamespace)
        google.genai = SimpleNamespace(Client=self.client, types=self.types)
        self.mods = patch.dict(sys.modules, {
            "google": google,
            "google.auth.credentials": SimpleNamespace(Credentials=Credentials),
            "google.genai": google.genai,
        })
        self.mods.start()
        self.addCleanup(self.mods.stop)

    def test_disabled_has_no_client(self):
        with self.assertRaisesRegex(ProviderFailure, "vertex_disabled"):
            vertex_session(project="project-test", credentials=Credentials())
        self.client.assert_not_called()

    def test_untrusted_args_have_no_client(self):
        for project, credentials in [("foo", Credentials()), ("project-test", None),
                                     ("project-test", object()),
                                     ("project-test", Credentials("other-project"))]:
            with self.subTest(project=project), self.assertRaises(ProviderFailure):
                vertex_session(trusted_enable=True, project=project, credentials=credentials)
        self.client.assert_not_called()

    def test_config_is_explicit_no_key_and_no_retry(self):
        adc = Credentials("project-test")
        session = vertex_session(trusted_enable=True, project="project-test", credentials=adc)
        self.assertIsInstance(session, GeminiSession)
        kw = self.client.call_args.kwargs
        self.assertTrue(kw["enterprise"])
        self.assertEqual(kw["project"], "project-test")
        self.assertEqual(kw["location"], "global")
        self.assertIs(kw["credentials"], adc)
        self.assertNotIn("api_key", kw)
        self.assertEqual(kw["http_options"].base_url, "https://aiplatform.googleapis.com")
        self.assertEqual(kw["http_options"].retry_options.attempts, 1)

    def test_sdk_exception_is_sanitized(self):
        self.client.side_effect = RuntimeError("private diagnostic")
        with self.assertRaisesRegex(ProviderFailure, "^vertex_unavailable$"):
            vertex_session(trusted_enable=True, project="project-test", credentials=Credentials())


if __name__ == "__main__":
    unittest.main()
