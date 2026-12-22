# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""Room for the Read tab's list: its share of the window, rows that are elided and
not scrolled, each row's full text as a plain-text tooltip, the step of a scan being
read, off-screen.

Every test runs under the platform's own font and under a "wide" one of a fixed
width in pixels (what the Windows job measured), and no bound is a pixel count
measured with one font. ``OPTAR_TEST_FONT_SCALE`` (tests/gui/conftest.py) widens the
platform's font first: the rehearsal on Linux of a platform whose font is wider.
"""

import os
import subprocess
import sys
import threading

import numpy as np
import pytest
from PySide6.QtCore import QModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics, QFontMetricsF, QImage, QTextDocument
from PySide6.QtGui import Qt as GuiQt
from PySide6.QtWidgets import QLabel, QPushButton, QRadioButton, QStyle, QStyleOptionViewItem

from optar import get_layout, i18n
from optar_gui import text
from optar_gui.document import Health, PageView, Progress
from optar_gui.elided import ElidedLabel, plain_tooltip
from optar_gui.main_window import MainWindow
from optar_gui.read_tab import ReadController
from optar_gui.work import Cancelled, ScanWork, process_scan
from tests.gui.conftest import _OFFSCREEN_FONT_WARNINGS as OFFSCREEN_FONT_WARNINGS
from tests.gui.conftest import MARK
from tests.gui.test_language_switch import choose
from tests.gui.test_progress import Stepper

TIMEOUT = 60_000  # ms
# The conftest's own ignore marker would hide a module-level one; each test carries this.
quiet = pytest.mark.qt_log_ignore(
    "This plugin does not support propagateSizeHints", *OFFSCREEN_FONT_WARNINGS
)
LONG = "a-rather-long-file-name-for-the-archive-of-2026-and-then-some.png"  # 63 characters
DEFAULT_SIZE = (1000, 700)  # MainWindow's size at start
SMALL_SCREEN = (1366, 768)
# The list's share of the splitter at the default size (read_tab.LIST_SHARE is 38). It
# may take more only as far as its own widest button needs (see list_share_ok).
SHARE = (0.36, 0.40)


# The Windows job's log (tests/gui/test_read_layout.py at 2a73506) measured this
# string, 41 characters, at 492 px in the list's font: 12 px a character, about 1.9
# times the Linux off-screen font. The "wide" variant is that width, and no wider.
REFERENCE = "Slower reader: pass 4 of 5Slower reader: "
WIDE_CHARACTER = 492 / len(REFERENCE)  # px


def character_width(font: QFont) -> float:
    """The average width of a character of REFERENCE in ``font``, in pixels."""
    return QFontMetrics(font).horizontalAdvance(REFERENCE) / len(REFERENCE)


def font_of_width(font: QFont, target: float) -> QFont:
    """``font`` at the largest size whose characters are no wider than ``target``;
    ``font`` itself when it is already that wide or wider (never shrunk)."""
    if character_width(font) >= target:
        return font
    wider = QFont(font)
    for _ in range(6):  # the width does not follow the size exactly (hinting)
        wider.setPointSizeF(wider.pointSizeF() * target / character_width(wider))
    while character_width(wider) > target:
        wider.setPointSizeF(wider.pointSizeF() - 0.05)
    return wider if character_width(wider) > character_width(font) else font


@pytest.fixture(params=["own", "wide"], ids=["font-own", "font-wide"])
def font_scale(request, qapp):
    """The platform's own font, and a font with characters WIDE_CHARACTER px wide (the
    guard for Windows and macOS); on a platform whose font is that wide already the
    two are the same."""
    font = QFont(qapp.font())
    if request.param == "wide":
        qapp.setFont(font_of_width(font, WIDE_CHARACTER))
    yield character_width(qapp.font())
    qapp.setFont(font)


@pytest.fixture
def make_window(qtbot, font_scale):
    controllers = []

    def make(process, language=None, tab=0):
        """The window, shown, in ``language`` (chosen before it is shown) with tab ``tab``
        current at first."""
        controller = ReadController(process=process, max_workers=1)
        controllers.append(controller)
        window = MainWindow(controller)
        qtbot.addWidget(window)
        if language is not None:
            choose(window, language)
        window.tabs.setCurrentIndex(tab)
        window.show()
        qtbot.waitExposed(window)
        return window

    yield make
    for controller in controllers:
        controller.shutdown(TIMEOUT)


def list_share_ok(tab):
    """(share, whether it is right): SHARE, or more only as far as the list's pane
    needs for its own widest button under a wide font."""
    first, second = tab.splitter.sizes()
    share = first / (first + second)
    needs = tab.splitter.widget(0).minimumSizeHint().width() / (first + second)
    return share, SHARE[0] <= share <= max(SHARE[1], needs + 0.005)


def tooltips(tab):
    model = tab.page_list.model()
    return [model.index(i).data(Qt.ItemDataRole.ToolTipRole) for i in range(model.rowCount())]


@quiet
def test_the_list_gets_about_two_fifths_of_the_window_and_neither_pane_can_vanish(make_window):
    window = make_window(Stepper())
    splitter = window.read_tab.splitter
    first, second = splitter.sizes()
    share, ok = list_share_ok(window.read_tab)
    assert ok, share
    assert window.read_tab.page_list.viewport().width() >= 0.9 * first  # the list fills it
    assert not splitter.childrenCollapsible()
    assert splitter.count() == 2 and splitter.handle(1).isEnabled()  # the user can move it
    splitter.setSizes([0, 1000])
    assert min(splitter.sizes()) > 0
    splitter.setSizes([1000, 0])
    assert min(splitter.sizes()) > 0


@quiet
def test_the_list_has_its_share_at_the_default_size_in_every_language(make_window):
    assert tuple(i18n.languages()) == i18n.ORDER
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code)
        first, second = window.read_tab.splitter.sizes()
        share, ok = list_share_ok(window.read_tab)
        viewport = window.read_tab.page_list.viewport().width()
        assert (window.width(), window.height()) == DEFAULT_SIZE
        assert ok, (code, share)
        assert viewport >= 0.9 * first, (code, viewport, first)
        buttons = window.read_tab.splitter.widget(1).findChildren(QPushButton)
        pane = window.read_tab.splitter.widget(1).rect()
        for button in buttons:  # nothing clipped or hanging out of the pane at default size
            assert pane.contains(button.geometry()), (code, button.text())


@quiet
def test_the_buttons_wrap_instead_of_fixing_the_panes_width_and_keep_their_order(make_window):
    window = make_window(Stepper(), language="ru")
    tab = window.read_tab
    buttons = [
        tab.replace_button,
        tab.use_spare_button,
        tab.switch_button,
        tab.assign_button,
        tab.remove_button,
    ]
    placed = sorted(buttons, key=lambda b: (b.geometry().top(), b.geometry().left()))
    assert placed == buttons  # reading order is the order of controls
    assert len({b.geometry().top() for b in buttons}) >= 2  # wrapped in Russian
    pane = tab.splitter.widget(1)
    for button in buttons:  # nothing clipped or overlapping
        assert pane.rect().contains(button.geometry()), button.text()
        others = [b for b in buttons if b is not button]
        assert not any(button.geometry().intersects(b.geometry()) for b in others)
    # The pane's minimum is no wider than its widest button needs (the row wraps as far
    # as one button a line), and leaves the list its share at the default size.
    widest = max(b.sizeHint().width() for b in buttons)
    margins = pane.layout().contentsMargins()
    assert pane.minimumSizeHint().width() <= widest + margins.left() + margins.right()
    assert pane.minimumSizeHint().width() <= (1 - SHARE[1]) * DEFAULT_SIZE[0]


@quiet
def test_the_minimum_size_of_the_window_is_within_its_default_size(make_window):
    """In every language the window can be made no smaller than it starts, so its
    start size and a small screen always hold it."""
    for code in i18n.ORDER:
        hint = make_window(Stepper(), language=code).minimumSizeHint()
        assert hint.width() <= DEFAULT_SIZE[0] and hint.height() <= DEFAULT_SIZE[1], (code, hint)


@quiet
def test_a_saved_file_note_does_not_widen_the_window(qtbot, make_window):
    """The summary wraps: neither a translation nor a long file name (untrusted, and
    shown in full as plain text in the tooltip) raises the window's minimum width."""
    long_name = "n" * 196 + ".tar"
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code)
        tab = window.read_tab
        before = window.minimumSizeHint().width()
        for name in ("doc.tar", long_name, "<b>x.tar"):
            tab.controller.note = text.Words(text.saved_message, f"/home/u/{name}", 250_000)
            tab.refresh()
            qtbot.wait(1)
            assert name in tab.summary.text(), (code, name)
            assert window.minimumSizeHint().width() <= before, (code, name)
            assert tab.summary.textFormat() == Qt.TextFormat.PlainText
            tooltip = tab.summary.toolTip()
            assert tooltip == plain_tooltip(tab.summary.text()), (code, name)


