from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from threading import Event
from typing import Callable
from urllib.parse import urlparse

from huggingface_hub.errors import (
    GatedRepoError,
    HFValidationError,
    RepositoryNotFoundError,
)
from huggingface_hub import hf_hub_download, list_repo_files
from huggingface_hub.utils import disable_progress_bars

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int, str], None]

CORE_TRANSLATIONS = {
    "ru": {
        "repo_required": "Repo ID обязателен.",
        "repo_type_invalid": "Тип репозитория должен быть 'model' или 'dataset'.",
        "unsupported_url": "Поддерживаются ссылки на модели и датасеты Hugging Face.",
        "invalid_repo": "Репозиторий должен быть указан как 'owner/name' или ссылкой Hugging Face.",
        "repo_not_found": "Репозиторий не найден или у вас нет доступа к нему.",
        "gated_repo": "Для этого репозитория нужен Hugging Face token с доступом.",
        "request_files": "Запрашиваю список файлов для {repo_id} ({repo_type})...",
        "no_files": "Ни один файл не подошел под выбранные фильтры.",
        "selected_files": "Выбрано файлов: {total}. Папка загрузки: {target_dir}",
        "download_file": "[{current}/{total}] Скачиваю {file_name}",
        "cancelled": "Загрузка отменена.",
        "finished": "Загрузка завершена.",
    },
    "en": {
        "repo_required": "Repo ID is required.",
        "repo_type_invalid": "Repo type must be 'model' or 'dataset'.",
        "unsupported_url": "Only Hugging Face model and dataset URLs are supported.",
        "invalid_repo": "Repository must be entered as 'owner/name' or a Hugging Face URL.",
        "repo_not_found": "Repository was not found or you do not have access to it.",
        "gated_repo": "This repository requires a Hugging Face token with access.",
        "request_files": "Requesting file list for {repo_id} ({repo_type})...",
        "no_files": "No files matched the selected filters.",
        "selected_files": "Selected {total} file(s). Download folder: {target_dir}",
        "download_file": "[{current}/{total}] Downloading {file_name}",
        "cancelled": "Download cancelled.",
        "finished": "Download finished.",
    },
}


class DownloadCancelled(RuntimeError):
    """Raised when a user cancels an active download."""


@dataclass(frozen=True)
class DownloadRequest:
    repo_id: str
    repo_type: str
    destination: Path
    language: str = "ru"
    token: str | None = None
    allow_patterns: tuple[str, ...] = ()
    ignore_patterns: tuple[str, ...] = ()


@dataclass(frozen=True)
class DownloadResult:
    target_dir: Path
    downloaded_files: int


def download_repository(
    request: DownloadRequest,
    cancel_event: Event,
    log: LogCallback,
    progress: ProgressCallback,
) -> DownloadResult:
    language = request.language if request.language in CORE_TRANSLATIONS else "ru"
    repo_id, repo_type = normalize_repo_input(request.repo_id, request.repo_type, language)
    token = request.token.strip() if request.token else None

    if not repo_id:
        raise ValueError(_t(language, "repo_required"))

    if repo_type not in {"model", "dataset"}:
        raise ValueError(_t(language, "repo_type_invalid"))

    target_dir = request.destination / _safe_repo_dir(repo_id)
    target_dir.mkdir(parents=True, exist_ok=True)

    log(_t(language, "request_files").format(repo_id=repo_id, repo_type=repo_type))

    try:
        files = list_repo_files(repo_id=repo_id, repo_type=repo_type, token=token)
    except HFValidationError as exc:
        raise ValueError(_t(language, "invalid_repo")) from exc
    except GatedRepoError as exc:
        raise PermissionError(_t(language, "gated_repo")) from exc
    except RepositoryNotFoundError as exc:
        raise FileNotFoundError(_t(language, "repo_not_found")) from exc

    selected_files = [
        file_name
        for file_name in files
        if _is_selected(file_name, request.allow_patterns, request.ignore_patterns)
    ]

    if not selected_files:
        raise ValueError(_t(language, "no_files"))

    total = len(selected_files)
    log(_t(language, "selected_files").format(total=total, target_dir=target_dir))

    if cancel_event.is_set():
        raise DownloadCancelled(_t(language, "cancelled"))

    disable_progress_bars()

    for index, file_name in enumerate(selected_files, start=1):
        if cancel_event.is_set():
            raise DownloadCancelled(_t(language, "cancelled"))

        progress(index - 1, total, file_name)
        log(
            _t(language, "download_file").format(
                current=index,
                total=total,
                file_name=file_name,
            )
        )

        try:
            hf_hub_download(
                repo_id=repo_id,
                repo_type=repo_type,
                filename=file_name,
                token=token,
                local_dir=str(target_dir),
            )
        except HFValidationError as exc:
            raise ValueError(_t(language, "invalid_repo")) from exc
        except GatedRepoError as exc:
            raise PermissionError(_t(language, "gated_repo")) from exc
        except RepositoryNotFoundError as exc:
            raise FileNotFoundError(_t(language, "repo_not_found")) from exc

    if cancel_event.is_set():
        raise DownloadCancelled(_t(language, "cancelled"))

    progress(total, total, _t(language, "finished"))
    log(_t(language, "finished"))
    return DownloadResult(target_dir=target_dir, downloaded_files=total)


def normalize_repo_input(raw_repo: str, fallback_repo_type: str, language: str = "ru") -> tuple[str, str]:
    repo = raw_repo.strip()
    repo_type = fallback_repo_type

    if not repo:
        return "", repo_type

    parsed = urlparse(repo)
    if parsed.scheme and parsed.netloc:
        host = parsed.netloc.lower()
        if host not in {"huggingface.co", "www.huggingface.co"}:
            raise ValueError(_t(language, "unsupported_url"))

        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if parts[:1] == ["datasets"] and len(parts) >= 3:
            return "/".join(parts[1:3]), "dataset"

        if parts[:1] == ["models"] and len(parts) >= 3:
            return "/".join(parts[1:3]), "model"

        if len(parts) >= 2 and parts[0] not in {"spaces", "datasets", "models"}:
            return "/".join(parts[:2]), "model"

        raise ValueError(_t(language, "unsupported_url"))

    repo = repo.strip("/")
    if repo.count("/") != 1:
        raise ValueError(_t(language, "invalid_repo"))

    return repo, repo_type


def _is_selected(
    file_name: str,
    allow_patterns: tuple[str, ...],
    ignore_patterns: tuple[str, ...],
) -> bool:
    normalized_name = file_name.replace("\\", "/")

    if allow_patterns and not any(fnmatch(normalized_name, pattern) for pattern in allow_patterns):
        return False

    if ignore_patterns and any(fnmatch(normalized_name, pattern) for pattern in ignore_patterns):
        return False

    return True


def _safe_repo_dir(repo_id: str) -> str:
    repo_name = repo_id.replace("\\", "/").rstrip("/").split("/")[-1]
    return repo_name.replace(":", "_").strip() or "repository"


def _t(language: str, key: str) -> str:
    return CORE_TRANSLATIONS[language][key]
