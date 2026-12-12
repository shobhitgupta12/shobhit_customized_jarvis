# Architecture decisions

- The desktop entry point uses a single-instance x64 WinForms executable with
  an isolated WebView2 profile. It reuses the loopback server or starts the
  project Python entry point in the background. The host restricts navigation
  to the local UI. Ctrl+Alt+J uses Windows RegisterHotKey with repeat suppressed
  and invokes the same reviewed voice flow as the in-page microphone button.
  Exiting the desktop client releases this binding. The server owns Ctrl+Alt+F12.
- A separate circular WinForms tool window appears without taking focus.
  The host reasserts its topmost position after showing it. Dragging stores
  two coordinates in `data/ball-position.txt`. The main window minimizes
  on a user close request and pauses the microphone. Two fixed messages
  from the local page report when to show the microphone indicator. The
  sign-in switch manages a per-user Startup link with the `--orb` argument.

- JARVIS is a separate local layer in this folder; the existing `OpenJarvis`
  clone, its virtual environment, the root `Jarvis.cmd`, and its speech TOML
  are not modified.
- A Python standard-library HTTP server serves the UI and binds exclusively to
  `127.0.0.1`. Control routes require a fresh random bearer token and validate the
  Host and Origin headers.
- Ollama is accessed through its loopback HTTP API. The installed model list is
  discovered at runtime; requests are rejected unless the selected model is
  already installed.
- Requests carry a UUID. The registry admits 12 active tasks and retains
  terminal records for 10 minutes, capped at 1,024 records. A FIFO queue
  serializes desktop control. Model calls use a separate single slot. The
  browser retains a pending ID per tab and reconciles interrupted streams
  through authenticated GET /api/task. Restarting clears in-memory state.
- The router binds intent, application and arguments. On a miss,
  automation/corrections.py checks common command patterns and compares
  each target against approved names using bounded spelling distance.
  A single corrected command must parse to an allowed typed intent.
  The selected local model checks masked wording without tools or history.
  Only MATCH accepts that correction. Unfamiliar explicit Calculator phrasing
  also supports ENTER or CALCULATE for a pre-bound numeric request.
  Model calls finish before entering the desktop queue. The executor
  checks permissions independently, runs a static PowerShell adapter under
  normal execution policy and compares observed results. General chat tools
  are read-only. Side effects require dedicated validated handlers.
- Calculator and Notepad use UI Automation. Explorer uses Shell.Application
  for path verification and sorting. The original aliases in automation/apps.json
  are supplemented by Windows AppsFolder discovery. automation/installed.py
  resolves names against the current inventory. The adapter matches the name
  and registration fingerprint again before launch. Desktop targets require
  a GUI executable under a supported installation root and a path without
  reparse points. No shortcut arguments are forwarded. Packaged apps require
  matching Windows package identity. A visible, enabled window owned by the
  expected process or package is required for success. Open Applications folder
  navigates to the fixed Windows shell location for manual selection.
  Windows Search uses the verified
  Explorer taskbar toggle. No generic keyboard, terminal or script tool is exposed.
- Closing uses WM_CLOSE on a verified window and waits for the handle to disappear.
  Notepad insertion uses EM_REPLACESEL on a verified empty editor and checks
  both the resulting text and the selected tab's modified flag. The save
  preview keeps a digest of the window identity, tab IDs and labels on the
  server. A single-use decision expires after 45 seconds. The authenticated
  confirmation endpoint accepts only a request ID, nonce and boolean. The
  adapter checks the digest before invoking Save or Save all and requires
  all original tabs to be clean before it requests closure.
- Accepted events and task status distinguish chat responses from desktop
  actions. Interrupted streams cannot replay a confirmation.
- Desktop context expires after five minutes and choices after two minutes.
  The router preserves literal Windows paths. Filesystem commands require
  File Explorer permission. Python checks local drive type and path components
  before access. The Windows adapter repeats those checks for Explorer operations
  and verifies the resulting view. Repository discovery checks .git metadata
  only. Search is bounded and cancellable. A numbered repository choice
  revalidates both the directory and marker before opening it.
  Recovery is limited to checking or retrying a failed fresh Calculator entry.