def at_its_minimum_size(qtbot, window):
    """Makes the window as small as its layout allows."""
    resized(qtbot, window, None)


def resized(qtbot, window, size):
    """Gives the window ``size`` (its minimum: None), or as much more as it needs, once
    that has settled: a changed text reaches the window's own minimum only after a few
    queued layout passes."""
    tab = window.tabs.currentWidget()

    def settled():
        window.resize(window.minimumSizeHint() if size is None else QSize(*size))
        return tab.height() >= tab.minimumSizeHint().height()

    qtbot.wait(50)
    qtbot.waitUntil(settled, timeout=TIMEOUT)
    qtbot.wait(50)


# A saved file's path: 80 characters of many words, and one name of 120 characters
# with nowhere to break it.
WORDY_PATH = ("/home/u/" + "my old papers " * 6)[:76] + ".tar"
UNBREAKABLE = "n" * 116 + ".tar"


def details():
    """Texts of the detail under the preview, in the current language: a scan with a name
    of 63 characters, one with a long name that cannot be broken, and the fullest detail
    a page can have (read by the slower reader, a spare, too coarse)."""
    reason = text.unreadable_reason(text.NO_PAGE)
    page = PageView(1, Health.DAMAGED, 1, (), 33, 4, (60_000, 30, 2, 1), slow=True)
    coarse = text.coarse_scan(203.0, get_layout("a4", "standard"))
    return {
        "two lines": f"{LONG}\n{reason}",
        "unbreakable": f"{3 * UNBREAKABLE}\n{reason}",
        "fullest": "\n".join((*text.spare_detail(page, LONG, 3), coarse)),
    }


