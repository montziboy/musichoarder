"""
Results tree widget: shows scan issues grouped by category.
Right-click menu: Explorer, Mp3tag, add mix suffix, copy path, delete.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QBrush, QFont
from PyQt6.QtWidgets import (
    QTreeWidget,
    QTreeWidgetItem,
    QMenu,
    QApplication,
    QAbstractItemView,
    QMessageBox,
)

from scanner import Issue, IssueKind, ScanResult
import file_ops
from ui.cover_dialog import CoverManagerDialog

# Colour palette per issue kind
KIND_COLORS: dict[IssueKind, str] = {
    IssueKind.DUPLICATE: "#ff6b6b",
    IssueKind.SIMILAR:   "#ffd93d",
    IssueKind.NAMING:    "#ff9f43",
    IssueKind.TAGS:      "#a29bfe",
    IssueKind.COVERS:    "#74c7ec",
}

KIND_ICONS: dict[IssueKind, str] = {
    IssueKind.DUPLICATE: "🔴",
    IssueKind.SIMILAR:   "🟡",
    IssueKind.NAMING:    "🟠",
    IssueKind.TAGS:      "🟣",
    IssueKind.COVERS:    "🖼️",
}

FILE_ROLE = Qt.ItemDataRole.UserRole
KIND_ROLE = Qt.ItemDataRole.UserRole + 1

MENU_STYLE = """
    QMenu {
        background-color: #2b2b2b;
        color: #e0e0e0;
        border: 1px solid #555;
        padding: 4px 0;
    }
    QMenu::item {
        padding: 6px 20px 6px 12px;
    }
    QMenu::item:selected {
        background-color: #3d3d3d;
    }
    QMenu::item:disabled {
        color: #666;
    }
    QMenu::separator {
        height: 1px;
        background: #444;
        margin: 4px 8px;
    }
