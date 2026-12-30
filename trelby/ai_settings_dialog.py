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
    def __init__(self, parent, settings_path=None, font_size=None):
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
            "openai_compatible": self.settings.custom_base_url,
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
            choices=[
                "LM Studio",
                "Ollama",
                _("OpenAI-Compatible (Custom / Cloud)"),
            ],
        )
        self.provider_choice.SetSelection(
            ("lmstudio", "ollama", "openai_compatible").index(
                self.settings.provider
            )
        )
        grid.Add(self.provider_choice, 1, wx.EXPAND)

        self.url_label = wx.StaticText(base_box, wx.ID_ANY, _("URL del server:"))
        grid.Add(self.url_label, 0, wx.ALIGN_CENTER_VERTICAL)
        url_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.url_entry = wx.TextCtrl(base_box, wx.ID_ANY)
        initial_url = (
            self.settings.custom_base_url
            if self.settings.provider == "openai_compatible"
            else self._url_by_provider[self.settings.provider]
        )
        self.url_entry.SetValue(initial_url)
        url_sizer.Add(self.url_entry, 1, wx.EXPAND)
        self.refresh_button = wx.Button(
            base_box, wx.ID_ANY, _("Aggiorna modelli")
        )
        url_sizer.Add(self.refresh_button, 0, wx.LEFT, 6)
        grid.Add(url_sizer, 1, wx.EXPAND)

        self.custom_url_label = wx.StaticText(
            base_box, wx.ID_ANY, _("Base URL (OpenAI-Compatible):")
        )
        grid.Add(self.custom_url_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.custom_base_url_entry = wx.TextCtrl(base_box, wx.ID_ANY)
        self.custom_base_url_entry.SetValue(self.settings.custom_base_url)
        self.custom_base_url_entry.SetHint(
            _("http://localhost:8080/v1 oppure https://openrouter.ai/api/v1")
        )
        grid.Add(self.custom_base_url_entry, 1, wx.EXPAND)

        self.api_key_label = wx.StaticText(
            base_box, wx.ID_ANY, _("API Key (opzionale):")
        )
        grid.Add(self.api_key_label, 0, wx.ALIGN_CENTER_VERTICAL)
        api_key_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.api_key_entry = wx.TextCtrl(
            base_box,
            wx.ID_ANY,
            style=wx.TE_PASSWORD,
        )
        self.api_key_entry.SetHint(
            _("Lascia vuoto per mantenere la chiave corrente")
        )
        api_key_sizer.Add(self.api_key_entry, 1, wx.EXPAND)
        self.remove_api_key_button = wx.Button(
            base_box, wx.ID_ANY, _("Rimuovi chiave")
        )
        api_key_sizer.Add(self.remove_api_key_button, 0, wx.LEFT, 6)
        grid.Add(api_key_sizer, 1, wx.EXPAND)

        self.api_key_source_label = wx.StaticText(base_box, wx.ID_ANY, "")
        grid.Add(self.api_key_source_label, 0, wx.EXPAND)
        grid.Add((1, 1))
        self.keyring_note_label = wx.StaticText(base_box, wx.ID_ANY, "")
        grid.Add(self.keyring_note_label, 0, wx.EXPAND)
        grid.Add((1, 1))

        self.server_defaults_checkbox = wx.CheckBox(base_box, wx.ID_ANY, "")
        self.server_defaults_checkbox.SetValue(self.settings.use_server_defaults)
        self.server_defaults_label = wx.StaticText(
            base_box,
            wx.ID_ANY,
            _("Usa parametri del server (non inviare temperature / num_ctx)"),
        )
        self.server_defaults_label.Wrap(240)
        server_defaults_tooltip = _(
            "Lascia che il server usi i parametri già configurati per il "
            "modello invece di sovrascriverli con temperature o num_ctx."
        )
        self.server_defaults_checkbox.SetToolTip(server_defaults_tooltip)
        self.server_defaults_label.SetToolTip(server_defaults_tooltip)
        self.server_defaults_label.Bind(
            wx.EVT_LEFT_DOWN, self.OnServerDefaultsLabelClick
        )
        server_defaults_sizer = wx.BoxSizer(wx.HORIZONTAL)
        server_defaults_sizer.Add(
            self.server_defaults_checkbox,
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            6,
        )
        server_defaults_sizer.Add(
            self.server_defaults_label,
            1,
            wx.EXPAND,
        )
        grid.Add(server_defaults_sizer, 1, wx.EXPAND)
        grid.Add((1, 1))

        self.context_length_label = wx.StaticText(
            base_box, wx.ID_ANY, _("Contesto rilevato: non dichiarato dal server")
        )
        grid.Add(self.context_length_label, 0, wx.EXPAND)
        grid.Add((1, 1))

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
        self.provider_status = wx.StaticText(
            base_box,
            wx.ID_ANY,
            "",
        )
        grid.Add(self.provider_status, 1, wx.EXPAND)
        self._base_grid = grid
        self._base_sizer = base_sizer
        self._url_sizer = url_sizer
        self._api_key_sizer = api_key_sizer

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

        self._apply_accessible_font(font_size)
        self.SetSizerAndFit(root)
        
        # --- MODIFICA: Calcolo automatico della larghezza della finestra ---
        # Leggi la larghezza utile del monitor
        try:
            display = wx.Display(wx.Display.GetFromWindow(self))
            screen_width = display.GetClientArea().width
        except:
            # Fallback a wx.GetDisplaySize() in caso di errore
            screen_width = wx.GetDisplaySize()[0]
        
            # Calculate a comfortable target width without exceeding the display area.
        best_w = self.GetBestSize().width  # Minimum natural width required by the sizer layout.
        max_w = max(320, screen_width - 40)  # Reserve a 40px safety margin from the screen edges.
        target_w = max(best_w, int(screen_width * 0.50), 680)  # Aim for at least 50% of screen width or 680px.
        target_w = min(target_w, max_w, int(screen_width * 0.90))  # Cap width to 90% of screen width to avoid overflow.

        
        best_h = self.GetBestSize().height
        
        # Imposta dimensioni minime e fisse
        self.SetMinSize((target_w, best_h))
        self.SetSize((target_w, best_h))
        
        # Applica layout e centra sulla finestra padre
        self.Layout()
        self.CentreOnParent()
        
        # Applica Wrap ai text statici lunghi per evitare di uscire dai bordi
        for child in self.GetChildren():
            if isinstance(child, wx.StaticText) and child.GetLabel():
                # Verifica se il testo è troppo lungo
                if child.GetBestSize().width > target_w - 60:
                    child.Wrap(target_w - 60)
        # --- FINE MODIFICA ---

        self.Bind(wx.EVT_CHOICE, self.OnProviderChanged, id=self.provider_choice.GetId())
        self.Bind(wx.EVT_TEXT, self.OnURLChanged, id=self.url_entry.GetId())
        self.Bind(
            wx.EVT_TEXT,
            self.OnCustomURLChanged,
            id=self.custom_base_url_entry.GetId(),
        )
        self.Bind(wx.EVT_BUTTON, self.OnRefreshModels, id=self.refresh_button.GetId())
        self.Bind(
            wx.EVT_BUTTON,
            self.OnRemoveAPIKey,
            id=self.remove_api_key_button.GetId(),
        )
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
        self._refresh_api_key_status()
        self._update_provider_controls()
        self.OnModelChanged()

    def _provider(self):
        providers = ("lmstudio", "ollama", "openai_compatible")
        selection = self.provider_choice.GetSelection()
        if not 0 <= selection < len(providers):
            return "lmstudio"
        return providers[selection]

    def OnServerDefaultsLabelClick(self, event):
        self.server_defaults_checkbox.SetValue(
            not self.server_defaults_checkbox.GetValue()
        )
        event.Skip()

    def _apply_accessible_font(self, font_size):
        if (
            isinstance(font_size, bool)
            or not isinstance(font_size, (int, float))
        ):
            return
        point_size = max(10, min(24, int(round(font_size))))

        def apply_to_children(window):
            for child in window.GetChildren():
                font = child.GetFont()
                font.SetPointSize(point_size)
                child.SetFont(font)
                apply_to_children(child)

        apply_to_children(self)

    def _update_provider_controls(self):
        custom = self._provider() == "openai_compatible"
        # --- MODIFICA: Aggiornamento visibilità usando Show() sui controlli direttamente ---
        self.url_label.Show(not custom)
        self._url_sizer.Show(not custom)
        self.custom_url_label.Show(custom)
        self.custom_base_url_entry.Show(custom)
        self.api_key_label.Show(custom)
        self._api_key_sizer.Show(custom)
        self.api_key_source_label.Show(custom)
        self.keyring_note_label.Show(custom)
        self.server_defaults_checkbox.Show(True)
        self.context_length_label.Show(True)
        # --- FINE MODIFICA ---

        self.url_entry.Enable(not custom)
        self.custom_base_url_entry.Enable(custom)
        self.api_key_entry.Enable(custom)
        self.remove_api_key_button.Enable(
            custom and ai_config.is_keyring_available()
        )
        self.load_button.Enable(not custom and not self._busy)
        self.unload_button.Enable(not custom and not self._busy)
        self._base_grid.Layout()
        self._base_sizer.Layout()
        self.Layout()
        # --- MODIFICA: Rimozione di self.Fit() ---
        # self.Fit()
        # --- FINE MODIFICA ---

    def _refresh_api_key_status(self, message=None):
        _api_key, source = ai_config.get_api_key()
        if source == "env":
            label = _("Chiave letta dalla variabile TRELBY_AI_API_KEY")
        elif source == "keyring":
            label = _("Chiave salvata nel portachiavi di sistema")
        else:
            label = _("Nessuna chiave salvata")
        self.api_key_source_label.SetLabel(label)

        if message:
            note = message
        elif not ai_config.is_keyring_available():
            note = _(
                "Salvataggio nel portachiavi non disponibile. Esegui "
                "pip install keyring oppure usa TRELBY_AI_API_KEY."
            )
        else:
            note = ""
        self.keyring_note_label.SetLabel(note)
        self.remove_api_key_button.Enable(
            self._provider() == "openai_compatible"
            and ai_config.is_keyring_available()
        )

    def _selected_model(self):
        selection = self.model_combo.GetSelection()
        if selection < 0 or selection >= len(self._model_ids):
            return ""
        return self._model_ids[selection]

    def _update_model_buttons(self):
        enabled = (
            not self._busy
            and self._provider() != "openai_compatible"
            and bool(self._selected_model())
        )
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
        if previous_provider == "openai_compatible":
            self._url_by_provider[previous_provider] = (
                self.custom_base_url_entry.GetValue().strip()
            )
        elif hasattr(self, "url_entry"):
            self._url_by_provider[previous_provider] = self.url_entry.GetValue().strip()
        self._active_provider = self._provider()
        if self._active_provider == "openai_compatible":
            self.custom_base_url_entry.SetValue(
                self._url_by_provider[self._active_provider]
            )
        else:
            self.url_entry.SetValue(self._url_by_provider[self._active_provider])
        self._model_ids = []
        self._models_by_id = {}
        self.model_combo.SetItems([])
        self.context_length_label.SetLabel(
            _("Contesto rilevato: non dichiarato dal server")
        )
        self._update_model_buttons()
        self._update_provider_controls()
        self.provider_status.SetLabel("")

    def OnURLChanged(self, event=None):
        provider = self._provider()
        if provider != "openai_compatible":
            self._url_by_provider[provider] = self.url_entry.GetValue().strip()

    def OnCustomURLChanged(self, event=None):
        if self._provider() == "openai_compatible":
            self._url_by_provider["openai_compatible"] = (
                self.custom_base_url_entry.GetValue().strip()
            )

    def OnRemoveAPIKey(self, event=None):
        if not ai_config.delete_api_key():
            self._refresh_api_key_status(
                _(
                    "Impossibile rimuovere la chiave dal portachiavi. "
                    "Controlla il backend keyring."
                )
            )
            return
        self.api_key_entry.Clear()
        self._refresh_api_key_status()

    def OnModelChanged(self, event=None):
        self._update_model_buttons()
        model = self._models_by_id.get(self._selected_model())
        self.context_length_label.SetLabel(
            _("Contesto rilevato: {} token").format(model.context_length)
            if model and model.context_length
            else _("Contesto rilevato: non dichiarato dal server")
        )

    def OnMCPSettingsChanged(self, event=None):
        self._update_mcp_url()

    def OnAdvancedPaneChanged(self, event=None):
        self.Layout()
        self.Fit()

    def OnRefreshModels(self, event=None):
        if self._busy:
            return

        provider = self._provider()
        current_url = (
            self.custom_base_url_entry.GetValue().strip()
            if provider == "openai_compatible"
            else self.url_entry.GetValue().strip()
        )
        if provider == "openai_compatible" and not current_url:
            self.provider_status.SetLabel(_("Inserisci una Base URL valida."))
            return
        urls = dict(self._url_by_provider)
        urls[provider] = current_url
        selected_model = self._selected_model() or self.settings.model_id
        entered_api_key = self.api_key_entry.GetValue()
        self._set_busy(True)
        self.provider_status.SetLabel(_("Ricerca dei modelli in corso..."))

        def worker():
            try:
                api_key = entered_api_key
                if provider == "openai_compatible" and not api_key:
                    api_key = ai_config.get_api_key()[0]
                statuses = ai_providers.discover_providers(
                    lmstudio_url=urls["lmstudio"],
                    ollama_url=urls["ollama"],
                    timeout=2.0,
                    custom_base_url=(
                        current_url if provider == "openai_compatible" else ""
                    ),
                    api_key=api_key,
                )
                provider_status = next(
                    (
                        item
                        for item in statuses
                        if item.provider == provider and item.reachable
                    ),
                    None,
                )
                target_model_id = selected_model
                if (
                    provider_status
                    and not any(
                        model.id == target_model_id
                        for model in provider_status.models
                    )
                    and provider_status.models
                ):
                    target_model_id = provider_status.models[0].id
                selected_model_info = (
                    next(
                        (
                            model
                            for model in provider_status.models
                            if model.id == target_model_id
                        ),
                        None,
                    )
                    if provider_status
                    else None
                )
                context_length = (
                    selected_model_info.context_length
                    if selected_model_info
                    else None
                )
                if target_model_id and context_length is None:
                    context_length = ai_providers.fetch_model_context_length(
                        provider,
                        current_url,
                        target_model_id,
                        api_key=api_key,
                        timeout=2.0,
                    )
                wx.CallAfter(
                    self._OnDiscoveryComplete,
                    statuses,
                    None,
                    provider,
                    current_url,
                    selected_model,
                    context_length,
                )
            except Exception as exc:
                wx.CallAfter(
                    self._OnDiscoveryComplete,
                    None,
                    str(exc),
                    provider,
                    current_url,
                    selected_model,
                    None,
                )

        threading.Thread(target=worker, daemon=True).start()

    def _OnDiscoveryComplete(
        self,
        statuses,
        error,
        provider,
        base_url,
        selected_model,
        context_length=None,
    ):
        if self._closing:
            return
        self._set_busy(False)
        if error:
            self.provider_status.SetLabel(
                _("Impossibile aggiornare i modelli: {}").format(error)
            )
            self.context_length_label.SetLabel(
                _("Contesto rilevato: non dichiarato dal server")
            )
            return

        status = next((item for item in statuses if item.provider == provider), None)
        if status is None or not status.reachable:
            message = status.error if status else _("Provider non disponibile.")
            self.provider_status.SetLabel(message)
            self._model_ids = []
            self._models_by_id = {}
            self.model_combo.SetItems([])
            self.context_length_label.SetLabel(
                _("Contesto rilevato: non dichiarato dal server")
            )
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
        self.provider_status.SetLabel(
            _("{} modelli disponibili presso {}").format(
                len(status.models), base_url
            )
        )
        self.context_length_label.SetLabel(
            _("Contesto rilevato: {} token").format(context_length)
            if context_length
            else _("Contesto rilevato: non dichiarato dal server")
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
        if provider == "openai_compatible":
            return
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
        self.provider_status.SetLabel(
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
            self.provider_status.SetLabel(
                _("Operazione non riuscita: {}").format(error)
            )
            return
        label = _("Modello caricato.") if action == "load" else _("Modello scaricato.")
        self.provider_status.SetLabel(label)
        self.OnRefreshModels()

    def _settings_from_controls(self):
        provider = self._provider()
        if provider == "openai_compatible":
            self._url_by_provider[provider] = (
                self.custom_base_url_entry.GetValue().strip()
            )
        else:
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
            custom_base_url=self._url_by_provider["openai_compatible"],
            use_server_defaults=self.server_defaults_checkbox.IsChecked(),
        )

    def OnSave(self, event=None):
        keyring_warning = None
        try:
            settings = self._settings_from_controls()
            entered_api_key = self.api_key_entry.GetValue()
            if entered_api_key:
                saved, message = ai_config.set_api_key(entered_api_key)
                self.api_key_entry.Clear()
                if not saved:
                    keyring_warning = message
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
        self._refresh_api_key_status(keyring_warning)
        if keyring_warning:
            wx.MessageBox(
                keyring_warning,
                _("Chiave API non salvata"),
                wx.OK | wx.ICON_WARNING,
                self,
            )
        self._closing = True
        self.EndModal(wx.ID_OK)

    def OnCancel(self, event=None):
        self._closing = True
        self.EndModal(wx.ID_CANCEL)

    def OnClose(self, event):
        self._closing = True
        event.Skip()
