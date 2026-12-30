import os
import subprocess
import sys

import pytest


def _run_wx_smoke():
    sys.path.insert(
        0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )
    import wx

    import trelby.translations as translations
    from trelby.toolpanels.scene_data import SceneSnapshot
    from trelby.toolpanels.scene_navigator import SceneNavigatorPanel

    translations.trelby_translations_load()
    app = wx.App(False)
    frame = wx.Frame(None, size=(640, 480))

    try:
        root_sizer = wx.BoxSizer(wx.VERTICAL)
        header = wx.Panel(frame, size=(-1, 24))
        host = wx.Panel(frame)
        host_sizer = wx.BoxSizer(wx.HORIZONTAL)
        host.SetSizer(host_sizer)
        navigator = SceneNavigatorPanel(
            host, on_scene_selected=lambda scene: None
        )
        host_sizer.Add(navigator, 1, wx.EXPAND)
        editor = wx.Panel(frame)

        root_sizer.Add(header, 0, wx.EXPAND)
        root_sizer.Add(host, 0, wx.EXPAND)
        root_sizer.Add(editor, 1, wx.EXPAND)
        frame.SetSizer(root_sizer)

        scenes = tuple(
            SceneSnapshot(
                index + 1,
                index,
                "INT. LONG LOCATION NAME {}".format(index),
            )
            for index in range(20)
        )
        navigator.on_script_updated(scenes)
        frame.Show()
        frame.Layout()
        app.ProcessPendingEvents()

        for query, width in (("", 640), ("no matching scene", 900), ("1.", 480)):
            frame.SetSize((width, 480))
            navigator.filter_ctrl.ChangeValue(query)
            navigator._render_scenes()
            frame.Layout()
            app.ProcessPendingEvents()

            assert navigator.GetSize().height >= navigator._required_height
            assert (
                navigator.scene_scroll.GetSize().height
                >= navigator._scene_scroll_min_height
            )
            assert (
                navigator.scene_scroll.GetClientSize().height
                >= navigator.scene_sizer.CalcMin().height
            )
            assert (
                editor.GetPosition().y
                >= host.GetPosition().y + host.GetSize().height
            )
            if not query:
                assert navigator.scene_scroll.GetScrollRange(wx.HORIZONTAL) > 0
    finally:
        frame.Destroy()
        app.Destroy()


def test_scene_navigator_reserves_control_and_scrollbar_height():
    if sys.platform != "win32" and not os.environ.get("DISPLAY"):
        pytest.skip("A graphical display is required for wx layout tests.")

    result = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--wx-smoke"],
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "{}\n{}".format(
        result.stdout, result.stderr
    )


if __name__ == "__main__" and sys.argv[1:] == ["--wx-smoke"]:
    _run_wx_smoke()
