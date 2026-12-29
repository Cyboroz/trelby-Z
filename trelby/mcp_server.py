# -*- coding: utf-8 -*-
"""Optional local MCP server for the active Trelby screenplay."""

import asyncio
import logging
import queue
import threading

import trelby.ai_context as ai_context
import trelby.ai_metadata as ai_metadata

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:
    FastMCP = None
    MCP_AVAILABLE = False
else:
    MCP_AVAILABLE = True


HOST = "127.0.0.1"
MAIN_THREAD_TIMEOUT = 10
STARTUP_TIMEOUT = 10

logger = logging.getLogger(__name__)


class MCPServerError(RuntimeError):
    pass


def _utf8_text(value):
    if not isinstance(value, str):
        raise ValueError("Text values must be strings.")

    try:
        return value.encode("utf-8", errors="strict").decode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError("Text values must be valid UTF-8.") from exc


def run_on_main_thread(fn):
    import wx

    if wx.IsMainThread():
        return fn()

    result = queue.Queue(maxsize=1)
    completed = threading.Event()
    cancelled = threading.Event()

    def call():
        if cancelled.is_set():
            return

        try:
            result.put((True, fn()))
        except BaseException as exc:
            result.put((False, exc))
        finally:
            completed.set()

    wx.CallAfter(call)
    if not completed.wait(MAIN_THREAD_TIMEOUT):
        cancelled.set()
        raise TimeoutError("Timed out waiting for the Trelby main thread.")

    succeeded, value = result.get_nowait()
    if not succeeded:
        raise value

    return value


def _script_context(sp, lines_before):
    if type(lines_before) is not int or lines_before < 0:
        raise ValueError("lines_before must be a non-negative integer.")

    import trelby.screenplay as screenplay

    lines = sp.lines
    cursor_line = sp.line
    if not lines or not 0 <= cursor_line < len(lines):
        raise RuntimeError("The active screenplay has an invalid cursor line.")

    type_names = ai_context.line_type_names()
    current_scene = None
    for index in range(cursor_line, -1, -1):
        if lines[index].lt == screenplay.SCENE:
            current_scene = _utf8_text(lines[index].text)
            break

    start = max(0, cursor_line - lines_before)
    context_lines = [
        {
            "index": index,
            "type": type_names[line.lt],
            "text": _utf8_text(line.text),
        }
        for index, line in enumerate(lines[start:cursor_line], start)
    ]

    return {
        "current_scene": current_scene,
        "cursor_line": cursor_line,
        "lines": context_lines,
    }


def _make_lines(blocks):
    if not isinstance(blocks, list):
        raise ValueError("blocks must be a list.")

    import trelby.screenplay as screenplay
    from trelby.line import Line

    line_types = ai_context.line_type_ids()
    result = []

    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or set(block) != {"type", "text"}:
            raise ValueError(
                "Each block must contain exactly the 'type' and 'text' fields."
            )

        block_type = block["type"]
        if not isinstance(block_type, str):
            raise ValueError("Block types must be strings.")

        type_name = block_type.strip().upper()
        if type_name not in line_types:
            raise ValueError(
                "Unknown screenplay block type at index {}: {!r}.".format(
                    index, block_type
                )
            )

        text = _utf8_text(block["text"])
        result.append(Line(screenplay.LB_LAST, line_types[type_name], text))

    return result


def _insert_script_blocks(sp, blocks):
    lines = _make_lines(blocks)
    if lines:
        # Screenplay.paste uses AnyDifference, then setAfter/addUndo, and
        # also updates the cursor and screenplay formatting.
        sp.paste(lines)

    return {"blocks_inserted": len(lines), "cursor_line": sp.line}


