import sys
from types import SimpleNamespace
from unittest.mock import Mock

import tests.u
import trelby.util as util
import wx as real_wx


def test_get_text_extent_from_dc_corrects_fixed_width_rounding():
    dc = Mock()
    dc.GetTextExtent.side_effect = [(9, 13), (17, 13)]
    font = object()

    extent = util.getTextExtentFromDC(dc, font, "O")

    dc.SetFont.assert_called_once_with(font)
    assert extent == (8, 13)


def test_control_refresh_uses_its_client_dc_for_font_metrics(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    dc = Mock()
    dc.GetTextExtent.side_effect = [
        (9, 13),
        (17, 13),
    ] * 4
    monkeypatch.setattr(
        trelbyctrl,
        "wx",
        SimpleNamespace(ClientDC=Mock(return_value=dc)),
    )
    fonts = [SimpleNamespace(font=object(), fx=1, fy=1) for _ in range(4)]
    ctrl = SimpleNamespace(gd=SimpleNamespace(cfgGui=SimpleNamespace(fonts=fonts)))

    trelbyctrl.MyCtrl._refreshScreenFontMetrics(ctrl)

    assert [(fi.fx, fi.fy) for fi in fonts] == [(8, 13)] * 4
