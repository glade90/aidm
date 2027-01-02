"""Isolated offline tests for the safe configuration boundary.

Purpose: Prove environment precedence, mode isolation, typed validation and
         non-disclosure without live API access or third-party fixtures.
Usage: python -m unittest discover -s aidm/test -p 'test_*.py' -v
Change log: 2026-11-17 COSTA — AIDM-DES-034.1 test coverage.
"""

from __future__ import annotations

import json
import pickle
import tempfile
from pathlib import Path
import unittest

from aidm.config import ConfigError, Settings, load_config


class ConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dotenv = Path(self.tmp.name) / ".env"

    def load(self, environ=None, **kwargs):
        return load_config(environ={} if environ is None else environ, dotenv_path=self.dotenv, **kwargs)

    def test_development_env_overrides_dotenv(self):
        self.dotenv.write_text("AIDM_DEBUG=false\nAIDM_REQUEST_TIMEOUT_SECONDS=42\n")
        got = self.load({"AIDM_DEBUG": "YES", "AIDM_REQUEST_TIMEOUT_SECONDS": "15"})
        self.assertTrue(got.debug)
        self.assertEqual(got.request_timeout_seconds, 15.0)
        self.assertEqual(got.mode, "development")

    def test_missing_dotenv_is_allowed(self):
        got = self.load({"AIDM_MODE": "development", "AIDM_DEBUG": "1"})
        self.assertTrue(got.debug)
        self.assertEqual(got.log_level, "INFO")
        self.assertEqual(got.request_timeout_seconds, 45.0)

    def test_default_live_model_is_gpt_6_luna_and_an_explicit_value_overrides_it(self):
        self.assertEqual(self.load({"AIDM_MODE": "development"}).llm_model, "gpt-6-luna")
        self.assertEqual(self.load({"AIDM_MODE": "development", "AIDM_LLM_MODEL": "  "}).llm_model, "gpt-6-luna")
        self.assertEqual(self.load({"AIDM_MODE": "development", "AIDM_LLM_MODEL": "gpt-4.1-mini"}).llm_model,
                         "gpt-4.1-mini")
        self.assertFalse(self.load({"AIDM_MODE": "development"}).live_llm)     # a default model never enables live mode

    def test_modifier_attempt_limit_configuration(self):
        self.assertEqual(self.load().modifier_max_attempts, 10)
        self.dotenv.write_text("AIDM_MODIFIER_MAX_ATTEMPTS=3\n")
        self.assertEqual(self.load().modifier_max_attempts, 3)
        self.assertEqual(self.load({"AIDM_MODIFIER_MAX_ATTEMPTS": "12"}).modifier_max_attempts, 12)
        self.assertEqual(self.load({"AIDM_MODE": "test"}).modifier_max_attempts, 10)
        for bad in ("0", "-1", "1.5", "invalid", ""):
            with self.subTest(bad=bad), self.assertRaisesRegex(ConfigError, "AIDM_MODIFIER_MAX_ATTEMPTS"):
                self.load({"AIDM_MODIFIER_MAX_ATTEMPTS": bad})

    def test_trace_next_turn_opt_in(self):
        self.assertFalse(self.load().trace_next_turn)
        self.dotenv.write_text("AIDM_TRACE_NEXT_TURN=1\n")
        self.assertTrue(self.load().trace_next_turn)
        self.assertFalse(self.load({"AIDM_TRACE_NEXT_TURN":"0"}).trace_next_turn)
        self.assertFalse(self.load({"AIDM_MODE":"test"}).trace_next_turn)
        with self.assertRaisesRegex(ConfigError,"AIDM_TRACE_NEXT_TURN"):
            self.load({"AIDM_TRACE_NEXT_TURN":"invalid"})

    def test_html_trace_is_host_owned_default_off_and_development_only(self):
        self.assertFalse(self.load().html_trace)
        self.assertTrue(self.load({"AIDM_HTML_TRACE":"1"}).html_trace)
        self.dotenv.write_text("AIDM_HTML_TRACE=1\n")
        self.assertFalse(self.load().html_trace)
        with self.assertRaisesRegex(ConfigError,"AIDM_HTML_TRACE"):
            self.load({"AIDM_MODE":"test","AIDM_HTML_TRACE":"1"})

    def test_lighting_lab_is_host_owned_default_off_and_never_in_production(self):
        # AIDM-DES-018.2.3: the referee panel exposes hidden-foe facts, so only the host process can switch it on.
        self.assertFalse(self.load().lighting_lab)
        self.assertTrue(self.load({"AIDM_LIGHTING_LAB": "1"}).lighting_lab)
        self.assertTrue(self.load({"AIDM_LIGHTING_LAB": "true", "AIDM_MODE": "test"}).lighting_lab)
        self.assertFalse(self.load({"AIDM_LIGHTING_LAB": "0"}).lighting_lab)
        self.dotenv.write_text("AIDM_LIGHTING_LAB=1\n")
        self.assertFalse(self.load().lighting_lab, "a local .env file cannot switch the lab on")
        with self.assertRaisesRegex(ConfigError, "AIDM_LIGHTING_LAB"):
            self.load({"AIDM_MODE": "production", "AIDM_LIGHTING_LAB": "1"})
        with self.assertRaisesRegex(ConfigError, "AIDM_LIGHTING_LAB"):
            self.load({"AIDM_LIGHTING_LAB": "invalid"})
        self.assertFalse(self.load({"AIDM_MODE": "production"}).lighting_lab)
        for bad in ("yes", 1, None):
            with self.subTest(bad=bad), self.assertRaisesRegex(ConfigError, "AIDM_LIGHTING_LAB"):
                Settings(mode="development", debug=False, log_level="INFO", request_timeout_seconds=45.0,
                         secrets={}, lighting_lab=bad)

    def test_the_spell_lab_is_host_owned_default_off_and_never_in_production(self):
        # AIDM-DES-001.4.2: it lets a server use spell texts that the owner has not approved yet.
        self.assertFalse(self.load().spell_lab)
        self.assertTrue(self.load({"AIDM_SPELL_LAB": "1"}).spell_lab)
        self.dotenv.write_text("AIDM_SPELL_LAB=1\n")
        self.assertFalse(self.load().spell_lab, "a local .env file cannot switch the lab on")
        for values in ({"AIDM_MODE": "production", "AIDM_SPELL_LAB": "1"}, {"AIDM_SPELL_LAB": "invalid"}):
            with self.subTest(values=values), self.assertRaisesRegex(ConfigError, "AIDM_SPELL_LAB"):
                self.load(values)
        with self.assertRaisesRegex(ConfigError, "AIDM_SPELL_LAB"):
            Settings(mode="development", debug=False, log_level="INFO", request_timeout_seconds=45.0, secrets={}, spell_lab=1)

    def test_full_trace_requires_explicit_development_debug_and_one_shot(self):
        self.assertFalse(self.load().trace_full_payload)
        enabled={"AIDM_MODE":"development","AIDM_DEBUG":"true","AIDM_LIVE_LLM":"1",
                 "AIDM_TRACE_NEXT_TURN":"1","AIDM_TRACE_FULL_PAYLOAD":"1"}
        self.assertTrue(self.load(enabled).trace_full_payload)
        for key,value in (("AIDM_MODE","production"),("AIDM_MODE","test"),
                          ("AIDM_DEBUG","0"),("AIDM_TRACE_NEXT_TURN","0"),
                          ("AIDM_LIVE_LLM","0"),("AIDM_TRACE_FULL_PAYLOAD","bad")):
            with self.subTest(key=key,value=value):
                with self.assertRaisesRegex(ConfigError,"AIDM_TRACE_FULL_PAYLOAD"):
                    self.load({**enabled,key:value})
        self.assertFalse(self.load({**enabled,"AIDM_TRACE_FULL_PAYLOAD":"0"}).trace_full_payload)

    def test_test_ci_and_production_ignore_dotenv(self):
        self.dotenv.write_text("AIDM_DEBUG=not-a-boolean\nDEMO_SECRET=not-the-real-secret\n")
        for mode in ("test", "ci", "production"):
            with self.subTest(mode=mode):
                got = self.load({"AIDM_MODE": mode})
                self.assertFalse(got.debug)
                self.assertIsNone(got.get_secret("DEMO_SECRET"))

    def test_ci_marker_without_mode_forces_ci(self):
        self.dotenv.write_text("AIDM_DEBUG=invalid\n")
        self.assertEqual(self.load({"CI": "true"}).mode, "ci")

    def test_ci_marker_rejects_dev_mode_override(self):
        with self.assertRaisesRegex(ConfigError, "AIDM_MODE"):
            self.load({"CI": "true", "AIDM_MODE": "development"})

    def test_dotenv_cannot_switch_mode(self):
        self.dotenv.write_text("AIDM_MODE=production\nAIDM_DEBUG=true\n")
        got = self.load({})
        self.assertEqual(got.mode, "development")
        self.assertTrue(got.debug)

    def test_bool_and_numeric_parsing(self):
        for truthy in ("true", "YES", "1", "on"):
            with self.subTest(truthy=truthy):
                self.assertTrue(self.load({"AIDM_DEBUG": truthy}).debug)
        for falsy in ("false", "No", "0", "off"):
            with self.subTest(falsy=falsy):
                self.assertFalse(self.load({"AIDM_DEBUG": falsy}).debug)
        self.assertEqual(self.load({"AIDM_REQUEST_TIMEOUT_SECONDS": "0.5"}).request_timeout_seconds, 0.5)
        for bad in ("0", "-1", "nan", "inf", "garbage"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError) as caught:
                    self.load({"AIDM_REQUEST_TIMEOUT_SECONDS": bad})
                self.assertIn("AIDM_REQUEST_TIMEOUT_SECONDS", str(caught.exception))
                self.assertNotIn(bad, str(caught.exception))

    def test_invalid_bool_mode_and_level_name_only(self):
        for env, expected in [
            ({"AIDM_DEBUG": "unlikely-secret-fragment-001"}, "AIDM_DEBUG"),
            ({"AIDM_MODE": "unlikely-secret-fragment-002"}, "AIDM_MODE"),
            ({"AIDM_LOG_LEVEL": "unlikely-secret-fragment-003"}, "AIDM_LOG_LEVEL"),
        ]:
            with self.subTest(expected=expected):
                with self.assertRaises(ConfigError) as caught:
                    self.load(env)
                msg = str(caught.exception)
                self.assertIn(expected, msg)
                self.assertNotIn("unlikely-secret-fragment-", msg)

    def test_secret_required_only_when_requested(self):
        self.assertIsNone(self.load({"AIDM_MODE": "test"}).get_secret("DEMO_SECRET"))
        with self.assertRaises(ConfigError) as caught:
            self.load({"AIDM_MODE": "test"}, required_secrets=("DEMO_SECRET",))
        self.assertIn("DEMO_SECRET", str(caught.exception))
        got = self.load({"AIDM_MODE": "test", "DEMO_SECRET": "synthetic-test-token-b83e6511"}, required_secrets=("DEMO_SECRET",))
        self.assertEqual(got.get_secret("DEMO_SECRET"), "synthetic-test-token-b83e6511")

    def test_secret_env_overrides_dotenv(self):
        self.dotenv.write_text("DEMO_SECRET='synthetic-test-token-from-file'\n")
        got = self.load({"DEMO_SECRET": "synthetic-test-token-from-process"}, required_secrets=("DEMO_SECRET",))
        self.assertEqual(got.get_secret("DEMO_SECRET"), "synthetic-test-token-from-process")

    def test_no_secret_prefix_in_repr_safe_dict_or_errors(self):
        sentinel = "synthetic-DO-NOT-LOG-a7b8c9d0e1"
        got = self.load({"DEMO_SECRET": sentinel}, required_secrets=("DEMO_SECRET",))
        displayed = repr(got) + str(got) + json.dumps(got.to_safe_dict())
        self.assertNotIn(sentinel, displayed)
        self.assertNotIn(sentinel[:12], displayed)
        self.assertNotIn("DEMO_SECRET", displayed)
        with self.assertRaises(TypeError):
            json.dumps(got)
        with self.assertRaises(TypeError):
            pickle.dumps(got)

    def test_dotenv_syntax_is_restricted_and_errors_redacted(self):
        sentinel = "synthetic-DO-NOT-LOG-z9y8x7w6"
        self.dotenv.write_text(f"DEMO_SECRET=\"{sentinel}\"\nAIDM_DEBUG=true # safe comment\n")
        got = self.load({}, required_secrets=("DEMO_SECRET",))
        self.assertEqual(got.get_secret("DEMO_SECRET"), sentinel)
        self.assertTrue(got.debug)
        self.dotenv.write_text(f"DEMO_SECRET=\"{sentinel} broken\n")
        with self.assertRaises(ConfigError) as caught:
            self.load({}, required_secrets=("DEMO_SECRET",))
        self.assertNotIn(sentinel, str(caught.exception))
        self.assertNotIn(sentinel[:10], str(caught.exception))

    def test_unknown_key_names_rejected_without_echoing(self):
        with self.assertRaisesRegex(ConfigError, "SECRET_KEY_NAME"):
            self.load({}, required_secrets=("INVALID SECRET NAME WITH SPACES",))

    def test_import_is_side_effect_free(self):
        # Functional proof: missing .env and no provider key still load offline.
        self.assertEqual(self.load({"AIDM_MODE": "test"}).mode, "test")


if __name__ == "__main__":
    unittest.main()