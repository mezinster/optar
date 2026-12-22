# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""A label for untrusted text of any length: a few lines, the whole text in the tooltip."""

from __future__ import annotations

import html

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter, QTextLayout, QTextOption
from PySide6.QtGui import Qt as GuiQt  # Qt.mightBeRichText lives in this one
from PySide6.QtWidgets import QLabel, QWidget

_ANYWHERE = QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere


def _wrapping(mode: QTextOption.WrapMode) -> QTextOption:
    option = QTextOption()
    option.setWrapMode(mode)
    return option


def plain_tooltip(label: str) -> str:
    """``label`` as a tooltip that Qt shows as plain text: Qt shows a
    tooltip as rich text when it looks like it (``<b>x</b>.png``), and file names and
    label text are untrusted, so such a text is escaped and marked as rich text."""
    if GuiQt.mightBeRichText(label):
        return f'<qt><p style="white-space:pre-wrap">{html.escape(label, quote=False)}</p></qt>'
    return label


class ElidedLabel(QLabel):
    """A plain-text label drawn on at most ``lines`` lines, the last one elided.

    For text of any length (a file name, an error), which must not set the window's
    minimum size. A word too long for a line is broken anywhere. ``text()`` stays the
    whole text (accessibility reads it), and so does the tooltip; ``shown_text()`` is
    what is drawn. The lines are worked out for the width in use whenever they are
    needed, so nothing is kept to go stale. The minimum height is always that of
    ``lines`` lines; a shorter text takes only the height it needs.
    """

    def __init__(self, parent: QWidget | None = None, *, lines: int = 3, **properties) -> None:
        super().__init__(parent, **properties)
        self._most = lines
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)  # so that layouts ask for the height for a width

    def setText(self, words: str) -> None:  # noqa: N802
        super().setText(words)
        self.setToolTip(plain_tooltip(words))

    def set_lines(self, lines: int) -> None:
        """Changes the most lines the label may take."""
        if lines != self._most:
            self._most = lines
            self.updateGeometry()
            self.update()

    def shown_text(self) -> str:
        """The text as drawn at the present width, its lines separated by newlines."""
        return "\n".join(self._lines(self.contentsRect().width(), self._most))

    def height_in(self, width: int, lines: int) -> int:
        """The height the text needs at ``width`` when it may take ``lines`` lines."""
        margins = self.contentsMargins()
        inner = width - margins.left() - margins.right()
        return self._height_of(len(self._lines(inner, lines)))

    def _starts(self, words: str, width: int, most: int, wrap: QTextOption.WrapMode) -> list[int]:
        """Where each line of ``words`` starts, up to one line more than ``most``."""
        layout = QTextLayout(words, self.font(), self)
        layout.setTextOption(_wrapping(wrap))
        starts = []
        layout.beginLayout()
        while len(starts) <= most and (line := layout.createLine()).isValid():
            line.setLineWidth(max(width, 1))
            starts.append(line.textStart())
        layout.endLayout()
        return starts

    def _lines(self, width: int, most: int) -> list[str]:
        whole = self._words()
        starts = self._starts(whole, width, most, _ANYWHERE)
        # QTextLayout counts in UTF-16 units, as a character outside the BMP is two.
        units = whole.encode("utf-16-le", "surrogatepass")
        cuts = [2 * start for start in starts[:most]] + [len(units)]
        lines = [
            units[a:b].decode("utf-16-le", "surrogatepass").rstrip("\u2028 ")
            for a, b in zip(cuts, cuts[1:], strict=False)
        ]
        if len(starts) > most:
            rest = lines[-1].replace("\u2028", " ")
            lines[-1] = self.fontMetrics().elidedText(rest, Qt.TextElideMode.ElideRight, width)
        return lines

    def _words(self) -> str:
        return self.text().replace("\n", "\u2028")  # a line break to QTextLayout

    def _plain(self) -> bool:
        """Whether QLabel itself would draw the same lines: none elided, no word broken."""
        words, width = self._words(), self.contentsRect().width()
        starts = self._starts(words, width, self._most, _ANYWHERE)
        return len(starts) <= self._most and starts == self._starts(
            words, width, self._most, QTextOption.WrapMode.WordWrap
        )

    def _height_of(self, lines: int) -> int:
        margins = self.contentsMargins()
        return lines * self.fontMetrics().lineSpacing() + margins.top() + margins.bottom()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True  # QLabel says no while it is empty, and would get the full minimum

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self.height_in(width, self._most)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(1, self._height_of(self._most))

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._plain():
            super().paintEvent(event)  # which also shows what the mouse has selected
            return
        painter = QPainter(self)
        self.style().drawItemText(
            painter,
            self.contentsRect(),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.palette(),
            self.isEnabled(),
            self.shown_text(),
            self.foregroundRole(),
        )