# Font sizes, as multiples of the font in use, at which the height of a line rounds
# differently (at 1.1 and 1.75 times the Linux font QFontMetrics.lineSpacing() is
# less than the height Qt gives a line of text).
ROUNDING_SCALES = (1, 1.1, 1.75)


def scaled(font, scale):
    bigger = QFont(font)
    bigger.setPointSizeF(font.pointSizeF() * scale)
    return bigger


def lines_height(label, lines):
    """The most Qt takes for ``lines`` lines of the text of ``label``, its own QLabel
    measured with that many: a character from another font can make a line higher than
    the label's own font does, and a font with leading (the gap between two lines) makes
    several lines higher than as many times one. A selectable QLabel counts that gap
    after the last line too, so it is the higher of the two kinds."""
    line = "x" + label.text().replace("\n", " ")
    several = QLabel("\n".join(lines * [line]))
    several.setTextFormat(Qt.TextFormat.PlainText)
    several.setFont(label.font())
    painted = several.sizeHint().height()
    several.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return max(painted, several.sizeHint().height())


def drawn_height(label):
    """The height Qt needs for what ``label`` draws: QLabel's own height for a text it
    shows whole, and the height of the lines shown for one that is elided or broken."""
    shown = label.shown_text()
    lines = label.fontMetrics().boundingRect(QRect(0, 0, 10_000, 10_000), 0, shown).height()
    # Qt elides with three full stops in a font that has no "…".
    if shown.endswith(("…", "...")) or not label.text():
        return lines
    return max(lines, QLabel.heightForWidth(label, label.width()))


def ink_rows(label, height):
    """How many rows of pixels ``label`` draws on when it is ``height`` high."""
    label.resize(label.width(), height)
    image = label.grab().toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    pixels = np.frombuffer(image.constBits(), np.uint8)
    pixels = pixels.reshape(image.height(), image.bytesPerLine())[:, : image.width()]
    return int((pixels != pixels[0, -1]).any(axis=1).sum())


def show_in_read_tab(tab, *, summary="", caution=False, detail=""):
    """Puts the tab in a state: a saved file's note, the caution, the detail's text."""
    tab.controller.note = text.Words(text.saved_message, summary, 250_000) if summary else ""
    tab.refresh()
    tab.caution.setText(text.untagged_caution() if caution else "")
    tab.caution.setVisible(caution)
    tab.detail.setText(detail)


@quiet
def test_no_read_button_is_cut_at_the_minimum_size(qtbot, make_window):
    """Whatever stands in the tab's labels: the summary, the caution, the detail."""
    cut = {}
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code)
        tab = window.read_tab
        pane = tab.splitter.widget(1)
        states = {
            "summary, words": {"summary": WORDY_PATH},
            "summary, unbreakable": {"summary": UNBREAKABLE},
            "caution": {"caution": True},
            **{f"detail, {name}": {"detail": words} for name, words in details().items()},
            "all": {"summary": WORDY_PATH, "caution": True, "detail": details()["fullest"]},
        }
        for name, state in states.items():
            show_in_read_tab(tab)
            at_its_minimum_size(qtbot, window)
            show_in_read_tab(tab, **state)
            at_its_minimum_size(qtbot, window)
            assert tab.caution.isVisible() == state.get("caution", False)
            assert tab.detail.isVisible() and tab.summary.isVisible()
            buttons = [b for b in pane.findChildren(QPushButton) if b.isVisible()]
            assert len(buttons) >= 5
            for button in buttons:
                over = button.geometry().bottom() - pane.rect().bottom()
                if (
                    not pane.rect().contains(button.geometry())
                    or button.height() < button.minimumSizeHint().height()
                ):
                    cut.setdefault(name, {}).setdefault(code, []).append(
                        (button.objectName(), over)
                    )
    assert not cut, "\n".join(f"{name}: {codes}" for name, codes in cut.items())


@quiet
@pytest.mark.parametrize("selectable", [False, True])
def test_an_elided_label_is_high_enough_for_every_row_of_its_text(qtbot, font_scale, selectable):
    """Compared in pixels with the same label given more height than it asks for."""
    cut = []
    for scale in (*ROUNDING_SCALES, 1.25, 1.5):
        for name, words in {
            "words": 4 * "Scan it at 600 dpi. ",
            "elided": 60 * "my old papers ",
            "broken": f"{UNBREAKABLE}\ngy",
            "tall glyphs": "\n".join(5 * ["\u4e00\u4e01 gy"]),
            "tall glyphs, elided": 200 * "\u4e00\u4e01 gy ",
        }.items():
            label = ElidedLabel(lines=6)
            qtbot.addWidget(label)
            label.setFont(scaled(label.font(), scale))
            if selectable:
                label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setText(words)
            label.resize(300, 10)
            asked = label.heightForWidth(300)
            if ink_rows(label, asked) < ink_rows(label, asked + 100):
                cut.append((scale, name, asked, drawn_height(label)))
            if label.minimumSizeHint().height() < asked:  # what the window has room for
                cut.append((scale, name, "minimum", label.minimumSizeHint().height(), asked))
    assert not cut


