"""Dialogs for creating and managing screenplay alternatives."""

import builtins

import wx


def _(text):
    translator = getattr(builtins, "_", None)
    return translator(text) if translator else text


def _apply_font(font_size, controls):
    if (
        font_size is None
        or isinstance(font_size, bool)
        or not isinstance(font_size, (int, float))
    ):
        return

    point_size = max(10, min(24, int(round(font_size))))
    for control in controls:
        font = control.GetFont()
        font.SetPointSize(point_size)
        control.SetFont(font)


class CreateAlternativeDialog(wx.Dialog):
    def __init__(self, parent, original_text, line_type, font_size=None):
        wx.Dialog.__init__(
            self,
            parent,
            wx.ID_ANY,
            _("Crea alternativa"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.alternative_text = original_text

        root = wx.BoxSizer(wx.VERTICAL)
        self.original_label = wx.StaticText(
            self,
            wx.ID_ANY,
            _("Battuta originale ({})").format(line_type),
        )
        root.Add(self.original_label, 0, wx.EXPAND | wx.ALL, 10)

        self.original_text_ctrl = wx.TextCtrl(
            self,
            wx.ID_ANY,
            value=original_text,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.original_text_ctrl.SetMinSize((480, 90))
        root.Add(self.original_text_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.alternative_label = wx.StaticText(
            self,
            wx.ID_ANY,
            _("Battuta alternativa:"),
        )
        root.Add(self.alternative_label, 0, wx.EXPAND | wx.ALL, 10)

        self.alternative_editor = wx.TextCtrl(
            self,
            wx.ID_ANY,
            value=original_text,
            style=wx.TE_MULTILINE,
        )
        self.alternative_editor.SetMinSize((480, 140))
        root.Add(self.alternative_editor, 2, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add((1, 1), 1)
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, _("Annulla"))
        self.save_button = wx.Button(self, wx.ID_OK, _("Salva alternativa"))
        buttons.Add(self.cancel_button, 0, wx.RIGHT, 8)
        buttons.Add(self.save_button, 0)
        root.Add(buttons, 0, wx.EXPAND | wx.ALL, 10)

        _apply_font(
            font_size,
            (
                self.original_label,
                self.original_text_ctrl,
                self.alternative_label,
                self.alternative_editor,
                self.cancel_button,
                self.save_button,
            ),
        )
        self.alternative_editor.Bind(wx.EVT_TEXT, self.OnAlternativeText)
        self.SetSizerAndFit(root)
        self.SetMinSize((520, 400))
        self.Layout()

    def OnAlternativeText(self, event):
        self.alternative_text = self.alternative_editor.GetValue()
        event.Skip()


class AlternativesDialog(wx.Dialog):
    def __init__(
        self,
        parent,
        current_text,
        alternatives,
        font_size=None,
        on_update=None,
    ):
        wx.Dialog.__init__(
            self,
            parent,
            wx.ID_ANY,
            _("Battute alternative"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.action = None
        self.selected_index = -1
        self.selected_text = ""
        self.alternatives = (
            alternatives if isinstance(alternatives, list) else list(alternatives or [])
        )
        self.on_update = on_update

        root = wx.BoxSizer(wx.VERTICAL)
        self.alternatives_label = wx.StaticText(
            self,
            wx.ID_ANY,
            _("Alternative salvate:"),
        )
        root.Add(self.alternatives_label, 0, wx.EXPAND | wx.ALL, 10)

        self.alternatives_list = wx.ListBox(
            self,
            wx.ID_ANY,
            choices=[
                self._alternative_label(index, alternative)
                for index, alternative in enumerate(self.alternatives)
            ],
        )
        self.alternatives_list.SetMinSize((500, 110))
        root.Add(self.alternatives_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.preview_label = wx.StaticText(
            self,
            wx.ID_ANY,
            _("Anteprima:"),
        )
        root.Add(self.preview_label, 0, wx.EXPAND | wx.ALL, 10)
        self.preview_text = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE,
        )
        self.preview_text.SetMinSize((500, 120))
        root.Add(self.preview_text, 2, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.update_button = wx.Button(self, wx.ID_ANY, _("Salva modifica"))
        self.swap_button = wx.Button(self, wx.ID_ANY, _("Scambia con selezionata"))
        self.delete_button = wx.Button(self, wx.ID_ANY, _("Elimina selezionata"))
        self.close_button = wx.Button(self, wx.ID_CANCEL, _("Chiudi"))
        buttons.Add(self.update_button, 0, wx.RIGHT, 8)
        buttons.Add(self.swap_button, 0, wx.RIGHT, 8)
        buttons.Add(self.delete_button, 0, wx.RIGHT, 8)
        buttons.Add((1, 1), 1)
        buttons.Add(self.close_button, 0)
        root.Add(buttons, 0, wx.EXPAND | wx.ALL, 10)

        controls = (
            self.alternatives_label,
            self.alternatives_list,
            self.preview_label,
            self.preview_text,
            self.update_button,
            self.swap_button,
            self.delete_button,
            self.close_button,
        )
        _apply_font(font_size, controls)
        self.update_button.Disable()
        self.swap_button.Disable()
        self.delete_button.Disable()
        self.alternatives_list.Bind(wx.EVT_LISTBOX, self.OnSelectAlternative)
        self.update_button.Bind(wx.EVT_BUTTON, self.OnSaveModification)
        self.swap_button.Bind(wx.EVT_BUTTON, self.OnSwap)
        self.delete_button.Bind(wx.EVT_BUTTON, self.OnDelete)

        self.SetSizerAndFit(root)
        self.SetMinSize((540, 410))
        self.Layout()

    @staticmethod
    def _alternative_label(index, alternative):
        preview = " ".join(str(alternative).split())
        if len(preview) > 100:
            preview = preview[:97] + "..."
        return "{}: {}".format(index + 1, preview)

    def OnSelectAlternative(self, event):
        index = self.alternatives_list.GetSelection()
        if 0 <= index < len(self.alternatives):
            self.preview_text.SetValue(str(self.alternatives[index]))
            self.selected_index = index
            self.selected_text = str(self.alternatives[index])
            self.update_button.Enable()
            self.swap_button.Enable()
            self.delete_button.Enable()
        event.Skip()

    def OnSaveModification(self, event=None):
        self._save_current_edit()

    def OnSwap(self, event):
        if not self._save_current_edit():
            return
        self._finish_action("swap")

    def OnDelete(self, event):
        self._finish_action("delete")

    def _finish_action(self, action):
        index = self.alternatives_list.GetSelection()
        if not 0 <= index < len(self.alternatives):
            return
        self.action = action
        self.selected_index = index
        self.EndModal(wx.ID_OK)

    def _save_current_edit(self):
        index = self.alternatives_list.GetSelection()
        if not 0 <= index < len(self.alternatives):
            return False
        new_text = self.preview_text.GetValue()
        if self.on_update is not None:
            self.on_update(index, new_text)
        self.alternatives[index] = new_text
        self.alternatives_list.SetString(
            index,
            self._alternative_label(index, new_text),
        )
        self.alternatives_list.SetSelection(index)
        self.action = "update"
        self.selected_index = index
        self.selected_text = new_text
        return True
