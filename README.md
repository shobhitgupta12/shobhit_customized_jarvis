# JARVIS Local Assistant

A lightweight Windows interface for a local Ollama installation. It reuses the
Python environment already present in `..\OpenJarvis\.venv` when available and
otherwise uses Python 3.11+. The core app uses the Python standard library.
The optional neural voice has a separate local runtime and model; neither chat
prompts nor speech are sent to a cloud API.

## Start

On this laptop, open **JARVIS** from the taskbar or Start menu. Press **Ctrl+Alt+J**
from any application while the desktop window is open or minimized. The shortcut
brings JARVIS forward and starts voice input. Press it again to finish Whisper
capture. **Esc** discards the recording. Review the transcript before sending.

For hands-free operation, choose **Live commands** in Assistant mode. Whisper
listens between tasks and sends each phrase automatically. The chat shows
task progress and streamed replies. Enable **Speak replies** for spoken results.
Say “stop” or press **Esc** to cancel active work, clear pending commands and
turn off the mic. **Ctrl+Alt+J** also pauses an active live session.
Click **Live commands** again to resume. See [live controls](COMMANDS.md#live-commands).

1. Run `install.bat` to verify Python, Ollama, and installed models.
2. Run `install-voice.bat` once to add the optional, more natural local Piper
   neural voice. Its runtime and model are isolated from OpenJarvis.
3. Run `start.bat`. It opens the desktop app when built and uses the browser otherwise.
4. Use `stop.bat` to stop only the server process started from this folder.
5. Run `update.bat` to execute the local test suite.

Ollama should be available at `http://127.0.0.1:11434`. The app uses an
installed model only; the initial selection prefers `qwen3.5:4b`, then falls
back to the first model Ollama reports. Context defaults to 4K. The browser
offers installed-model selection, context selection, streaming chat, a
confirmation-gated model unload button, local memory, current system telemetry,
one-shot screen analysis for vision-capable models, and explicit local
push-to-talk / speech playback controls.
When Piper is installed, JARVIS defaults to its offline neural voice, Cori
(English); Microsoft David and Zira remain selectable alternatives.

## Windows desktop build

The Start menu and pinned shortcut both target `desktop\bin\JARVIS.exe`.
Keep this project in place. The app uses the local Python 3.11 installation,
the same JARVIS backend, and the installed WebView2 runtime.

The floating **J** appears above other windows when JARVIS loses focus or
is minimized. Click it to maximize JARVIS. Drag it to move it. Right-click
for **Reset position**, **Start at sign-in** or **Exit desktop app**.
The sign-in option manages a shortcut in your Windows Startup folder that
starts `JARVIS.exe --orb` with the microphone off.

Minimizing keeps a live session running. A red dot indicates voice input.
Use **Pause microphone** on the ball or the main window’s **×** to pause
voice input and leave the ball available. **Exit desktop app** releases
the global voice shortcut. The server stays available for browser tabs.
Exit the desktop app before running `stop.bat` to shut down the server.

The app has a dedicated WebView2 profile in `data\desktop-profile`. Saved
chats and projects are shared with the browser. Drafts and browser preferences
are separate. To rebuild, exit the desktop app and run
`py -3.11 desktop\build.py`. The builder uses the Windows .NET Framework
compiler and checks the Microsoft signatures of the local WebView2 assemblies
and x64 loader. It defaults to the installed Office Power Query components.
`WEBVIEW2_SDK` can point to another local folder containing those three DLLs.

## Run directly

From this folder in a standard Windows session, run `py -3.11 jarvis.py --no-browser`
and visit http://127.0.0.1:8765/. Omit the last flag to launch the browser.
Refresh any old tabs after restarting. Each run creates a new API token.
The health endpoint reports the build fingerprint and hotkey registration.

## Chats

Use **+ New chat** in the sidebar to start a separate conversation in General
or the selected project. The sidebar searches saved titles derived from the
first saved user message. Opening an older chat shows the latest 40 messages
with an option to load earlier pages. Existing conversations keep their IDs.
Drafts and local-only messages survive switching chats within the open page.

## Project notebooks and Focus

Use **Project → + New project** in Assistant mode. This starts a separate
conversation with an optional local Markdown notebook. Try `Save project note:
Next step is testing the parser`, then `Where did we leave off?`. Notes are
explicit saves. Project selection is per tab. Personal memories are shared.
The **Project notes** button also lets you save and review entries.

**Focus** shows live request, microphone and speech states alongside chat.
The animation indicates activity and does not sample audio. Escape exits Focus.
These features are original local implementations inspired by Jared Rhod's
[AI Memory Vault](https://github.com/jaredrhod/ai-memory-vault),
[AI Visualizer](https://github.com/jaredrhod/ai-visualizer) and
[Backtalk](https://github.com/jaredrhod/backtalk). JARVIS uses its existing
Ollama and Windows audio services. No subscription, new account, installer,
Obsidian or extra model is required.

## Everyday commands

| Try saying or typing | What happens |
| --- | --- |
| Open Calculator and type 939*292935 | Runs the expression in Standard Calculator and compares its display to an independent calculation. |
| Now 939330 | Starts a fresh entry in the recent verified Calculator window. Use “append 45” to extend a number. |
| Calculator kholo aur 888 type karo | Enters and verifies the number. |
| Open Notepad and type Hello Shobhit | Uses a blank, writable editor and checks the inserted text. No automatic saving. |
| Close Calculator | Checks the window and any unfinished operation, then requests a normal close and verifies it. |
| Close Notepad | Closes a verified window only when every tab reports no unsaved changes. |
| Close Notepad and save all the files | Reviews the number of changed tabs and asks for confirmation before saving changes. |
| List apps / Search apps for Chrome | Checks Windows registrations for supported everyday programs. |
| Open Paint / VS Code kholo / Open Word | Opens or finds a verified application window. |
| Open Windows Search | Opens the taskbar search panel. You can type in the panel yourself. |
| Open file manager / Open Downloads | Opens Downloads in Explorer. Documents, Desktop and workspace are also supported. |
| Open "C:\My Projects" / List drives | Opens an existing local folder by full path or lists local drives. |
| Open this repo / List repos here | Opens the Git root containing JARVIS or finds repositories in the last folder opened by JARVIS. |
| List repos in C:\Code / Open the second one | Searches one directory tree and rechecks the selected repository before opening it. |
| Sort Downloads by size / Sort by name | Changes Explorer view order. Date and size default to descending. Name and type default to ascending. |
| Find files named handout in Documents | Searches permitted document names. |
| Open Handout from Downloads / Open the second one | Finds a folder and asks for a choice if needed. |
| Open Handout folder for me / Show the matching PDFs in Downloads | When a folder search finds related files instead, the follow-up selects verified matches in Explorer without opening them. |
| List files / Go back | Uses the most recently verified directory or its predecessor. |
| Search the web for civil engineering lectures | Requests confirmation before handing the query to Google in the default browser. |
| Stop / Ruk jao / Task status | Cancels work or checks the latest desktop task. |

Calculator supports two operands of up to 16 digits in Standard mode. Explicit
clear and append are separate commands. Finish pending calculations before
replacing them. Keep the Windows session unlocked. If a window closes, open
it again explicitly. The assistant never sends system-wide keystrokes.

Close applies to a recently verified window or a unique match. JARVIS never
force-quits an app. For changes in Notepad, review the tabs first and click
**Save all and close** within 45 seconds. This updates existing files in place.
Click **Cancel** to leave changes alone. A chat reply such as “yes” cannot
approve a save. If Notepad asks for filenames or overwrite decisions, finish
those dialogs yourself and ask JARVIS to close the window again. Bulk saving
requires a single Notepad window. Checking tab state requires a version of
Notepad that exposes the English Modified and Unmodified accessibility labels.

**List apps** discovers Windows desktop and packaged apps. **Search apps for NVIDIA**
filters them. **Open Applications folder** opens the full Windows list for manual
selection, including entries that require special arguments. Built-in aliases
remain in automation/apps.json. Opening a program does not authorize controlling
its content. Supervised mode remains limited to its three original app choices.
Extra launch targets and Windows Search require Assistant mode.

Folder and document searches default to Downloads, Documents, Desktop and
data\workspace. Paste an absolute local path to use another folder, or use
“on my PC” to search across local drives within the search budget. Searches
use names only and exclude links and sensitive paths. Repository discovery
checks for a .git file or directory without reading it. See [COMMANDS.md](COMMANDS.md)
for drive, search, Git, navigation and sorting examples.

## PC care and Explorer

In **Assistant** mode, try “Find files named handout on my PC”, then
“Open the first file”. An exact document or media path also works. JARVIS
checks the Explorer selection and asks the Windows default app to open it.
Source files and archives can be selected in Explorer without running them.

Use **PC care** to review free space, Windows Defender status, app crashes
and possible unused desktop apps. While the UI is open, local reports refresh
about every 15 minutes. Windows notification settings can suppress the desktop
alert. The sidebar badge stays available. Reports use Windows logs and limited
Explorer launch history. They cannot certify that a PC is free of malware or
that an app is unused.

“Find large files” checks metadata in common personal folders on demand.
“Clean my storage” prepares an unchecked selection of old user Temp files.
Only selected, unchanged .tmp files can be removed after confirmation.
**This removal is permanent.** Windows cleanup recommendations, antivirus
scans and uninstall decisions stay in their respective Windows interfaces.

## Privacy and permissions

- The server binds to `127.0.0.1` only and requires a per-run bearer token for
  control requests. Health and UI assets are available over loopback.
- Chat history and explicit memories live in `data\jarvis.sqlite3`. This folder
  is ignored by Git. Desktop input and screen requests are excluded from new chat history. Ordinary model chat is stored locally.
- Screen sharing starts only after clicking **Analyze screen** and choosing a
  screen/window in the browser. The captured frame is sent to Ollama for that
  request and is not written to disk or added to the conversation database.
- Explicit project notes are plain Markdown files in `data/notebooks/<project>`.
  A local SQLite index associates registered filenames with conversations.
  JARVIS reads only registered notes. Removing a file from that folder removes
  it from future retrieval. Prior chat responses may still mention it.
- **Live commands** is opt-in. Nearby speech may trigger actions. Live audio
  stays in memory and ordinary chat may be saved locally. During spoken playback,
  only a pause command is accepted by voice. Use **Pause live** to end the session.
- For a reviewed draft, use **Push to talk** or **Alt+M**. Wait for **Listening**.
  Local Whisper Base detects a pause or accepts **Finish** after you speak.
  Review the draft before sending. A recognized Stop during an active task cancels it.
  [Voice controls](COMMANDS.md#voice-input) include microphone selection, English,
  Hindi and automatic language detection. Audio stays in memory during capture.
  **Speak** reads a chosen reply. Optional **Speak replies** reads completed
  replies to unedited voice drafts submitted from this tab while visible.
  Use **Stop voice** to interrupt playback.
- Speech output uses Piper locally when installed, or a Windows SAPI voice.
  Windows dictation remains available as an English fallback. No wake word is active.
- This laptop already has the speech runtime and model. For a fresh installation,
  Whisper input expects a Python 3.11 virtual environment in
  `voice/whisper-runtime` with `faster-whisper==1.2.1` and `sounddevice==0.5.6`.
  It reads a complete cached `Systran/faster-whisper-base` snapshot under
  `~/.cache/huggingface/hub`. JARVIS never downloads a model while listening.
- The Piper engine is GPL-3.0-or-later. The Cori/Hi-Fi TTS voice model card is
  kept beside the model; its dataset is CC BY 4.0 and requires attribution.
  See [Piper's licensing notes](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md).
- The action log stores tool names, outcomes, and timestamps, not tool
  arguments or conversation text.
- Tool permissions are derived from the typed request, not from screenshots,
  documents, or other model-provided content. The default **Assistant** mode
  runs periodic local PC checks and supports explicitly requested tools.
  **Observer** mode is
  read-only. **Supervised** mode is temporary (10 minutes) and limited to the
  selected Calculator, File Explorer, or Notepad app.
- JARVIS refuses to start with an elevated Windows administrator token.
  Press **Ctrl+Alt+F12** at any time to cancel active tasks.
- Calculator uses targeted UI Automation. An explicit single digit button
  press additionally requires the foreground Calculator. JARVIS checks
  permissions in code and does not accept model-generated desktop commands.
- Delete saved memories from the Memory view. Public search, memory deletion,
  temporary file removal and model unload each require a matching single-use confirmation valid for
  45 seconds. Stop cannot undo actions Windows has already completed.
- JARVIS will not save obvious password, API-key, token, OTP, or recovery-code
  memories.
- Model tool calls cannot execute arbitrary commands, modify files, submit forms, send
  messages, make purchases, or perform financial actions. UI button automation
  is limited to explicit, low-impact buttons and blocks sensitive actions.

## Language and scope

Routine desktop operations run without Ollama. For [common command typos](COMMANDS.md#automatic-spelling-help)
and unfamiliar Calculator wording, JARVIS can ask the selected installed model
to check a single locally validated interpretation. The code binds the action
and target before inference, masks literal inputs and rejects unexpected model
output. Automatic correction excludes closing apps, saving and arbitrary paths. General chat can
request read-only tools. The four-round limit still applies.

The voice interface offers push-to-talk and opt-in live mode. There is no wake-word listener,
general shell, autonomous file editing, automatic messaging or continuous
screen monitoring. Use the Memory view for specific deletions.

## Troubleshooting

- **Ollama offline:** start Ollama and confirm it is listening on
  `127.0.0.1:11434`; JARVIS does not start or reinstall it automatically.
- **No models listed:** run `ollama list`. JARVIS will not download a model.
- **Model fails to load:** close memory-heavy applications and choose a smaller
  installed model or a shorter context. The 9B models require more resources
  than the 6 GB GPU can hold by themselves.
- **Screen analysis unavailable:** choose a model whose Ollama capabilities
  include `vision`, then use a Chromium-based browser with screen-capture
  permission.
- If the port is busy, confirm the running project and build before restarting.
  Use Ctrl+C for a foreground server. Never terminate a process based on port alone.
- To rerun tests, use the following commands from the project folder.

```powershell
py -3.11 -m py_compile jarvis.py notebooks.py automation\desktop.py automation\corrections.py tests\test_jarvis.py
py -3.11 -m unittest discover -s tests -v
node --check web\app.js
node --test tests\test_stream.js
```