@quiet
def test_an_elided_label_has_room_for_its_lines_in_every_font(qtbot, qapp):
    """In the platform's own font and in one installed font of each different leading
    (none, positive, negative): the least height holds the lines, however they are drawn."""
    fonts = {}
    for family in (qapp.font().family(), *QFontDatabase.families()):
        font = QFont(qapp.font())
        font.setFamily(family)
        fonts.setdefault(round(QFontMetricsF(font).leading(), 1), font)
    wrong = []
    for font in fonts.values():
        for scale in (*ROUNDING_SCALES, 1.25, 1.5):
            for selectable in (False, True):
                label = ElidedLabel(lines=6)
                qtbot.addWidget(label)
                label.setFont(scaled(font, scale))
                if selectable:
                    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                for words in ("\n".join(6 * ["xg"]), 200 * "my papers ", 200 * "\u4e00 gy "):
                    label.setText(words)
                    label.resize(300, label.heightForWidth(300))
                    least = label.minimumSizeHint().height()
                    if least < max(label.height(), drawn_height(label)):
                        wrong.append((font.family(), scale, selectable, words[:9], least))
    assert not wrong


# Run by the test below in a Python of its own: the fonts are read once a process.
WITHOUT_FONTS = """
import sys
import pytest
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication
app = QApplication(["test"])
if QFontMetrics(app.font()).leading() <= 0:
    sys.exit("the font still has no leading: this rehearses nothing")
sys.exit(pytest.main(sys.argv[1:]))
"""


