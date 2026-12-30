import wx


PANEL_POSITIONS = ("top", "left", "right", "bottom", "center/tab", "floating")
LAYOUT_COMPACT = "compact"
LAYOUT_PANEL = "panel"
PANEL_LAYOUTS = (LAYOUT_COMPACT, LAYOUT_PANEL)


class BaseToolPanel(wx.Panel):
    panel_id = ""
    title = ""
    default_position = "top"
    layout_mode = LAYOUT_PANEL
    min_size = (160, 100)

    def __init__(self, parent):
        wx.Panel.__init__(self, parent, wx.ID_ANY)

        if not self.panel_id:
            raise ValueError("Tool panels must define panel_id.")
        if self.default_position not in PANEL_POSITIONS:
            raise ValueError("Unsupported tool panel position.")
        if self.layout_mode not in PANEL_LAYOUTS:
            raise ValueError("Unsupported tool panel layout mode.")

        if self.min_size is not None:
            self.SetMinSize(self.min_size)

    def on_document_changed(self, document):
        pass

    def on_script_updated(self, scenes_snapshot):
        pass

    def on_active_scene_changed(self, scene_index_or_line):
        pass

    def on_scenes_reordered(
        self, document, old_to_new_scene_index, scenes_before
    ):
        return {}

    def restore_scene_links(self, document, changes, undo):
        pass
