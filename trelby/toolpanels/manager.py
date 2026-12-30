import wx


class PanelManager:
    def __init__(
        self,
        frame,
        view_menu,
        position_hosts,
        scene_snapshot_provider,
        debounce_ms=180,
    ):
        self.frame = frame
        self.view_menu = view_menu
        self.position_hosts = dict(position_hosts)
        self.scene_snapshot_provider = scene_snapshot_provider
        self.debounce_ms = debounce_ms

        self.panels = {}
        self._active_document = None
        self._pending_document = None
        self._update_call = None

    def register_position_host(self, position, parent, sizer):
        if position in self.position_hosts:
            raise ValueError(
                "A layout host is already registered for position '{}'.".format(
                    position
                )
            )
        self.position_hosts[position] = (parent, sizer)

    def register_panel(self, panel_class, visible=False, **panel_kwargs):
        panel_id = panel_class.panel_id
        if not panel_id:
            raise ValueError("Tool panels must define panel_id.")
        if panel_id in self.panels:
            raise ValueError("Tool panel '{}' is already registered.".format(panel_id))

        position = panel_class.default_position
        if position not in self.position_hosts:
            raise ValueError(
                "No layout host is registered for panel position '{}'.".format(
                    position
                )
            )

        parent, sizer = self.position_hosts[position]
        panel = panel_class(parent, **panel_kwargs)
        panel.Hide()
        sizer.Add(panel, 1, wx.EXPAND)

        item_id = wx.NewIdRef()
        menu_item = self.view_menu.AppendCheckItem(item_id, _(panel_class.title))
        self.frame.Bind(
            wx.EVT_MENU,
            lambda event, registered_id=panel_id: self.show_panel(
                registered_id, event.IsChecked()
            ),
            id=item_id,
        )

        self.panels[panel_id] = {
            "panel": panel,
            "menu_item": menu_item,
            "position": position,
            "shown": False,
        }

        if visible:
            self.show_panel(panel_id, True)

        return panel

    def show_panel(self, panel_id, shown=True):
        record = self.panels[panel_id]
        record["panel"].Show(shown)
        record["menu_item"].Check(shown)
        record["shown"] = bool(shown)

        host, _ = self.position_hosts[record["position"]]
        host.Show(
            any(
                item["position"] == record["position"] and item["shown"]
                for item in self.panels.values()
            )
        )
        host.Layout()
        self.frame.Layout()
        if shown and hasattr(host, "Raise"):
            host.Raise()

    def can_close(self):
        for record in self.panels.values():
            confirm_close = getattr(record["panel"], "can_close", None)
            if confirm_close and not confirm_close():
                return False
        return True

    def set_active_document(self, document, active_line, force=False):
        if force or document is not self._active_document:
            self._active_document = document
            for record in self.panels.values():
                record["panel"].on_document_changed(document)
            self._publish_script_update(document)

        self.on_active_scene_changed(active_line)

    def on_active_document_updated(self, document, active_line):
        if document is not self._active_document:
            self.set_active_document(document, active_line)
            return

        self._schedule_script_update(document)
        self.on_active_scene_changed(active_line)

    def on_active_scene_changed(self, scene_index_or_line):
        for record in self.panels.values():
            record["panel"].on_active_scene_changed(scene_index_or_line)

    def on_scenes_reordered(
        self, document, old_to_new_scene_index, scenes_before
    ):
        changes = {}
        for panel_id, record in self.panels.items():
            panel_changes = record["panel"].on_scenes_reordered(
                document, old_to_new_scene_index, scenes_before
            )
            if panel_changes:
                changes[panel_id] = panel_changes
        return changes

    def restore_scene_links(self, document, changes, undo):
        for panel_id, panel_changes in changes.items():
            record = self.panels.get(panel_id)
            if record:
                record["panel"].restore_scene_links(
                    document, panel_changes, undo
                )

    def _schedule_script_update(self, document):
        self._pending_document = document
        if self._update_call is not None:
            self._update_call.Stop()
        self._update_call = wx.CallLater(self.debounce_ms, self._flush_script_update)

    def _flush_script_update(self):
        document = self._pending_document
        self._pending_document = None
        self._update_call = None

        if document is self._active_document and document is not None:
            self._publish_script_update(document)

    def flush_script_update(self, document):
        if self._pending_document is document:
            if self._update_call is not None:
                self._update_call.Stop()
                self._update_call = None
            self._pending_document = None

        if document is self._active_document:
            self._publish_script_update(document)

    def _publish_script_update(self, document):
        scenes_snapshot = self.scene_snapshot_provider(document)
        for record in self.panels.values():
            record["panel"].on_script_updated(scenes_snapshot)

    def close(self):
        if self._update_call is not None:
            self._update_call.Stop()
            self._update_call = None
        self._pending_document = None