- Document selection keeps file identity and timestamps in the conversation
  for two minutes. Only a direct user request can open a supported file.
  Explorer verifies the selection, Python rechecks identity and the default
  application receives an open request. Its rendering is outside JARVIS.
- PC care runs locally in Assistant mode. The UI requests a cached report
  every 15 minutes. A fixed PowerShell script reads Defender state, event
  IDs 1116, 1000 and 1002, running process names and AppsFolder registrations.
  Python checks exact executable paths against Explorer launch timestamps.
  Missing evidence never marks an app unused. The UI stores an alert digest
  and notification preference. The desktop host accepts a fixed PC care notification
  signal from the local page and never displays file or event details in Windows.
- Large-file discovery and cleanup preview run only on request. Cleanup accepts
  opaque IDs from a five-minute in-memory preview, with an independent 45-second
  approval bound to the exact selection. The server checks user Temp location,
  age, metadata, file identity, link count and exclusive handle before setting
  file disposition on Windows. It verifies disappearance before reporting removal.
  Repeated requests with new IDs are intentional. Abrupt server termination
  can lose a task result, so the client never retries a command automatically.
- SQLite stores ordinary model chat text, explicit memories, and minimal action outcomes.
  Screen images are sent only in-memory to a vision-capable Ollama model and
  are excluded from persistent message storage.
- Each conversation has its own UUID and desktop session. A SQLite mapping
  connects project chats to a shared notebook. Existing projects keep their
  original conversation UUID as their first chat. Unmapped chats belong to
  General. Sidebar titles and timestamps come from persisted messages. Older
  history uses a message ID cursor. Browser storage keeps selection IDs while
  drafts and local-only messages remain in page memory.
  Notebook text lives in new Markdown files, created exclusively under the data
  directory. SQLite stores project names, conversation IDs and generated filenames.
  The notebook checks regular files, link counts, directory ancestry, size and
  credential patterns. It ignores unregistered files and never scans repositories.
  Search ranks up to 80 recent entries. Ordinary project chat receives a bounded
  excerpt of the latest entry and up to two matches. The server authorizes tools
  from the original typed message before adding quoted context. Screen requests,
  detected sensitive prompts and deterministic desktop commands skip note retrieval.
- Focus reads existing task stream and voice states. Canvas animation runs only
  in the visible Focus view and respects reduced motion. Push-to-talk transcripts
  require review. Opt-in playback is tab-local.
- The voice/listen.py worker captures one microphone at 16 kHz in memory.
  Local Silero speech detection limits leading and trailing silence. Whisper
  Base runs on CPU with INT8 weights and three threads. English push-to-talk
  uses a static vocabulary hint. Capture and playback exclude each other in
  this mode. The browser scopes cancellation and draft updates to a session.
- Explicit live mode keeps Whisper loaded and reads bounded audio frames
  while earlier phrases transcribe. The server processes standalone stop
  phrases immediately. It drops other speech overlapping playback and
  clears pending commands on pause. The server checks a session ID, chat,
  request ID and exact command before dispatch through the normal task path.
  Up to five commands may wait. UI polling renews a 15-second lease. The
  emergency hotkey, mode changes, connection loss or audio overflow end
  capture. No session resumes on reload.
- Windows `System.Speech` is invoked through reviewed local PowerShell scripts
  for one-shot en-US push-to-talk and fallback TTS. Optional Piper neural TTS
  runs from a separate Python environment with its own local model; temporary
  WAV output is deleted after playback. Windows dictation requires review.
- The browser UI uses local static assets without a package manager or external
  font/service requests.
- Context defaults to 4096 tokens to balance the measured 6 GB VRAM against
  current memory pressure. The user can select a larger context when resources
  permit.
