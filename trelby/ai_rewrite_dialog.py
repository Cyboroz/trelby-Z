import builtins
from dataclasses import replace
import threading
import time

import wx

import trelby.ai_config as ai_config
import trelby.ai_providers as ai_providers
import trelby.ai_rewrite as ai_rewrite


GENERATION_IDLE_TIMEOUT = 15.0
REWRITE_MAX_TOKENS = 1536


def _(text):
    translator = getattr(builtins, "_", None)
    return translator(text) if translator else text


def _position_dialog_near(
    dialog,
    position,
    width_ratio=0.43,
    height_ratio=0.53,
    min_width=620,
    min_height=560,
):
    anchor = position if position is not None else wx.GetMousePosition()
    display_count = wx.Display.GetCount()
    if display_count <= 0:
        return
    display_index = wx.Display.GetFromPoint(anchor)
    if display_index < 0 or display_index >= display_count:
        display_index = 0
    display = wx.Display(display_index)
    area = display.GetClientArea()
    width = min(
        area.width,
        max(min_width, int(area.width * width_ratio), dialog.GetMinSize().width),
    )
    height = min(
        area.height,
        max(
            min_height,
            int(area.height * height_ratio),
            dialog.GetMinSize().height,
        ),
    )
    dialog.SetMinSize(
        (
            min(width, max(min_width, dialog.GetMinSize().width)),
            min(height, max(min_height, dialog.GetMinSize().height)),
        )
    )
    dialog.SetSize((width, height))
    dialog.Layout()

    gap = 12
    right = area.x + area.width
    bottom = area.y + area.height
    candidates = (
        (anchor.x + gap, anchor.y + gap),
        (anchor.x - width - gap, anchor.y + gap),
        (anchor.x + gap, anchor.y - height - gap),
        (anchor.x - width - gap, anchor.y - height - gap),
    )
    x, y = next(
        (
            (candidate_x, candidate_y)
            for candidate_x, candidate_y in candidates
            if area.x <= candidate_x
            and candidate_x + width <= right
            and area.y <= candidate_y
            and candidate_y + height <= bottom
        ),
        (
            min(max(anchor.x + gap, area.x), right - width),
            min(max(anchor.y + gap, area.y), bottom - height),
        ),
    )
    dialog.SetPosition((x, y))