def _replace_selection_blocks(sp, blocks):
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("blocks must be a non-empty list.")

    lines = _make_lines(blocks)
    mark = sp.mark
    if mark is None or (
        mark.line == sp.line and mark.column == sp.column
    ):
        raise ValueError("An active selection is required.")

    marked_lines = sp.getMarkedLines()
    if marked_lines is None or sp.getSelectedAsCD(False) is None:
        raise ValueError("The active screenplay selection is invalid.")
    start_line, end_line = marked_lines
    if not 0 <= start_line <= end_line < len(sp.lines):
        raise ValueError("The active screenplay selection is outside the screenplay.")

    replaced_lines = end_line - start_line + 1
    import trelby.undo as undo

    replacement_undo = undo.AnyDifference(sp)
    original_mark = sp.mark
    original_has_changed = sp.hasChanged
    add_undo = sp.addUndo
    discarded_undo_records = []
    try:
        # Delete adds an undo record; commit the replacement as one snapshot.
        sp.addUndo = discarded_undo_records.append
        sp.getSelectedAsCD(True)

        import trelby.screenplay as screenplay
        from trelby.line import Line

        insert_line = min(start_line, len(sp.lines))
        anchor = sp.lines[insert_line] if insert_line < len(sp.lines) else None
        prefix = anchor.text[: sp.column] if anchor is not None else ""
        suffix = anchor.text[sp.column :] if anchor is not None else ""
        separate_suffix = bool(
            anchor is not None and suffix and lines[-1].lt != anchor.lt
        )
        cursor_column = None
        if anchor is not None and not sp.isFirstLineOfElem(insert_line):
            sp.lines[insert_line - 1].lb = screenplay.LB_LAST

        if prefix:
            lines[0].text = prefix + lines[0].text

        if anchor is not None and lines[-1].lt == anchor.lt:
            cursor_column = len(lines[-1].text)
            lines[-1].text += suffix
            lines[-1].lb = anchor.lb

        replacement_lines = list(lines)
        if separate_suffix:
            replacement_lines.append(Line(anchor.lb, anchor.lt, suffix))

        replace_end = insert_line + 1 if anchor is not None else insert_line
        sp.lines[insert_line:replace_end] = replacement_lines
        inserted_end = insert_line + len(lines) - 1
        sp.line = inserted_end
        sp.column = (
            cursor_column
            if cursor_column is not None
            else len(sp.lines[inserted_end].text)
        )

        if separate_suffix:
            reformat_end = sp.getParaLastIndexFromLine(inserted_end + 1)
        else:
            reformat_end = inserted_end
        sp.reformatRange(insert_line, reformat_end)
        if not sp.lines:
            raise RuntimeError("The screenplay is empty after replacing the selection.")
        sp.line = min(max(sp.line, 0), len(sp.lines) - 1)
        sp.column = min(max(sp.column, 0), len(sp.lines[sp.line].text))
        sp.clearAutoComp()
        sp.markChanged()
    except Exception:
        replacement_undo.setAfter(sp)
        replacement_undo.undo(sp)
        sp.mark = original_mark
        sp.hasChanged = original_has_changed
        raise
    finally:
        sp.addUndo = add_undo

    replacement_undo.setAfter(sp)
    sp.addUndo(replacement_undo)
    return {
        "replaced_lines": replaced_lines,
        "inserted_blocks": len(lines),
        "cursor_line": sp.line,
    }


def _get_selection_context(sp, lines_before=10, lines_after=10):
    """Get selection and context information for the active screenplay."""
    return ai_context.get_selection_context(sp, lines_before, lines_after)


def _get_metadata_script_path(ctrl):
    script_path = getattr(ctrl, "fileName", None)
    if not script_path or (
        isinstance(script_path, str) and not script_path.strip()
    ):
        raise ValueError(
            "Save the screenplay as a .trelby file before using story metadata."
        )
    return script_path


def _update_story_metadata(script_path, section, key, data):
    if not isinstance(section, str) or section not in (
        "scenes",
        "characters",
        "notes",
    ):
        raise ValueError("section must be 'scenes', 'characters', or 'notes'.")
    if not isinstance(key, str) or not key.strip():
        raise ValueError("key must be a non-empty string.")
    if not isinstance(data, dict):
        raise ValueError("data must be a JSON object.")

    if section == "scenes":
        allowed_fields = {"summary", "notes"}
        if set(data) - allowed_fields:
            raise ValueError("Scene metadata supports only summary and notes.")
        return ai_metadata.update_scene_metadata(script_path, key, **data)

    if section == "characters":
        allowed_fields = {"bio", "voice_notes", "traits"}
        if set(data) - allowed_fields:
            raise ValueError(
                "Character metadata supports only bio, voice_notes, and traits."
            )
        return ai_metadata.update_character_metadata(script_path, key, **data)

    note_key = key.strip()
    metadata = ai_metadata.load_metadata(script_path)
    existing = metadata["notes"].get(note_key)
    if note_key in metadata["notes"] and not isinstance(existing, dict):
        raise ValueError(
            "Metadata note {!r} must be a JSON object.".format(note_key)
        )
    updated = dict(existing or {})
    updated.update(data)
    if data:
        metadata["notes"][note_key] = updated
        ai_metadata.save_metadata(script_path, metadata)
    return updated


