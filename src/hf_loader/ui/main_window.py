from __future__ import annotations

import os
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Qt, Signal, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from hf_loader import __version__
from hf_loader.core.downloader import (
    DownloadCancelled,
    DownloadRequest,
    download_repository,
    normalize_repo_input,
)
from hf_loader.core.settings import AppSettings, SettingsStore

LANGUAGE_OPTIONS = {
    "ru": "Русский",
    "en": "English",
}

TRANSLATIONS = {
    "ru": {
        "subtitle": "Скачивайте модели и датасеты Hugging Face без Git LFS и консоли.",
        "language": "Язык",
        "repo_id": "Репозиторий",
        "repo_type": "Тип репозитория",
        "destination": "Папка загрузки",
        "hf_token": "HF token",
        "save_token": "Сохранить token локально",
        "allow_files": "Разрешить файлы",
        "ignore_files": "Исключить файлы",
        "browse": "Обзор...",
        "download": "Скачать",
        "cancel": "Отмена",
        "open_folder": "Открыть папку",
        "clear_log": "Очистить лог",
        "download_tab": "Загрузка",
        "settings_tab": "Настройки",
        "version": "Версия {version}",
        "ready": "Готово.",
        "done": "Готово.",
        "cancelled": "Отменено.",
        "snapshot": "Скачивание snapshot...",
        "log_placeholder": "Здесь появится лог загрузки.",
        "token_placeholder": "Необязательно. Если поле пустое, используется HF_TOKEN.",
        "allow_placeholder": "Необязательно, через запятую: *.safetensors, *.json",
        "ignore_placeholder": "Необязательно, через запятую: *.bin, *.onnx",
        "select_folder": "Выберите папку загрузки",
        "repo_placeholder": "username/dataset-name или https://huggingface.co/datasets/username/dataset-name",
        "missing_repo_title": "Не указан репозиторий",
        "missing_repo_message": "Введите ссылку Hugging Face или repo ID.",
        "missing_destination_title": "Не указана папка",
        "missing_destination_message": "Выберите папку для загрузки.",
        "folder_not_found_title": "Папка не найдена",
        "folder_not_found_message": "Выбранная папка пока не существует.",
        "download_failed_title": "Ошибка загрузки",
        "download_running_title": "Идет загрузка",
        "download_running_message": "Загрузка еще идет. Отменить ее и закрыть HF Loader?",
        "start_log": "Начинаю загрузку: {repo_id}",
        "cancel_requested_log": "Запрошена отмена. Текущий файл может сначала докачаться.",
        "completed_log": "Завершено. Скачано файлов: {count}.",
        "error_log": "Ошибка: {error}",
        "cancelled_log": "Загрузка отменена.",
    },
    "en": {
        "subtitle": "Download Hugging Face models and datasets without Git LFS or terminal commands.",
        "language": "Language",
        "repo_id": "Repository",
        "repo_type": "Repo type",
        "destination": "Destination",
        "hf_token": "HF token",
        "save_token": "Save token locally",
        "allow_files": "Allow files",
        "ignore_files": "Ignore files",
        "browse": "Browse...",
        "download": "Download",
        "cancel": "Cancel",
        "open_folder": "Open Folder",
        "clear_log": "Clear Log",
        "download_tab": "Download",
        "settings_tab": "Settings",
        "version": "Version {version}",
        "ready": "Ready.",
        "done": "Done.",
        "cancelled": "Cancelled.",
        "snapshot": "Downloading snapshot...",
        "log_placeholder": "Download logs will appear here.",
        "token_placeholder": "Optional. Uses HF_TOKEN env var when empty.",
        "allow_placeholder": "Optional, comma-separated: *.safetensors, *.json",
        "ignore_placeholder": "Optional, comma-separated: *.bin, *.onnx",
        "select_folder": "Select download folder",
        "repo_placeholder": "username/dataset-name or https://huggingface.co/datasets/username/dataset-name",
        "missing_repo_title": "Missing Repository",
        "missing_repo_message": "Enter a Hugging Face URL or repo ID.",
        "missing_destination_title": "Missing Destination",
        "missing_destination_message": "Choose a destination folder.",
        "folder_not_found_title": "Folder Not Found",
        "folder_not_found_message": "The selected folder does not exist yet.",
        "download_failed_title": "Download Failed",
        "download_running_title": "Download Running",
        "download_running_message": "A download is still running. Cancel it and close HF Loader?",
        "start_log": "Starting download for {repo_id}",
        "cancel_requested_log": "Cancel requested. The current file may finish first.",
        "completed_log": "Completed. Downloaded {count} file(s).",
        "error_log": "Error: {error}",
        "cancelled_log": "Download cancelled.",
    },
}


