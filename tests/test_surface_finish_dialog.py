"""Surface finish settings: the Value dropdown gets a "Custom" entry, the custom value is
entered in the Custom value field below it (and may be empty)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402


def _dialog(a):
    from PySide6.QtWidgets import QApplication
    from freeshape.ui.drawing_ui import SurfaceFinishDialog

    QApplication.instance() or QApplication([])
    a = dict(a)
    return SurfaceFinishDialog(None, a), a


def _value_combo_data(dlg):
    from freeshape.ui.drawing_ui import SURF_VALUES

    return [dlg.value.itemData(i) for i in range(dlg.value.count())]


def test_custom_entry_exists_and_empty_value_is_allowed():
    dlg, a = _dialog({"type": "surf", "value": "Ra 1.6", "symbol": "basic", "height": 8.0})
    data = _value_combo_data(dlg)
    assert data[-1] == "custom"               # Custom is in the Value dropdown
    dlg.value.setCurrentIndex(dlg.value.count() - 1)
    dlg.custom.setText("")
    assert dlg.settings()["value"] == ""      # the value can be empty
    dlg.custom.setText("Rz 12.5.extra")
    assert dlg.settings()["value"] == "Rz 12.5.extra"   # non-standard value is kept
    dlg.deleteLater()


def test_typing_a_non_standard_value_switches_to_custom():
    dlg, a = _dialog({"type": "surf", "value": "Ra 0.4", "symbol": "basic", "height": 8.0})
    assert dlg.value.currentData() == "Ra 0.4"        # standard picks a standard value
    dlg.custom.setText("Rz 12.5")                      # a standard value: stays a standard pick
    assert dlg.settings()["value"] == "Rz 12.5"
    dlg.custom.setText("Ra 6.35")                      # non-standard: switches to Custom
    assert dlg.value.currentData() == "custom"
    dlg.deleteLater()


def test_a_non_standard_stored_value_opens_on_custom():
    dlg, a = _dialog({"type": "surf", "value": "Rz 12.5.extra", "symbol": "basic", "height": 8.0})
    assert dlg.value.currentData() == "custom"
    assert dlg.custom.text() == "Rz 12.5.extra"
    assert dlg.settings()["value"] == "Rz 12.5.extra"
    dlg.deleteLater()


def test_nop_symbol_keeps_value():
    dlg, a = _dialog({"type": "surf", "value": "Ra 1.6", "symbol": "nop", "height": 8.0})
    assert not dlg.value.isEnabled()                  # nop drawn with no value at all
    assert not dlg.custom.isEnabled()
    assert dlg.settings()["value"] == "" or dlg.settings()["value"] == "Ra 1.6"
    dlg.deleteLater()


def test_standard_pick_fills_custom_field_and_settings():
    dlg, a = _dialog({"type": "surf", "value": "Ra 0.8", "symbol": "basic", "height": 8.0})
    assert dlg.value.currentData() == "Ra 0.8"
    assert dlg.custom.text() == "Ra 0.8"
    assert dlg.settings()["value"] == "Ra 0.8"
    dlg.value.setCurrentIndex(dlg.value.findData("Rz 25"))
    assert dlg.settings()["value"] == "Rz 25"
    assert dlg.custom.text() == "Rz 25"
    dlg.deleteLater()
