"""Shared offline font policy for Tk controls and scientific figures."""

import ctypes
from ctypes.util import find_library
from functools import lru_cache
import logging
import os
from pathlib import Path
import sys

import matplotlib as mpl
from matplotlib import font_manager

GUI_FONT_FAMILY = "Noto Sans CJK SC"
GUI_FONT_SIZE = -14  # Tk negative sizes are pixels, independent of X11 DPI.
PLOT_FONT_FAMILY = "Arial"
CHINESE_PLOT_FONT_FAMILY = "SimSun"  # 宋体; reserved for Chinese figure text.
GUI_FONT_FALLBACKS = (GUI_FONT_FAMILY, "Noto Sans SC", "Source Han Sans SC",
                      "Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑",
                      "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "SimHei", "SimSun",
                      "AR PL UMing CN", "AR PL UKai CN", "Noto Sans Mono CJK SC",
                      "Song Ti", "Fangsong Ti")
PLOT_FONT_FALLBACKS = (PLOT_FONT_FAMILY, "Liberation Sans", "DejaVu Sans")
_FONT_DIR = Path(__file__).resolve().parent / "third_party" / "fonts" / "noto-sans-cjk-sc"
_GUI_FONT_FILES = tuple(_FONT_DIR / ("NotoSansCJKsc-" + weight + ".otf")
                        for weight in ("Regular", "Bold"))
_LOG = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _register_gui_fonts():
    """Register bundled fonts in this process, without installing/downloading."""
    paths = [path for path in _GUI_FONT_FILES if path.is_file()]
    if not paths:
        return
    try:
        if sys.platform == "win32":
            add_font = ctypes.WinDLL("gdi32", use_last_error=True).AddFontResourceExW
            add_font.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
            add_font.restype = ctypes.c_int
            for path in paths:
                if not add_font(str(path), 0x10, None):  # FR_PRIVATE; removed on exit.
                    raise OSError("Cannot load bundled GUI font: " + path.name)
        elif sys.platform.startswith("linux"):
            library = find_library("fontconfig")
            if not library:
                raise OSError("Fontconfig is unavailable")
            config = ctypes.CDLL(library)
            config.FcConfigGetCurrent.argtypes = []
            config.FcConfigGetCurrent.restype = ctypes.c_void_p
            config.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            config.FcConfigAppFontAddFile.restype = ctypes.c_int
            config.FcConfigBuildFonts.argtypes = [ctypes.c_void_p]
            config.FcConfigBuildFonts.restype = ctypes.c_int
            current = config.FcConfigGetCurrent()
            if not current:
                raise OSError("Cannot get the Fontconfig configuration")
            for path in paths:
                if not config.FcConfigAppFontAddFile(current, os.fsencode(path)):
                    raise OSError("Cannot load bundled GUI font: " + path.name)
            if not config.FcConfigBuildFonts(current):
                raise OSError("Cannot refresh application fonts")
    except (OSError, AttributeError) as exc:
        _LOG.warning("Bundled Noto GUI font unavailable; using an installed fallback: %s", exc)


@lru_cache(maxsize=1)
def _register_matplotlib_gui_fonts():
    # The GUI's empty-canvas prompt is interface text, not a scientific label.
    if any(font.name == GUI_FONT_FAMILY for font in font_manager.fontManager.ttflist):
        return
    for path in _GUI_FONT_FILES:
        if path.is_file():
            font_manager.fontManager.addfont(str(path))


def gui_font_family(root):
    from tkinter import font as tkfont
    # Core-X11 Tk builds expose lowercase legacy names and cannot use the
    # Fontconfig application fonts. Keep their installed CJK fonts eligible.
    families = {name.casefold(): name for name in tkfont.families(root)}
    if GUI_FONT_FAMILY.casefold() not in families:
        _register_gui_fonts()
        families = {name.casefold(): name for name in tkfont.families(root)}
    _register_matplotlib_gui_fonts()
    family = next((families[name.casefold()] for name in GUI_FONT_FALLBACKS
                   if name.casefold() in families), None)
    return (family or tkfont.Font(root=root, name="TkDefaultFont", exists=True).actual("family"),
            family is not None)

