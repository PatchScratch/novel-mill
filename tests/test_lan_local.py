"""LM Studio / Ollama on another machine (a LAN address set in the Workbench): the launcher marks
the job NO_KEY, and the mill must treat it like a local server: no key required, and a saved cloud
key is never sent to it. Dummy keys, no network."""
import unittest

from helpers import mill_mod
from translation_core import jobs, providers

m = mill_mod()

REAL = "dummy-saved-cloud-key-123"
LAN = providers.all_providers([], {"lm-studio": "192.168.1.50", "ollama": "192.168.1.51"})


def env_for(pid, model="gemma"):
    return jobs.env_for({"mill": jobs.Choice(pid, model)}, LAN)


class LanLocalServer(unittest.TestCase):
    def test_lm_studio_on_the_lan_uses_the_override_address(self):
        eff, locked = m.apply_job_override({"api": "http://127.0.0.1:1234/v1", "model": "x", "key": ""},
                                           env=env_for("lm-studio"))
        self.assertEqual(eff["api"], "http://192.168.1.50:1234/v1")
        self.assertIn("key", locked)

    def test_a_saved_cloud_key_is_not_sent_to_it(self):
        eff, _ = m.apply_job_override({"api": "https://openrouter.ai/api/v1", "model": "x", "key": REAL},
                                      env=env_for("ollama"))
        self.assertEqual(eff["api"], "http://192.168.1.51:11434/v1")
        self.assertNotEqual(eff["key"], REAL)
        self.assertIn(eff["key"], ("", m.DEFAULT_KEY))

    def test_start_does_not_demand_a_key_for_it(self):
        self.assertFalse(m.key_required("http://192.168.1.50:1234/v1", "", job_no_key=True))
        self.assertFalse(m.key_required("http://192.168.1.50:1234/v1", m.DEFAULT_KEY, job_no_key=True))

    def test_start_still_demands_a_key_for_a_cloud_api(self):
        self.assertTrue(m.key_required("https://openrouter.ai/api/v1", "", job_no_key=False))
        self.assertTrue(m.key_required("https://openrouter.ai/api/v1", m.DEFAULT_KEY, job_no_key=False))
        self.assertFalse(m.key_required("https://openrouter.ai/api/v1", REAL, job_no_key=False))
        self.assertFalse(m.key_required("http://127.0.0.1:1234/v1", "", job_no_key=False))