class DownloadThread(QThread):
    log_message = Signal(str)
    progress_changed = Signal(int, int, str)
    completed = Signal(str, int)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, request: DownloadRequest) -> None:
        super().__init__()
        self._request = request
        self._cancel_event = Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = download_repository(
                self._request,
                self._cancel_event,
                self.log_message.emit,
                self.progress_changed.emit,
            )
        except DownloadCancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.completed.emit(str(result.target_dir), result.downloaded_files)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings_store = SettingsStore()
        self._download_thread: DownloadThread | None = None
        self._last_target_dir: Path | None = None
        self._language = "ru"

        self.setWindowTitle("HF Loader")
        self.resize(900, 680)

        self._build_ui()
        self._load_settings()
        self._connect_signals()
        self._apply_language()

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 24, 24, 18)
        layout.setSpacing(16)

        self.title_label = QLabel("HF Loader")
        self.title_label.setObjectName("titleLabel")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.title_label.setStyleSheet("font-size: 24px; font-weight: 600;")
        layout.addWidget(self.title_label)

        self.subtitle_label = QLabel()
        self.subtitle_label.setObjectName("subtitleLabel")
        layout.addWidget(self.subtitle_label)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("tabs")
        layout.addWidget(self.tabs, 1)

        download_tab = QWidget()
        download_layout = QVBoxLayout(download_tab)
        download_layout.setContentsMargins(18, 18, 18, 18)
        download_layout.setSpacing(14)

        repo_card = QFrame()
        repo_card.setObjectName("card")
        repo_layout = QFormLayout(repo_card)
        repo_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        repo_layout.setContentsMargins(18, 18, 18, 18)
        repo_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        repo_layout.setFormAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.repo_id_label = QLabel()
        self.repo_id_edit = QLineEdit()
        self.repo_id_edit.setMinimumHeight(42)
        repo_layout.addRow(self.repo_id_label, self.repo_id_edit)
        download_layout.addWidget(repo_card)

        progress_grid = QGridLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.current_file_label = QLabel()
        self.current_file_label.setWordWrap(True)
        progress_grid.addWidget(self.progress_bar, 0, 0)
        progress_grid.addWidget(self.current_file_label, 1, 0)
        download_layout.addLayout(progress_grid)

        self.log_frame = QFrame()
        self.log_frame.setObjectName("logFrame")
        log_layout = QVBoxLayout(self.log_frame)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_layout.setSpacing(8)

        log_actions = QHBoxLayout()
        log_actions.addStretch(1)
        self.clear_log_button = QPushButton()
        self.clear_log_button.setObjectName("ghostButton")
        log_actions.addWidget(self.clear_log_button)
        log_layout.addLayout(log_actions)

        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setMinimumHeight(220)
        log_layout.addWidget(self.log_output, 1)
        download_layout.addWidget(self.log_frame)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.download_button = QPushButton()
        self.download_button.setObjectName("primaryButton")
        self.cancel_button = QPushButton()
        self.cancel_button.setObjectName("dangerButton")
        self.cancel_button.setEnabled(False)
        self.open_folder_button = QPushButton()
        self.open_folder_button.setObjectName("outlineButton")
        actions.addStretch(1)
        actions.addWidget(self.download_button)
        actions.addWidget(self.cancel_button)
        actions.addStretch(1)
        actions.addWidget(self.open_folder_button)
        download_layout.addLayout(actions)

        settings_tab = QWidget()
        settings_layout = QVBoxLayout(settings_tab)
        settings_layout.setContentsMargins(18, 18, 18, 18)

        settings_card = QFrame()
        settings_card.setObjectName("card")
        settings_form = QFormLayout(settings_card)
        settings_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        settings_form.setContentsMargins(18, 18, 18, 18)
        settings_form.setSpacing(12)
        settings_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        settings_form.setFormAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.repo_type_label = QLabel()
        self.repo_type_combo = QComboBox()
        self.repo_type_combo.addItems(["model", "dataset"])
        settings_form.addRow(self.repo_type_label, self.repo_type_combo)

        self.destination_label = QLabel()
        destination_row = QHBoxLayout()
        self.destination_edit = QLineEdit()
        self.destination_edit.setPlaceholderText(str(Path.home() / "Downloads" / "HF Loader"))
        self.browse_button = QPushButton()
        destination_row.addWidget(self.destination_edit, 1)
        destination_row.addWidget(self.browse_button)
        settings_form.addRow(self.destination_label, destination_row)

        self.token_label = QLabel()
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        settings_form.addRow(self.token_label, self.token_edit)

        self.save_token_checkbox = QCheckBox()
        settings_form.addRow("", self.save_token_checkbox)

        self.allow_patterns_label = QLabel()
        self.allow_patterns_edit = QLineEdit()
        settings_form.addRow(self.allow_patterns_label, self.allow_patterns_edit)

        self.ignore_patterns_label = QLabel()
        self.ignore_patterns_edit = QLineEdit()
        settings_form.addRow(self.ignore_patterns_label, self.ignore_patterns_edit)

        settings_layout.addWidget(settings_card)
        settings_layout.addStretch(1)

        self.tabs.addTab(download_tab, "")
        self.tabs.addTab(settings_tab, "")

        footer = QHBoxLayout()
        self.version_label = QLabel()
        self.version_label.setObjectName("footerLabel")
        self.language_label = QLabel()
        self.language_label.setObjectName("footerLabel")
        self.language_combo = QComboBox()
        for language_code, language_name in LANGUAGE_OPTIONS.items():
            self.language_combo.addItem(language_name, language_code)
        footer.addWidget(self.version_label)
        footer.addStretch(1)
        footer.addWidget(self.language_label)
        footer.addWidget(self.language_combo)
        layout.addLayout(footer)

        self.setCentralWidget(root)
        self._apply_form_label_alignment()
        self._apply_cursors()
        self._apply_styles()

    def _connect_signals(self) -> None:
        self.language_combo.currentIndexChanged.connect(self._language_changed)
        self.browse_button.clicked.connect(self._select_destination)
        self.download_button.clicked.connect(self._start_download)
        self.cancel_button.clicked.connect(self._cancel_download)
        self.open_folder_button.clicked.connect(self._open_folder)
        self.clear_log_button.clicked.connect(self.log_output.clear)

    def _load_settings(self) -> None:
        settings = self._settings_store.load()
        self._language = settings.language if settings.language in TRANSLATIONS else "ru"
        language_index = self.language_combo.findData(self._language)
        if language_index >= 0:
            self.language_combo.setCurrentIndex(language_index)
        self.repo_type_combo.setCurrentText(settings.repo_type)
        self.destination_edit.setText(str(settings.destination))
        self.allow_patterns_edit.setText(settings.allow_patterns)
        self.ignore_patterns_edit.setText(settings.ignore_patterns)
        self.save_token_checkbox.setChecked(settings.save_token)
        if settings.save_token:
            self.token_edit.setText(settings.token)

    def _save_settings(self) -> None:
        self._settings_store.save(
            AppSettings(
                language=self._language,
                repo_type=self.repo_type_combo.currentText(),
                destination=Path(self.destination_edit.text().strip()),
                allow_patterns=self.allow_patterns_edit.text().strip(),
                ignore_patterns=self.ignore_patterns_edit.text().strip(),
                save_token=self.save_token_checkbox.isChecked(),
                token=self.token_edit.text().strip(),
            )
        )

    def _select_destination(self) -> None:
        current = self.destination_edit.text().strip() or str(Path.home() / "Downloads")
        selected = QFileDialog.getExistingDirectory(self, self._t("select_folder"), current)
        if selected:
            self.destination_edit.setText(selected)

    def _start_download(self) -> None:
        repo_input = self.repo_id_edit.text().strip()
        destination_text = self.destination_edit.text().strip()

        if not repo_input:
            QMessageBox.warning(self, self._t("missing_repo_title"), self._t("missing_repo_message"))
            return

        if not destination_text:
            QMessageBox.warning(
                self,
                self._t("missing_destination_title"),
                self._t("missing_destination_message"),
            )
            return

        try:
            repo_id, repo_type = normalize_repo_input(
                repo_input,
                self.repo_type_combo.currentText(),
                self._language,
            )
        except ValueError as exc:
            QMessageBox.warning(self, self._t("missing_repo_title"), str(exc))
            return

        if repo_type != self.repo_type_combo.currentText():
            self.repo_type_combo.setCurrentText(repo_type)

        destination = Path(destination_text)
        request = DownloadRequest(
            repo_id=repo_id,
            repo_type=repo_type,
            destination=destination,
            language=self._language,
            token=self._resolve_token(),
            allow_patterns=_parse_patterns(self.allow_patterns_edit.text()),
            ignore_patterns=_parse_patterns(self.ignore_patterns_edit.text()),
        )

        self._save_settings()
        self.log_output.clear()
        self._append_log(self._t("start_log").format(repo_id=repo_id))
        self._set_busy(True)

        self._download_thread = DownloadThread(request)
        self._download_thread.log_message.connect(self._append_log)
        self._download_thread.progress_changed.connect(self._update_progress)
        self._download_thread.completed.connect(self._download_completed)
        self._download_thread.failed.connect(self._download_failed)
        self._download_thread.cancelled.connect(self._download_cancelled)
        self._download_thread.finished.connect(self._thread_finished)
        self._download_thread.start()

    def _cancel_download(self) -> None:
        if self._download_thread and self._download_thread.isRunning():
            self.cancel_button.setEnabled(False)
            self._append_log(self._t("cancel_requested_log"))
            self._download_thread.cancel()

    def _open_folder(self) -> None:
        path = self._last_target_dir or Path(self.destination_edit.text().strip())
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            return

        QMessageBox.information(
            self,
            self._t("folder_not_found_title"),
            self._t("folder_not_found_message"),
        )

    def _resolve_token(self) -> str | None:
        token = self.token_edit.text().strip()
        if token:
            return token

        return os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")

    def _append_log(self, message: str) -> None:
        self.log_output.append(message)

    def _update_progress(self, current: int, total: int, file_name: str) -> None:
        percent = int((current / total) * 100) if total else 0
        self.progress_bar.setValue(percent)
        self.current_file_label.setText(file_name)

    def _download_completed(self, target_dir: str, downloaded_files: int) -> None:
        self._last_target_dir = Path(target_dir)
        self.progress_bar.setValue(100)
        self.current_file_label.setText(self._t("done"))
        self._append_log(self._t("completed_log").format(count=downloaded_files))
        self._set_busy(False)

    def _download_failed(self, error_message: str) -> None:
        self._append_log(self._t("error_log").format(error=error_message))
        QMessageBox.critical(self, self._t("download_failed_title"), error_message)
        self._set_busy(False)

    def _download_cancelled(self) -> None:
        self.current_file_label.setText(self._t("cancelled"))
        self._append_log(self._t("cancelled_log"))
        self._set_busy(False)

    def _thread_finished(self) -> None:
        self._download_thread = None

    def _language_changed(self) -> None:
        language = self.language_combo.currentData()
        self._language = language if language in TRANSLATIONS else "ru"
        self._apply_language()
        self._save_settings()

    def _apply_language(self) -> None:
        self.subtitle_label.setText(self._t("subtitle"))
        self.language_label.setText(self._label("language"))
        self.repo_id_label.setText(self._label("repo_id"))
        self.repo_type_label.setText(self._label("repo_type"))
        self.destination_label.setText(self._label("destination"))
        self.token_label.setText(self._label("hf_token"))
        self.save_token_checkbox.setText(self._t("save_token"))
        self.allow_patterns_label.setText(self._label("allow_files"))
        self.ignore_patterns_label.setText(self._label("ignore_files"))

        self.repo_id_edit.setPlaceholderText(self._t("repo_placeholder"))
        self.token_edit.setPlaceholderText(self._t("token_placeholder"))
        self.allow_patterns_edit.setPlaceholderText(self._t("allow_placeholder"))
        self.ignore_patterns_edit.setPlaceholderText(self._t("ignore_placeholder"))
        self.log_output.setPlaceholderText(self._t("log_placeholder"))
        self.version_label.setText(self._t("version").format(version=__version__))
        self.tabs.setTabText(0, self._t("download_tab"))
        self.tabs.setTabText(1, self._t("settings_tab"))

        self.browse_button.setText(self._t("browse"))
        self.download_button.setText(self._t("download"))
        self.cancel_button.setText(self._t("cancel"))
        self.open_folder_button.setText(self._t("open_folder"))
        self.clear_log_button.setText(self._t("clear_log"))

        if not self._download_thread:
            self.current_file_label.setText(self._t("ready"))

    def _t(self, key: str) -> str:
        return TRANSLATIONS[self._language][key]

    def _label(self, key: str) -> str:
        return f"{self._t(key)}:"

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget#root {
                background: #181818;
                color: #f2f2f2;
                font-size: 14px;
            }
            QLabel {
                color: #f2f2f2;
            }
            QLabel#titleLabel {
                color: #ffffff;
                font-size: 30px;
                font-weight: 700;
            }
            QLabel#subtitleLabel,
            QLabel#footerLabel {
                color: #a7a7a7;
            }
            QFrame#card {
                background: #1d1d1d;
                border: none;
                border-radius: 0px;
            }
            QFrame#logFrame {
                background: #1d1d1d;
                border: 1px solid #303030;
                border-top-left-radius: 0px;
                border-top-right-radius: 0px;
                border-bottom-left-radius: 14px;
                border-bottom-right-radius: 14px;
            }
            QLineEdit,
            QTextEdit,
            QComboBox {
                background: #242424;
                border: 1px solid #3a3a3a;
                border-radius: 8px;
                color: #f2f2f2;
                padding: 8px 10px;
                selection-background-color: #1e984e;
            }
            QLineEdit:focus,
            QTextEdit:focus,
            QComboBox:focus {
                border: 1px solid #1e984e;
            }
            QTextEdit {
                font-family: Consolas, "Cascadia Mono", monospace;
                border: 1px solid #303030;
            }
            QTabWidget::pane {
                border: 1px solid #303030;
                border-top-left-radius: 0px;
                border-top-right-radius: 0px;
                border-bottom-left-radius: 14px;
                border-bottom-right-radius: 14px;
                background: #1d1d1d;
            }
            QTabBar::tab {
                background: #242424;
                color: #bdbdbd;
                padding: 10px 18px;
                border-top-left-radius: 0px;
                border-top-right-radius: 0px;
                border-bottom-left-radius: 8px;
                border-bottom-right-radius: 8px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #1e984e;
                color: white;
            }
            QPushButton {
                border: none;
                border-radius: 8px;
                color: white;
                font-weight: 600;
                padding: 10px 16px;
            }
            QPushButton#primaryButton {
                background: #1e984e;
                color: white;
            }
            QPushButton#primaryButton:hover {
                background: #25b85f;
                color: white;
            }
            QPushButton#primaryButton:disabled {
                background: #145f35;
                color: white;
            }
            QPushButton#outlineButton {
                background: transparent;
                border: 1px solid #1e984e;
                color: #7ee2a3;
            }
            QPushButton#outlineButton:hover {
                background: #1e984e;
                color: white;
            }
            QPushButton#dangerButton {
                background: #9b2c2c;
                color: white;
            }
            QPushButton#dangerButton:hover {
                background: #c03636;
                color: white;
            }
            QPushButton#dangerButton:disabled {
                background: #343434;
                color: white;
            }
            QPushButton#ghostButton,
            QPushButton {
                background: #343434;
                color: white;
            }
            QPushButton#ghostButton:hover,
            QPushButton:hover {
                background: #444444;
                color: white;
            }
            QPushButton:disabled {
                background: #2a2a2a;
                color: white;
            }
            QPushButton#primaryButton:disabled {
                background: #145f35;
                color: white;
            }
            QPushButton#dangerButton:disabled {
                background: #343434;
                color: white;
            }
            QProgressBar {
                background: #242424;
                border: 1px solid #303030;
                border-radius: 8px;
                color: #f2f2f2;
                height: 18px;
                text-align: center;
            }
            QProgressBar::chunk {
                background: #1e984e;
                border-radius: 8px;
            }
            QCheckBox {
                color: #f2f2f2;
            }
            """
        )

    def _apply_cursors(self) -> None:
        pointing_cursor = Qt.CursorShape.PointingHandCursor
        for widget in (
            self.tabs.tabBar(),
            self.language_combo,
            self.repo_type_combo,
            self.browse_button,
            self.download_button,
            self.cancel_button,
            self.open_folder_button,
            self.clear_log_button,
            self.save_token_checkbox,
        ):
            widget.setCursor(pointing_cursor)

    def _apply_form_label_alignment(self) -> None:
        for label in (
            self.repo_id_label,
            self.repo_type_label,
            self.destination_label,
            self.token_label,
            self.allow_patterns_label,
            self.ignore_patterns_label,
        ):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            label.setMinimumHeight(42)

    def _set_busy(self, is_busy: bool) -> None:
        self.download_button.setEnabled(not is_busy)
        self.cancel_button.setEnabled(is_busy)
        self.browse_button.setEnabled(not is_busy)
        self.repo_id_edit.setEnabled(not is_busy)
        self.repo_type_combo.setEnabled(not is_busy)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._download_thread and self._download_thread.isRunning():
            answer = QMessageBox.question(
                self,
                self._t("download_running_title"),
                self._t("download_running_message"),
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

            self._download_thread.cancel()
            self._download_thread.wait(3000)

        self._save_settings()
        event.accept()


def _parse_patterns(raw_patterns: str) -> tuple[str, ...]:
    normalized = raw_patterns.replace(";", ",")
    return tuple(pattern.strip() for pattern in normalized.split(",") if pattern.strip())