class MCPServer:
    def __init__(self, frame, port, host=HOST):
        if not MCP_AVAILABLE:
            raise MCPServerError("The optional 'mcp<2' package is not installed.")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("MCP port must be between 1 and 65535.")
        if type(host) is not str or not host.strip():
            raise ValueError("MCP host must be a non-empty string.")

        self.frame = frame
        self.port = port
        self.host = host.strip()
        self.mcp = FastMCP("Trelby", host=self.host, port=port)
        self.mcp.tool()(self.get_characters)
        self.mcp.tool()(self.get_script_context)
        self.mcp.tool()(self.insert_script_blocks)
        self.mcp.tool()(self.get_character_samples)
        self.mcp.tool()(self.get_scene_context)
        self.mcp.tool()(self.replace_selection_blocks)
        self.mcp.tool()(self.get_story_metadata)
        self.mcp.tool()(self.update_story_metadata)
        self.mcp.tool()(self.get_selection_context)

        self._thread = None
        self._loop = None
        self._shutdown_event = None
        self._uvicorn_server = None
        self._stop_requested = threading.Event()
        self._startup_event = threading.Event()
        self._startup_error = None
        self._runtime_error = None

    @property
    def url(self):
        return "http://{}:{}/sse".format(self.host, self.port)

    def get_characters(self) -> list[str]:
        names = run_on_main_thread(
            lambda: self.frame.panel.ctrl.sp.getCharacterList()
        )
        return [_utf8_text(name) for name in names]

    def get_script_context(self, lines_before: int = 30):
        return run_on_main_thread(
            lambda: _script_context(
                self.frame.panel.ctrl.sp,
                lines_before,
            )
        )

    def get_selection_context(self, lines_before: int = 10, lines_after: int = 10):
        """Get selection and context information for the active screenplay."""
        return run_on_main_thread(
            lambda: _get_selection_context(
                self.frame.panel.ctrl.sp,
                lines_before,
                lines_after,
            )
        )

    def get_character_samples(self, character_name: str, limit: int = 15):
        """Return dialogue samples for a character in the active screenplay."""
        return run_on_main_thread(
            lambda: ai_context.get_character_samples(
                self.frame.panel.ctrl.sp,
                character_name,
                limit,
            )
        )

    def get_scene_context(self, scene_line=None):
        """Return the scene containing the cursor or the specified line."""
        return run_on_main_thread(
            lambda: ai_context.get_scene_context(
                self.frame.panel.ctrl.sp,
                scene_line,
            )
        )

    def replace_selection_blocks(self, blocks: list[dict[str, str]]):
        """Replace the active screenplay selection with validated blocks."""
        def replace():
            ctrl = self.frame.panel.ctrl
            result = _replace_selection_blocks(ctrl.sp, blocks)
            ctrl.makeLineVisible(ctrl.sp.line)
            ctrl.updateScreen()
            return result

        return run_on_main_thread(replace)

    def get_story_metadata(self):
        """Read AI metadata stored beside the active screenplay."""
        return run_on_main_thread(
            lambda: ai_metadata.load_metadata(
                _get_metadata_script_path(self.frame.panel.ctrl)
            )
        )

    def update_story_metadata(self, section: str, key: str, data: dict):
        """Update an AI metadata entry beside the active screenplay."""
        return run_on_main_thread(
            lambda: _update_story_metadata(
                _get_metadata_script_path(self.frame.panel.ctrl),
                section,
                key,
                data,
            )
        )

    def insert_script_blocks(self, blocks: list[dict[str, str]]):
        def insert():
            ctrl = self.frame.panel.ctrl
            result = _insert_script_blocks(ctrl.sp, blocks)
            if blocks:
                ctrl.makeLineVisible(ctrl.sp.line)
                ctrl.updateScreen()
            return result

        return run_on_main_thread(insert)

    def start(self):
        if self._thread and self._thread.is_alive():
            return

        self._stop_requested.clear()
        self._startup_event.clear()
        self._startup_error = None
        self._thread = threading.Thread(
            target=self._run,
            name="TrelbyMCPServer",
            daemon=True,
        )
        self._thread.start()

        if not self._startup_event.wait(STARTUP_TIMEOUT + 1):
            self.stop()
            raise MCPServerError(
                "Timed out while starting the MCP server on {}.".format(self.url)
            )
        if self._startup_error:
            error = self._startup_error
            self.stop()
            raise MCPServerError(
                "Could not start the MCP server on {}: {}".format(self.url, error)
            ) from error

    def stop(self):
        self._stop_requested.set()
        if self._thread and self._thread.is_alive() and not self._startup_event.is_set():
            self._startup_error = MCPServerError("MCP server startup was cancelled.")
            self._startup_event.set()

        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._request_shutdown)

        if (
            self._thread
            and self._thread.is_alive()
            and threading.current_thread() is not self._thread
        ):
            import wx

            if not wx.IsMainThread():
                self._thread.join(timeout=STARTUP_TIMEOUT)
                if self._thread.is_alive():
                    raise MCPServerError("Timed out while stopping the MCP server.")

    def _request_shutdown(self):
        if self._shutdown_event:
            self._shutdown_event.set()
        if self._uvicorn_server:
            self._uvicorn_server.should_exit = True

    async def _serve(self):
        import uvicorn

        self._shutdown_event = asyncio.Event()
        if self._stop_requested.is_set():
            self._shutdown_event.set()

        config = uvicorn.Config(
            self.mcp.sse_app(),
            host=self.host,
            port=self.port,
            log_level="warning",
            access_log=False,
            log_config=None,
        )
        self._uvicorn_server = uvicorn.Server(config)

        async def serve():
            try:
                await self._uvicorn_server.serve()
            except SystemExit as exc:
                raise MCPServerError(
                    "Uvicorn could not bind to {}:{}.".format(self.host, self.port)
                ) from exc

        server_task = asyncio.create_task(serve())
        stop_task = asyncio.create_task(self._shutdown_event.wait())
        deadline = asyncio.get_running_loop().time() + STARTUP_TIMEOUT

        try:
            while not self._uvicorn_server.started:
                if server_task.done():
                    server_task.result()
                    raise MCPServerError("The MCP server stopped before becoming ready.")
                if stop_task.done():
                    self._uvicorn_server.should_exit = True
                    await server_task
                    return
                if asyncio.get_running_loop().time() >= deadline:
                    self._uvicorn_server.should_exit = True
                    await server_task
                    raise MCPServerError(
                        "Timed out waiting for the MCP server to become ready."
                    )
                await asyncio.sleep(0.05)

            self._startup_event.set()
            done, _ = await asyncio.wait(
                (server_task, stop_task),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if stop_task in done:
                self._uvicorn_server.should_exit = True
                await server_task
            else:
                server_task.result()
                if not self._stop_requested.is_set():
                    raise MCPServerError("The MCP server stopped unexpectedly.")
        finally:
            try:
                if not server_task.done():
                    self._uvicorn_server.should_exit = True
                    await server_task
            finally:
                stop_task.cancel()
                await asyncio.gather(stop_task, return_exceptions=True)
                self._uvicorn_server = None

    def _notify_runtime_failure(self, error):
        import wx

        try:
            wx.CallAfter(self.frame.OnMCPServerError, self, error)
        except RuntimeError:
            logger.exception("Could not report the MCP server failure to Trelby.")

    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except BaseException as exc:
            if not self._startup_event.is_set():
                self._startup_error = exc
                self._startup_event.set()
            elif not self._stop_requested.is_set():
                self._runtime_error = exc
                logger.exception("The Trelby MCP server failed.")
        finally:
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            if pending:
                self._loop.run_until_complete(
                    asyncio.gather(*pending, return_exceptions=True)
                )
            self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            self._loop.close()
            self._loop = None
            if self._runtime_error:
                self._notify_runtime_failure(self._runtime_error)
