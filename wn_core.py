#!/usr/bin/env python3
"""
Finds the shared ``translation_core`` package (MIT, stdlib only) for every Novel Mill module.

Novel Mill takes its text IO, lock-folder system prompt, OpenAI-compatible client and design
tokens from translation-core instead of keeping private copies. Lookup order:

1. already importable: ``pip install -e path/to/translation-core`` into the venv (recommended),
   or a PyInstaller bundle (the specs bundle it);
2. the folder named by the ``TRANSLATION_CORE_PATH`` environment variable (the folder that
   *contains* ``translation_core/``, i.e. the translation-core checkout);
3. a ``translation-core`` checkout next to this repo (``../translation-core``), or a
   ``vendor/`` folder inside it.

If none of them works, importing this module raises CoreMissing (an ImportError) saying what to do.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

ENV_VAR = "TRANSLATION_CORE_PATH"
HERE = Path(__file__).resolve().parent


class CoreMissing(ImportError):
    pass


def candidate_dirs() -> list[Path]:
    out: list[Path] = []
    env = (os.environ.get(ENV_VAR) or "").strip()
    if env:
        out.append(Path(env).expanduser())
    out.append(HERE.parent / "translation-core")
    out.append(HERE / "vendor")
    return out


def ensure_core():
    """Import and return the translation_core package, adding a found checkout to sys.path."""
    try:
        return importlib.import_module("translation_core")
    except ImportError:
        pass
    tried = []
    for d in candidate_dirs():
        tried.append(str(d))
        if (d / "translation_core" / "__init__.py").is_file():
            sys.path.append(str(d))   # appended: an installed copy always wins
            return importlib.import_module("translation_core")
    raise CoreMissing(
        "Novel Mill needs the translation_core package (translation-core repo) and cannot find it.\n"
        "Fix one of:\n"
        "  - pip install -e path/to/translation-core   (inside the venv you run Novel Mill from)\n"
        f"  - set {ENV_VAR} to the translation-core folder\n"
        "  - put a translation-core checkout beside this folder\n"
        "Looked in: " + (", ".join(tried) or "(nowhere)")
    )


core = ensure_core()

from translation_core import appearance, jobs, llm, lock, paths, textio, tokens  # noqa: E402

__all__ = ["core", "appearance", "jobs", "llm", "lock", "paths", "textio", "tokens", "ensure_core", "CoreMissing", "candidate_dirs"]
