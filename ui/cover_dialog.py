"""
Cover Manager Dialog – shows all embedded cover images for a single audio file.
The user can select which cover to keep; all others are removed.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QPixmap, QColor, QFont, QCursor
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QScrollArea,
    QWidget,
    QLabel,
    QPushButton,
    QFrame,
    QMessageBox,
    QSizePolicy,
)

import file_ops
from file_ops import CoverInfo

DIALOG_STYLE = """
QDialog {
    background-color: #1e1e2e;
    color: #cdd6f4;
}
QLabel {
    color: #cdd6f4;
}
QScrollArea {
    background-color: #181825;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background-color: #181825;
}
QPushButton {
    background-color: #313244;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 8px 20px;
    color: #cdd6f4;
    font-size: 13px;
    min-width: 120px;
}
QPushButton:hover {
    background-color: #45475a;
    border-color: #89b4fa;
}
QPushButton#keepBtn {
    background-color: #89b4fa;
    color: #1e1e2e;
    font-weight: bold;
    border: none;
}
QPushButton#keepBtn:hover {
    background-color: #b4befe;
}
QPushButton#keepBtn:disabled {
    background-color: #45475a;
    color: #6c7086;
}
"""

CARD_NORMAL = """
    QFrame#coverCard {
        background-color: #313244;
        border: 2px solid #45475a;
        border-radius: 10px;
    }
"""
CARD_SELECTED = """
    QFrame#coverCard {
        background-color: #2a2a45;
        border: 2px solid #89b4fa;
        border-radius: 10px;
    }
