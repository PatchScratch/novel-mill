# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Novel Mill (Linux AppImage build).
#
# Produces in dist/NovelMill/  (onedir — the AppDir wraps this tree, so
# the AppImage does not double-extract on every launch).
#
# Build:  pyinstaller --noconfirm build_linux.spec
#
# Same data layout as the Windows spec; see the comment there.

import importlib.util
import os
from pathlib import Path

ROOT = Path(SPECPATH).resolve()
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def _core_dir():
    """Folder holding translation_core/: installed copy, $TRANSLATION_CORE_PATH, or ../translation-core."""
    found = importlib.util.find_spec("translation_core")
    if found and found.submodule_search_locations:
        return Path(list(found.submodule_search_locations)[0]).parent
    for cand in (os.environ.get("TRANSLATION_CORE_PATH"), ROOT.parent / "translation-core"):
        if cand and (Path(cand) / "translation_core" / "__init__.py").is_file():
            return Path(cand)
    raise SystemExit("translation_core not found: pip install -e ../translation-core, or set TRANSLATION_CORE_PATH")


CORE = _core_dir()

DATAS = [
    (str(ROOT / "wn_core.py"), "."),
    (str(ROOT / "wn_series.py"), "."),
    (str(ROOT / "wn-epub-extract.py"), "."),
    (str(ROOT / "wn-ocr.py"), "."),
    (str(ROOT / "wn-raw-split.py"), "."),
    (str(ROOT / "wn-scene-mill.py"), "."),
    (str(ROOT / "wn-raw-split.rules.json"), "."),
    (str(ROOT / "VERSION"), "."),
    (str(CORE / "translation_core" / "data" / "tokens.json"), "translation_core/data"),
]

a = Analysis(
    [str(ROOT / "wn-local-mill.py")],
    pathex=[str(ROOT), str(CORE)],
    binaries=[],
    datas=DATAS,
    # The sibling wn-*.py files ship as data, so their imports are invisible
    # to analysis — list every stdlib module they pull in.
    hiddenimports=[
        # the wn-*.py siblings import these; analysis cannot see into data files
        "translation_core",
        "translation_core.textio",
        "translation_core.paths",
        "translation_core.lock",
        "translation_core.llm",
        "translation_core.tokens",
        "translation_core.aozora",
        "html",
        "html.parser",
        "zipfile",
        "posixpath",
        "xml.etree.ElementTree",
        "shutil",
        "subprocess",
        "tempfile",
        "queue",
        "threading",
        "dataclasses",
        "urllib.request",
        "urllib.error",
        "json",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NovelMill",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="NovelMill",
)
