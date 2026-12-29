import builtins
import threading
import time

import wx

import trelby.ai_config as ai_config
import trelby.ai_providers as ai_providers
import trelby.ai_rewrite as ai_rewrite


GENERATION_TIMEOUT = 45.0
PREVIEW_MAX_CHARS = 1000


def _(text):
    translator = getattr(builtins, "_", None)
    return translator(text) if translator else text


class AIRewriteDialog(wx.Dialog):
    def __init__(
        self,
        parent,
        selected_lines,
        default_line_type,
        settings,
        scene_header=None,
        character_samples=None,
    ):
        wx.Dialog.__init__(
            self,
            parent,
            wx.ID_ANY,
            _("Riscrivi con AI"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )

        self.selected_lines = list(selected_lines)
        self.default_line_type = default_line_type
        self.settings = settings
        self.scene_header = scene_header
        self.character_samples = character_samples or []
        self.context_budget = ai_config.get_context_budget(settings.context_profile)
        self.blocks = None
        self._model_options = []
        self._busy = False
        self._discovering = True
        self._closing = False
        self._request_id = 0
        self._cancel_event = None
        self._generation_started = None

        root = wx.BoxSizer(wx.VERTICAL)

        root.Add(
            wx.StaticText(self, wx.ID_ANY, _("Testo selezionato:")),
            0,
            wx.LEFT | wx.RIGHT | wx.TOP,
            10,
        )
        self.selection_preview = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        preview = "\n".join(line["text"] for line in self.selected_lines)
        if len(preview) > PREVIEW_MAX_CHARS:
            preview = preview[:PREVIEW_MAX_CHARS].rstrip() + "\n…"
        self.selection_preview.SetValue(preview)
        self.selection_preview.SetMinSize((500, 70))
        root.Add(self.selection_preview, 0, wx.EXPAND | wx.ALL, 10)

        model_sizer = wx.BoxSizer(wx.HORIZONTAL)
        model_sizer.Add(
            wx.StaticText(self, wx.ID_ANY, _("Modello:")),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            8,
        )
        self.model_choice = wx.ComboBox(self, wx.ID_ANY, style=wx.CB_READONLY)
        model_sizer.Add(self.model_choice, 1, wx.EXPAND)
        root.Add(model_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        root.Add(
            wx.StaticText(self, wx.ID_ANY, _("Istruzione:")),
            0,
            wx.LEFT | wx.RIGHT,
            10,
        )
        preset_sizer = wx.BoxSizer(wx.HORIZONTAL)
        presets = (
            (_("Più incisiva"), "Rendila più incisiva e diretta."),
            (_("Più lunga"), "Sviluppala un po' di più senza aggiungere fatti."),
            (_("Alternativa"), "Proponi una variante originale mantenendo il senso."),
            (_("Più ironica"), "Rendila più ironica, senza forzare la battuta."),
        )
        self.preset_buttons = []
        for label, instruction in presets:
            button = wx.Button(self, wx.ID_ANY, label)
            self.preset_buttons.append(button)
            preset_sizer.Add(button, 0, wx.RIGHT, 5)
            self.Bind(
                wx.EVT_BUTTON,
                lambda event, value=instruction: self.instruction_entry.SetValue(
                    value
                ),
                id=button.GetId(),
            )
        root.Add(preset_sizer, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)

        self.instruction_entry = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE,
            size=(500, 65),
        )
        root.Add(self.instruction_entry, 0, wx.EXPAND | wx.ALL, 10)

        root.Add(
            wx.StaticText(self, wx.ID_ANY, _("Anteprima riscrittura:")),
            0,
            wx.LEFT | wx.RIGHT,
            10,
        )
        self.result_preview = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.result_preview.SetMinSize((500, 100))
        root.Add(self.result_preview, 1, wx.EXPAND | wx.ALL, 10)

        self.status_label = wx.StaticText(self, wx.ID_ANY, "")
        root.Add(self.status_label, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        self.status_text = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.status_text.SetMinSize((-1, 55))
        root.Add(self.status_text, 0, wx.EXPAND | wx.ALL, 10)

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add((1, 1), 1)
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, _("Annulla"))
        self.generate_button = wx.Button(self, wx.ID_ANY, _("Genera"))
        self.apply_button = wx.Button(self, wx.ID_OK, _("Applica"))
        self.apply_button.Disable()
        button_sizer.Add(self.cancel_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.generate_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.apply_button, 0)
        root.Add(button_sizer, 0, wx.EXPAND | wx.ALL, 10)

        self.SetSizerAndFit(root)
        self.SetMinSize((620, 560))

        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.OnTimer, id=self.timer.GetId())
        self.Bind(wx.EVT_COMBOBOX, self.OnModelChanged, id=self.model_choice.GetId())
        self.Bind(wx.EVT_TEXT, self.OnInstructionChanged, id=self.instruction_entry.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnGenerate, id=self.generate_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnApply, id=self.apply_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnCancel, id=self.cancel_button.GetId())
        self.Bind(wx.EVT_CLOSE, self.OnClose)

        self._update_controls()
        self._discover_models()

    def _selected_model(self):
        selection = self.model_choice.GetSelection()
        if selection < 0 or selection >= len(self._model_options):
            return None
        return self._model_options[selection]

    def _update_controls(self):
        self.model_choice.Enable(not self._busy and not self._discovering)
        self.instruction_entry.Enable(not self._busy)
        for button in self.preset_buttons:
            button.Enable(not self._busy)
        self.generate_button.Enable(
            not self._busy
            and not self._discovering
            and self._selected_model() is not None
            and bool(self.instruction_entry.GetValue().strip())
        )
        self.apply_button.Enable(not self._busy and self.blocks is not None)
        self.cancel_button.Enable(True)

    def _discover_models(self):
        self.status_text.SetValue(_("Ricerca dei modelli locali in corso..."))
        lmstudio_url = self.settings.lmstudio_url
        ollama_url = self.settings.ollama_url

        def worker():
            try:
                statuses = ai_providers.discover_providers(
                    lmstudio_url=lmstudio_url,
                    ollama_url=ollama_url,
                    timeout=2.0,
                )
                wx.CallAfter(self._OnModelsDiscovered, statuses, None)
            except Exception as exc:
                wx.CallAfter(self._OnModelsDiscovered, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _OnModelsDiscovered(self, statuses, error):
        if self._closing:
            return
        self._discovering = False
        if error:
            self.status_text.SetValue(ai_rewrite.classify_ai_error(RuntimeError(error)))
            self._update_controls()
            return

        options = []
        for status in statuses:
            if status.reachable:
                options.extend(
                    (status.provider, status.base_url, model)
                    for model in status.models
                )
        options.sort(
            key=lambda option: (
                not option[2].loaded,
                option[0] != self.settings.provider,
                option[2].id.casefold(),
            )
        )
        self._model_options = options
        self.model_choice.SetItems(
            [
                "{} — {}{}".format(
                    "LM Studio" if provider == "lmstudio" else "Ollama",
                    model.id,
                    _(" (caricato)") if model.loaded else "",
                )
                for provider, _, model in options
            ]
        )

        selected = next(
            (
                index
                for index, (provider, _, model) in enumerate(options)
                if model.id == self.settings.model_id
                and provider == self.settings.provider
            ),
            None,
        )
        if selected is None and options:
            selected = 0
        if selected is not None:
            self.model_choice.SetSelection(selected)

        if options:
            self.status_text.SetValue(
                _("{} modelli disponibili; quelli caricati sono in cima.").format(
                    len(options)
                )
            )
        else:
            self.status_text.SetValue(
                _(
                    "Nessun modello disponibile. Avvia LM Studio o Ollama e carica "
                    "un modello."
                )
            )
        self._update_controls()

    def OnModelChanged(self, event=None):
        self._update_controls()

    def OnInstructionChanged(self, event=None):
        self._update_controls()

    def OnTimer(self, event=None):
        if self._generation_started is None or self._closing:
            return
        elapsed = int(time.monotonic() - self._generation_started)
        self.status_label.SetLabel(
            _("Elaborazione in corso... {}s").format(elapsed)
        )

    def OnGenerate(self, event=None):
        if self._busy:
            return
        selected_model = self._selected_model()
        if selected_model is None:
            self.status_text.SetValue(_("Seleziona un modello disponibile."))
            return

        if len(self.selected_lines) > self.context_budget["max_lines"]:
            self.status_text.SetValue(
                _(
                    "La selezione supera il limite del profilo contesto. Accorciala "
                    "oppure scegli un profilo più esteso nelle impostazioni AI."
                )
            )
            return

        provider, base_url, model = selected_model
        try:
            system_prompt, user_prompt = ai_rewrite.build_rewrite_prompts(
                self.selected_lines,
                self.instruction_entry.GetValue(),
                character_samples=self.character_samples[
                    : self.context_budget["sample_limit"]
                ],
                scene_header=self.scene_header,
                max_chars=self.context_budget["max_lines"] * 400,
            )
        except ValueError as exc:
            self.status_text.SetValue(ai_rewrite.classify_ai_error(exc))
            return

        self._request_id += 1
        request_id = self._request_id
        cancelled = threading.Event()
        self._cancel_event = cancelled
        self._generation_started = time.monotonic()
        self._busy = True
        self.blocks = None
        self.result_preview.SetValue("")
        self.status_label.SetLabel(_("Elaborazione in corso... 0s"))
        self.status_text.SetValue("")
        self.apply_button.Disable()
        self.timer.Start(1000)
        self._update_controls()

        def worker():
            try:
                raw_text = ai_providers.generate_text(
                    provider,
                    base_url,
                    model.id,
                    system_prompt,
                    user_prompt,
                    timeout=GENERATION_TIMEOUT,
                )
                blocks = ai_rewrite.parse_rewritten_blocks(
                    raw_text,
                    self.default_line_type,
                )
                error = None
            except Exception as exc:
                blocks = None
                error = ai_rewrite.classify_ai_error(exc)

            if not cancelled.is_set():
                wx.CallAfter(
                    self._OnGenerationComplete,
                    request_id,
                    cancelled,
                    blocks,
                    error,
                )

        threading.Thread(target=worker, daemon=True).start()

    def _OnGenerationComplete(self, request_id, cancelled, blocks, error):
        if (
            self._closing
            or cancelled.is_set()
            or request_id != self._request_id
        ):
            return
        self.timer.Stop()
        self._generation_started = None
        self._busy = False
        self.status_label.SetLabel("")
        if error:
            self.blocks = None
            self.status_text.SetValue(error)
        else:
            self.blocks = blocks
            rewritten_text = "\n".join(block["text"] for block in blocks)
            self.result_preview.SetValue(rewritten_text)
            self.status_text.SetValue(_("Anteprima pronta. Puoi applicarla o rigenerare."))
        self._update_controls()

    def OnApply(self, event=None):
        if self._busy or not self.blocks:
            return
        self._closing = True
        self.timer.Stop()
        self.EndModal(wx.ID_OK)

    def OnCancel(self, event=None):
        self._closing = True
        if self._cancel_event is not None:
            self._cancel_event.set()
        self.timer.Stop()
        self._generation_started = None
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)

    def OnClose(self, event):
        self._closing = True
        if self._cancel_event is not None:
            self._cancel_event.set()
        self.timer.Stop()
        self._generation_started = None
        event.Skip()