"""

THUMB_SIZE = 200


class CoverCard(QFrame):
    """Clickable card showing a single cover thumbnail + metadata."""

    def __init__(self, cover: CoverInfo, parent=None):
        super().__init__(parent)
        self.cover = cover
        self.setObjectName("coverCard")
        self.setFixedWidth(THUMB_SIZE + 32)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._selected = False
        self._build(cover)
        self._apply_style()

    def _build(self, cover: CoverInfo) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 14, 12, 14)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        # Thumbnail
        self._thumb_label = QLabel()
        self._thumb_label.setFixedSize(THUMB_SIZE, THUMB_SIZE)
        self._thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumb_label.setStyleSheet(
            "background-color: #181825; border-radius: 6px;"
        )
        pm = QPixmap()
        if pm.loadFromData(cover.data):
            self._thumb_label.setPixmap(
                pm.scaled(THUMB_SIZE, THUMB_SIZE,
                          Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
            )
            w, h = pm.width(), pm.height()
        else:
            self._thumb_label.setText("(kein Vorschau)")
            w = h = 0
        layout.addWidget(self._thumb_label, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Type badge
        type_lbl = QLabel(cover.type_name)
        type_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        type_font = QFont(); type_font.setBold(True); type_font.setPointSize(10)
        type_lbl.setFont(type_font)
        type_lbl.setStyleSheet("color: #89b4fa;")
        layout.addWidget(type_lbl)

        # Dimensions
        if w and h:
            dim_lbl = QLabel(f"{w} × {h} px")
        else:
            dim_lbl = QLabel("Unbekannte Größe")
        dim_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dim_lbl.setStyleSheet("color: #a6adc8; font-size: 11px;")
        layout.addWidget(dim_lbl)

        # File size + MIME
        info_lbl = QLabel(f"{cover.size_kb:.1f} KB  ·  {cover.mime.split('/')[-1].upper()}")
        info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_lbl.setStyleSheet("color: #6c7086; font-size: 11px;")
        layout.addWidget(info_lbl)

    @property
    def selected(self) -> bool:
        return self._selected

    @selected.setter
    def selected(self, value: bool) -> None:
        self._selected = value
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(CARD_SELECTED if self._selected else CARD_NORMAL)

    def mousePressEvent(self, event) -> None:
        self.parent().parent().parent().parent()  # walk up — handled via callback
        if self._on_click:
            self._on_click(self)
        super().mousePressEvent(event)

    def set_click_handler(self, fn) -> None:
        self._on_click = fn

    _on_click = None


class CoverManagerDialog(QDialog):
    def __init__(self, filepath: str, parent=None):
        super().__init__(parent)
        self._filepath = filepath
        self._covers: list[CoverInfo] = []
        self._cards: list[CoverCard] = []
        self._selected_index: int | None = None

        self.setWindowTitle(f"Cover-Verwaltung  –  {Path(filepath).name}")
        self.setMinimumWidth(700)
        self.setStyleSheet(DIALOG_STYLE)
        self.setModal(True)

        self._build_ui()
        self._load_covers()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        # Header
        self._header_lbl = QLabel("Cover werden geladen…")
        hdr_font = QFont(); hdr_font.setPointSize(12)
        self._header_lbl.setFont(hdr_font)
        self._header_lbl.setStyleSheet("color: #a6adc8;")
        root.addWidget(self._header_lbl)

        # Scroll area with card row
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFixedHeight(THUMB_SIZE + 140)

        self._card_container = QWidget()
        self._card_layout = QHBoxLayout(self._card_container)
        self._card_layout.setContentsMargins(8, 8, 8, 8)
        self._card_layout.setSpacing(16)
        self._card_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self._scroll.setWidget(self._card_container)
        root.addWidget(self._scroll)

        # Instruction
        self._instruction_lbl = QLabel("")
        self._instruction_lbl.setStyleSheet("color: #6c7086; font-size: 11px;")
        self._instruction_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._instruction_lbl)

        # Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("Abbrechen")
        cancel_btn.clicked.connect(self.reject)
        self._keep_btn = QPushButton("Ausgewähltes behalten  (andere löschen)")
        self._keep_btn.setObjectName("keepBtn")
        self._keep_btn.setEnabled(False)
        self._keep_btn.clicked.connect(self._apply)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self._keep_btn)
        root.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _load_covers(self) -> None:
        covers, err = file_ops.get_covers(self._filepath)
        if err:
            self._header_lbl.setText(f"Fehler: {err}")
            return

        self._covers = covers
        n = len(covers)

        if n == 0:
            self._header_lbl.setText("Keine eingebetteten Cover gefunden.")
            self._instruction_lbl.setText("")
            return

        self._header_lbl.setText(
            f"{n} Cover eingebettet – klicke auf das Cover das du behalten möchtest:"
        )
        self._instruction_lbl.setText(
            "Das ausgewählte Cover bleibt in der Datei. Alle anderen werden entfernt."
        )

        for cover in covers:
            card = CoverCard(cover, self._card_container)
            card.set_click_handler(self._on_card_clicked)
            self._card_layout.addWidget(card)
            self._cards.append(card)

        # Auto-select the "Cover (Vorne)" if there is one
        for i, c in enumerate(covers):
            if c.type_id == 3:
                self._select(i)
                break

        # Resize dialog width to fit cards nicely
        ideal_w = min(n * (THUMB_SIZE + 32 + 16) + 80, 1200)
        self.setMinimumWidth(max(700, ideal_w))

    # ------------------------------------------------------------------
    # Interaction
    # ------------------------------------------------------------------

    def _on_card_clicked(self, card: CoverCard) -> None:
        for i, c in enumerate(self._cards):
            c.selected = (c is card)
            if c is card:
                self._selected_index = i
        self._keep_btn.setEnabled(True)

    def _select(self, index: int) -> None:
        for i, c in enumerate(self._cards):
            c.selected = (i == index)
        self._selected_index = index
        self._keep_btn.setEnabled(True)

    # ------------------------------------------------------------------
    # Apply
    # ------------------------------------------------------------------

    def _apply(self) -> None:
        if self._selected_index is None:
            return

        n = len(self._covers)
        if n <= 1:
            QMessageBox.information(self, "Hinweis", "Nur ein Cover vorhanden – nichts zu tun.")
            self.accept()
            return

        ok, err = file_ops.keep_cover(self._filepath, self._selected_index)
        if not ok:
            QMessageBox.critical(self, "Fehler", err)
            return

        kept = self._covers[self._selected_index]
        removed = n - 1
        QMessageBox.information(
            self, "Fertig",
            f"{removed} Cover entfernt.\nBehalten: {kept.type_name} ({kept.size_kb:.1f} KB)"
        )
        self.accept()