@pytest.mark.skipif(sys.platform != "linux", reason="takes the fonts away through fontconfig")
def test_the_labels_and_buttons_have_room_where_qt_finds_no_font(tmp_path):
    """The Windows job, on Linux. Off-screen Qt finds no font there and draws boxes, in
    a stand-in font that is wide and, unlike the usual Linux font, has leading."""
    (tmp_path / "fonts").mkdir()
    config = tmp_path / "fonts.conf"
    config.write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
        f"<dir>{tmp_path}/fonts</dir><cachedir>{tmp_path}/cache</cachedir></fontconfig>"
    )
    chosen = (
        test_no_read_button_is_cut_at_the_minimum_size,
        test_an_elided_label_is_high_enough_for_every_row_of_its_text,
        test_the_detail_is_whole_where_there_is_room_and_elided_at_the_minimum_size,
        test_the_summary_is_at_most_three_lines_and_ends_in_an_ellipsis,
    )
    names = " or ".join(test.__name__ for test in chosen)
    options = ["-q", "-m", "gui", "-p", "no:cacheprovider", f"--basetemp={tmp_path}/run"]
    # The stand-in font is as wide as OPTAR_TEST_FONT_SCALE makes the usual one.
    env = {k: v for k, v in os.environ.items() if k != "OPTAR_TEST_FONT_SCALE"}
    run = subprocess.run(
        [sys.executable, "-c", WITHOUT_FONTS, *options, "-k", f"own and ({names})", __file__],
        env={**env, "FONTCONFIG_FILE": str(config), "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert run.returncode == 0, run.stdout[-5000:] + run.stderr[-2000:]
    assert "5 passed" in run.stdout, run.stdout[-500:]


@quiet
def test_no_elided_label_of_the_window_is_lower_than_what_it_draws(
    qtbot, qapp, make_window, tmp_path
):
    source = tmp_path / LONG
    source.write_bytes(bytes(1000))
    font = QFont(qapp.font())
    cut = {}

    def check(label, scale, code, name):
        assert label.isVisible() and label.text(), (scale, code, name)
        if label.height() < drawn_height(label):
            found = cut.setdefault((scale, name), {})
            found[code] = (label.height(), drawn_height(label))

    for scale in ROUNDING_SCALES:
        qapp.setFont(scaled(font, scale))
        for code in i18n.ORDER:
            window = make_window(Stepper(), language=code)
            tab = window.read_tab
            for detail in ("two lines", "fullest"):
                show_in_read_tab(tab, summary=WORDY_PATH, detail=details()[detail])
                for size in ("default", "minimum"):
                    resized(qtbot, window, DEFAULT_SIZE if size == "default" else None)
                    check(tab.detail, scale, code, f"detail, {detail}, {size}")
                    check(tab.summary, scale, code, f"summary, {size}")
            window.tabs.setCurrentIndex(1)
            tab = window.write_tab
            tab.set_file(str(source))
            qtbot.waitUntil(lambda tab=tab: tab.prepared, timeout=TIMEOUT)
            tab.name_edit.setText("\u0430\u0431\u4e00.tar")
            tab._show_status(text.Words(text.created_message, f"/home/u/{LONG}.pdf", 1))
            at_its_minimum_size(qtbot, window)
            check(tab.status, scale, code, "status")
            check(tab.warning, scale, code, "warning")
            window.close()
    assert not cut, "\n".join(f"{where}: {codes}" for where, codes in cut.items())


def whole_if_there_is_room(tab):
    """Whether the detail is shown whole, or would not fit whole even with the preview
    at its least height (Russian in the wide font, at the default size)."""
    if not tab.detail.shown_text().endswith("…"):
        return True
    room = tab.detail.height() + tab.preview.height() - tab.preview.minimumSizeHint().height()
    return QLabel.heightForWidth(tab.detail, tab.detail.width()) > room


@quiet
def test_the_detail_is_whole_where_there_is_room_and_elided_at_the_minimum_size(
    qtbot, make_window
):
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code)
        tab = window.read_tab
        label = tab.detail
        show_in_read_tab(tab, detail=details()["fullest"])
        qtbot.wait(50)
        assert (window.width(), window.height()) == DEFAULT_SIZE
        assert whole_if_there_is_room(tab), code
        least = window.minimumSizeHint()
        # What the present size shows does not keep the window from being made small.
        show_in_read_tab(tab, detail=3 * details()["unbreakable"])
        at_its_minimum_size(qtbot, window)
        assert window.minimumSizeHint() == least, (code, window.minimumSizeHint(), least)
        lines = label.shown_text().split("\n")
        assert label.isVisible() and lines[-1].endswith("…"), (code, lines)
        assert drawn_height(label) <= label.height(), code
        assert label.toolTip() == plain_tooltip(label.text())
        window.resize(*DEFAULT_SIZE)  # and it is whole again
        show_in_read_tab(tab, detail=details()["fullest"])
        qtbot.wait(50)
        assert whole_if_there_is_room(tab), code


@quiet
def test_the_minimum_height_follows_the_caution_through_a_language_switch(qtbot, make_window):
    window = make_window(Stepper(), language="en")
    tab = window.read_tab
    show_in_read_tab(tab)
    qtbot.wait(50)
    without = tab.minimumSizeHint().height()
    for code in i18n.ORDER:
        choose(window, code)
        show_in_read_tab(tab, caution=True)
        at_its_minimum_size(qtbot, window)
        assert tab.caution.height() >= tab.caution.heightForWidth(tab.caution.width()), code
        assert tab.minimumSizeHint().height() > without
    show_in_read_tab(tab)
    choose(window, "en")
    qtbot.wait(50)
    assert tab.minimumSizeHint().height() == without


@quiet
def test_the_summary_is_at_most_three_lines_and_ends_in_an_ellipsis(qtbot, make_window):
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code)
        tab = window.read_tab
        label = tab.summary
        at_its_minimum_size(qtbot, window)
        margins = label.contentsMargins()
        for name in (30 * "my old papers " + ".tar", 6 * UNBREAKABLE):
            tab.controller.note = text.Words(text.saved_message, f"/home/u/{name}", 250_000)
            tab.refresh()
            qtbot.wait(50)
            lines = label.shown_text().split("\n")
            assert label.isVisible(), code
            most = lines_height(label, 3) + margins.top() + margins.bottom()
            assert label.height() <= most, (code, label.height(), most)
            assert len(lines) == 3 and lines[-1].endswith("…"), (code, lines)
            width = label.contentsRect().width()
            assert all(label.fontMetrics().horizontalAdvance(x) <= width for x in lines), code
            assert name in label.text()  # whole for a screen reader, and in the tooltip
            assert label.toolTip() == label.text()
        # A short text is shown whole and takes no more room than it needs.
        tab.controller.note = ""
        tab.refresh()
        window.resize(*DEFAULT_SIZE)
        qtbot.wait(50)
        assert label.shown_text() == label.text()
        assert label.height() <= max(lines_height(label, 1), tab.save_button.height())


@quiet
def test_no_write_button_is_squeezed_at_the_minimum_size(qtbot, make_window, tmp_path):
    """With nothing chosen, and with a file chosen and its PDF created (more lines)."""
    source = tmp_path / LONG
    source.write_bytes(bytes(1000))
    squeezed = []
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code, tab=1)
        tab = window.write_tab
        buttons = [*tab.findChildren(QPushButton), *tab.findChildren(QRadioButton)]
        assert len(buttons) == 4
        for chosen in (False, True):
            if chosen:
                tab.set_file(str(source))
                qtbot.waitUntil(lambda tab=tab: tab.prepared, timeout=TIMEOUT)
                tab._show_status(text.Words(text.created_message, f"/home/u/{LONG}.pdf", 1))
            at_its_minimum_size(qtbot, window)
            squeezed += [
                (code, chosen, button.objectName(), button.height(), button.minimumSizeHint())
                for button in buttons
                if button.height() < button.minimumSizeHint().height()
            ]
    assert not squeezed


# A status worded from untrusted text of any length: many words, and one word.
LONG_STATUSES = (60 * "my old <b>papers</b> ", 10 * UNBREAKABLE)
# A name of 500 different characters the printed label has no glyph for: the warning
# under the form lists each of them.
UNPRINTABLE = "".join(chr(0x4E00 + i) for i in range(500))


