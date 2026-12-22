# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""A label for untrusted text of any length: a few lines, the whole text in the tooltip."""

from __future__ import annotations

import html

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter, QTextLayout, QTextOption
from PySide6.QtGui import Qt as GuiQt  # Qt.mightBeRichText lives in this one
from PySide6.QtWidgets import QLabel, QWidget


def plain_tooltip(label: str) -> str:
    """``label`` as a tooltip that Qt shows as plain text: Qt shows a
    tooltip as rich text when it looks like it (``<b>x</b>.png``), and file names and
    label text are untrusted, so such a text is escaped and marked as rich text."""
    if GuiQt.mightBeRichText(label):
        return f'<qt><p style="white-space:pre-wrap">{html.escape(label, quote=False)}</p></qt>'
    return label


class ElidedLabel(QLabel):
    """A plain-text label drawn on at most ``LINES`` lines, the last one elided.

    For text of any length (a file name, an error), which must not set the window's
    minimum size. A word too long for a line is broken anywhere. ``text()`` stays the
    whole text (accessibility reads it), and so does the tooltip; ``shown_text()`` is
    what is drawn. The lines are worked out for the width in use whenever they are
    needed, so nothing is kept to go stale. The minimum height is always that of
    ``LINES`` lines; a shorter text takes only the height it needs.
    """

    LINES = 3

    def __init__(self, parent: QWidget | None = None, **properties) -> None:
        super().__init__(parent, **properties)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)  # so that layouts ask for the height for a width

    def setText(self, words: str) -> None:  # noqa: N802
        super().setText(words)
        self.setToolTip(plain_tooltip(words))

    def shown_text(self) -> str:
        """The text as drawn at the present width, its lines separated by newlines."""
        return "\n".join(self._lines(self.contentsRect().width()))

    def _lines(self, width: int) -> list[str]:
        whole = self.text().replace("\n", "\u2028")  # a line break to QTextLayout
        layout = QTextLayout(whole, self.font(), self)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        starts = []
        layout.beginLayout()
        while len(starts) <= self.LINES and (line := layout.createLine()).isValid():
            line.setLineWidth(max(width, 1))
            starts.append(line.textStart())
        layout.endLayout()
        # QTextLayout counts in UTF-16 units, as a character outside the BMP is two.
        units = whole.encode("utf-16-le", "surrogatepass")
        cuts = [2 * start for start in starts[: self.LINES]] + [len(units)]
        lines = [
            units[a:b].decode("utf-16-le", "surrogatepass").rstrip("\u2028 ")
            for a, b in zip(cuts, cuts[1:], strict=False)
        ]
        if len(starts) > self.LINES:
            rest = lines[-1].replace("\u2028", " ")
            lines[-1] = self.fontMetrics().elidedText(rest, Qt.TextElideMode.ElideRight, width)
        return lines

    def _height_of(self, lines: int) -> int:
        margins = self.contentsMargins()
        return lines * self.fontMetrics().lineSpacing() + margins.top() + margins.bottom()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True  # QLabel says no while it is empty, and would get the full minimum

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        margins = self.contentsMargins()
        return self._height_of(len(self._lines(width - margins.left() - margins.right())))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(1, self._height_of(self.LINES))

    def paintEvent(self, event) -> None:  # noqa: N802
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
