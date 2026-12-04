"""Spin boxes, drop-downs and date fields show arrows under the stylesheet.

Field test (v2.5.1): styling the drop-down sub-control without an arrow image
left blank or broken corners on every number box and drop-down.
"""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_both_themes_reference_existing_arrow_images():
    from ui.theme.theme_manager import ThemeManager
    for mode in ("light", "dark"):
        qss = ThemeManager.build_qss(mode, 1.0)
        for control in ("QComboBox::down-arrow", "QSpinBox::up-arrow", "QSpinBox::down-arrow",
                        "QDoubleSpinBox::up-arrow", "QDateEdit::down-arrow"):
            assert control in qss
        urls = set(re.findall(r'url\("([^"]+)"\)', qss))
        assert {os.path.basename(url) for url in urls} == {f"chevron-down-{mode}.svg", f"chevron-up-{mode}.svg"}
        for url in urls:
            assert os.path.isfile(url) and "\\" not in url
    ThemeManager.build_qss("light", 1.0)  # leave the light palette active for later tests


def test_release_build_bundles_arrow_images():
    spec = (ROOT / "pharma_khaato.spec").read_text(encoding="utf-8")
    assert "('ui/theme/icons/*.svg', 'ui/theme/icons')" in spec


def test_sidebar_scrollbar_uses_sidebar_colours():
    """Field test (v2.5.1): at 125% text the navigation scrolled and showed a
    pale page-coloured scrollbar strip down the dark sidebar."""
    from ui.theme.theme_manager import ThemeManager
    for mode in ("light", "dark"):
        qss = ThemeManager.build_qss(mode, 1.25)
        assert "QScrollArea#sidebarScroll QScrollBar:vertical" in qss
        rule = qss.split("QScrollArea#sidebarScroll QScrollBar:vertical", 1)[1].split("}", 1)[0]
        assert ("#152843" if mode == "light" else "#0E1A2C") in rule
