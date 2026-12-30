from bisect import bisect_right

import wx

import trelby.screenplay as screenplay
from trelby.toolpanels.base import BaseToolPanel, LAYOUT_COMPACT


class SceneNavigatorPanel(BaseToolPanel):
    panel_id = "scene_navigator"
    title = "Scene Navigator"
    default_position = "top"
    layout_mode = LAYOUT_COMPACT
    min_size = None

    def __init__(self, parent, on_scene_selected):
        BaseToolPanel.__init__(self, parent)
        self.on_scene_selected_callback = on_scene_selected
        self.scenes = ()
        self.scene_lines = ()
        self.active_line = 0
        self.active_scene_number = None
        self.buttons = {}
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
        self.scene_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.scene_scroll.SetSizer(self.scene_sizer)
        sizer.Add(self.scene_scroll, 1, wx.EXPAND)

        self.SetSizer(sizer)
        self._render_scenes()

    def on_document_changed(self, document):
        self.document = document

    def on_script_updated(self, scenes_snapshot):
        self.scenes = tuple(scenes_snapshot)
        self.scene_lines = tuple(scene.line for scene in self.scenes)
        self.active_scene_number = self._find_active_scene_number()
        self._render_scenes()

    def on_active_scene_changed(self, scene_index_or_line):
        self.active_line = scene_index_or_line
        active_number = self._find_active_scene_number()
        if active_number == self.active_scene_number:
            return

        old_button = self.buttons.get(self.active_scene_number)
        if old_button:
            old_button.SetValue(False)

        new_button = self.buttons.get(active_number)
        if new_button:
            new_button.SetValue(True)
        self.active_scene_number = active_number

    def on_filter_changed(self, event):
        self._render_scenes()

    def _render_scenes(self):
        self.scene_sizer.Clear(True)
        self.buttons = {}

        filter_text = self.filter_ctrl.GetValue().strip().casefold()
        matching_scenes = [
            scene
            for scene in self.scenes
            if filter_text
            in "{} {}".format(scene.number, scene.slugline).casefold()
        ]

        if not matching_scenes:
            message = _("No scenes") if not self.scenes else _("No matching scenes")
            self.scene_sizer.Add(
                wx.StaticText(self.scene_scroll, wx.ID_ANY, message),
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
                button.SetToolTip(scene.slugline)
                button.SetValue(scene.number == self.active_scene_number)
                button.Bind(
                    wx.EVT_TOGGLEBUTTON,
                    lambda event, selected_scene=scene: self._on_scene_selected(
                        selected_scene
                    ),
                )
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

    def _find_active_scene_number(self):
        scene_index = bisect_right(self.scene_lines, self.active_line) - 1
        if scene_index < 0:
            return None
        return self.scenes[scene_index].number

    def _on_scene_selected(self, scene):
        self.on_scene_selected_callback(scene)
        self.on_active_scene_changed(scene.line)
