import sys
from types import SimpleNamespace
from unittest.mock import Mock

import trelby.config as config
import trelby.screenplay as screenplay
import trelby.util as util
import wx as real_wx


class KeyEvent:
    def __init__(self, key_code, unicode_key):
        self.key_code = key_code
        self.unicode_key = unicode_key
        self.skipped = False

    def GetKeyCode(self):
        return self.key_code

    def GetUnicodeKey(self):
        return self.unicode_key

    def ControlDown(self):
        return False

    def AltDown(self):
        return False

    def ShiftDown(self):
        return False

    def Skip(self):
        self.skipped = True


class WheelEvent:
    def __init__(self, rotation, control=True, delta=120):
        self.rotation = rotation
        self.control = control
        self.delta = delta

    def ControlDown(self):
        return self.control

    def GetWheelRotation(self):
        return self.rotation

    def GetWheelDelta(self):
        return self.delta


def test_non_unicode_cursor_key_uses_wx_key_code_for_command_lookup(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    left_key = next(key for key, name in util.Key.keyMap.items() if name == "Left")
    event = KeyEvent(left_key, 0)
    move_left = Mock()

    class Control:
        gd = SimpleNamespace(
            mainFrame=SimpleNamespace(
                kbdCommands={
                    util.Key(left_key).toInt(): SimpleNamespace(
                        scrollDirection=config.SCROLL_CENTER,
                        isMenu=False,
                        name="MoveLeft",
                    )
                }
            ),
            cfgGl=SimpleNamespace(paginateInterval=0),
        )
        sp = SimpleNamespace(cmdPost=Mock(), line=0)
        updateScreen = Mock()
        makeLineVisible = Mock()
        cmdMoveLeft = move_left

    ctrl = Control()
    trelbyctrl.MyCtrl.OnKeyChar(ctrl, event)

    move_left.assert_called_once()
    assert not event.skipped


def test_space_is_inserted_when_wx_does_not_supply_unicode_key(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    monkeypatch.setattr(trelbyctrl.opts, "isTest", False, raising=False)
    event = KeyEvent(real_wx.WXK_SPACE, 0)

    class Control:
        gd = SimpleNamespace(
            mainFrame=SimpleNamespace(kbdCommands={}),
            cfgGl=SimpleNamespace(paginateInterval=0),
        )
        sp = SimpleNamespace(
            mark=None,
            addCharCmd=Mock(),
            cmdPost=Mock(),
            line=0,
        )
        updateScreen = Mock()
        makeLineVisible = Mock()

    ctrl = Control()
    trelbyctrl.MyCtrl.OnKeyChar(ctrl, event)

    cmd_state = ctrl.sp.addCharCmd.call_args.args[0]
    assert cmd_state.char == " "
    assert not event.skipped


def test_control_mouse_wheel_changes_zoom_in_ten_percent_steps(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    ctrl = SimpleNamespace(
        zoomPercent=100,
        zoomWheelRemainder=0,
        updateScreen=Mock(),
    )

    trelbyctrl.MyCtrl.OnMouseWheel(ctrl, WheelEvent(60))
    assert ctrl.zoomPercent == 100
    assert not ctrl.updateScreen.called

    trelbyctrl.MyCtrl.OnMouseWheel(ctrl, WheelEvent(60))
    assert ctrl.zoomPercent == 110
    ctrl.updateScreen.assert_called_once_with()


def test_control_mouse_wheel_zoom_is_clamped(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    ctrl = SimpleNamespace(
        zoomPercent=200,
        zoomWheelRemainder=0,
        updateScreen=Mock(),
    )

    trelbyctrl.MyCtrl.OnMouseWheel(ctrl, WheelEvent(120))

    assert ctrl.zoomPercent == 200
    assert not ctrl.updateScreen.called


def test_mouse_wheel_without_control_keeps_scrolling(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    ctrl = SimpleNamespace(
        zoomWheelRemainder=0,
        gd=SimpleNamespace(cfgGl=SimpleNamespace(mouseWheelLines=4)),
        sp=SimpleNamespace(getTopLine=Mock(return_value=7), setTopLine=Mock()),
        updateScreen=Mock(),
    )

    trelbyctrl.MyCtrl.OnMouseWheel(ctrl, WheelEvent(120, control=False))

    ctrl.sp.setTopLine.assert_called_once_with(3)
    ctrl.updateScreen.assert_called_once_with()


def test_logical_client_size_preserves_wx_size_attributes(monkeypatch):
    monkeypatch.setitem(sys.modules, "wx", real_wx)
    import trelby.trelbyctrl as trelbyctrl

    ctrl = SimpleNamespace(
        zoomPercent=200,
        GetClientSize=Mock(return_value=real_wx.Size(800, 600)),
    )

    size = trelbyctrl.MyCtrl.getLogicalClientSize(ctrl)

    assert size.width == 400
    assert size.height == 300
