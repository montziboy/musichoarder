"""
Main application window: folder picker, scan controls, status bar,
sidebar category filter, and the results tree.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject
from PyQt6.QtGui import QFont, QColor, QPalette
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLineEdit,
    QFileDialog,
    QLabel,
    QProgressBar,
    QSplitter,
    QListWidget,
    QListWidgetItem,
    QFrame,
    QSizePolicy,
    QStatusBar,
    QMessageBox,
)

from scanner import Scanner, ScanResult, IssueKind
from ui.results_view import ResultsView, KIND_COLORS, KIND_ICONS

SIDEBAR_ITEMS = [
    ("Alle",              None),
    ("Duplikate",         IssueKind.DUPLICATE),
    ("Ähnliche Namen",    IssueKind.SIMILAR),
    ("Benennung",         IssueKind.NAMING),
    ("Tags",              IssueKind.TAGS),
    ("Covers",            IssueKind.COVERS),
]

DARK_STYLE = """
QMainWindow, QWidget {
    background-color: #1e1e2e;
    color: #cdd6f4;
}
QLineEdit {
    background-color: #313244;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 6px 10px;
    color: #cdd6f4;
    font-size: 13px;
}
QLineEdit:focus {
    border-color: #89b4fa;
}
QPushButton {
    background-color: #313244;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 7px 18px;
    color: #cdd6f4;
    font-size: 13px;
    min-width: 80px;
}
QPushButton:hover {
    background-color: #45475a;
    border-color: #89b4fa;
}
QPushButton:pressed {
    background-color: #585b70;
}
QPushButton#scanBtn {
    background-color: #89b4fa;
    color: #1e1e2e;
    font-weight: bold;
    border: none;
}
QPushButton#scanBtn:hover {
    background-color: #b4befe;
}
QPushButton#scanBtn:disabled {
    background-color: #45475a;
    color: #6c7086;
}
QProgressBar {
    background-color: #313244;
    border: none;
    border-radius: 4px;
    height: 6px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #89b4fa;
    border-radius: 4px;
}
QListWidget {
    background-color: #181825;
    border: none;
    border-right: 1px solid #313244;
    outline: none;
}
QListWidget::item {
    padding: 10px 14px;
    border-radius: 6px;
    margin: 2px 4px;
    font-size: 13px;
}
QListWidget::item:selected {
    background-color: #313244;
    color: #89b4fa;
}
QListWidget::item:hover:!selected {
    background-color: #2a2a3e;
}
QTreeWidget {
    background-color: #1e1e2e;
    alternate-background-color: #181825;
    border: none;
    outline: none;
    font-size: 12px;
}
QTreeWidget::item {
    padding: 4px 2px;
    border: none;
}
QTreeWidget::item:selected {
    background-color: #313244;
}
QHeaderView::section {
    background-color: #181825;
    color: #6c7086;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #313244;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 1px;
}
QScrollBar:vertical {
    background-color: #181825;
    width: 8px;
    border: none;
}
QScrollBar::handle:vertical {
    background-color: #45475a;
    border-radius: 4px;
    min-height: 20px;
}
QScrollBar::handle:vertical:hover {
    background-color: #585b70;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QStatusBar {
    background-color: #181825;
    color: #6c7086;
    border-top: 1px solid #313244;
    font-size: 11px;
}
QSplitter::handle {
    background-color: #313244;
    width: 1px;
}
"""


# ---------------------------------------------------------------------------
# Background worker thread
# ---------------------------------------------------------------------------

class ScanWorker(QObject):
    # step, total_steps, files_done, total_files, message
    progress = pyqtSignal(int, int, int, int, str)
    finished = pyqtSignal(object)   # ScanResult
    error = pyqtSignal(str)

    def __init__(self, folder: str):
        super().__init__()
        self.folder = folder

    def run(self):
        try:
            scanner = Scanner(progress_callback=self.progress.emit)
            result = scanner.scan(self.folder)
            self.finished.emit(result)
        except Exception as exc:
            self.error.emit(str(exc))


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MusicHoarder")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 780)
        self.setStyleSheet(DARK_STYLE)

        self._result: ScanResult | None = None
        self._active_kind: IssueKind | None = None  # None = show all
        self._thread: QThread | None = None
        self._worker: ScanWorker | None = None

        self._build_ui()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_toolbar())
        root_layout.addWidget(self._build_progress_bar())
        root_layout.addWidget(self._build_body(), stretch=1)

        self.setStatusBar(self._build_status_bar())

    def _build_toolbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("toolbar")
        bar.setFixedHeight(64)
        bar.setStyleSheet("QWidget#toolbar { background-color: #181825; border-bottom: 1px solid #313244; }")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(10)

        title = QLabel("🎵  MusicHoarder")
        title_font = QFont()
        title_font.setPointSize(15)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet("color: #89b4fa; margin-right: 20px;")
        layout.addWidget(title)

        self._folder_edit = QLineEdit()
        self._folder_edit.setPlaceholderText("Musik-Ordner auswählen…")
        self._folder_edit.setMinimumWidth(400)
        layout.addWidget(self._folder_edit, stretch=1)

        browse_btn = QPushButton("📁  Durchsuchen")
        browse_btn.clicked.connect(self._browse_folder)
        layout.addWidget(browse_btn)

        self._scan_btn = QPushButton("▶  Scan starten")
        self._scan_btn.setObjectName("scanBtn")
        self._scan_btn.clicked.connect(self._start_scan)
        layout.addWidget(self._scan_btn)

        return bar

    def _build_progress_bar(self) -> QProgressBar:
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setFixedHeight(6)
        self._progress_bar.setVisible(False)
        return self._progress_bar

    def _build_body(self) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(self._build_results_panel())
        splitter.setSizes([200, 900])
        splitter.setHandleWidth(1)
        return splitter

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setStyleSheet("QWidget#sidebar { background-color: #181825; }")
        sidebar.setFixedWidth(200)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 16, 0, 16)
        layout.setSpacing(4)

        section_label = QLabel("  KATEGORIEN")
        section_label.setStyleSheet("color: #6c7086; font-size: 10px; letter-spacing: 2px; padding: 0 14px 8px;")
        layout.addWidget(section_label)

        self._sidebar_list = QListWidget()
        self._sidebar_list.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self._sidebar_list, stretch=1)

        self._sidebar_items: list[tuple[str, IssueKind | None]] = []
        self._rebuild_sidebar(None)

        self._sidebar_list.currentRowChanged.connect(self._on_sidebar_changed)
        return sidebar

    def _rebuild_sidebar(self, result: ScanResult | None) -> None:
        self._sidebar_list.clear()
        for label, kind in SIDEBAR_ITEMS:
            count = ""
            if result is not None:
                if kind is None:
                    count = f"  {result.issue_count}"
                else:
                    n = len(result.by_kind(kind))
                    count = f"  {n}" if n else "  0"
                    if kind is not None and n > 0:
                        color = KIND_COLORS[kind]
                    else:
                        color = "#6c7086"

            item = QListWidgetItem(f"{label}{count}")
            if kind is not None and result is not None:
                n = len(result.by_kind(kind))
                clr = KIND_COLORS[kind] if n > 0 else "#6c7086"
                item.setForeground(QColor(clr))
            self._sidebar_list.addItem(item)

        self._sidebar_list.setCurrentRow(0)

    def _build_results_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._stats_bar = self._build_stats_bar()
        layout.addWidget(self._stats_bar)

        self._results_view = ResultsView()
        layout.addWidget(self._results_view, stretch=1)

        self._empty_label = QLabel("Wähle einen Ordner und starte den Scan.")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setStyleSheet("color: #6c7086; font-size: 14px;")
        layout.addWidget(self._empty_label)
        self._results_view.setVisible(False)

        return panel

    def _build_stats_bar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(42)
        bar.setStyleSheet("background-color: #181825; border-bottom: 1px solid #313244;")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(24)

        def make_stat(label: str) -> QLabel:
            lbl = QLabel(label)
            lbl.setStyleSheet("color: #6c7086; font-size: 12px;")
            return lbl

        self._stat_files = make_stat("Dateien: –")
        self._stat_audio = make_stat("Audio: –")
        self._stat_issues = make_stat("Probleme: –")

        layout.addWidget(self._stat_files)
        layout.addWidget(self._stat_audio)
        layout.addWidget(self._stat_issues)
        layout.addStretch()
        return bar

    def _build_status_bar(self) -> QStatusBar:
        bar = QStatusBar()
        self._status_label = QLabel("Bereit.")
        bar.addWidget(self._status_label)
        return bar

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Musik-Ordner auswählen", self._folder_edit.text() or ""
        )
        if folder:
            self._folder_edit.setText(folder)

    def _start_scan(self) -> None:
        folder = self._folder_edit.text().strip()
        if not folder:
            QMessageBox.warning(self, "Kein Ordner", "Bitte zuerst einen Ordner auswählen.")
            return
        if not Path(folder).is_dir():
            QMessageBox.warning(self, "Ungültiger Pfad", f"Der Pfad existiert nicht:\n{folder}")
            return

        self._scan_btn.setEnabled(False)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setVisible(True)
        self._results_view.setVisible(False)
        self._empty_label.setVisible(True)
        self._empty_label.setText("Scan läuft…")
        self._status_label.setText("Scan läuft…")

        self._thread = QThread()
        self._worker = ScanWorker(folder)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_scan_finished)
        self._worker.error.connect(self._on_scan_error)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._thread.deleteLater)

        self._thread.start()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_progress(
        self, step: int, total_steps: int, files_done: int, total_files: int, message: str
    ) -> None:
        if total_files > 0:
            # Progress within the current step as a 0-100 value
            step_pct = files_done / total_files * 100
            # Each step contributes an equal share of the overall bar
            overall = int(((step - 1) * 100 + step_pct) / total_steps) if step > 0 else 0
            self._progress_bar.setValue(overall)

        if total_files > 0 and step > 0:
            self._status_label.setText(
                f"Schritt {step}/{total_steps}:  {message}  "
                f"({files_done:,} / {total_files:,} Dateien)"
            )
        else:
            self._status_label.setText(message)

    def _on_scan_finished(self, result: ScanResult) -> None:
        self._result = result
        self._scan_btn.setEnabled(True)
        self._progress_bar.setVisible(False)

        self._stat_files.setText(f"Dateien: {result.total_files}")
        self._stat_audio.setText(f"Audio: {result.audio_files}")
        n = result.issue_count
        color = "#ff6b6b" if n > 0 else "#a6e3a1"
        self._stat_issues.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: bold;")
        self._stat_issues.setText(f"Probleme: {n}")
        self._status_label.setText(
            f"Scan abgeschlossen – {result.audio_files} Audio-Dateien, {n} Problem(e) gefunden."
        )

        self._rebuild_sidebar(result)
        self._apply_filter(None)

    def _on_scan_error(self, message: str) -> None:
        self._scan_btn.setEnabled(True)
        self._progress_bar.setVisible(False)
        self._empty_label.setText(f"Fehler: {message}")
        self._status_label.setText("Fehler beim Scan.")
        QMessageBox.critical(self, "Scan-Fehler", message)

    def _on_sidebar_changed(self, row: int) -> None:
        if row < 0 or row >= len(SIDEBAR_ITEMS):
            return
        _, kind = SIDEBAR_ITEMS[row]
        self._apply_filter(kind)

    def _apply_filter(self, kind: IssueKind | None) -> None:
        self._active_kind = kind
        if self._result is None:
            return

        if kind is None:
            issues = self._result.issues
        else:
            issues = self._result.by_kind(kind)

        if not issues:
            self._results_view.setVisible(False)
            self._empty_label.setVisible(True)
            self._empty_label.setText("Keine Probleme in dieser Kategorie. 🎉")
        else:
            self._empty_label.setVisible(False)
            self._results_view.setVisible(True)

            # Build a temporary filtered result for the view
            from scanner import ScanResult as SR
            filtered = SR(
                folder=self._result.folder,
                total_files=self._result.total_files,
                audio_files=self._result.audio_files,
            )
            filtered.issues = issues
            self._results_view.populate(filtered)
