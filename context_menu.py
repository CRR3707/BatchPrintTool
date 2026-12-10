"""Windows Explorer context-menu registration for single PDF files.

The verb is registered under HKCU (no administrator rights required) in the
``SystemFileAssociations\\.pdf`` tree, so it does not take over the user's
default PDF application. ``MultiSelectModel=Single`` makes Explorer hide the
entry when more than one file is selected.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from i18n import tr

try:  # pragma: no cover - only Windows has winreg
    import winreg
except ImportError:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

VERB_NAME = "BatchPrintTool.Print"
MENU_TITLE = "使用批量打印工具打印"
SHELL_ROOT = r"Software\Classes\SystemFileAssociations\.pdf\shell"
VERB_KEY = rf"{SHELL_ROOT}\{VERB_NAME}"
COMMAND_KEY = rf"{VERB_KEY}\command"
ARG_FLAG = "--print-file"


class ContextMenuError(RuntimeError):
    """Raised when the Explorer context menu cannot be registered."""


def is_windows() -> bool:
    return sys.platform == "win32" and winreg is not None


def executable_command() -> str:
    """Build the registry command for the current (frozen or source) build."""
    if getattr(sys, "frozen", False):
        program = Path(sys.executable).resolve()
        return f'"{program}" {ARG_FLAG} "%1"'
    script = Path(__file__).resolve().parent / "main.py"
    return f'"{sys.executable}" "{script}" {ARG_FLAG} "%1"'


def _open_verb_key(writable: bool):
    if not is_windows():
        raise ContextMenuError(tr("右键菜单注册仅支持 Windows。"))
    root = winreg.HKEY_CURRENT_USER
    access = winreg.KEY_WRITE if writable else winreg.KEY_READ
    return winreg.OpenKey(root, VERB_KEY, 0, access)


def is_registered() -> bool:
    """True when this tool's PDF verb is present and points at this exe."""
    if not is_windows():
        return False
    try:
        with _open_verb_key(writable=False) as key:
            try:
                winreg.QueryValueEx(key, "MultiSelectModel")
            except OSError:
                return False
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, COMMAND_KEY, 0, winreg.KEY_READ) as command:
            value, _ = winreg.QueryValueEx(command, "")
        return bool(value) and ARG_FLAG in str(value)
    except OSError:
        return False


def register() -> None:
    """Register the single-file PDF context menu entry."""
    if not is_windows():
        raise ContextMenuError(tr("右键菜单注册仅支持 Windows。"))
    command = executable_command()
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, VERB_KEY) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, MENU_TITLE)
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Single")
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, f'"{sys.executable}",0')
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, COMMAND_KEY) as command_key:
            winreg.SetValueEx(command_key, "", 0, winreg.REG_SZ, command)
    except OSError as exc:
        raise ContextMenuError(tr("注册右键菜单失败：{p0}", p0=exc)) from exc
    _notify_shell()


def unregister() -> None:
    """Remove the context menu entry if it exists."""
    if not is_windows():
        raise ContextMenuError(tr("右键菜单注册仅支持 Windows。"))
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, COMMAND_KEY)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise ContextMenuError(tr("取消右键菜单失败：{p0}", p0=exc)) from exc
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, VERB_KEY)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise ContextMenuError(tr("取消右键菜单失败：{p0}", p0=exc)) from exc
    _notify_shell()


def _notify_shell() -> None:
    """Tell Explorer to refresh shell associations (best effort)."""
    try:
        import ctypes

        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass
