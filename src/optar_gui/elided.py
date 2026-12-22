# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""A label for untrusted text of any length: a few lines, the whole text in the tooltip."""

from __future__ import annotations

import html
import math

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPalette, QRegion, QTextDocument, QTextLayout, QTextOption
from PySide6.QtGui import Qt as GuiQt  # Qt.mightBeRichText lives in this one
from PySide6.QtWidgets import QLabel, QWidget

_ANYWHERE = QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
_ALIGNED = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_FROM_TOP = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
_ANY_ROOM = QRect(0, 0, 1 << 20, 1 << 20)  # to measure text in, without wrapping
_LEFT = Qt.MouseButton.LeftButton


def _x(answer) -> float:
    """The x of ``QTextLine.cursorToX``, which may come with the cursor's position."""
    return answer[0] if isinstance(answer, tuple) else answer


def _units(words: str) -> int:
    """The length of ``words`` as Qt counts it, in UTF-16 units."""
    return len(words.encode("utf-16-le", "surrogatepass")) // 2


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

    QLabel knows nothing of lines drawn here: where the text is selectable by mouse,
    the label reads the mouse by its own lines and shows the selection itself. The
    ellipsis stands for all the text it hides.
    """

    def __init__(self, parent: QWidget | None = None, *, lines: int = 3, **properties) -> None:
        super().__init__(parent, **properties)
        self._most = lines
        self._anchor: int | None = None  # where a drag over lines drawn here began
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)  # so that layouts ask for the height for a width

    def setText(self, words: str) -> None:  # noqa: N802
        if words != self.text():
            # A selection and a drag belong to the old text. QLabel forgets its
            # selection only when it paints, which it does not do for lines drawn here.
            self._anchor = None
            if self.hasSelectedText():
                self.setSelection(0, 0)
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
        pitch = max(alone, self._drawn_height(f"{line}\n{line}") - alone)
        if self.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse:
            pitch = max(pitch, self._document_pitch(line))
        return pitch

    def _document_pitch(self, line: str) -> int:
        """The room QLabel gives each line of a text it can select in. It lays that
        text out as a document, where a line takes the leading of every font it holds
        (a glyph the label's own font lacks comes from another font), the last line
        too; lines drawn with the label's font metrics take only that font's."""
        document = QTextDocument()
        document.setDocumentMargin(0)
        document.setDefaultFont(self.font())
        document.setPlainText(f"{line}\n{line}")
        both = document.size().height()
        document.setPlainText(line)
        return math.ceil(max(both - document.size().height(), both / 2))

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
        return self._cut(width, most)[0]

    def _cut(self, width: int, most: int) -> tuple[list[str], list[int], bool]:
        """The lines as drawn, where each starts in the text (in UTF-16 units, as Qt
        counts), and whether the last one is elided."""
        whole = self._words()
        starts = self._starts(whole, width, most, _ANYWHERE)
        # QTextLayout counts in UTF-16 units, as a character outside the BMP is two.
        units = whole.encode("utf-16-le", "surrogatepass")
        cuts = [2 * start for start in starts[:most]] + [len(units)]
        lines = [
            units[a:b].decode("utf-16-le", "surrogatepass").rstrip("\u2028 ")
            for a, b in zip(cuts, cuts[1:], strict=False)
        ]
        elided = len(starts) > most
        if elided:
            rest = lines[-1].replace("\u2028", " ")
            lines[-1] = self.fontMetrics().elidedText(rest, Qt.TextElideMode.ElideRight, width)
        return lines, starts[:most], elided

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
        if self.hasSelectedText():
            self._draw_selected(painter)
        else:
            self._draw_text(painter, self.palette())

    # The selection, where the lines are drawn here. Positions are counted in the whole
    # text in UTF-16 units, as QLabel's own selection is.

    def _own_lines(self) -> bool:
        """Whether the mouse selects in lines drawn here, not in QLabel's."""
        flags = self.textInteractionFlags()
        return bool(flags & Qt.TextInteractionFlag.TextSelectableByMouse) and not self._plain(
            self.contentsRect().width(), self._most
        )

    def _drawn(self) -> tuple[QTextLayout, QPointF, list[tuple[int, int, int, int]]]:
        """The drawn lines laid out as Qt's drawText places them, the layout's corner,
        and for each line: where it starts in the layout, where it starts in the text,
        how many of its units are the text's own, and how many stand for hidden text."""
        rect = self.contentsRect()
        lines, starts, elided = self._cut(rect.width(), self._most)
        layout = QTextLayout("\u2028".join(lines), self.font(), self)
        layout.setTextOption(_wrapping(QTextOption.WrapMode.NoWrap))
        leading = self.fontMetrics().leading()
        height = -leading
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(_ANY_ROOM.width())
            height = math.ceil(height + leading)
            line.setPosition(QPointF(0, height))
            height += line.ascent() + line.descent()  # not height(), which rounds up
        layout.endLayout()
        corner = QPointF(rect.left(), rect.top() + (rect.height() - height) / 2)
        spans, at = [], 0
        for number, (line, start) in enumerate(zip(lines, starts, strict=False)):
            own, hidden = _units(line), 0
            if elided and number == len(lines) - 1:
                # What elidedText put at the end: "…", or three dots in a font without it.
                hidden = next((len(end) for end in ("…", "...") if line.endswith(end)), 0)
                own -= hidden
            spans.append((at, start, own, hidden))
            at += _units(line) + 1
        return layout, corner, spans

    def _position_at(self, point) -> int:
        """The position in the text under ``point``, by the lines as drawn."""
        layout, corner, spans = self._drawn()
        if not spans:
            return 0
        number = len(spans) - 1
        for index in range(layout.lineCount()):
            line = layout.lineAt(index)
            if point.y() - corner.y() < line.y() + line.height():
                number = min(index, number)
                break
        at, start, own, hidden = spans[number]
        offset = layout.lineAt(number).xToCursor(point.x() - corner.x()) - at
        if hidden and offset > own:
            return _units(self.text())
        return start + min(max(offset, 0), own)

    def _select(self, one: int, other: int) -> None:
        self.setSelection(min(one, other), abs(one - other))
        self.update()

    def _draw_selected(self, painter: QPainter) -> None:
        """The text as always, then the selected part of each line again on the
        selection's colour. The same call draws both, so no glyph moves."""
        layout, corner, spans = self._drawn()
        first = self.selectionStart()
        last = first + _units(self.selectedText())
        chosen = QRegion()
        for number, (at, start, own, hidden) in enumerate(spans):
            a, b = max(first, start), min(last, start + own)
            if hidden and last > start + own:  # some of what the ellipsis hides
                a, b = min(a, start + own), start + own + hidden
            if b <= a:
                continue
            line = layout.lineAt(number)
            # Sorted, as in a line written from right to left the end lies to the left.
            left, right = sorted(_x(line.cursorToX(at + end - start)) for end in (a, b))
            part = QRectF(left, line.y(), right - left, line.height()).translated(corner)
            chosen += part.toRect()  # rounded, so the bands of two lines meet and do not overlap
        self._draw_text(painter, self.palette())
        painter.setClipRegion(chosen)
        painter.fillRect(self.rect(), self.palette().brush(QPalette.ColorRole.Highlight))
        inverse = QPalette(self.palette())
        for group in QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive:
            colour = inverse.color(group, QPalette.ColorRole.HighlightedText)
            inverse.setColor(group, self.foregroundRole(), colour)
        self._draw_text(painter, inverse)

    def _draw_text(self, painter: QPainter, palette: QPalette) -> None:
        self.style().drawItemText(
            painter,
            self.contentsRect(),
            _ALIGNED,
            palette,
            self.isEnabled(),
            self.shown_text(),
            self.foregroundRole(),
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == _LEFT and self._own_lines():
            self._anchor = self._position_at(event.position())
            self._select(self._anchor, self._anchor)
            event.accept()
            return
        self._anchor = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._anchor is not None and event.buttons() & _LEFT:
            self._select(self._anchor, self._position_at(event.position()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._anchor is not None and event.button() == _LEFT:
            self._select(self._anchor, self._position_at(event.position()))
            self._anchor = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == _LEFT and self._own_lines():
            self._anchor = None
            units = self.text().encode("utf-16-le", "surrogatepass")
            at = self._position_at(event.position())
            before = units[: 2 * at].decode("utf-16-le", "surrogatepass")
            after = units[2 * at :].decode("utf-16-le", "surrogatepass")
            # The word is what stands between spaces on either side of the mouse.
            head = before.split()[-1] if before and not before[-1].isspace() else ""
            tail = after.split()[0] if after and not after[0].isspace() else ""
            self._select(at - _units(head), at + _units(tail))
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