"""


class ResultsView(QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(2)
        self.setHeaderLabels(["Datei / Problem", "Details"])
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self.setColumnWidth(0, 480)
        self.setColumnWidth(1, 340)
        self.setUniformRowHeights(False)
        self.setExpandsOnDoubleClick(True)
        self.setSortingEnabled(False)
        self.header().setStretchLastSection(True)

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def populate(self, result: ScanResult) -> None:
        self.clear()
        for kind in [IssueKind.DUPLICATE, IssueKind.SIMILAR, IssueKind.NAMING, IssueKind.TAGS, IssueKind.COVERS]:
            issues = result.by_kind(kind)
            if issues:
                self._add_category(kind, issues)
        self.expandAll()

    def clear_results(self) -> None:
        self.clear()

    # ------------------------------------------------------------------
    # Building the tree
    # ------------------------------------------------------------------

    def _add_category(self, kind: IssueKind, issues: list[Issue]) -> None:
        color_hex = KIND_COLORS[kind]
        icon_char = KIND_ICONS[kind]

        cat = QTreeWidgetItem(self)
        cat.setText(0, f"{icon_char}  {kind.value}  ({len(issues)})")
        cat.setFont(0, self._bold_font())
        cat.setBackground(0, QBrush(QColor(color_hex + "33")))
        cat.setBackground(1, QBrush(QColor(color_hex + "33")))
        cat.setForeground(0, QBrush(QColor(color_hex)))
        cat.setFlags(cat.flags() & ~Qt.ItemFlag.ItemIsSelectable)

        for issue in issues:
            self._add_issue(cat, issue, color_hex)

    def _add_issue(self, parent: QTreeWidgetItem, issue: Issue, color_hex: str) -> None:
        issue_item = QTreeWidgetItem(parent)
        issue_item.setText(0, issue.description)
        issue_item.setText(1, "  |  ".join(issue.details))
        issue_item.setForeground(0, QBrush(QColor(color_hex)))
        issue_item.setFlags(issue_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)

        for filepath in issue.files:
            self._make_file_item(issue_item, filepath, issue.kind)

    def _make_file_item(
        self, parent: QTreeWidgetItem, filepath: str, kind: IssueKind | None = None
    ) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent)
        item.setText(0, "    " + Path(filepath).name)
        item.setText(1, str(Path(filepath).parent))
        item.setData(0, FILE_ROLE, filepath)
        item.setData(0, KIND_ROLE, kind)
        item.setToolTip(0, filepath)
        item.setForeground(0, QBrush(QColor("#e0e0e0")))
        item.setForeground(1, QBrush(QColor("#888888")))
        return item

    # ------------------------------------------------------------------
    # Context menu
    # ------------------------------------------------------------------

    def _show_context_menu(self, pos) -> None:
        item = self.itemAt(pos)
        if item is None:
            return
        filepath = item.data(0, FILE_ROLE)
        if not filepath:
            return

        stem = Path(filepath).stem.lower()
        has_orig  = stem.endswith("(original mix)")
        has_vip   = stem.endswith("(vip)")
        item_kind  = item.data(0, KIND_ROLE)
        is_tag     = item_kind == IssueKind.TAGS
        is_cover   = item_kind == IssueKind.COVERS

        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE)

        # ── Navigation ──────────────────────────────────────────────
        act_explorer = menu.addAction("📂  Im Explorer anzeigen")
        act_mp3tag   = menu.addAction("🏷️  In Mp3tag öffnen")
        act_copy     = menu.addAction("📋  Pfad kopieren")

        menu.addSeparator()

        # ── Tag-Leerzeichen entfernen (nur bei Tag-Issues) ──────────
        act_fix_ws = menu.addAction("🧹  Leerzeichen in Tags entfernen (Title / Artist)")
        act_fix_ws.setEnabled(is_tag and Path(filepath).exists())

        # ── Cover verwalten (nur bei Cover-Issues) ──────────────────
        act_covers = menu.addAction("🖼️  Cover anzeigen & auswählen…")
        act_covers.setEnabled(is_cover and Path(filepath).exists())

        menu.addSeparator()

        # ── Mix-Suffix hinzufügen / korrigieren ─────────────────────
        bare_vip = bool(re.search(r'(?<!\()\bVIP\b(?!\))', Path(filepath).stem))
        act_fix_vip = menu.addAction('✏️  VIP  →  (VIP)  in Dateiname + Tag korrigieren')
        act_fix_vip.setEnabled(bare_vip)

        act_orig = menu.addAction("✏️  (Original Mix) zu Dateiname + Tag hinzufügen")
        act_vip  = menu.addAction("✏️  (VIP) zu Dateiname + Tag hinzufügen")
        act_orig.setEnabled(not has_orig)
        act_vip.setEnabled(not has_vip)

        menu.addSeparator()

        # ── Löschen ─────────────────────────────────────────────────
        act_delete = menu.addAction("🗑️  Datei löschen  (Papierkorb)")
        act_delete.setEnabled(Path(filepath).exists())

        # ── Execute ─────────────────────────────────────────────────
        chosen = menu.exec(self.viewport().mapToGlobal(pos))

        if chosen == act_explorer:
            self._reveal_in_explorer(filepath)

        elif chosen == act_mp3tag:
            ok, err = file_ops.open_in_mp3tag(filepath)
            if not ok:
                QMessageBox.warning(self, "Mp3tag nicht gefunden", err)

        elif chosen == act_copy:
            QApplication.clipboard().setText(filepath)

        elif chosen == act_fix_ws:
            self._do_fix_tag_whitespace(item, filepath)

        elif chosen == act_covers:
            self._do_manage_covers(item, filepath)

        elif chosen == act_fix_vip:
            self._do_fix_vip(item, filepath)

        elif chosen == act_orig:
            self._do_add_suffix(item, filepath, "(Original Mix)")

        elif chosen == act_vip:
            self._do_add_suffix(item, filepath, "(VIP)")

        elif chosen == act_delete:
            self._do_delete(item, filepath)

    # ------------------------------------------------------------------
    # File operations
    # ------------------------------------------------------------------

    def _do_manage_covers(self, item: QTreeWidgetItem, filepath: str) -> None:
        dlg = CoverManagerDialog(filepath, parent=self)
        if dlg.exec() == CoverManagerDialog.DialogCode.Accepted:
            # Mark item green and update the detail text
            item.setForeground(0, QBrush(QColor("#a6e3a1")))
            item.setText(1, "✓ Cover bereinigt")

    def _do_fix_vip(self, item: QTreeWidgetItem, filepath: str) -> None:
        ok, new_path, msg = file_ops.fix_vip_brackets(filepath)
        if not ok:
            QMessageBox.warning(self, "Fehler", msg)
            return
        item.setData(0, FILE_ROLE, new_path)
        item.setText(0, "    " + Path(new_path).name)
        item.setToolTip(0, new_path)
        item.setForeground(0, QBrush(QColor("#a6e3a1")))  # green = fixed
        item.setText(1, f"✓ {msg}")

    def _do_fix_tag_whitespace(self, item: QTreeWidgetItem, filepath: str) -> None:
        ok, msg = file_ops.fix_tag_whitespace(filepath)
        if ok:
            item.setForeground(0, QBrush(QColor("#a6e3a1")))  # green = fixed
            item.setText(1, f"✓ Behoben: {msg}")
        else:
            QMessageBox.warning(self, "Tag-Fix fehlgeschlagen", msg)

    def _do_add_suffix(self, item: QTreeWidgetItem, filepath: str, suffix: str) -> None:
        ok, new_path, err = file_ops.add_mix_suffix(filepath, suffix)
        if not ok:
            QMessageBox.warning(self, "Fehler", err)
            return
        # Update item in-place
        item.setData(0, FILE_ROLE, new_path)
        item.setText(0, "    " + Path(new_path).name)
        item.setToolTip(0, new_path)
        item.setForeground(0, QBrush(QColor("#a6e3a1")))  # green = done
        if err:
            QMessageBox.information(self, "Hinweis", err)

    def _do_delete(self, item: QTreeWidgetItem, filepath: str) -> None:
        reply = QMessageBox.question(
            self,
            "Datei löschen",
            f"Datei in den Papierkorb verschieben?\n\n{Path(filepath).name}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        ok, err = file_ops.delete_file(filepath)
        if not ok:
            QMessageBox.critical(self, "Fehler beim Löschen", err)
            return

        # Remove item from tree; clean up empty parent nodes
        issue_item = item.parent()
        if issue_item:
            issue_item.removeChild(item)
            if issue_item.childCount() == 0:
                cat_item = issue_item.parent()
                if cat_item:
                    cat_item.removeChild(issue_item)
                    # Update category count label
                    count = cat_item.childCount()
                    text = cat_item.text(0)
                    # Replace trailing "(N)" with new count
                    if "(" in text:
                        base = text[:text.rfind("(")].rstrip()
                        cat_item.setText(0, f"{base}  ({count})")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _reveal_in_explorer(filepath: str) -> None:
        path = Path(filepath)
        if path.exists():
            subprocess.run(["explorer", "/select,", str(path)], check=False)
        elif path.parent.exists():
            subprocess.run(["explorer", str(path.parent)], check=False)

    @staticmethod
    def _bold_font() -> QFont:
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        return font
