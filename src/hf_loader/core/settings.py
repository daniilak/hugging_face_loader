from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings

DEFAULT_DESTINATION = Path.home() / "Downloads" / "HF Loader"


@dataclass(frozen=True)
class AppSettings:
    language: str = "ru"
    repo_type: str = "dataset"
    destination: Path = DEFAULT_DESTINATION
    allow_patterns: str = ""
    ignore_patterns: str = ""
    save_token: bool = False
    token: str = ""


class SettingsStore:
    def __init__(self) -> None:
        self._settings = QSettings("HF Loader", "HF Loader")

    def load(self) -> AppSettings:
        destination = self._settings.value(
            "destination",
            str(DEFAULT_DESTINATION),
            type=str,
        )

        return AppSettings(
            language=self._settings.value("language", "ru", type=str),
            repo_type=self._settings.value("repo_type", "dataset", type=str),
            destination=Path(destination),
            allow_patterns=self._settings.value("allow_patterns", "", type=str),
            ignore_patterns=self._settings.value("ignore_patterns", "", type=str),
            save_token=self._settings.value("save_token", False, type=bool),
            token=self._settings.value("token", "", type=str),
        )

    def save(self, settings: AppSettings) -> None:
        self._settings.setValue("language", settings.language)
        self._settings.setValue("repo_type", settings.repo_type)
        self._settings.setValue("destination", str(settings.destination))
        self._settings.setValue("allow_patterns", settings.allow_patterns)
        self._settings.setValue("ignore_patterns", settings.ignore_patterns)
        self._settings.setValue("save_token", settings.save_token)
        self._settings.setValue("token", settings.token if settings.save_token else "")
