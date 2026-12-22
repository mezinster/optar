# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""A label for untrusted text of any length: a few lines, the whole text in the tooltip."""

from __future__ import annotations

import html

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QPainter, QTextLayout, QTextOption
from PySide6.QtGui import Qt as GuiQt  # Qt.mightBeRichText lives in this one
from PySide6.QtWidgets import QLabel, QWidget

_ANYWHERE = QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
_ALIGNED = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_FROM_TOP = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
_ANY_ROOM = QRect(0, 0, 1 << 20, 1 << 20)  # to measure text in, without wrapping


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
        """The height the text needs at ``width`` when it may take ``lines`` lines.

        Qt is asked for the height of what ``paintEvent`` draws, by the way it draws it:
        lines counted from the font's metrics can come out lower than Qt lays them
        (rounding, a character from a taller font), and the last one is cut."""
        margins = self.contentsMargins()
        inner = width - margins.left() - margins.right()
        if self.text() and self._plain(inner, lines):
            return super().heightForWidth(width)
        shown = "\n".join(self._lines(inner, lines))
        return self._drawn_height(shown or "x") + margins.top() + margins.bottom()

    def line_height(self) -> int:
        """The room each line of the text needs, however it is wrapped: that of its
        tallest line, with the font's leading (the gap Qt leaves between two lines).

        One line measured alone has no leading, so the distance between two lines is
        measured too. The height of one line still counts when the leading is negative:
        lines painted here then overlap, but a selectable QLabel does not let them."""
        # With an "x", as a line can hold the label's own font next to another font's glyphs.
        line = "x" + self._words().replace("\u2028", " ")
        alone = self._drawn_height(line)
        return max(alone, self._drawn_height(f"{line}\n{line}") - alone)

    def _drawn_height(self, lines: str) -> int:
        """The height of ``lines`` as ``paintEvent`` draws them itself (measured from the
        top: centred in the room they could start on half a pixel, and count one more)."""
        return self.fontMetrics().boundingRect(_ANY_ROOM, _FROM_TOP, lines).height()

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

    def _plain(self, width: int, most: int) -> bool:
        """Whether QLabel itself would draw the same lines: none elided, no word broken."""
        words = self._words()
        starts = self._starts(words, width, most, _ANYWHERE)
        return len(starts) <= most and starts == self._starts(
            words, width, most, QTextOption.WrapMode.WordWrap
        )

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True  # QLabel says no while it is empty, and would get the full minimum

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self.height_in(width, self._most)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        margins = self.contentsMargins()
        return QSize(1, self._most * self.line_height() + margins.top() + margins.bottom())

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._plain(self.contentsRect().width(), self._most):
            super().paintEvent(event)  # which also shows what the mouse has selected
            return
        painter = QPainter(self)
        self.style().drawItemText(
            painter,
            self.contentsRect(),
            _ALIGNED,
            self.palette(),
            self.isEnabled(),
            self.shown_text(),
            self.foregroundRole(),
        )