def assert_three_lines(label, code):
    """``label`` shows exactly three lines, elided, with its whole text in the tooltip."""
    assert label.isVisible(), code
    lines = label.shown_text().split("\n")
    assert len(lines) == 3 and lines[-1].endswith("…"), (code, lines)
    margins = label.contentsMargins()
    most = lines_height(label, 3) + margins.top() + margins.bottom()
    assert label.height() <= most, (code, label.height(), most)
    assert label.textFormat() == Qt.TextFormat.PlainText
    assert label.toolTip() == plain_tooltip(label.text()), code


@quiet
def test_the_write_tabs_status_is_at_most_three_lines_and_ends_in_an_ellipsis(
    qtbot, make_window
):
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code, tab=1)
        tab = window.write_tab
        for status in LONG_STATUSES:
            tab._show_status(text.Words(text.create_failed, status))
            at_its_minimum_size(qtbot, window)
            assert status in tab.status.text()
            assert_three_lines(tab.status, code)


@quiet
def test_the_write_tabs_name_warning_is_at_most_three_lines(qtbot, make_window, tmp_path):
    source = tmp_path / LONG
    source.write_bytes(bytes(1000))
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code, tab=1)
        tab = window.write_tab
        tab.set_file(str(source))
        qtbot.waitUntil(lambda tab=tab: tab.prepared, timeout=TIMEOUT)
        tab.name_edit.setText(UNPRINTABLE)
        at_its_minimum_size(qtbot, window)
        assert_three_lines(tab.warning, code)
        assert window.minimumSizeHint().height() <= SMALL_SCREEN[1], code


@quiet
def test_a_long_status_does_not_raise_the_windows_minimum_beyond_three_lines(
    qtbot, make_window
):
    for code in i18n.ORDER:
        window = make_window(Stepper(), language=code, tab=1)
        tab = window.write_tab
        before = window.minimumSizeHint().width()
        tab._show_status("one\ntwo\nthree")
        at_its_minimum_size(qtbot, window)
        three = window.minimumSizeHint()
        for status in LONG_STATUSES:
            tab._show_status(text.Words(text.create_failed, status))
            at_its_minimum_size(qtbot, window)
            hint = window.minimumSizeHint()
            assert hint == three and hint.width() == before, (code, hint, three, before)
            assert hint.width() <= DEFAULT_SIZE[0] and hint.height() <= DEFAULT_SIZE[1], code
            assert hint.width() <= SMALL_SCREEN[0] and hint.height() <= SMALL_SCREEN[1], code


@quiet
def test_the_list_has_its_share_when_the_read_tab_is_not_shown_first(qtbot, make_window):
    window = make_window(Stepper(), language="ru", tab=1)
    window.tabs.setCurrentIndex(0)
    qtbot.waitUntil(lambda: window.read_tab._shared, timeout=TIMEOUT)
    first, second = window.read_tab.splitter.sizes()
    share, ok = list_share_ok(window.read_tab)
    assert ok, share
    assert window.read_tab.page_list.viewport().width() >= 0.9 * first
    # And once the user has moved the splitter, switching tabs does not undo it.
    step = (first + second) // 10
    window.read_tab.splitter.setSizes([first + step, second - step])
    moved = window.read_tab.splitter.sizes()
    assert moved[0] > first
    window.tabs.setCurrentIndex(1)
    window.tabs.setCurrentIndex(0)
    assert window.read_tab.splitter.sizes() == moved


@quiet
def test_the_window_still_fits_a_small_screen(make_window):
    window = make_window(Stepper())
    hint = window.minimumSizeHint()
    assert hint.width() <= SMALL_SCREEN[0] and hint.height() <= SMALL_SCREEN[1]
    assert (window.width(), window.height()) == DEFAULT_SIZE


@quiet
def test_a_long_row_is_elided_and_not_scrolled(qtbot, make_window, tmp_path):
    bad = tmp_path / LONG
    bad.write_bytes(b"not an image")
    stepper = Stepper()
    window = make_window(stepper)
    tab = window.read_tab
    tab.controller.add_paths([f"/scans/{LONG}"])  # being read, in the stepper's hands
    view = tab.page_list
    assert any(LONG in r for r in tab.rows())
    assert view.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert not view.horizontalScrollBar().isVisible()
    assert view.horizontalScrollBar().maximum() == 0
    stepper.advance(LONG)
    tab.controller.remove(next(s.id for s in tab.controller.document.scans()))
    # An unreadable scan, a plain row.
    tab.controller._process = process_scan
    tab.controller.add_paths([str(bad)])
    qtbot.waitUntil(lambda: text.NOT_READABLE in tab.rows(), timeout=TIMEOUT)
    assert any(LONG in r for r in tab.rows())
    assert not view.horizontalScrollBar().isVisible()
    assert view.horizontalScrollBar().maximum() == 0
    assert view.textElideMode() == Qt.TextElideMode.ElideMiddle
    # The 63-character row really is too long for the list, and elision shortens it to fit.
    row = next(r for r in tab.rows() if LONG in r)
    metrics = view.fontMetrics()
    assert metrics.horizontalAdvance(row) > view.viewport().width()
    shown = metrics.elidedText(row, view.textElideMode(), view.viewport().width() - 8)
    assert shown != row and "\u2026" in shown
    assert metrics.horizontalAdvance(shown) <= view.viewport().width()


