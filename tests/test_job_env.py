"""novel-mill honours the PatchScratch per-job provider/model choice (translation_core.jobs env
contract) for the scene mill ("mill" job). Nothing set = behaviour exactly as before. A chosen
value is for that run only: it must never be written into mill.json (and the key never at all).
Dummy keys, no network."""
import json
import unittest

from helpers import TempDirCase, mill_mod
from translation_core import jobs, providers

m = mill_mod()

DUMMY = "dummy-key-not-real-123"
PROXY = providers.make_provider({"name": "My Proxy", "base_url": "https://proxy.example.com/v1",
                                 "key_env": "MY_PROXY_KEY"})
PS = providers.all_providers([PROXY])


def env_for(**choices):
    ch = {jid: jobs.Choice(*c) for jid, c in choices.items()}
    return {**jobs.env_for(ch, PS), "MY_PROXY_KEY": DUMMY, "OPENROUTER_API_KEY": DUMMY}


SAVED = {"api": "http://127.0.0.1:1234/v1", "model": "local-model", "key": "sk-xxx", "provider": "LM Studio",
         "temp": "0.1"}


class Override(unittest.TestCase):
    def test_nothing_set_changes_nothing(self):
        eff, locked = m.apply_job_override(dict(SAVED), env={})
        self.assertEqual(eff, SAVED)
        self.assertEqual(locked, frozenset())

    def test_openrouter_choice(self):
        eff, locked = m.apply_job_override(dict(SAVED), env=env_for(mill=("openrouter", "deepseek/deepseek-chat")))
        self.assertEqual((eff["api"], eff["model"], eff["key"], eff["provider"]),
                         ("https://openrouter.ai/api/v1", "deepseek/deepseek-chat", DUMMY, "OpenRouter"))
        self.assertEqual(eff["temp"], "0.1")                      # other settings untouched
        self.assertEqual(locked, frozenset({"api", "model", "key", "provider"}))

    def test_custom_provider_is_the_custom_preset_with_its_own_key(self):
        eff, _ = m.apply_job_override(dict(SAVED), env=env_for(mill=("my-proxy", "m1")))
        self.assertEqual((eff["api"], eff["model"], eff["key"], eff["provider"]),
                         ("https://proxy.example.com/v1", "m1", DUMMY, "Custom"))

    def test_local_server_keeps_the_placeholder_key(self):
        eff, _ = m.apply_job_override(dict(SAVED, key=""), env=env_for(mill=("lm-studio", "gemma")))
        self.assertEqual((eff["api"], eff["model"]), ("http://127.0.0.1:1234/v1", "gemma"))
        self.assertEqual(eff["key"], "")                           # nothing injected for a keyless provider

    def test_default_applies_when_mill_has_no_choice(self):
        eff, _ = m.apply_job_override(dict(SAVED), env=env_for(default=("openrouter", "x/y")))
        self.assertEqual(eff["model"], "x/y")

    def test_other_jobs_do_not_apply(self):
        eff, locked = m.apply_job_override(dict(SAVED), env=env_for(check=("openrouter", "x/y")))
        self.assertEqual((eff, locked), (SAVED, frozenset()))

    def test_input_dict_is_not_mutated(self):
        saved = dict(SAVED)
        m.apply_job_override(saved, env=env_for(mill=("openrouter", "x/y")))
        self.assertEqual(saved, SAVED)


class StubVar:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v


class NeverPersisted(TempDirCase):
    def stub(self, locked, disk, **vars_):
        app = type("S", (), {})()
        app._applying_preset = False
        app._job_locked = locked
        app._disk_saved = disk
        defaults = dict(provider="Custom", api="https://proxy.example.com/v1", key=DUMMY, model="m1",
                        temp="0.2", timeout="1200", pause="10", ctx="8192", overwrite=False)
        defaults.update(vars_)
        for k, v in defaults.items():
            setattr(app, f"{k}_var", StubVar(v))
        return app

    def saved_file(self):
        return json.loads((self.config_dir / "mill.json").read_text(encoding="utf-8"))

    def test_locked_values_are_not_written_and_the_key_never_is(self):
        locked = frozenset({"api", "model", "key", "provider"})
        disk = {"api": "http://127.0.0.1:1234/v1", "model": "local-model", "provider": "LM Studio", "key": ""}
        m.MillApp._save_mill_settings(self.stub(locked, disk))
        out = self.saved_file()
        self.assertEqual((out["api"], out["model"], out["provider"]),
                         ("http://127.0.0.1:1234/v1", "local-model", "LM Studio"))
        self.assertNotIn(DUMMY, json.dumps(out))
        self.assertEqual(out["temp"], "0.2")                       # unlocked settings still save

    def test_unlocked_behaviour_is_unchanged(self):
        m.MillApp._save_mill_settings(self.stub(frozenset(), {}))
        out = self.saved_file()
        self.assertEqual((out["api"], out["model"], out["key"]), ("https://proxy.example.com/v1", "m1", DUMMY))


if __name__ == "__main__":
    unittest.main()
