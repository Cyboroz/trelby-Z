# Trelby-Z
## Screenplay writing software (Enhanced Fork)

**Trelby-Z** is a custom fork of [Trelby](https://github.com/trelby/trelby), the free, multiplatform screenplay writing program. It builds on the classic Python 3 / wxPython codebase with AI-assisted writing tools, MCP support, and visual story-planning features.

### About this project

This fork is maintained at [cyboroz/trelby-Z](https://github.com/cyboroz/trelby-Z) and extends the original Trelby (`2.4.16.x`) with ongoing improvements:
- **Local AI & MCP integration** (e.g., rewrite tools, local LLM support such as LM Studio)
- **Scene Navigator & Beat Board** panels for visual outlining and reordering
- **Modular architecture** designed to keep core logic independent from the UI (`wxPython`)
- **Planned / in-progress:** improved multi-language spellchecking (Hunspell), alternative dialogue versions, continuity tracking, and the `.trelbyz` project container

*(For the original upstream project, see https://github.com/trelby/trelby and https://www.trelby.org/.)*

### Installation

> **Note:** Official package managers (`choco install trelby`, `pip install trelby`, `dnf install trelby`, `flatpak install trelby`) still install the **original Trelby**, not **Trelby-Z**. Currently, Trelby-Z must be run from source. I'll fix that once Trelby-Z will be mature enough!

#### From source

From source

Clone this repository:

git clone https://github.com/cyboroz/trelby-Z.git

Move into the project folder:

<<<<<<< HEAD
5. ./trelby.py

### Optional local MCP server

Install the optional FastMCP dependency with `pip install ".[mcp]"` from the
source tree, or `pip install "trelby[mcp]"` from PyPI. In Trelby, set the port
under **File > Settings > Change > Misc**, then choose **Tools > Start MCP
Server**. The local SSE endpoint is shown in the status bar (by default,
`http://127.0.0.1:8765/sse`). The server is only bound to the loopback
interface.

In the editor, hold **Ctrl** and use the mouse wheel to zoom the on-screen
script from 50% to 200%. This changes only the view; screenplay and PDF
formatting remain unchanged.
=======
cd trelby-Z

(Recommended) Create and activate a virtual environment:

python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

Install dependencies:

pip install -r requirements.txt

Depending on your Python version, you might run into https://github.com/wxWidgets/Phoenix/issues/2296.

Run Trelby-Z:

python trelby.py

Running Tests

pytest
>>>>>>> feat/trelbyz-arcs-and-props
