from bisect import bisect_right
import math

import wx

import trelby.screenplay as screenplay
from trelby.toolpanels.base import BaseToolPanel, LAYOUT_COMPACT


class SceneNavigatorPanel(BaseToolPanel):
    panel_id = "scene_navigator"
    title = "Scene Navigator"
    default_position = "top"
    layout_mode = LAYOUT_COMPACT
    min_size = None

    def __init__(self, parent, on_scene_selected, on_scene_reordered=None):
        BaseToolPanel.__init__(self, parent)
        self.on_scene_selected_callback = on_scene_selected
        self.on_scene_reordered_callback = on_scene_reordered
        self.scenes = ()
        self.scene_lines = ()
        self.active_line = 0
        self.active_scene_number = None
        self.buttons = {}
        self._scene_structure_snapshot = None
        self.document = None
        self._drag_state = None
        self._capture_window = None
        self._pending_scenes_snapshot = None
        self._pending_render = False
        self._ensure_scene_number = None
        self._suppressed_click_button_id = None
        self._wheel_remainder_units = 0.0
        self._auto_scroll_direction = 0
        self._destroying = False
        self._button_padding = self.FromDIP(2)
        self._scene_scroll_min_height = 0
        self._required_height = 0

        sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.filter_label = wx.StaticText(self, wx.ID_ANY, _("Filter:"))
        sizer.Add(
            self.filter_label,
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT,
            self.FromDIP(5),
        )

        self.filter_ctrl = wx.TextCtrl(
            self, wx.ID_ANY, size=(self.FromDIP(150), -1)
        )
        self.filter_ctrl.SetHint(_("Filter scenes"))
        self.filter_ctrl.Bind(wx.EVT_TEXT, self.on_filter_changed)
        self.filter_ctrl.Bind(wx.EVT_MOUSEWHEEL, self._on_mouse_wheel)
        sizer.Add(
            self.filter_ctrl,
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            self.FromDIP(5),
        )

        self.scene_scroll = wx.ScrolledWindow(
            self, wx.ID_ANY, style=wx.HSCROLL | wx.BORDER_NONE
        )
        self.scene_scroll.SetScrollRate(self.FromDIP(12), 0)
        self.scene_scroll.Bind(wx.EVT_MOUSEWHEEL, self._on_mouse_wheel)
        self.scene_scroll.Bind(wx.EVT_MOTION, self._on_mouse_motion)
        self.scene_scroll.Bind(wx.EVT_LEFT_UP, self._on_mouse_left_up)
        self.scene_scroll.Bind(
            wx.EVT_MOUSE_CAPTURE_LOST, self._on_mouse_capture_lost
        )
        self.scene_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.scene_scroll.SetSizer(self.scene_sizer)
        self._insert_marker = wx.Panel(
            self.scene_scroll, wx.ID_ANY, style=wx.BORDER_NONE
        )
        self._insert_marker.SetBackgroundColour(wx.Colour(0, 120, 215))
        self._insert_marker.Enable(False)
        self._insert_marker.Bind(wx.EVT_LEFT_DOWN, lambda event: event.Skip())
        self._insert_marker.Bind(wx.EVT_LEFT_UP, lambda event: event.Skip())
        self._insert_marker.Bind(wx.EVT_MOTION, lambda event: event.Skip())
        self._insert_marker.Bind(
            wx.EVT_MOUSEWHEEL, lambda event: event.Skip()
        )
        self._insert_marker.Hide()
        sizer.Add(self.scene_scroll, 1, wx.EXPAND)

        self.SetSizer(sizer)
        self._auto_scroll_timer = wx.Timer(self)
        self.Bind(
            wx.EVT_TIMER, self._on_auto_scroll_timer, self._auto_scroll_timer
        )
        self.Bind(wx.EVT_MOUSEWHEEL, self._on_mouse_wheel)
        self.Bind(wx.EVT_MOTION, self._on_mouse_motion)
        self.Bind(wx.EVT_LEFT_UP, self._on_mouse_left_up)
        self.Bind(
            wx.EVT_MOUSE_CAPTURE_LOST, self._on_mouse_capture_lost
        )
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_window_destroy)
        self.filter_label.Bind(wx.EVT_MOUSEWHEEL, self._on_mouse_wheel)
        self._render_scenes()

    def on_document_changed(self, document):
        if self.document is not document:
            self.document = document
            self._cancel_drag(
                suppress_click=bool(
                    self._drag_state and self._drag_state["dragging"]
                ),
                apply_pending=False,
            )

    def on_script_updated(self, scenes_snapshot):
        scenes_snapshot = tuple(scenes_snapshot)
        if self._drag_state is not None:
            self._pending_scenes_snapshot = scenes_snapshot
            return

        self._set_scenes(scenes_snapshot)

    def _set_scenes(self, scenes_snapshot):
        scenes_snapshot = tuple(scenes_snapshot)
        structure_snapshot = tuple(
            (scene.number, scene.slugline) for scene in scenes_snapshot
        )
        structure_changed = (
            structure_snapshot != self._scene_structure_snapshot
        )
        self._scene_structure_snapshot = structure_snapshot
        self.scenes = scenes_snapshot
        self.scene_lines = tuple(scene.line for scene in self.scenes)
        active_number = self._find_active_scene_number()
        if structure_changed:
            self.active_scene_number = active_number
            self._render_scenes()
        else:
            self._update_active_scene_highlight(active_number)

    def on_active_scene_changed(self, scene_index_or_line):
        self.active_line = scene_index_or_line
        active_number = self._find_active_scene_number()
        if self._drag_state is not None:
            self.active_scene_number = active_number
            return
        self._update_active_scene_highlight(active_number)

    def _update_active_scene_highlight(self, active_number):
        if active_number == self.active_scene_number:
            return
        old_button = self.buttons.get(self.active_scene_number)
        if old_button and old_button.GetValue():
            old_button.SetValue(False)

        new_button = self.buttons.get(active_number)
        if new_button and not new_button.GetValue():
            new_button.SetValue(True)
        self.active_scene_number = active_number

    def on_filter_changed(self, event):
        self._render_scenes()

    def _render_scenes(self):
        if self._drag_state is not None:
            self._pending_render = True
            return

        self.Freeze()
        try:
            self.scene_sizer.Clear(True)
            self.buttons = {}

            filter_text = self.filter_ctrl.GetValue().strip().casefold()
            filtered = bool(filter_text)
            matching_scenes = [
                scene
                for scene in self.scenes
                if filter_text
                in "{} {}".format(scene.number, scene.slugline).casefold()
            ]

            if not matching_scenes:
                message = (
                    _("No scenes")
                    if not self.scenes
                    else _("No matching scenes")
                )
                self.scene_sizer.Add(
                    self._create_empty_label(message),
                    0,
                    wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT,
                    self.FromDIP(8),
                )
            else:
                for scene in matching_scenes:
                    label = "{}. {}".format(scene.number, scene.slugline)
                    button = wx.ToggleButton(
                        self.scene_scroll,
                        wx.ID_ANY,
                        label,
                        style=wx.BU_EXACTFIT,
                    )
                    button.SetToolTip(self._scene_tooltip(scene, filtered))
                    button.SetValue(scene.number == self.active_scene_number)
                    button.Bind(
                        wx.EVT_TOGGLEBUTTON,
                        lambda event, scene_number=scene.number, selected_button=button: self._on_scene_button_toggled(
                            event,
                            self.scenes[scene_number - 1],
                            selected_button,
                        ),
                    )
                    button.Bind(
                        wx.EVT_LEFT_DOWN,
                        lambda event, scene_number=scene.number, selected_button=button: self._on_mouse_left_down(
                            event,
                            self.scenes[scene_number - 1],
                            selected_button,
                        ),
                    )
                    button.Bind(wx.EVT_LEFT_UP, self._on_mouse_left_up)
                    button.Bind(wx.EVT_MOTION, self._on_mouse_motion)
                    button.Bind(
                        wx.EVT_MOUSE_CAPTURE_LOST,
                        self._on_mouse_capture_lost,
                    )
                    button.Bind(wx.EVT_MOUSEWHEEL, self._on_mouse_wheel)
                    self.scene_sizer.Add(
                        button,
                        0,
                        wx.ALIGN_CENTER_VERTICAL | wx.ALL,
                        self._button_padding,
                    )
                    self.buttons[scene.number] = button

            self.scene_scroll.FitInside()
            self.scene_scroll.Layout()
            self._update_min_size()
            self.Layout()
            self._layout_parent_chain()
        finally:
            self.Thaw()
            self.Refresh(False)

    def _create_empty_label(self, message):
        label = wx.StaticText(self.scene_scroll, wx.ID_ANY, message)
        label.Bind(wx.EVT_MOUSEWHEEL, self._on_mouse_wheel)
        return label

    def _scene_tooltip(self, scene, filtered):
        if filtered:
            return "{}\n{}".format(
                scene.slugline,
                _("Clear the scene filter to reorder scenes."),
            )
        return scene.slugline

    def _update_min_size(self):
        scrollbar_height = max(
            0,
            wx.SystemSettings.GetMetric(
                wx.SYS_HSCROLL_Y, self.scene_scroll
            ),
        )
        self._scene_scroll_min_height = (
            self.scene_sizer.CalcMin().height + scrollbar_height
        )
        self.scene_scroll.SetMinSize(
            wx.Size(-1, self._scene_scroll_min_height)
        )

        control_height = max(
            self.filter_label.GetBestSize().height,
            self.filter_ctrl.GetBestSize().height,
            self._scene_scroll_min_height,
        )
        self._required_height = control_height
        self.SetMinSize(wx.Size(self.FromDIP(300), control_height))

    def _layout_parent_chain(self):
        parent = self.GetParent()
        while parent:
            parent.Layout()
            parent = parent.GetParent()

    def _on_mouse_wheel(self, event):
        rotation = event.GetWheelRotation()
        wheel_delta = event.GetWheelDelta()
        if wheel_delta <= 0:
            wheel_delta = 120

        lines = event.GetLinesPerAction()
        horizontal = event.GetWheelAxis() == wx.MOUSE_WHEEL_HORIZONTAL
        self._apply_wheel_scroll(rotation, wheel_delta, lines, horizontal)

    def _apply_wheel_scroll(self, rotation, wheel_delta, lines, horizontal):
        pixels_per_unit = self.scene_scroll.GetScrollPixelsPerUnit()[0]
        if not rotation or pixels_per_unit <= 0:
            return
        if wheel_delta <= 0:
            wheel_delta = 120
        if lines == 0:
            return
        if lines < 0:
            lines = max(
                1,
                self.scene_scroll.GetClientSize().width // pixels_per_unit,
            )

        direction = 1 if horizontal else -1
        self._wheel_remainder_units += (
            direction * rotation * lines / float(wheel_delta)
        )
        unit_delta = int(self._wheel_remainder_units)
        self._wheel_remainder_units -= unit_delta

        max_x = max(
            0,
            self.scene_scroll.GetVirtualSize().width
            - self.scene_scroll.GetClientSize().width,
        )
        max_units = int(math.ceil(max_x / float(pixels_per_unit)))
        current_units = self.scene_scroll.GetViewStart()[0]
        target_units = max(0, min(max_units, current_units + unit_delta))
        if target_units == 0 and self._wheel_remainder_units < 0:
            self._wheel_remainder_units = 0.0
        elif (
            target_units == max_units
            and self._wheel_remainder_units > 0
        ):
            self._wheel_remainder_units = 0.0

        self.scene_scroll.Scroll(target_units, 0)

    def _scroll_to_pixel(self, pixel_offset):
        pixels_per_unit = self.scene_scroll.GetScrollPixelsPerUnit()[0]
        if pixels_per_unit <= 0:
            return

        max_x = max(
            0,
            self.scene_scroll.GetVirtualSize().width
            - self.scene_scroll.GetClientSize().width,
        )
        pixel_offset = max(0, min(max_x, int(pixel_offset)))
        target_units = int(math.ceil(pixel_offset / float(pixels_per_unit)))
        max_units = int(math.ceil(max_x / float(pixels_per_unit)))
        self.scene_scroll.Scroll(min(target_units, max_units), 0)

    def _on_scene_button_toggled(self, event, scene, button):
        if button.GetId() == self._suppressed_click_button_id:
            self._suppressed_click_button_id = None
            button.SetValue(scene.number == self.active_scene_number)
            return
        self._on_scene_selected(scene)

    def _on_mouse_left_down(self, event, scene, button):
        if self._drag_state is None:
            self._suppressed_click_button_id = None
            if self.filter_ctrl.GetValue().strip():
                button.SetToolTip(self._scene_tooltip(scene, True))
            else:
                self._drag_state = {
                    "source_index": scene.number - 1,
                    "source_button": button,
                    "start": button.ClientToScreen(event.GetPosition()),
                    "last": button.ClientToScreen(event.GetPosition()),
                    "document": self.document,
                    "focus": wx.Window.FindFocus(),
                    "dragging": False,
                    "slot": scene.number - 1,
                }
        event.Skip()

    def _event_screen_position(self, event):
        window = event.GetEventObject()
        if window is None:
            window = self
        return window.ClientToScreen(event.GetPosition())

    def _on_mouse_motion(self, event):
        state = self._drag_state
        if state is None:
            event.Skip()
            return
        if not event.LeftIsDown():
            self._cancel_drag()
            event.Skip()
            return

        position = self._event_screen_position(event)
        state["last"] = position
        if not state["dragging"]:
            threshold_x = self._drag_threshold(wx.SYS_DRAG_X)
            threshold_y = self._drag_threshold(wx.SYS_DRAG_Y)
            if (
                abs(position.x - state["start"].x) < threshold_x
                and abs(position.y - state["start"].y) < threshold_y
            ):
                event.Skip()
                return

            if self.filter_ctrl.GetValue().strip() or not self._capture_drag_mouse():
                self._cancel_drag(suppress_click=True)
                event.Skip()
                return
            state["dragging"] = True
            focus = state["focus"]
            if focus is not None and focus is not state["source_button"]:
                focus.SetFocus()

        state["slot"] = self._scene_insertion_slot(position.x)
        self._show_insert_marker(state["slot"])
        self._update_auto_scroll_direction(position.x)

    def _drag_threshold(self, metric):
        value = wx.SystemSettings.GetMetric(metric, self)
        return max(1, value if value > 0 else self.FromDIP(4))

    def _capture_drag_mouse(self):
        state = self._drag_state
        source = state["source_button"]
        capture = wx.Window.GetCapture()

        if capture is source and source.HasCapture():
            self._capture_window = source
            return True
        if capture is self and self.HasCapture():
            self._capture_window = self
            return True
        if capture is not None:
            return False

        if not source.HasCapture():
            source.CaptureMouse()
        if source.HasCapture():
            self._capture_window = source
            return True
        return False

    def _scene_insertion_slot(self, screen_x):
        for index, scene in enumerate(self.scenes):
            button = self.buttons.get(scene.number)
            if button is None:
                continue
            rect = button.GetScreenRect()
            if screen_x < rect.x + rect.width // 2:
                return index
        return len(self.scenes)

    def _show_insert_marker(self, insertion_slot):
        if not self.scenes:
            return

        if insertion_slot <= 0:
            button = self.buttons.get(self.scenes[0].number)
            marker_x = button.GetPosition().x - self._button_padding
        elif insertion_slot >= len(self.scenes):
            button = self.buttons.get(self.scenes[-1].number)
            marker_x = (
                button.GetPosition().x
                + button.GetSize().width
                + self._button_padding
            )
        else:
            left = self.buttons.get(self.scenes[insertion_slot - 1].number)
            right = self.buttons.get(self.scenes[insertion_slot].number)
            marker_x = (
                left.GetPosition().x
                + left.GetSize().width
                + right.GetPosition().x
            ) // 2

        self._insert_marker.SetPosition((marker_x, 0))
        self._insert_marker.SetSize(
            (self.FromDIP(3), self.scene_scroll.GetClientSize().height)
        )
        self._insert_marker.Show()
        self._insert_marker.Raise()
        self._insert_marker.Refresh()

    def _update_auto_scroll_direction(self, screen_x):
        rect = self.scene_scroll.GetScreenRect()
        edge = self.FromDIP(28)
        direction = 0
        if screen_x < rect.x + edge:
            direction = -1
        elif screen_x > rect.x + rect.width - edge:
            direction = 1

        if direction == self._auto_scroll_direction:
            return
        self._auto_scroll_direction = direction
        if direction:
            if not self._auto_scroll_timer.IsRunning():
                self._auto_scroll_timer.Start(50)
        elif self._auto_scroll_timer.IsRunning():
            self._auto_scroll_timer.Stop()

    def _on_auto_scroll_timer(self, event):
        state = self._drag_state
        if state is None or not state["dragging"]:
            self._stop_auto_scroll()
            return

        pixels_per_unit = self.scene_scroll.GetScrollPixelsPerUnit()[0]
        if pixels_per_unit <= 0:
            self._stop_auto_scroll()
            return
        max_x = max(
            0,
            self.scene_scroll.GetVirtualSize().width
            - self.scene_scroll.GetClientSize().width,
        )
        max_units = int(math.ceil(max_x / float(pixels_per_unit)))
        current_units = self.scene_scroll.GetViewStart()[0]
        target_units = max(
            0,
            min(max_units, current_units + self._auto_scroll_direction * 2),
        )
        if target_units == current_units:
            self._stop_auto_scroll()
            return

        self.scene_scroll.Scroll(target_units, 0)
        state["slot"] = self._scene_insertion_slot(state["last"].x)
        self._show_insert_marker(state["slot"])

    def _stop_auto_scroll(self):
        self._auto_scroll_direction = 0
        if self._auto_scroll_timer.IsRunning():
            self._auto_scroll_timer.Stop()

    def _on_mouse_left_up(self, event):
        state = self._drag_state
        if state is None:
            event.Skip()
            return

        if state["dragging"]:
            position = self._event_screen_position(event)
            state["slot"] = self._scene_insertion_slot(position.x)
            self._cancel_drag(
                suppress_click=True,
                apply_pending=False,
                defer_pending=True,
            )
            wx.CallAfter(
                self._apply_drop,
                state["document"],
                state["source_index"],
                state["slot"],
            )
        else:
            self._drag_state = None
            self._stop_auto_scroll()
            self._insert_marker.Hide()
            if (
                self._pending_scenes_snapshot is not None
                or self._pending_render
            ):
                wx.CallAfter(self._apply_pending_refresh)
        event.Skip()

    def _on_mouse_capture_lost(self, event):
        self._cancel_drag(suppress_click=True)
        event.Skip()

    def cancel_drag(self):
        if self._drag_state is None:
            return False
        return self._cancel_drag(suppress_click=True)

    def _cancel_drag(
        self, suppress_click=False, apply_pending=True, defer_pending=False
    ):
        state = self._drag_state
        self._stop_auto_scroll()
        self._drag_state = None
        self._capture_drag_mouse_release(state)
        self._insert_marker.Hide()

        if suppress_click and state is not None and state["dragging"]:
            button = state["source_button"]
            self._suppressed_click_button_id = button.GetId()
            button.SetValue(
                self.active_scene_number == state["source_index"] + 1
            )
            wx.CallAfter(self._clear_click_suppression, button.GetId())

        if apply_pending:
            self._apply_pending_refresh()
        elif not defer_pending:
            self._pending_scenes_snapshot = None
            self._pending_render = False
        if (
            state is not None
            and state["dragging"]
            and state["document"] is self.document
            and not self._destroying
        ):
            focus = state["focus"]
            if focus is not None and focus is not state["source_button"]:
                focus.SetFocus()
        return state is not None

    def _apply_drop(self, document, source_index, insertion_slot):
        self._apply_pending_refresh()
        try:
            if (
                document is self.document
                and not self.filter_ctrl.GetValue().strip()
                and self.on_scene_reordered_callback
            ):
                moved = self.on_scene_reordered_callback(
                    source_index, insertion_slot
                )
                if moved is not None:
                    self._ensure_scene_number = (
                        moved.old_to_new_scene_index[source_index + 1]
                    )
        finally:
            self._apply_pending_refresh()

    def _apply_pending_refresh(self):
        if self._drag_state is not None:
            return
        if self._pending_scenes_snapshot is not None:
            snapshot = self._pending_scenes_snapshot
            self._pending_scenes_snapshot = None
            self._pending_render = False
            self._set_scenes(snapshot)
        elif self._pending_render:
            self._pending_render = False
            self._render_scenes()

        if self._ensure_scene_number is not None:
            self._ensure_scene_visible(self._ensure_scene_number)
            self._ensure_scene_number = None

    def _capture_drag_mouse_release(self, state):
        capture_window = self._capture_window
        self._capture_window = None
        if capture_window is None and state is not None and state["dragging"]:
            source = state["source_button"]
            if source.HasCapture():
                source.ReleaseMouse()
        elif capture_window is not None and capture_window.HasCapture():
            capture_window.ReleaseMouse()

    def _clear_click_suppression(self, button_id):
        if self._suppressed_click_button_id == button_id:
            self._suppressed_click_button_id = None

    def _ensure_scene_visible(self, scene_number):
        button = self.buttons.get(scene_number)
        if button is None:
            return
        button_left = button.GetPosition().x
        button_right = button_left + button.GetSize().width
        client_width = self.scene_scroll.GetClientSize().width
        view_x = self.scene_scroll.GetViewStart()[0]
        pixels_per_unit = self.scene_scroll.GetScrollPixelsPerUnit()[0]
        current_x = view_x * pixels_per_unit
        if button_left < current_x:
            self._scroll_to_pixel(button_left)
        elif button_right > current_x + client_width:
            self._scroll_to_pixel(button_right - client_width)

    def _on_window_destroy(self, event):
        if event.GetEventObject() is self:
            self._destroying = True
            self._cancel_drag(apply_pending=False)
        event.Skip()

    def _find_active_scene_number(self):
        scene_index = bisect_right(self.scene_lines, self.active_line) - 1
        if scene_index < 0:
            return None
        return self.scenes[scene_index].number

    def _on_scene_selected(self, scene):
        self.on_scene_selected_callback(scene)
        self.on_active_scene_changed(scene.line)
