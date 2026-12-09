"""Shared test helpers for novel-mill's characterisation tests (stdlib unittest only).

The tab modules have hyphens in their file names (wn-scene-mill.py), so they are loaded
with importlib, the same way wn-local-mill.py loads its siblings. Loading a module only
imports tkinter; no Tk window is ever created by these tests.

Every test that can touch the per-user config dir runs under a throw-away XDG_CONFIG_HOME
(and APPDATA), so real settings, queues and keys are never read or written.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_CACHE: dict = {}


def load(mod_name: str, filename: str):
    """Load ROOT/filename once as module `mod_name`."""
    if mod_name not in _CACHE:
        spec = importlib.util.spec_from_file_location(mod_name, ROOT / filename)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        _CACHE[mod_name] = mod
    return _CACHE[mod_name]


def series():
    return load("wn_series", "wn_series.py")


def split_mod():
    series()
    return load("wn_raw_split_mod", "wn-raw-split.py")


def extract_mod():
    series()
    return load("wn_epub_extract_mod", "wn-epub-extract.py")


def mill_mod():
    series()
    return load("wn_scene_mill_mod", "wn-scene-mill.py")


def local_mod():
    series()
    return load("wn_local_mill_mod", "wn-local-mill.py")


class TempDirCase(unittest.TestCase):
    """A fresh temp dir per test, plus an isolated per-user config dir."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.cfg_home = self.tmp / "cfg_home"
        self.cfg_home.mkdir()
        saved = {k: os.environ.get(k) for k in ("XDG_CONFIG_HOME", "APPDATA", "HOME")}

        def restore():
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

        self.addCleanup(restore)
        os.environ["XDG_CONFIG_HOME"] = str(self.cfg_home)
        os.environ["APPDATA"] = str(self.cfg_home)
        # config_dir() on Linux is $XDG_CONFIG_HOME/novel_mill
        self.config_dir = self.cfg_home / "novel_mill"

    def write(self, rel: str, data, encoding: str = "utf-8") -> Path:
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            p.write_bytes(data)
        else:
            p.write_text(data, encoding=encoding, newline="")
        return p