@quiet
def test_the_name_of_a_scan_being_read_is_elided_in_the_middle_to_fit(make_window):
    stepper = Stepper()
    window = make_window(stepper)
    tab = window.read_tab
    tab.controller.add_paths([f"/scans/{LONG}"])
    view = tab.page_list
    row = tab.rows().index(f"{LONG} · Waiting")
    index = view.model().index(row)
    area = view.visualRect(index).adjusted(2, 0, -2, 0)
    metrics = view.fontMetrics()
    name_rect, bar_rect, step_rect = view.itemDelegate().layout(area, metrics, LONG, 0)
    assert name_rect.width() < metrics.horizontalAdvance(LONG)  # so it is elided, in the middle
    assert metrics.elidedText(LONG, Qt.TextElideMode.ElideMiddle, name_rect.width()) != LONG
    assert name_rect.right() < bar_rect.left() and bar_rect.right() <= area.right()
    assert step_rect.top() > name_rect.bottom() and step_rect.width() == area.width()
    stepper.advance(LONG)
    tab.controller.remove(next(s.id for s in tab.controller.document.scans()))


@quiet
def test_every_row_gets_the_full_width_of_the_viewport(make_window):
    stepper = Stepper()
    window = make_window(stepper)
    tab = window.read_tab
    tab.controller.add_paths(["/scans/page.png"])
    view = tab.page_list
    for row in range(view.model().rowCount()):
        rect = view.visualRect(view.model().index(row))
        assert rect.width() == view.viewport().width(), (row, rect)
    stepper.advance("page.png")
    tab.controller.remove(next(s.id for s in tab.controller.document.scans()))


@quiet
def test_each_row_has_its_full_text_as_a_tooltip(qtbot, make_window, tmp_path):
    bad = tmp_path / "notes.png"
    bad.write_bytes(b"not an image")
    window = make_window(process_scan)
    tab = window.read_tab
    tab.controller.add_paths([str(bad)])
    qtbot.waitUntil(lambda: text.NOT_READABLE in tab.rows(), timeout=TIMEOUT)
    assert tab.rows() == [text.NOT_READABLE, tab.rows()[1]]
    assert tooltips(tab) == tab.rows()  # the heading and the unreadable scan


@quiet
def test_the_tooltip_of_a_scan_being_read_is_its_row_and_markup_is_shown_literally(
    qtbot, make_window
):
    stepper = Stepper()
    window = make_window(stepper)
    tab = window.read_tab
    name = "<b>x<i>&amp;.png"
    tab.controller.add_paths([f"/scans/{name}"])
    row = f"{name} · Waiting"
    assert row in tab.rows()
    assert tooltips(tab) != tab.rows()  # escaped for display, so not the raw text
    tip = tooltips(tab)[tab.rows().index(row)]
    assert GuiQt.mightBeRichText(tip)  # declared rich, and the markup in it is escaped
    for raw in (name, "<b>x</b> & y\nsecond  line"):  # shown literally, newline and spaces kept
        document = QTextDocument()
        document.setHtml(plain_tooltip(raw))
        assert document.toPlainText() == raw
    assert "<b>" not in tip and "&lt;b&gt;x&lt;i&gt;&amp;amp;.png" in tip
    # Plain rows are the row itself and are shown as plain text.
    heading = tooltips(tab)[tab.rows().index(text.BEING_READ_SECTION)]
    assert heading == text.BEING_READ_SECTION and not GuiQt.mightBeRichText(heading)
    stepper.advance(name)
    tab.controller.remove(next(s.id for s in tab.controller.document.scans()))


def step_room(tab, row, step):
    """The rectangle the delegate gives ``step`` in ``row``, the rectangle of the row
    in the list, and the rectangle ``step`` needs wrapped at the step's width."""
    view = tab.page_list
    index = view.model().index(row)
    opt = QStyleOptionViewItem()
    opt.widget = view
    opt.font = view.font()
    opt.rect = view.visualRect(index)
    opt.state = QStyle.StateFlag.State_Enabled
    area = view.style().subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, view)
    area = area.adjusted(2, 0, -2, 0)
    metrics = QFontMetrics(view.font())
    _name, _bar, step_rect = view.itemDelegate().layout(area, metrics, "scan.png", 0, step)
    flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
    need = metrics.boundingRect(QRect(0, 0, step_rect.width(), 0), flags, step)
    return QRect(step_rect), QRect(opt.rect), QRect(need)


def longest_progress():
    """The progress whose step text is the longest in the current language."""
    names = ("open", "find", "identify", "read", "slow-sample", "other")
    choices = [None, Progress("slow-fit", 3, 5, 0.5), *(Progress(n, 0, 1, 0.0) for n in names)]
    return max(choices, key=lambda progress: len(text.step_text(progress)))


class ShowsOneStep:
    """A ``process`` that reports ``progress`` and then waits until ``release`` is set."""

    def __init__(self, progress):
        self.progress = progress
        self.release = threading.Event()

    def __call__(self, path, cancelled=lambda: False, on_progress=None):
        if self.progress is not None:
            on_progress(self.progress)
        while not self.release.wait(0.01):
            if cancelled():
                raise Cancelled()
        return ScanWork(None, "no page found", None, 0, None, (10, 10))


