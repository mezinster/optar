# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""Selecting text with the mouse in an ``ElidedLabel`` that draws its own lines.

A label whose text is elided, or holds a word broken in the middle, is not drawn by
QLabel, so QLabel shows no selection in it and takes the mouse for lines it does not
draw. The label then shows the selection itself and reads the mouse by its own lines.
"""

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPalette
from PySide6.QtWidgets import QApplication

from optar_gui.elided import ElidedLabel

ELIDED = 60 * "my old papers "
BROKEN = 90 * "W" + " gy"
LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier


def make(qtbot, words, lines=2, width=200, selectable=True):
    label = ElidedLabel(lines=lines)
    qtbot.addWidget(label)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setText(words)
    label.resize(width, label.heightForWidth(width))
    label.show()
    qtbot.waitExposed(label)
    return label


def highlighted_rows(label):
    """The rows of the label that hold a pixel of the selection's colour."""
    colours = {
        label.palette().color(group, QPalette.ColorRole.Highlight).rgb()
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive)
    }
    image = label.grab().toImage()
    return [
        y
        for y in range(image.height())
        if any(image.pixelColor(x, y).rgb() in colours for x in range(image.width()))
    ]


def mouse(label, kind, point, buttons=LEFT):
    position = QPointF(point)
    event = QMouseEvent(kind, position, label.mapToGlobal(position), LEFT, buttons, NONE)
    QApplication.sendEvent(label, event)


def drag(label, start, end):
    mouse(label, QEvent.Type.MouseButtonPress, start)
    mouse(label, QEvent.Type.MouseMove, end)
    mouse(label, QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton)


def point_in(label, line, characters):
    """The point before character ``characters`` of drawn line ``line`` (from 0)."""
    lines = label.shown_text().split("\n")
    x = label.fontMetrics().horizontalAdvance(lines[line][:characters])
    y = label.height() * (2 * line + 1) // (2 * len(lines))
    return QPoint(x, y)


def test_the_labels_under_test_draw_their_own_lines(qtbot):
    """Otherwise the tests below would test QLabel."""
    elided = make(qtbot, ELIDED)
    # A font without "…" elides with three dots.
    assert elided.shown_text().count("\n") == 1 and elided.shown_text().endswith(("…", "..."))
    broken = make(qtbot, BROKEN, lines=6)
    assert not broken.shown_text().endswith(("…", "...")) and "\n" in broken.shown_text()
    assert broken.shown_text().replace("\n", "").replace(" ", "") == BROKEN.replace(" ", "")


def test_a_selection_is_shown_in_an_elided_label(qtbot):
    label = make(qtbot, ELIDED)
    assert highlighted_rows(label) == []
    label.setSelection(0, 6)
    rows = highlighted_rows(label)
    assert rows and max(rows) < label.height() / 2  # in the first of the two lines only


def test_a_selection_is_shown_in_a_label_with_a_broken_word(qtbot):
    label = make(qtbot, BROKEN, lines=6)
    second = len(label.shown_text().split("\n")[0])  # where the second drawn line starts
    label.setSelection(second, 5)
    rows = highlighted_rows(label)
    lines = label.shown_text().count("\n") + 1
    assert rows
    assert label.height() / lines * 0.9 < min(rows) and max(rows) < label.height() / lines * 2.1


def test_dragging_selects_the_text_under_the_mouse_in_an_elided_label(qtbot):
    label = make(qtbot, ELIDED)
    second = label.shown_text().split("\n")[1]
    drag(label, point_in(label, 1, 3), point_in(label, 1, 9))
    assert label.selectedText() == second[3:9]
    assert highlighted_rows(label) and min(highlighted_rows(label)) > label.height() / 2 * 0.9


def test_dragging_backwards_selects_the_same_text(qtbot):
    label = make(qtbot, ELIDED)
    second = label.shown_text().split("\n")[1]
    drag(label, point_in(label, 1, 9), point_in(label, 1, 3))
    assert label.selectedText() == second[3:9]


def test_dragging_over_two_lines_selects_what_lies_between(qtbot):
    label = make(qtbot, BROKEN, lines=6)
    first = len(label.shown_text().split("\n")[0])
    drag(label, point_in(label, 0, 4), point_in(label, 1, 2))
    assert label.selectedText() == BROKEN[4 : first + 2]


def test_dragging_onto_the_ellipsis_selects_to_the_end_of_the_text(qtbot):
    label = make(qtbot, ELIDED)
    first = label.shown_text().split("\n")[0]
    beyond = QPoint(label.width() - 1, point_in(label, 1, 0).y())
    drag(label, point_in(label, 0, 3), beyond)
    assert label.selectedText().replace("\u2029", "\n") == ELIDED[3:]
    assert first[3:] in label.selectedText()
    rows = highlighted_rows(label)
    assert min(rows) < label.height() / 2 < max(rows)  # both lines show it


