import os
from dataclasses import dataclass

import wx

import trelby.beatboard as beatboard
from trelby.toolpanels.base import BaseToolPanel, LAYOUT_PANEL


_CARD_COLORS = {
    "blue": wx.Colour(210, 228, 250),
    "green": wx.Colour(213, 239, 216),
    "yellow": wx.Colour(255, 244, 190),
    "red": wx.Colour(250, 216, 216),
    "purple": wx.Colour(230, 216, 245),
}


@dataclass
class _BoardState:
    model: beatboard.BeatBoardModel
    sidecar_path: str
    dirty: bool = False
    load_error: str = ""


class BeatBoardPanel(BaseToolPanel):
    panel_id = "beat_board"
    title = "Beat Board"
    default_position = "floating"
    layout_mode = LAYOUT_PANEL
    min_size = (720, 480)

    def __init__(self, parent, get_active_ctrl, navigate_to_scene):
        BaseToolPanel.__init__(self, parent)
        self.get_active_ctrl = get_active_ctrl
        self.navigate_to_scene = navigate_to_scene
        self.states = {}
        self.document = None
        self.state = None
        self.scenes_snapshot = ()
        self.active_line = 0
        self.active_scene = None
        self.card_panels = []

        root_sizer = wx.BoxSizer(wx.VERTICAL)
        toolbar = wx.BoxSizer(wx.HORIZONTAL)

        self.save_button = wx.Button(self, wx.ID_ANY, _("Save Board"))
        self.save_button.Bind(wx.EVT_BUTTON, self.on_save_board)
        toolbar.Add(self.save_button, 0, wx.ALL, 4)

        self.add_from_scene_button = wx.Button(
            self, wx.ID_ANY, _("Add Beat from Current Scene")
        )
        self.add_from_scene_button.Bind(
            wx.EVT_BUTTON, self.on_add_beat_from_scene
        )
        toolbar.Add(self.add_from_scene_button, 0, wx.ALL, 4)

        self.add_group_button = wx.Button(self, wx.ID_ANY, _("Add Group"))
        self.add_group_button.Bind(wx.EVT_BUTTON, self.on_add_group)
        toolbar.Add(self.add_group_button, 0, wx.ALL, 4)

        toolbar.Add(
            wx.StaticText(self, wx.ID_ANY, _("Filter:")),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.LEFT,
            8,
        )
        self.filter_text = wx.TextCtrl(self, wx.ID_ANY, size=(190, -1))
        self.filter_text.SetHint(_("Filter beats"))
        self.filter_text.Bind(wx.EVT_TEXT, self.on_filter_changed)
        toolbar.Add(self.filter_text, 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 4)

        self.filter_color = wx.Choice(self, wx.ID_ANY)
        self.filter_color.Append(_("All colors"))
        for color in beatboard.DEFAULT_COLORS:
            self.filter_color.Append(_(color.capitalize()))
        self.filter_color.SetSelection(0)
        self.filter_color.Bind(wx.EVT_CHOICE, self.on_filter_changed)
        toolbar.Add(self.filter_color, 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 4)

        root_sizer.Add(toolbar, 0, wx.EXPAND)

        self.status_text = wx.StaticText(self, wx.ID_ANY, "")
        root_sizer.Add(self.status_text, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        self.columns_scroll = wx.ScrolledWindow(
            self, wx.ID_ANY, style=wx.HSCROLL | wx.VSCROLL
        )
        self.columns_scroll.SetScrollRate(12, 12)
        self.columns_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.columns_scroll.SetSizer(self.columns_sizer)
        root_sizer.Add(self.columns_scroll, 1, wx.EXPAND | wx.ALL, 4)

        self.SetSizer(root_sizer)
        self._update_controls()
        self._render_board()

    def on_document_changed(self, document):
        self.document = document
        ctrl = self.get_active_ctrl()
        script_path = ctrl.fileName if ctrl and ctrl.sp is document else None
        path = beatboard.sidecar_path(script_path)

        state = self.states.get(document)
        if state is None:
            model = beatboard.BeatBoardModel()
            load_error = ""
            if path and os.path.exists(path):
                try:
                    model = beatboard.load_board(path)
                except beatboard.BeatBoardError as error:
                    load_error = str(error)
                    wx.MessageBox(
                        _("The Beat Board could not be loaded:\n{}").format(error),
                        _("Beat Board"),
                        wx.OK | wx.ICON_ERROR,
                        self,
                    )

            state = _BoardState(model, path or "", load_error=load_error)
            self.states[document] = state
        else:
            state.sidecar_path = path or ""

        self.state = state
        self._update_controls()
        self._render_board()

    def on_script_updated(self, scenes_snapshot):
        self.scenes_snapshot = tuple(scenes_snapshot)
        self._update_active_scene()

    def on_active_scene_changed(self, scene_index_or_line):
        self.active_line = scene_index_or_line
        self._update_active_scene()

    def on_scenes_reordered(
        self, document, old_to_new_scene_index, scenes_before
    ):
        state = self.states.get(document)
        if state is None or state.load_error:
            return {}

        changes = state.model.remap_scene_links(
            old_to_new_scene_index, scenes_before
        )
        if changes:
            state.dirty = True
            if self.state is state:
                self._update_controls()
                self._render_board()
        return changes

    def restore_scene_links(self, document, changes, undo):
        state = self.states.get(document)
        if state is None or state.load_error:
            return

        if state.model.restore_scene_links(changes, undo):
            state.dirty = True
            if self.state is state:
                self._update_controls()
                self._render_board()

    def can_close(self):
        dirty_states = [state for state in self.states.values() if state.dirty]
        if not dirty_states:
            return True

        dialog = wx.MessageDialog(
            self,
            _("The Beat Board has unsaved changes. Save them before closing?"),
            _("Save Beat Board"),
            wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION,
        )
        response = dialog.ShowModal()
        dialog.Destroy()

        if response == wx.ID_CANCEL:
            return False
        if response == wx.ID_NO:
            return True

        for state in dirty_states:
            if not state.sidecar_path:
                wx.MessageBox(
                    _("Save the screenplay before saving its Beat Board."),
                    _("Beat Board"),
                    wx.OK | wx.ICON_INFORMATION,
                    self,
                )
                return False
            if not self._save_state(state):
                return False
        return True

    def on_save_board(self, event=None):
        if self.state is not None:
            self._save_state(self.state)

    def on_add_group(self, event=None):
        if not self._can_edit():
            return

        dialog = wx.TextEntryDialog(self, _("Group name:"), _("Add Group"))
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            title = dialog.GetValue().strip()
        finally:
            dialog.Destroy()

        if not title:
            return
        self.state.model.add_group(title)
        self._mark_dirty()

    def on_add_beat_from_scene(self, event=None):
        if not self._can_edit():
            return
        if self.active_scene is None:
            wx.MessageBox(
                _("Place the cursor in a scene before adding a linked beat."),
                _("Beat Board"),
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return

        group = self.state.model.groups_in_order()[0]
        scene = self.active_scene
        card = self.state.model.add_card(
            group.id,
            title=scene.slugline,
            linked_scene_index=scene.number,
            linked_scene_slug=scene.slugline,
        )
        if not self._edit_card(card):
            self.state.model.delete_card(card.id)
            self._render_board()

    def on_filter_changed(self, event):
        self._render_board()

    def _update_active_scene(self):
        self.active_scene = None
        for scene in self.scenes_snapshot:
            if scene.line > self.active_line:
                break
            self.active_scene = scene
        if hasattr(self, "add_from_scene_button"):
            self.add_from_scene_button.Enable(
                self._can_edit() and self.active_scene is not None
            )

    def _update_controls(self):
        can_edit = self._can_edit()
        can_save = bool(
            self.state
            and self.state.sidecar_path
            and not self.state.load_error
        )
        self.save_button.Enable(can_save)
        self.add_group_button.Enable(can_edit)
        self.add_from_scene_button.Enable(can_edit and self.active_scene is not None)

        if self.state is None:
            message = _("Choose a script to use the Beat Board.")
        elif self.state.load_error:
            message = _("Board editing is disabled because its JSON file is invalid.")
        elif not self.state.sidecar_path:
            message = _("Save the screenplay before saving its Beat Board.")
        elif self.state.dirty:
            message = _("Unsaved Beat Board changes")
        else:
            message = _("Beat Board ready")
        self.status_text.SetLabel(message)

    def _render_board(self):
        self.columns_sizer.Clear(True)
        self.card_panels = []

        if self.state is None:
            self.columns_scroll.FitInside()
            self.columns_scroll.Layout()
            return

        query = self.filter_text.GetValue().strip().casefold()
        selected_color = self.filter_color.GetSelection()
        color_filter = (
            beatboard.DEFAULT_COLORS[selected_color - 1]
            if selected_color > 0
            else None
        )
        can_edit = self._can_edit()

        for group in self.state.model.groups_in_order():
            column = wx.Panel(self.columns_scroll, wx.ID_ANY, style=wx.BORDER_SIMPLE)
            column.SetMinSize((280, 260))
            column_sizer = wx.BoxSizer(wx.VERTICAL)

            heading = wx.StaticText(column, wx.ID_ANY, group.title)
            heading.SetFont(heading.GetFont().Bold())
            heading.SetToolTip(_("Double-click to rename this group"))
            heading.Bind(
                wx.EVT_LEFT_DCLICK,
                lambda event, selected_group=group: self._rename_group(
                    selected_group
                ),
            )
            column_sizer.Add(heading, 0, wx.ALL, 8)

            add_button = wx.Button(column, wx.ID_ANY, _("Add Beat"))
            add_button.Enable(can_edit)
            add_button.Bind(
                wx.EVT_BUTTON,
                lambda event, group_id=group.id: self._add_beat(group_id),
            )
            column_sizer.Add(add_button, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

            matching_cards = [
                card
                for card in self.state.model.cards_in_group(group.id)
                if (
                    not query
                    or query
                    in "{} {}".format(card.title, card.summary).casefold()
                )
                and (color_filter is None or card.color == color_filter)
            ]
            for card in matching_cards:
                column_sizer.Add(
                    self._create_card_panel(column, card, can_edit),
                    0,
                    wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
                    5,
                )

            if not matching_cards:
                column_sizer.Add(
                    wx.StaticText(column, wx.ID_ANY, _("No matching beats")),
                    0,
                    wx.ALL,
                    8,
                )

            column.SetSizer(column_sizer)
            self.columns_sizer.Add(
                column, 0, wx.EXPAND | wx.ALL, 4
            )

        self.columns_scroll.FitInside()
        self.columns_scroll.Layout()
        self.Layout()
        self._update_controls()

    def _create_card_panel(self, parent, card, can_edit):
        panel = wx.Panel(parent, wx.ID_ANY, style=wx.BORDER_SIMPLE)
        panel.SetBackgroundColour(_CARD_COLORS.get(card.color, wx.WHITE))
        sizer = wx.BoxSizer(wx.VERTICAL)

        title = wx.StaticText(panel, wx.ID_ANY, card.title or _("Untitled beat"))
        title.SetFont(title.GetFont().Bold())
        title.Bind(wx.EVT_LEFT_DCLICK, lambda event: self._edit_card(card))
        panel.Bind(wx.EVT_LEFT_DCLICK, lambda event: self._edit_card(card))
        sizer.Add(title, 0, wx.ALL, 6)

        if card.summary:
            summary = wx.StaticText(panel, wx.ID_ANY, card.summary)
            summary.Wrap(210)
            summary.Bind(wx.EVT_LEFT_DCLICK, lambda event: self._edit_card(card))
            sizer.Add(summary, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        controls = wx.BoxSizer(wx.HORIZONTAL)
        position = self.state.model.cards_in_group(card.group_id).index(card)
        group_index = next(
            index
            for index, group in enumerate(self.state.model.groups_in_order())
            if group.id == card.group_id
        )
        group_order = self.state.model.groups_in_order()

        self._add_card_action(
            controls,
            panel,
            "↑",
            lambda: self._move_card(card, card.group_id, position - 1),
            can_edit and position > 0,
            _("Move up"),
            (30, -1),
        )
        self._add_card_action(
            controls,
            panel,
            "↓",
            lambda: self._move_card(card, card.group_id, position + 1),
            can_edit and position < len(self.state.model.cards_in_group(card.group_id)) - 1,
            _("Move down"),
            (30, -1),
        )
        self._add_card_action(
            controls,
            panel,
            "←",
            lambda: self._move_card(
                card,
                group_order[group_index - 1].id,
                len(self.state.model.cards_in_group(group_order[group_index - 1].id)),
            ),
            can_edit and group_index > 0,
            _("Move to previous group"),
            (30, -1),
        )
        self._add_card_action(
            controls,
            panel,
            "→",
            lambda: self._move_card(
                card,
                group_order[group_index + 1].id,
                len(self.state.model.cards_in_group(group_order[group_index + 1].id)),
            ),
            can_edit and group_index < len(group_order) - 1,
            _("Move to next group"),
            (30, -1),
        )

        if card.linked_scene_index is not None:
            self._add_card_action(
                controls,
                panel,
                _("Go"),
                lambda: self.navigate_to_scene(
                    card.linked_scene_index, card.linked_scene_slug
                ),
                True,
                _("Go to linked scene"),
                (38, -1),
            )

        self._add_card_action(
            controls,
            panel,
            _("Edit"),
            lambda: self._edit_card(card),
            can_edit,
            size=(42, -1),
        )
        self._add_card_action(
            controls,
            panel,
            _("Delete"),
            lambda: self._delete_card(card),
            can_edit,
            size=(42, -1),
        )

        sizer.Add(controls, 0, wx.ALL, 3)
        panel.SetSizer(sizer)
        self.card_panels.append(panel)
        return panel

    def _add_card_action(
        self, sizer, parent, label, action, enabled, tooltip=None, size=(42, -1)
    ):
        button = wx.Button(parent, wx.ID_ANY, label, size=size)
        if tooltip:
            button.SetToolTip(tooltip)
        button.Enable(enabled)
        button.Bind(wx.EVT_BUTTON, lambda event: action())
        sizer.Add(button, 0, wx.RIGHT, 2)

    def _add_beat(self, group_id):
        if not self._can_edit():
            return

        card = self.state.model.add_card(group_id)
        if not self._edit_card(card):
            self.state.model.delete_card(card.id)
            self._render_board()

    def _edit_card(self, card):
        if not self._can_edit():
            return False

        dialog = _BeatCardDialog(self, self.state.model, card)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return False
            previous_group_id = card.group_id
            if previous_group_id != dialog.group_id_value:
                self.state.model.move_card(
                    card.id,
                    dialog.group_id_value,
                    len(self.state.model.cards_in_group(dialog.group_id_value)),
                )
            card.title = dialog.title_value
            card.summary = dialog.summary_value
            card.color = dialog.color_value
            self._mark_dirty()
            return True
        finally:
            dialog.Destroy()

    def _delete_card(self, card):
        if not self._can_edit():
            return
        if (
            wx.MessageBox(
                _("Delete beat '{}'?".format(card.title)),
                _("Confirm"),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                self,
            )
            != wx.YES
        ):
            return
        self.state.model.delete_card(card.id)
        self._mark_dirty()

    def _move_card(self, card, target_group_id, target_order):
        if not self._can_edit():
            return
        self.state.model.move_card(card.id, target_group_id, target_order)
        self._mark_dirty()

    def _rename_group(self, group):
        if not self._can_edit():
            return
        dialog = wx.TextEntryDialog(
            self, _("Group name:"), _("Rename Group"), group.title
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            title = dialog.GetValue().strip()
        finally:
            dialog.Destroy()

        if not title:
            return
        self.state.model.rename_group(group.id, title)
        self._mark_dirty()

    def _mark_dirty(self):
        self.state.dirty = True
        self._update_controls()
        self._render_board()

    def _can_edit(self):
        return bool(self.state and not self.state.load_error)

    def _save_state(self, state):
        if state.load_error:
            return False
        if not state.sidecar_path:
            wx.MessageBox(
                _("Save the screenplay before saving its Beat Board."),
                _("Beat Board"),
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return False

        if os.path.exists(state.sidecar_path):
            response = wx.MessageBox(
                _("Replace the existing Beat Board file?"),
                _("Confirm overwrite"),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                self,
            )
            if response != wx.YES:
                return False

        try:
            beatboard.save_board(state.sidecar_path, state.model)
        except (OSError, beatboard.BeatBoardError) as error:
            wx.MessageBox(
                _("Unable to save the Beat Board:\n{}").format(error),
                _("Error"),
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return False

        state.dirty = False
        self._update_controls()
        return True


class _BeatCardDialog(wx.Dialog):
    def __init__(self, parent, model, card):
        wx.Dialog.__init__(self, parent, wx.ID_ANY, _("Beat"))
        self.model = model

        root = wx.BoxSizer(wx.VERTICAL)
        grid = wx.FlexGridSizer(4, 2, 8, 8)
        grid.AddGrowableCol(1, 1)

        grid.Add(wx.StaticText(self, wx.ID_ANY, _("Title")))
        self.title_ctrl = wx.TextCtrl(self, wx.ID_ANY, card.title)
        grid.Add(self.title_ctrl, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self, wx.ID_ANY, _("Summary")))
        self.summary_ctrl = wx.TextCtrl(
            self, wx.ID_ANY, card.summary, style=wx.TE_MULTILINE
        )
        self.summary_ctrl.SetMinSize((360, 100))
        grid.Add(self.summary_ctrl, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self, wx.ID_ANY, _("Group")))
        self.group_choice = wx.Choice(self, wx.ID_ANY)
        for group in model.groups_in_order():
            self.group_choice.Append(group.title, group.id)
        selected_group = next(
            (
                index
                for index, group in enumerate(model.groups_in_order())
                if group.id == card.group_id
            ),
            0,
        )
        self.group_choice.SetSelection(selected_group)
        grid.Add(self.group_choice, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self, wx.ID_ANY, _("Color / plot label")))
        self.color_choice = wx.Choice(self, wx.ID_ANY)
        for color in beatboard.DEFAULT_COLORS:
            self.color_choice.Append(_(color.capitalize()))
        color_index = (
            beatboard.DEFAULT_COLORS.index(card.color)
            if card.color in beatboard.DEFAULT_COLORS
            else 0
        )
        self.color_choice.SetSelection(color_index)
        grid.Add(self.color_choice, 1, wx.EXPAND)

        root.Add(grid, 1, wx.EXPAND | wx.ALL, 12)

        buttons = wx.StdDialogButtonSizer()
        cancel_button = wx.Button(self, wx.ID_CANCEL)
        ok_button = wx.Button(self, wx.ID_OK)
        buttons.AddButton(cancel_button)
        buttons.AddButton(ok_button)
        buttons.Realize()
        root.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        self.SetSizerAndFit(root)
        self.SetMinSize((520, 270))
        self.CentreOnParent()

        self.Bind(wx.EVT_BUTTON, self.on_accept, id=wx.ID_OK)

    def on_accept(self, event):
        title = self.title_ctrl.GetValue().strip()
        if not title:
            wx.MessageBox(
                _("A beat title is required."),
                _("Beat"),
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        self.title_value = title
        self.summary_value = self.summary_ctrl.GetValue().strip()
        self.group_id_value = self.group_choice.GetClientData(
            self.group_choice.GetSelection()
        )
        self.color_value = beatboard.DEFAULT_COLORS[
            self.color_choice.GetSelection()
        ]
        self.EndModal(wx.ID_OK)