@quiet
def test_the_step_of_a_scan_being_read_is_not_elided_at_the_default_size(qtbot, make_window):
    """In every language a scan being read shows its longest step whole, measured in
    the font in use: on one line when it fits, wrapped onto more when it does not."""
    for code in i18n.ORDER:
        _check_the_longest_step(qtbot, make_window(Stepper(), language=code), code)


def _check_the_longest_step(qtbot, window, code):
    tab = window.read_tab
    progress = longest_progress()
    step = text.step_text(progress)
    assert len(step) > 20
    shows = ShowsOneStep(progress)
    tab.controller._process = shows
    tab.controller.add_paths(["/scans/page.png"])
    qtbot.waitUntil(lambda: any(r.endswith(step) for r in tab.rows()), timeout=TIMEOUT)
    qtbot.wait(10)  # the list lays the row out again for its new step
    row = next(i for i, r in enumerate(tab.rows()) if r.endswith(step))
    step_rect, row_rect, need = step_room(tab, row, step)
    assert need.width() <= step_rect.width(), (code, step, need, step_rect)
    assert need.height() <= step_rect.height(), (code, step, need, step_rect)
    assert row_rect.contains(step_rect), (code, step, row_rect, step_rect)
    shows.release.set()
    qtbot.waitUntil(lambda: not tab.controller.document.being_read(), timeout=TIMEOUT)


@quiet
def test_the_row_of_a_scan_being_read_is_two_lines_high(make_window):
    stepper = Stepper()
    window = make_window(stepper)
    tab = window.read_tab
    tab.controller.add_paths(["/scans/page.png"])
    view = tab.page_list
    model = view.model()
    row = tab.rows().index("page.png · Waiting")
    delegate = view.itemDelegate()
    option = QStyleOptionViewItem()
    option.font = view.font()
    heading = delegate.sizeHint(option, model.index(tab.rows().index(text.BEING_READ_SECTION)))
    being = delegate.sizeHint(option, model.index(row))
    assert being.height() >= 2 * QFontMetrics(view.font()).height()
    assert heading.height() < being.height()
    assert delegate.sizeHint(option, QModelIndex()).width() == 0
    stepper.advance("page.png")
    tab.controller.remove(next(s.id for s in tab.controller.document.scans()))


@quiet
def test_tooltips_are_worded_again_when_the_language_changes(qtbot, make_window, stub):
    stepper = Stepper()
    window = make_window(stepper)
    tab = window.read_tab
    tab.controller.add_paths(["/scans/page.png"])
    before = tooltips(tab)
    assert before == tab.rows() and MARK not in "".join(before)
    stepper.advance("page.png")
    qtbot.waitUntil(lambda: "page.png · Opening the file" in tab.rows(), timeout=TIMEOUT)
    choose(window, stub)
    after = tooltips(tab)
    assert after == tab.rows()
    assert all(MARK in tip for tip in after)
    assert any(tip.startswith("page.png · " + MARK) for tip in after)
    choose(window, None)
    assert tooltips(tab) == tab.rows() and MARK not in "".join(tooltips(tab))
    tab.controller.remove(next(s.id for s in tab.controller.document.scans()))


@quiet
def test_a_step_wraps_and_its_row_grows_when_the_list_is_made_narrow(qtbot, make_window):
    window = make_window(Stepper())
    tab = window.read_tab
    progress = longest_progress()
    step = text.step_text(progress)
    total = sum(tab.splitter.sizes())
    shows = ShowsOneStep(progress)
    tab.controller._process = shows
    tab.controller.add_paths(["/scans/page.png"])
    qtbot.waitUntil(lambda: any(r.endswith(step) for r in tab.rows()), timeout=TIMEOUT)
    row = next(i for i, r in enumerate(tab.rows()) if r.endswith(step))
    # The step's width in the narrowest list and in a list of 70% of the splitter, and a
    # list font in which the step is halfway between: one line wide, more narrow.
    tab.splitter.setSizes([1, total - 1])
    qtbot.wait(20)
    narrow_width = step_room(tab, row, step)[0].width()
    tab.splitter.setSizes([total * 7 // 10, total - total * 7 // 10])
    qtbot.wait(20)
    wide_width = step_room(tab, row, step)[0].width()
    assert narrow_width < wide_width
    big = QFont(tab.page_list.font())
    advance = QFontMetrics(big).horizontalAdvance(step)
    big.setPointSizeF(big.pointSizeF() * (narrow_width + wide_width) / 2 / advance)
    tab.page_list.setFont(big)
    qtbot.wait(20)
    wide = step_room(tab, row, step)
    line = QFontMetrics(big).height()
    assert wide[2].height() < 1.5 * line  # one line
    before = wide[1].height()
    tab.splitter.setSizes([1, total - 1])  # as narrow as the list may be
    qtbot.wait(20)
    step_rect, row_rect, need = step_room(tab, row, step)
    assert need.height() >= 1.5 * line  # it did wrap
    assert need.width() <= step_rect.width() and need.height() <= step_rect.height()
    assert row_rect.contains(step_rect) and row_rect.height() > before
    shows.release.set()
    qtbot.waitUntil(lambda: not tab.controller.document.being_read(), timeout=TIMEOUT)
