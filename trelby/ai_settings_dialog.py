import builtins
import os
import threading

import wx

import trelby.ai_config as ai_config
import trelby.ai_providers as ai_providers
import trelby.misc as misc


def _(text):
    translator = getattr(builtins, "_", None)
    return translator(text) if translator else text


class AISettingsDialog(wx.Dialog):
    def __init__(self, parent, settings_path=None):
        wx.Dialog.__init__(
            self,
            parent,
            wx.ID_ANY,
            _("AI & MCP Settings"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )

        self.settings_path = settings_path or os.path.join(
            misc.confPath, "ai_settings.json"
        )
        self.settings = ai_config.load_ai_settings(self.settings_path)
        self._closing = False
        self._busy = False
        self._url_by_provider = {
            "lmstudio": self.settings.lmstudio_url,
            "ollama": self.settings.ollama_url,
        }
        self._active_provider = self.settings.provider
        self._model_ids = []
        self._models_by_id = {}

        root = wx.BoxSizer(wx.VERTICAL)

        base_box = wx.StaticBox(self, wx.ID_ANY, _("Assistente AI"))
        base_sizer = wx.StaticBoxSizer(base_box, wx.VERTICAL)
        grid = wx.FlexGridSizer(0, 2, 8, 8)
        grid.AddGrowableCol(1, 1)

        self.enabled_checkbox = wx.CheckBox(
            base_box, wx.ID_ANY, _("Abilita Assistente AI")
        )
        self.enabled_checkbox.SetValue(self.settings.enabled)
        grid.Add(self.enabled_checkbox, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add((1, 1))

        grid.Add(
            wx.StaticText(base_box, wx.ID_ANY, _("Provider:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.provider_choice = wx.Choice(
            base_box,
            wx.ID_ANY,
            choices=["LM Studio", "Ollama"],
        )
        self.provider_choice.SetSelection(
            0 if self.settings.provider == "lmstudio" else 1
        )
        grid.Add(self.provider_choice, 1, wx.EXPAND)

        grid.Add(
            wx.StaticText(base_box, wx.ID_ANY, _("URL del server:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        url_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.url_entry = wx.TextCtrl(base_box, wx.ID_ANY)
        self.url_entry.SetValue(self._url_by_provider[self.settings.provider])
        url_sizer.Add(self.url_entry, 1, wx.EXPAND)
        self.refresh_button = wx.Button(
            base_box, wx.ID_ANY, _("Aggiorna modelli")
        )
        url_sizer.Add(self.refresh_button, 0, wx.LEFT, 6)
        grid.Add(url_sizer, 1, wx.EXPAND)

        grid.Add(
            wx.StaticText(base_box, wx.ID_ANY, _("Modello preferito:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.model_combo = wx.ComboBox(base_box, wx.ID_ANY, style=wx.CB_READONLY)
        grid.Add(self.model_combo, 1, wx.EXPAND)

        grid.Add(
            wx.StaticText(base_box, wx.ID_ANY, _("Gestione modello:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        model_buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.load_button = wx.Button(base_box, wx.ID_ANY, _("Carica modello"))
        self.unload_button = wx.Button(base_box, wx.ID_ANY, _("Scarica"))
        model_buttons.Add(self.load_button, 0, wx.RIGHT, 6)
        model_buttons.Add(self.unload_button, 0)
        grid.Add(model_buttons, 1, wx.EXPAND)

        grid.Add(
            wx.StaticText(base_box, wx.ID_ANY, _("Profilo contesto:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.context_choice = wx.Choice(
            base_box,
            wx.ID_ANY,
            choices=[
                _("Compatto (veloce / poca RAM)"),
                _("Bilanciato"),
                _("Esteso"),
            ],
        )
        self.context_choice.SetSelection(
            {"compact": 0, "balanced": 1, "extended": 2}[
                self.settings.context_profile
            ]
        )
        grid.Add(self.context_choice, 1, wx.EXPAND)

        grid.Add(
            wx.StaticText(base_box, wx.ID_ANY, _("Stato:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.provider_status = wx.TextCtrl(
            base_box,
            wx.ID_ANY,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.provider_status.SetMinSize((-1, 60))
        grid.Add(self.provider_status, 1, wx.EXPAND)

        base_sizer.Add(grid, 1, wx.EXPAND | wx.ALL, 8)
        root.Add(base_sizer, 0, wx.EXPAND | wx.ALL, 8)

        self.advanced_pane = wx.CollapsiblePane(
            self, wx.ID_ANY, _("Impostazioni avanzate (MCP)")
        )
        advanced_contents = self.advanced_pane.GetPane()
        advanced_box = wx.StaticBox(
            advanced_contents, wx.ID_ANY, _("Server MCP locale")
        )
        advanced_sizer = wx.StaticBoxSizer(advanced_box, wx.VERTICAL)
        advanced_grid = wx.FlexGridSizer(0, 2, 8, 8)
        advanced_grid.AddGrowableCol(1, 1)

        self.mcp_enabled_checkbox = wx.CheckBox(
            advanced_box, wx.ID_ANY, _("Abilita server MCP locale")
        )
        self.mcp_enabled_checkbox.SetValue(self.settings.mcp_enabled)
        advanced_grid.Add(self.mcp_enabled_checkbox, 0, wx.ALIGN_CENTER_VERTICAL)
        advanced_grid.Add((1, 1))

        advanced_grid.Add(
            wx.StaticText(advanced_box, wx.ID_ANY, _("Host MCP:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.mcp_host_entry = wx.TextCtrl(advanced_box, wx.ID_ANY)
        self.mcp_host_entry.SetValue(self.settings.mcp_host)
        advanced_grid.Add(self.mcp_host_entry, 1, wx.EXPAND)

        advanced_grid.Add(
            wx.StaticText(advanced_box, wx.ID_ANY, _("Porta MCP:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.mcp_port_entry = wx.SpinCtrl(
            advanced_box,
            wx.ID_ANY,
            min=1,
            max=65535,
        )
        self.mcp_port_entry.SetValue(self.settings.mcp_port)
        advanced_grid.Add(self.mcp_port_entry, 1, wx.EXPAND)

        advanced_grid.Add(
            wx.StaticText(advanced_box, wx.ID_ANY, _("URL MCP da copiare:")),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.mcp_url_entry = wx.TextCtrl(
            advanced_box, wx.ID_ANY, style=wx.TE_READONLY
        )
        advanced_grid.Add(self.mcp_url_entry, 1, wx.EXPAND)
        advanced_sizer.Add(advanced_grid, 1, wx.EXPAND | wx.ALL, 8)
        root.Add(self.advanced_pane, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        advanced_contents.SetSizer(advanced_sizer)
        self._update_mcp_url()

        buttons = wx.StdDialogButtonSizer()
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, _("Annulla"))
        self.save_button = wx.Button(self, wx.ID_OK, _("Salva"))
        buttons.AddButton(self.cancel_button)
        buttons.AddButton(self.save_button)
        buttons.Realize()
        root.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)

        self.SetSizerAndFit(root)
        self.SetMinSize((520, -1))

        self.Bind(wx.EVT_CHOICE, self.OnProviderChanged, id=self.provider_choice.GetId())
        self.Bind(wx.EVT_TEXT, self.OnURLChanged, id=self.url_entry.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnRefreshModels, id=self.refresh_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnLoadModel, id=self.load_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnUnloadModel, id=self.unload_button.GetId())
        self.Bind(wx.EVT_COMBOBOX, self.OnModelChanged, id=self.model_combo.GetId())
        self.Bind(wx.EVT_TEXT, self.OnMCPSettingsChanged, id=self.mcp_host_entry.GetId())
        self.Bind(
            wx.EVT_SPINCTRL,
            self.OnMCPSettingsChanged,
            id=self.mcp_port_entry.GetId(),
        )
        self.Bind(
            wx.EVT_COLLAPSIBLEPANE_CHANGED,
            self.OnAdvancedPaneChanged,
            id=self.advanced_pane.GetId(),
        )
        self.Bind(wx.EVT_BUTTON, self.OnSave, id=self.save_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnCancel, id=self.cancel_button.GetId())
        self.Bind(wx.EVT_CLOSE, self.OnClose)
        self.OnModelChanged()

    def _provider(self):
        return "lmstudio" if self.provider_choice.GetSelection() == 0 else "ollama"

    def _selected_model(self):
        selection = self.model_combo.GetSelection()
        if selection < 0 or selection >= len(self._model_ids):
            return ""
        return self._model_ids[selection]

    def _update_model_buttons(self):
        enabled = not self._busy and bool(self._selected_model())
        self.load_button.Enable(enabled)
        self.unload_button.Enable(enabled)

    def _update_mcp_url(self, event=None):
        host = self.mcp_host_entry.GetValue().strip()
        port = self.mcp_port_entry.GetValue()
        self.mcp_url_entry.SetValue("http://{}:{}/sse".format(host, port))

    def _set_busy(self, busy):
        self._busy = busy
        self.refresh_button.Enable(not busy)
        self._update_model_buttons()

    def OnProviderChanged(self, event=None):
        previous_provider = getattr(self, "_active_provider", self._provider())
        if hasattr(self, "url_entry"):
            self._url_by_provider[previous_provider] = self.url_entry.GetValue().strip()
        self._active_provider = self._provider()
        self.url_entry.SetValue(self._url_by_provider[self._active_provider])
        self._model_ids = []
        self._models_by_id = {}
        self.model_combo.SetItems([])
        self._update_model_buttons()
        self.provider_status.SetValue("")

    def OnURLChanged(self, event=None):
        self._url_by_provider[self._provider()] = self.url_entry.GetValue().strip()

    def OnModelChanged(self, event=None):
        self._update_model_buttons()

    def OnMCPSettingsChanged(self, event=None):
        self._update_mcp_url()

    def OnAdvancedPaneChanged(self, event=None):
        self.Layout()
        self.Fit()

    def OnRefreshModels(self, event=None):
        if self._busy:
            return

        provider = self._provider()
        current_url = self.url_entry.GetValue().strip()
        urls = dict(self._url_by_provider)
        urls[provider] = current_url
        selected_model = self._selected_model() or self.settings.model_id
        self._set_busy(True)
        self.provider_status.SetValue(_("Ricerca dei modelli in corso..."))

        def worker():
            try:
                statuses = ai_providers.discover_providers(
                    lmstudio_url=urls["lmstudio"],
                    ollama_url=urls["ollama"],
                    timeout=2.0,
                )
                wx.CallAfter(
                    self._OnDiscoveryComplete,
                    statuses,
                    None,
                    provider,
                    current_url,
                    selected_model,
                )
            except Exception as exc:
                wx.CallAfter(
                    self._OnDiscoveryComplete,
                    None,
                    str(exc),
                    provider,
                    current_url,
                    selected_model,
                )

        threading.Thread(target=worker, daemon=True).start()

    def _OnDiscoveryComplete(
        self, statuses, error, provider, base_url, selected_model
    ):
        if self._closing:
            return
        self._set_busy(False)
        if error:
            self.provider_status.SetValue(
                _("Impossibile aggiornare i modelli: {}").format(error)
            )
            return

        status = next((item for item in statuses if item.provider == provider), None)
        if status is None or not status.reachable:
            message = status.error if status else _("Provider non disponibile.")
            self.provider_status.SetValue(message)
            self._model_ids = []
            self._models_by_id = {}
            self.model_combo.SetItems([])
            self._update_model_buttons()
            return

        self._model_ids = [model.id for model in status.models]
        self._models_by_id = {model.id: model for model in status.models}
        labels = [
            model.id + (_(" (caricato)") if model.loaded else "")
            for model in status.models
        ]
        self.model_combo.SetItems(labels)
        if selected_model in self._model_ids:
            self.model_combo.SetSelection(self._model_ids.index(selected_model))
        elif self._model_ids:
            self.model_combo.SetSelection(0)
        self.provider_status.SetValue(
            _("{} modelli disponibili presso {}").format(
                len(status.models), base_url
            )
        )
        self._update_model_buttons()

    def OnLoadModel(self, event=None):
        self._run_model_action("load")

    def OnUnloadModel(self, event=None):
        self._run_model_action("unload")

    def _run_model_action(self, action):
        if self._busy:
            return
        provider = self._provider()
        base_url = self.url_entry.GetValue().strip()
        model_id = self._selected_model()
        if not model_id:
            return
        model = self._models_by_id.get(model_id)
        instance_id = (
            model.instance_id
            if provider == "lmstudio" and model is not None
            else None
        )

        self._set_busy(True)
        self.provider_status.SetValue(
            _("Operazione sul modello in corso...")
        )

        def worker():
            try:
                if action == "load":
                    ai_providers.load_model(provider, base_url, model_id)
                else:
                    kwargs = {}
                    if instance_id:
                        kwargs["instance_id"] = instance_id
                    ai_providers.unload_model(
                        provider,
                        base_url,
                        model_id,
                        **kwargs,
                    )
                error = None
            except Exception as exc:
                error = str(exc)
            wx.CallAfter(self._OnModelActionComplete, action, error)

        threading.Thread(target=worker, daemon=True).start()

    def _OnModelActionComplete(self, action, error):
        if self._closing:
            return
        self._set_busy(False)
        if error:
            self.provider_status.SetValue(
                _("Operazione non riuscita: {}").format(error)
            )
            return
        label = _("Modello caricato.") if action == "load" else _("Modello scaricato.")
        self.provider_status.SetValue(label)
        self.OnRefreshModels()

    def _settings_from_controls(self):
        provider = self._provider()
        self._url_by_provider[provider] = self.url_entry.GetValue().strip()
        return ai_config.AISettings(
            enabled=self.enabled_checkbox.IsChecked(),
            provider=provider,
            lmstudio_url=self._url_by_provider["lmstudio"],
            ollama_url=self._url_by_provider["ollama"],
            model_id=self._selected_model() or self.settings.model_id,
            context_profile=("compact", "balanced", "extended")[
                self.context_choice.GetSelection()
            ],
            mcp_enabled=self.mcp_enabled_checkbox.IsChecked(),
            mcp_host=self.mcp_host_entry.GetValue().strip(),
            mcp_port=self.mcp_port_entry.GetValue(),
        )

    def OnSave(self, event=None):
        try:
            settings = self._settings_from_controls()
            ai_config.save_ai_settings(settings, self.settings_path)
        except (OSError, ValueError) as exc:
            wx.MessageBox(
                _("Impossibile salvare le impostazioni:\n{}").format(exc),
                _("Errore"),
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self.settings = settings
        self._closing = True
        self.EndModal(wx.ID_OK)

    def OnCancel(self, event=None):
        self._closing = True
        self.EndModal(wx.ID_CANCEL)

    def OnClose(self, event):
        self._closing = True
        event.Skip()