def test_a_double_click_selects_the_word_under_the_mouse(qtbot):
    label = make(qtbot, ELIDED)
    second = label.shown_text().split("\n")[1]
    start = second.index("papers")
    point = point_in(label, 1, start + 2)
    mouse(label, QEvent.Type.MouseButtonPress, point)
    mouse(label, QEvent.Type.MouseButtonRelease, point, Qt.MouseButton.NoButton)
    mouse(label, QEvent.Type.MouseButtonDblClick, point)
    mouse(label, QEvent.Type.MouseButtonRelease, point, Qt.MouseButton.NoButton)
    assert label.selectedText() == "papers"


def test_a_click_removes_the_selection(qtbot):
    label = make(qtbot, ELIDED)
    label.setSelection(0, 6)
    point = point_in(label, 1, 4)
    mouse(label, QEvent.Type.MouseButtonPress, point)
    mouse(label, QEvent.Type.MouseButtonRelease, point, Qt.MouseButton.NoButton)
    assert label.selectedText() == "" and highlighted_rows(label) == []


def test_a_label_that_is_not_selectable_takes_no_selection_from_the_mouse(qtbot):
    label = make(qtbot, ELIDED, selectable=False)
    drag(label, point_in(label, 1, 3), point_in(label, 1, 9))
    assert label.selectedText() == "" and highlighted_rows(label) == []


def test_a_label_drawn_by_qlabel_still_shows_and_takes_a_selection(qtbot):
    label = make(qtbot, "Scan it at 600 dpi", lines=6, width=400)
    assert label.shown_text() == "Scan it at 600 dpi"
    drag(label, point_in(label, 0, 5), point_in(label, 0, 7))
    assert label.selectedText() == "it"
    assert highlighted_rows(label)


def test_characters_outside_the_basic_plane_are_counted_right(qtbot):
    words = 40 * "\U0001f600 gy "
    label = make(qtbot, words)
    second = label.shown_text().split("\n")[1]
    drag(label, point_in(label, 1, 0), point_in(label, 1, 5))
    assert label.selectedText() == second[:5]


def test_showing_a_selection_does_not_move_the_text(qtbot):
    """With the selection's colours made those of ordinary text, a label with a
    selection is drawn exactly as one without: same lines, same places."""
    moved = []
    for scale in (1, 1.1, 1.25, 1.75):
        for name, words in {
            "elided": ELIDED,
            "broken": BROKEN,
            "tall glyphs": 40 * "\u4e00\u4e01 gy ",
            "line breaks": "one\n" + 30 * "W" + "\n\nfour gy",
        }.items():
            label = ElidedLabel(lines=4)
            qtbot.addWidget(label)
            font = label.font()
            font.setPointSizeF(font.pointSizeF() * scale)
            label.setFont(font)
            palette = label.palette()
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                window = palette.color(group, QPalette.ColorRole.Window)
                palette.setColor(group, QPalette.ColorRole.Highlight, window)
                palette.setColor(
                    group,
                    QPalette.ColorRole.HighlightedText,
                    palette.color(group, label.foregroundRole()),
                )
            label.setPalette(palette)
            label.setAutoFillBackground(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setText(words)
            label.resize(180, label.heightForWidth(180) + 7)
            plain = label.grab().toImage()
            label.setSelection(0, len(words))
            assert label.hasSelectedText()
            if label.grab().toImage() != plain:
                moved.append((scale, name))
    assert not moved


def test_a_new_text_takes_the_selection_away(qtbot):
    label = make(qtbot, ELIDED)
    label.setSelection(0, 6)
    label.setText(60 * "other words here ")
    assert label.selectedText() == "" and highlighted_rows(label) == []


def test_the_same_text_set_again_keeps_the_selection(qtbot):
    label = make(qtbot, ELIDED)
    label.setSelection(0, 6)
    label.setText(ELIDED)
    assert label.selectedText() == ELIDED[:6] and highlighted_rows(label)


def test_a_new_text_ends_a_drag(qtbot):
    """The place the drag began at belongs to the old text (and may lie beyond the new)."""
    label = make(qtbot, ELIDED)
    mouse(label, QEvent.Type.MouseButtonPress, QPoint(label.width() - 1, label.height() - 2))
    label.setText(BROKEN)
    mouse(label, QEvent.Type.MouseMove, point_in(label, 0, 5))
    mouse(label, QEvent.Type.MouseButtonRelease, point_in(label, 0, 5), Qt.MouseButton.NoButton)
    assert label.selectedText() == "" and highlighted_rows(label) == []


def test_a_text_of_ellipses_is_selected_to_its_end_through_the_ellipsis(qtbot):
    """The drawn ellipsis is told from one of the text's own that stands before it."""
    words = 300 * "…"
    label = make(qtbot, words)
    drag(label, point_in(label, 0, 3), QPoint(label.width() - 1, point_in(label, 1, 0).y()))
    assert label.selectedText() == words[3:]
