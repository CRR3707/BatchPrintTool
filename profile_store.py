"""Persistent named print profiles for the portable tool."""
from __future__ import annotations

from dataclasses import asdict, fields
import json
import os
from pathlib import Path
import sys

from PyQt6.QtGui import QPageSize

from i18n import tr
from print_options import PrintOptions


APP_DIR_NAME = "BatchPrintTool"
PROFILE_FILE_NAME = "BatchPrintTool.profiles.json"
PROFILE_VERSION = 1
PROFILE_FIELDS = {field.name for field in fields(PrintOptions)} - {"page_indices", "copies"}


class ProfileError(RuntimeError):
    pass


def default_profile_path() -> Path:
    override = os.environ.get("BATCH_PRINT_TOOL_PROFILE_PATH")
    if override:
        return Path(override)
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / PROFILE_FILE_NAME)
    candidates.append(Path(__file__).resolve().parent / PROFILE_FILE_NAME)
    for candidate in candidates:
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            if candidate.is_file() or os.access(candidate.parent, os.W_OK):
                return candidate
        except OSError:
            continue
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / APP_DIR_NAME / "print_profiles.json"


def serialize_profile(options: PrintOptions) -> dict:
    values = asdict(options)
    values.pop("page_indices", None)
    values.pop("copies", None)
    paper = options.paper
    values["paper"] = int(paper.value if hasattr(paper, "value") else paper) if paper is not None else None
    return {key: value for key, value in values.items() if key in PROFILE_FIELDS}


def deserialize_profile(data: dict) -> PrintOptions | None:
    if not isinstance(data, dict):
        return None
    values = {key: value for key, value in data.items() if key in PROFILE_FIELDS}
    paper = values.get("paper")
    if paper is not None:
        try:
            values["paper"] = QPageSize.PageSizeId(int(paper))
        except (TypeError, ValueError):
            values.pop("paper", None)
    try:
        options = PrintOptions(**values)
        options.validate()
    except (TypeError, ValueError):
        return None
    return options


class ProfileStore:
    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self.path = Path(path) if path is not None else default_profile_path()
        self._profiles: dict[str, PrintOptions] = {}
        self.reload()

    def reload(self) -> None:
        self._profiles = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        profiles = raw.get("profiles")
        if not isinstance(profiles, dict):
            return
        for name, data in profiles.items():
            if not isinstance(name, str) or not name.strip():
                continue
            options = deserialize_profile(data)
            if options is not None:
                self._profiles[name.strip()] = options

    def names(self) -> list[str]:
        return sorted(self._profiles, key=str.casefold)

    def options(self, name: str) -> PrintOptions | None:
        return self._profiles.get(name)

    def save(self, name: str, options: PrintOptions) -> None:
        name = name.strip()
        if not name:
            raise ProfileError(tr("配置名称不能为空。"))
        if len(name) > 60:
            raise ProfileError(tr("配置名称不能超过 60 个字符。"))
        self._profiles[name] = PrintOptions(**{
            **serialize_profile(options),
            "paper": options.paper,
            "page_indices": [],
            "copies": 1,
        })
        self._write()

    def delete(self, name: str) -> None:
        if name not in self._profiles:
            return
        self._profiles.pop(name, None)
        self._write()

    def _write(self) -> None:
        payload = {
            "version": PROFILE_VERSION,
            "profiles": {name: serialize_profile(options) for name, options in self._profiles.items()},
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            os.replace(temporary, self.path)
        except OSError as exc:
            raise ProfileError(tr("无法保存打印配置：{p0}", p0=exc)) from exc
