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
    from trelby.toolpanels.beat_board import BeatBoardPanel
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
        editor = wx.TextCtrl(frame, value="Editor focus target")

        root_sizer.Add(header, 0, wx.EXPAND)
        bottom_gap = frame.FromDIP(4)
        root_sizer.Add(host, 0, wx.EXPAND | wx.BOTTOM, bottom_gap)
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

        original_buttons = dict(navigator.buttons)
        navigator.on_active_scene_changed(scenes[1].line)
        assert all(
            navigator.buttons[number] is button
            for number, button in original_buttons.items()
        )
        assert not navigator.buttons[1].GetValue()
        assert navigator.buttons[2].GetValue()

        shifted_scenes = tuple(
            SceneSnapshot(scene.number, scene.line + 1, scene.slugline)
            for scene in scenes
        )
        navigator.active_line = shifted_scenes[1].line
        navigator.on_script_updated(shifted_scenes)
        assert navigator.scene_lines == tuple(
            scene.line for scene in shifted_scenes
        )
        assert all(
            navigator.buttons[number] is button
            for number, button in original_buttons.items()
        )

        renamed_scenes = (
            SceneSnapshot(
                shifted_scenes[0].number,
                shifted_scenes[0].line,
                shifted_scenes[0].slugline + " RENAMED",
            ),
        ) + shifted_scenes[1:]
        navigator.on_script_updated(renamed_scenes)
        assert all(
            navigator.buttons[number] is not button
            for number, button in original_buttons.items()
        )

        editor.SetFocus()
        app.ProcessPendingEvents()
        assert wx.Window.FindFocus() is editor

        scroll = navigator.scene_scroll
        pixels_per_unit = scroll.GetScrollPixelsPerUnit()[0]
        max_x = max(
            0, scroll.GetVirtualSize().width - scroll.GetClientSize().width
        )
        max_units = (max_x + pixels_per_unit - 1) // pixels_per_unit
        navigator._scroll_to_pixel(max_x)
        app.ProcessPendingEvents()
        assert scroll.GetViewStart()[0] == max_units

        navigator._apply_wheel_scroll(120, 120, 3, False)
        app.ProcessPendingEvents()
        assert scroll.GetViewStart()[0] < max_units
        navigator._apply_wheel_scroll(-120, 120, 3, False)
        app.ProcessPendingEvents()
        assert scroll.GetViewStart()[0] == max_units

        navigator._scroll_to_pixel(0)
        navigator._apply_wheel_scroll(120, 120, 3, True)
        app.ProcessPendingEvents()
        assert scroll.GetViewStart()[0] > 0
        navigator._apply_wheel_scroll(-120, 120, 3, True)
        app.ProcessPendingEvents()
        assert scroll.GetViewStart()[0] == 0

        navigator._scroll_to_pixel(0)
        for _ in range(4):
            navigator._apply_wheel_scroll(-30, 120, 3, False)
            app.ProcessPendingEvents()
        assert scroll.GetViewStart()[0] == 3, (
            scroll.GetViewStart(),
            max_units,
            pixels_per_unit,
            navigator._wheel_remainder_units,
            max_x,
        )
        assert wx.Window.FindFocus() is editor

        for query, width in (("", 640), ("no matching scene", 900), ("1", 480)):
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
                >= host.GetPosition().y + host.GetSize().height + bottom_gap
            )
            if not query:
                assert navigator.scene_scroll.GetScrollRange(wx.HORIZONTAL) > 0

        class MouseDownEvent:
            def Skip(self):
                pass

        filtered_button = next(iter(navigator.buttons.values()))
        navigator._on_mouse_left_down(
            MouseDownEvent(), navigator.scenes[0], filtered_button
        )
        assert navigator._drag_state is None
        assert "Clear the scene filter" in filtered_button.GetToolTipText()

        board_frame = wx.Frame(None, size=(900, 600))
        board = BeatBoardPanel(
            board_frame,
            get_active_ctrl=lambda: None,
            navigate_to_scene=lambda scene_index, scene_slug: True,
        )
        document_one = object()
        document_two = object()
        board.on_document_changed(document_one)
        state_one = board.state
        card_one = state_one.model.add_card(
            "act-1",
            title="Linked scene",
            linked_scene_index=1,
            linked_scene_slug="Scene one",
        )
        board.on_document_changed(document_two)
        state_two = board.state
        card_two = state_two.model.add_card(
            "act-1",
            title="Other document",
            linked_scene_index=1,
            linked_scene_slug="Scene one",
        )

        board.Hide()
        changes = board.on_scenes_reordered(
            document_one,
            {1: 2, 2: 1},
            (
                SceneSnapshot(1, 0, "Scene one"),
                SceneSnapshot(2, 5, "Scene two"),
            ),
        )
        assert changes == {card_one.id: (1, 2)}
        assert card_one.linked_scene_index == 2
        assert card_two.linked_scene_index == 1
        assert state_one.dirty
        assert not state_two.dirty
        assert state_one.sidecar_path == ""

        board.restore_scene_links(document_one, changes, undo=True)
        assert card_one.linked_scene_index == 1
        assert state_one.dirty
        board.restore_scene_links(document_one, changes, undo=False)
        assert card_one.linked_scene_index == 2

        board.on_document_changed(document_one)
        assert board.state is state_one
        assert board.state.dirty
        board_frame.Destroy()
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