class RewriteContextDialog(wx.Dialog):
    def __init__(self, parent, summary, prompts_text, font_size=None, position=None):
        wx.Dialog.__init__(
            self,
            parent,
            wx.ID_ANY,
            _("Contesto inviato al modello"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.prompts_text = prompts_text

        root = wx.BoxSizer(wx.VERTICAL)
        self.summary_label = wx.StaticText(self, wx.ID_ANY, summary)
        self.summary_label.Wrap(1000)
        root.Add(self.summary_label, 0, wx.EXPAND | wx.ALL, 10)

        self.prompt_text = wx.TextCtrl(
            self,
            wx.ID_ANY,
            value=prompts_text,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        root.Add(self.prompt_text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add((1, 1), 1)
        self.copy_button = wx.Button(self, wx.ID_ANY, _("Copia"))
        self.close_button = wx.Button(self, wx.ID_CANCEL, _("Chiudi"))
        buttons.Add(self.copy_button, 0, wx.RIGHT, 8)
        buttons.Add(self.close_button, 0)
        root.Add(buttons, 0, wx.EXPAND | wx.ALL, 10)

        self._apply_font(font_size)
        self.summary_label.Wrap(1000)
        self.SetSizerAndFit(root)
        size = self.GetSize()
        self.SetMinSize((max(620, size.width), max(460, size.height)))
        self.Layout()
        _position_dialog_near(
            self,
            position,
            width_ratio=0.65,
            height_ratio=0.68,
            min_width=620,
            min_height=460,
        )

        self.Bind(wx.EVT_BUTTON, self.OnCopy, id=self.copy_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnClose, id=self.close_button.GetId())
        self.Bind(wx.EVT_CLOSE, self.OnClose)

    def _apply_font(self, font_size):
        if (
            font_size is None
            or isinstance(font_size, bool)
            or not isinstance(font_size, (int, float))
        ):
            self.font_size = None
            return

        self.font_size = max(10, min(24, int(round(font_size))))
        controls = (
            self.summary_label,
            self.prompt_text,
            self.copy_button,
            self.close_button,
        )
        for control in controls:
            font = control.GetFont()
            font.SetPointSize(self.font_size)
            control.SetFont(font)
        self.prompt_text.SetMinSize((560, 320))

    def OnCopy(self, event=None):
        if not wx.TheClipboard.Open():
            wx.MessageBox(
                _("Impossibile aprire gli appunti."),
                _("Errore"),
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return

        try:
            wx.TheClipboard.Clear()
            if not wx.TheClipboard.AddData(wx.TextDataObject(self.prompts_text)):
                wx.MessageBox(
                    _("Impossibile copiare il contesto negli appunti."),
                    _("Errore"),
                    wx.OK | wx.ICON_ERROR,
                    self,
                )
            elif not wx.TheClipboard.Flush():
                wx.MessageBox(
                    _("Impossibile copiare il contesto negli appunti."),
                    _("Errore"),
                    wx.OK | wx.ICON_ERROR,
                    self,
                )
        finally:
            wx.TheClipboard.Close()

    def OnClose(self, event=None):
        self.EndModal(wx.ID_CANCEL)


class AIRewriteDialog(wx.Dialog):
    def __init__(
        self,
        parent,
        selected_lines,
        default_line_type,
        settings,
        scene_header=None,
        character_samples=None,
        position=None,
        font_size=None,
        settings_path=None,
        on_save_alternative=None,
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
        typed_lines = [
            line
            if isinstance(line, dict)
            else {"type": default_line_type, "text": line}
            for line in self.selected_lines
        ]
        self.original_blocks = ai_rewrite.unwrap_block_lines(typed_lines)
        self.settings = settings
        self.scene_header = scene_header
        self.character_samples = character_samples or []
        self.settings_path = settings_path
        self.on_save_alternative = on_save_alternative
        self.context_budget = ai_config.get_context_budget(settings.context_profile)
        self.blocks = None
        self._model_options = []
        self._busy = False
        self._discovering = True
        self._closing = False
        self._request_id = 0
        self._cancel_event = None
        self._generation_started = None
        self._progress_message = _("Connessione al modello...")
        
        # Nuova proprietà per indicare se salvare come alternativa
        self.save_as_alternative = False

        root = wx.BoxSizer(wx.VERTICAL)

        model_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.model_label = wx.StaticText(self, wx.ID_ANY, _("Modello:"))
        model_sizer.Add(self.model_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.model_choice = wx.ComboBox(self, wx.ID_ANY, style=wx.CB_READONLY)
        model_sizer.Add(self.model_choice, 1, wx.EXPAND)
        root.Add(model_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.instruction_label = wx.StaticText(
            self, wx.ID_ANY, _("Istruzione:")
        )
        root.Add(self.instruction_label, 0, wx.LEFT | wx.RIGHT, 10)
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
        )
        self.instruction_entry.SetMinSize((500, 90))
        root.Add(self.instruction_entry, 1, wx.EXPAND | wx.ALL, 10)

        self.result_label = wx.StaticText(
            self, wx.ID_ANY, _("Testo selezionato / Risultato:")
        )
        root.Add(self.result_label, 0, wx.LEFT | wx.RIGHT, 10)
        self.result_preview = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE,
        )
        self.original_text = ai_rewrite.format_blocks_for_ai(self.original_blocks)
        self.result_preview.SetValue(self.original_text)
        self._result_text_colour = self.result_preview.GetForegroundColour()
        self._result_hint_colour = wx.Colour(96, 96, 96)
        self.result_preview.SetForegroundColour(self._result_hint_colour)
        self.result_preview.SetEditable(False)
        self.result_preview.SetMinSize((500, 180))
        root.Add(self.result_preview, 3, wx.EXPAND | wx.ALL, 10)

        self.status_label = wx.StaticText(self, wx.ID_ANY, "")
        root.Add(self.status_label, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        self.status_text = wx.TextCtrl(
            self,
            wx.ID_ANY,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.status_text.SetMinSize((-1, 55))
        root.Add(self.status_text, 1, wx.EXPAND | wx.ALL, 10)

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add((1, 1), 1)
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, _("Chiudi"))
        self.context_button = wx.Button(self, wx.ID_ANY, _("Mostra contesto..."))
        self.generate_button = wx.Button(self, wx.ID_ANY, _("Genera"))
        self.apply_button = wx.Button(self, wx.ID_OK, _("Applica"))
        self.apply_button.Disable()
        # Nuovo pulsante "Salva come alternativa"
        self.save_alt_btn = wx.Button(self, wx.ID_ANY, _("Salva come alternativa"))
        self.save_alt_btn.Disable()  # Disabilitato all'inizio
        button_sizer.Add(self.cancel_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.context_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.generate_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.apply_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.save_alt_btn, 0)
        root.Add(button_sizer, 0, wx.EXPAND | wx.ALL, 10)

        self._apply_editor_font(font_size)

        self.SetSizerAndFit(root)
        size = self.GetSize()
        self.SetMinSize((max(620, size.width), max(560, size.height)))
        self.Layout()
        self._position_near(position)

        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.OnTimer, id=self.timer.GetId())
        self.Bind(wx.EVT_COMBOBOX, self.OnModelChanged, id=self.model_choice.GetId())
        self.Bind(wx.EVT_TEXT, self.OnInstructionChanged, id=self.instruction_entry.GetId())
        self.Bind(
            wx.EVT_BUTTON,
            self.OnShowContext,
            id=self.context_button.GetId(),
        )
        self.Bind(wx.EVT_BUTTON, self.OnGenerate, id=self.generate_button.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnApply, id=self.apply_button.GetId())
        # Binding per il nuovo pulsante
        self.Bind(wx.EVT_BUTTON, self.OnSaveAsAlternative, id=self.save_alt_btn.GetId())
        self.Bind(wx.EVT_BUTTON, self.OnCancel, id=self.cancel_button.GetId())
        self.Bind(wx.EVT_CLOSE, self.OnClose)

        self._update_controls()
        self._discover_models()

    def _apply_editor_font(self, font_size):
        if (
            font_size is None
            or isinstance(font_size, bool)
            or not isinstance(font_size, (int, float))
        ):
            self.font_size = None
            return

        font_size = max(10, min(24, int(round(font_size))))
        self.font_size = font_size
        scale = font_size / 12.0
        controls = (
            self.model_label,
            self.model_choice,
            self.instruction_label,
            self.instruction_entry,
            self.result_label,
            self.result_preview,
            self.status_label,
            self.status_text,
            *self.preset_buttons,
            self.cancel_button,
            self.context_button,
            self.generate_button,
            self.apply_button,
            getattr(self, "save_alt_btn", None),
        )
        for control in controls:
            if control is None:
                continue
            font = control.GetFont()
            font.SetPointSize(font_size)
            control.SetFont(font)

        self.instruction_entry.SetMinSize((500, int(round(90 * scale))))
        self.result_preview.SetMinSize((500, int(round(180 * scale))))
        self.status_text.SetMinSize((-1, int(round(55 * scale))))

    def _selected_model(self):
        selection = self.model_choice.GetSelection()
        if selection < 0 or selection >= len(self._model_options):
            return None
        return self._model_options[selection]

    def _context_samples(self):
        return self.character_samples[: self.context_budget["sample_limit"]]

    def _build_prompts(self):
        system_prompt, user_prompt = ai_rewrite.build_rewrite_prompts(
            self.original_blocks,
            self.instruction_entry.GetValue(),
            character_samples=self._context_samples(),
            scene_header=self.scene_header,
            max_chars=self.context_budget["max_lines"] * 400,
        )
        return system_prompt, user_prompt

    def _position_near(self, position):
        _position_dialog_near(
            self,
            position,
            width_ratio=0.43,
            height_ratio=0.53,
            min_width=620,
            min_height=560,
        )

    def _remember_selected_model(self, provider, model_id):
        if not self.settings_path:
            return True

        updated_settings = replace(
            self.settings,
            provider=provider,
            model_id=model_id,
        )
        try:
            ai_config.save_ai_settings(updated_settings, self.settings_path)
        except (OSError, ValueError) as exc:
            self.status_text.SetValue(
                _("Impossibile salvare il modello preferito:\n{}").format(exc)
            )
            return False

        self.settings = updated_settings
        return True

    def _update_controls(self):
        self.model_choice.Enable(not self._busy and not self._discovering)
        self.instruction_entry.Enable(not self._busy)
        self.context_button.Enable(not self._busy)
        for button in self.preset_buttons:
            button.Enable(not self._busy)
        self.generate_button.Enable(
            not self._busy
            and not self._discovering
            and self._selected_model() is not None
            and bool(self.instruction_entry.GetValue().strip())
        )
        self.apply_button.Enable(not self._busy and self.blocks is not None)
        save_alt_button = getattr(self, "save_alt_btn", None)
        if save_alt_button is not None:
            save_alt_button.Enable(not self._busy and self.blocks is not None)
        self.cancel_button.Enable(True)
        if hasattr(self.cancel_button, "SetLabel"):
            self.cancel_button.SetLabel(_("Annulla") if self._busy else _("Chiudi"))

    def _discover_models(self):
        self.status_text.SetValue(_("Ricerca dei modelli configurati in corso..."))
        lmstudio_url = self.settings.lmstudio_url
        ollama_url = self.settings.ollama_url
        custom_base_url = self.settings.custom_base_url

        def worker():
            try:
                statuses = ai_providers.discover_providers(
                    lmstudio_url=lmstudio_url,
                    ollama_url=ollama_url,
                    timeout=2.0,
                    custom_base_url=custom_base_url,
                    api_key=ai_config.get_api_key()[0],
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
                    {
                        "lmstudio": "LM Studio",
                        "ollama": "Ollama",
                        "openai_compatible": "OpenAI-Compatible",
                    }.get(provider, provider),
                    model.id,
                    _(" (caricato)") if model.loaded else "",
                )
                for provider, _base_url, model in options
            ]
        )

        selected = next(
            (
                index
                for index, (provider, _base_url, model) in enumerate(options)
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

    def OnShowContext(self, event=None):
        try:
            system_prompt, user_prompt = self._build_prompts()
        except ValueError as exc:
            self.status_text.SetValue(ai_rewrite.classify_ai_error(exc))
            return

        samples = self._context_samples()
        prompts_text = (
            "SYSTEM PROMPT\n{}\n\nUSER PROMPT\n{}".format(
                system_prompt,
                user_prompt,
            )
        )
        summary = ai_rewrite.summarize_rewrite_context(
            self.settings.context_profile,
            samples,
            system_prompt,
            user_prompt,
        )
        dialog = RewriteContextDialog(
            self,
            summary,
            prompts_text,
            font_size=self.font_size,
            position=wx.GetMousePosition(),
        )
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def OnModelChanged(self, event=None):
        self._update_controls()

    def OnInstructionChanged(self, event=None):
        self._update_controls()

    def OnTimer(self, event=None):
        if self._generation_started is None or self._closing:
            return
        elapsed = int(time.monotonic() - self._generation_started)
        self.status_label.SetLabel(
            "{} — {}s".format(self._progress_message, elapsed)
        )

    def _OnGenerationProgress(self, request_id, cancelled, message):
        if (
            self._closing
            or cancelled.is_set()
            or request_id != self._request_id
            or self._generation_started is None
        ):
            return
        self._progress_message = message
        elapsed = int(time.monotonic() - self._generation_started)
        self.status_label.SetLabel("{} — {}s".format(message, elapsed))

    def OnGenerate(self, event=None):
        if self._busy:
            return
        selected_model = self._selected_model()
        if selected_model is None:
            self.status_text.SetValue(_("Seleziona un modello disponibile."))
            return

        if len(self.original_blocks) > self.context_budget["max_lines"]:
            self.status_text.SetValue(
                _(
                    "La selezione supera il limite del profilo contesto. Accorciala "
                    "oppure scegli un profilo più esteso nelle impostazioni AI."
                )
            )
            return

        provider, base_url, model = selected_model
        try:
            system_prompt, user_prompt = self._build_prompts()
        except ValueError as exc:
            self.status_text.SetValue(ai_rewrite.classify_ai_error(exc))
            return

        if not self._remember_selected_model(provider, model.id):
            return

        self._request_id += 1
        request_id = self._request_id
        cancelled = threading.Event()
        self._cancel_event = cancelled
        self._generation_started = time.monotonic()
        self._progress_message = _("Connessione al modello...")
        self._busy = True
        self.blocks = None
        self.result_preview.SetValue(self.original_text)
        self.result_preview.SetForegroundColour(self._result_hint_colour)
        self.result_preview.SetEditable(False)
        self.status_label.SetLabel(_("Elaborazione in corso... 0s"))
        self.status_text.SetValue("")
        self.apply_button.Disable()
        save_alt_button = getattr(self, "save_alt_btn", None)
        if save_alt_button is not None:
            save_alt_button.Disable()
        self.timer.Start(1000)
        self._update_controls()

        def report_progress(message):
            wx.CallAfter(
                self._OnGenerationProgress,
                request_id,
                cancelled,
                message,
            )

        def worker():
            try:
                raw_text = ai_providers.generate_text_stream(
                    provider,
                    base_url,
                    model.id,
                    system_prompt,
                    user_prompt,
                    temperature=0.7,
                    max_tokens=(
                        None
                        if self.settings.use_server_defaults
                        else REWRITE_MAX_TOKENS
                    ),
                    idle_timeout=GENERATION_IDLE_TIMEOUT,
                    cancel_event=cancelled,
                    on_progress=report_progress,
                    api_key=(
                        ai_config.get_api_key()[0]
                        if provider == "openai_compatible"
                        else ""
                    ),
                    use_server_defaults=self.settings.use_server_defaults,
                )
                blocks = ai_rewrite.parse_rewritten_blocks(
                    raw_text,
                    self.default_line_type,
                    max_chars=REWRITE_MAX_TOKENS * 20,
                    original_blocks=self.original_blocks,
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
        self._progress_message = _("Elaborazione completata.")
        self.status_label.SetLabel("")
        if error:
            self.blocks = None
            self.status_text.SetValue(error)
        else:
            self.blocks = blocks
            rewritten_text = ai_rewrite.format_blocks_for_ai(blocks)
            self.result_preview.SetValue(rewritten_text)
            self.result_preview.SetForegroundColour(self._result_text_colour)
            self.result_preview.SetEditable(True)
            self.status_text.SetValue(_("Anteprima pronta. Puoi applicarla o rigenerare."))
        self._update_controls()

    def OnApply(self, event=None):
        if self._busy or not self.blocks:
            return
        try:
            self.blocks = ai_rewrite.parse_rewritten_blocks(
                self.result_preview.GetValue(),
                self.default_line_type,
                max_chars=REWRITE_MAX_TOKENS * 20,
                original_blocks=self.original_blocks,
            )
        except ValueError as exc:
            self.status_text.SetValue(ai_rewrite.classify_ai_error(exc))
            self.blocks = None
            self._update_controls()
            return
        self._closing = True
        self.timer.Stop()
        # Resetta la flag quando si applica direttamente
        self.save_as_alternative = False
        self.EndModal(wx.ID_OK)

    def OnSaveAsAlternative(self, event=None):
        if self._busy or not self.blocks:
            return
        try:
            blocks = ai_rewrite.parse_rewritten_blocks(
                self.result_preview.GetValue(),
                self.default_line_type,
                max_chars=REWRITE_MAX_TOKENS * 20,
                original_blocks=self.original_blocks,
            )
        except ValueError as exc:
            self.status_text.SetValue(ai_rewrite.classify_ai_error(exc))
            self.blocks = None
            self._update_controls()
            return

        self.blocks = blocks
        if self.on_save_alternative is None:
            self.save_as_alternative = True
            self.EndModal(wx.ID_OK)
            return

        try:
            self.on_save_alternative(blocks)
        except (OSError, TypeError, ValueError) as exc:
            self.status_text.SetValue(
                _("Impossibile salvare l'alternativa:\n{}").format(exc)
            )
            return

        self.save_as_alternative = False
        self.status_text.SetValue(
            _("Alternativa salvata. Puoi generarne un'altra.")
        )
        self._update_controls()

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
