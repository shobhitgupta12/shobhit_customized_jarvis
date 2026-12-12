# JARVIS command reference

Use [local JARVIS](http://127.0.0.1:8765/) in Assistant mode with Windows unlocked. Send one line at a time. Replace sample numbers, text and names. Desktop targets expire after five minutes and search choices after two minutes. Use the same conversation for follow-ups.

## Automatic spelling help

Send your command normally. When JARVIS recognizes one likely correction, it checks the wording with your selected local Ollama model. If the model agrees, JARVIS runs the command, checks the result and shows **Interpreted as** in the reply. Commands the router already understands still work offline.

| What you can type | What JARVIS tries to do |
| --- | --- |
| `opne caluclator and tpye 9292*344` | Calculate 9292 × 344 in Windows Calculator |
| `opne notepda and tyep Helo!!` | Type exactly **Helo!!** in a blank Notepad editor |
| `opne chorme` | Open Google Chrome |
| `launch vs cdoe` | Open Visual Studio Code |
| `caluclator kholo` | Open Calculator |
| `opne windwos serch` | Open Windows Search |
| `srot downlaods by sze` | Sort Downloads by size |
| `fnid files named handout in downlaods` | Find matching files in Downloads |

Spelling help covers common commands and approved targets. JARVIS keeps Calculator numbers, Notepad text and custom search names out of the spelling prompt. Use the exact name for a local path. Close, save and delete actions are excluded from automatic repair. If the spelling check is unavailable or unclear, send the full command again with the intended app or folder.

## Start or reopen a chat

Click **+ New chat** in the left sidebar for a fresh conversation. **Search chats** filters the current project's titles by the first saved prompt. Select a title to continue or click **Load earlier messages** above a long conversation. On small screens, use **+** for a new chat and **☰** to open history. Exit Focus with **Esc** to see the sidebar.

Each chat has its own message and desktop context. Project notes remain available across that project's chats. Drafts and actions excluded from saved history stay in the open page only. Refreshing or leaving the page clears them.

## Floating JARVIS ball

| Action | Result |
| --- | --- |
| Click the round J | Maximize JARVIS |
| Drag the ball | Move it and remember its position |
| Minimize or switch to another app | Show the ball above other windows and keep current voice input active |
| Click the main window’s × | Return to the ball and pause microphone input |
| Right-click → Pause microphone | End the live session or discard push-to-talk input when the red dot appears |
| Right-click → Reset position | Return the ball to the right side of the primary screen |
| Right-click → Start at sign-in | Toggle the current user's Windows Startup shortcut |
| Right-click → Exit desktop app | Quit the desktop client and release Ctrl+Alt+J |

## Projects, Focus and voice

Choose **Project → + New project** in Assistant mode and name it, for example **DSA Prep**. Select that project again to return to its conversation. Choose **General** to go back to the original chat. Each tab remembers its selection until closed.

```text
Save project note: Finished arrays. Next step is two-pointer practice.
Project note: Use C++ for the graph exercises.
Where did we leave off?
Show project notes
Search project notes for arrays
```

These commands work with Ollama offline. **Project notes** also opens a form and shows the latest 20 notes. JARVIS saves each entry as a separate Markdown file under `data/notebooks/<project name>`. Personal memories saved with “Remember” are shared across projects.

Ask Ollama a follow-up such as “Which topic should I practise next?” JARVIS includes the most recent note and up to two relevant excerpts from the current project. Note search covers the latest 80 entries. Use short, specific notes without passwords or keys.

Click **Focus** to see live status beside the chat. Press **Esc** to return.

### Live commands

In **Assistant** mode, select Whisper in **Inference settings** and click **Live commands** or type `Start live mode`. Confirm the microphone prompt and wait for **Mic on · Listening**. This mode sends recognized speech automatically. Nearby voices can also issue commands.

Speak one request at a time with a short pause between phrases. For example, say “Open Calculator” and then “Now 9292”. You can also type while JARVIS works. The current chat shows progress, streamed replies and the waiting count. Up to five commands can wait.

| Control | What happens |
| --- | --- |
| Say `Stop`, `Jarvis stop`, `Pause`, `Ruk jao` or `Bas karo` | Pauses the microphone, cancels the current task where possible and clears waiting commands |
| **Pause live**, **Esc** or **Ctrl+Alt+J** during live mode | Pauses without waiting for speech recognition |
| **Ctrl+Alt+F12** | Global emergency stop for active tasks and live listening |
| **Live commands** or type `Resume live mode` | Starts a fresh queue in the current chat |
| **Speak replies** | Reads brief results when the queue is empty. During playback, voice accepts stop commands only |

Use the button to resume because a paused microphone is off. Completed steps stay in place. Normal permissions and confirmations still apply. Live mode also pauses if the connection expires, the queue fills beyond its limit, the input fails or the permission mode changes. Keep individual phrases under 25 seconds.

### Voice input

**Ctrl+Alt+J** brings the desktop app forward and starts voice input even when
minimized. Leave JARVIS open for the global shortcut. Press it again to finish
Whisper capture. In the browser, the shortcut works with the page focused.
**Ctrl+Alt+F12** remains the emergency stop for active tasks.

1. In **Inference settings**, choose **Voice input → Whisper · English** for English commands. **Auto-detect** and **Hindi** are also available. Mixed-language results vary.
2. Choose **Microphone** if Windows picked the wrong input. Use **Microphone Array** to speak into the laptop or **Headset** to use your earbuds.
3. Click **Push to talk** or press **Alt+M**. Wait for **Listening** and check that the level meter moves when you talk.
4. Speak one request, such as “Open Calculator and type twenty-four times twenty-eight.” Pause for about two seconds or press **Finish** or **Alt+M** again. **Cancel** or **Esc** discards the recording.
5. Review the draft, especially names and numbers, then press **Enter**. A recognized Stop during an active task cancels it. **Speak replies** reads completed responses to unedited voice drafts. Editing a draft leaves playback manual.

Push-to-talk Whisper listens for up to 25 seconds. Windows dictation uses the default microphone and ends automatically. If a draft is already present, JARVIS keeps it.

## Find and launch programs

```text
List apps
List all installed apps
Show apps
List approved apps
What apps can you open
Search apps for Chrome
Search apps for NVIDIA
Find app Code
Open Applications folder
Open Cursor
Launch Postman
Open GitHub Desktop
Docker Desktop kholo
Open MongoDB Compass
Open MySQL Workbench
Open RStudio
Open Windows Settings
Open Task Manager
Open Claude
Open Chrome
Launch VS Code
Start CLion
Switch to Excel
Bring up Paint
VS Code kholo
Open Windows Search
Open search bar
```

**List apps** checks Windows for launchable programs, including installations added since JARVIS started. **Search apps for** filters the list. Say **Open**, **Launch** or **Start** followed by the full name. For example, use `Open NVIDIA Control Panel` when several names match NVIDIA. The shortcuts `Open GitHub`, `Open Docker` and `Open MongoDB` refer to GitHub Desktop, Docker Desktop and MongoDB Compass.

**Open Applications folder** shows the full Windows Applications view in Explorer. Use it to choose entries manually, including web shortcuts and programs with special startup arguments. JARVIS does not launch arbitrary executables, scripts, shells, password managers or installers by name. Windows Search opens the search panel for you to type into.

App launching requires Assistant mode. JARVIS checks the app window before reporting success. Background-only programs may not expose a window. Opening an app grants no permission to type, click, send messages or edit files inside it. Calculator, Notepad and Explorer have separate controls below.

### Built-in shortcuts

The table covers the original named shortcuts. Use **List apps** for the current list on this laptop.

| Program | Other names | Registered on this laptop |
| --- | --- | --- |
| Google Chrome | chrome | Yes |
| Microsoft Edge | edge | Yes |
| Firefox | mozilla firefox | Yes |
| Brave | brave browser | Yes |
| Visual Studio Code | vs code, vscode | Yes |
| Word | microsoft word, ms word | Yes |
| Excel | microsoft excel, ms excel | Yes |
| OneNote | microsoft onenote, ms onenote | Yes |
| PowerPoint | microsoft powerpoint, ms powerpoint | Yes |
| VLC media player | vlc | Yes |
| Paint | ms paint, mspaint | Yes |
| Clock | alarms | Yes |
| WhatsApp | — | Yes |
| Telegram Desktop | telegram | Yes |
| Media Player | — | Yes |
| Microsoft Teams | teams | Yes |
| Microsoft To Do | to do, todo | Yes |
| Microsoft Whiteboard | whiteboard | Yes |
| Microsoft Clipchamp | clipchamp | Yes |
| Outlook | mail | Yes |
| Weather | — | Yes |
| Microsoft Store | store | Yes |
| Snipping Tool | — | Yes |
| Photos | — | Yes |
| Spotify | — | No |
| CLion | clion 2025.2.3 | Yes |
| WinRAR | — | Yes |
| Copilot | microsoft copilot | Yes |
| Phone Link | — | Yes |
| Sticky Notes | notes | Yes |
| Sound Recorder | voice recorder | Yes |

## Calculator

```text
Open Calculator
Open Calculator and type 9292
Open Calculator and type 9292*344
Type 939*292935 in Calculator
Enter 125.5 in Calculator
Calculate 125 multiplied by 48
Compute 45 divided by 9
Calculate 23 plus 12
Calculate 90 minus 8
24*28
What is 24*28
Press 7 in Calculator
Click five on Calculator
Clear Calculator
Minimize Calculator
Restore Calculator
Switch to Calculator
Close Calculator
Exit Calculator
Quit Calculator
```

Use Standard mode. A calculation takes two nonnegative numbers up to 16 digits each and one operator. Use +, -, *, /, x, ×, ÷, plus, minus, times, multiplied by, divided by or guna. “What is 24*28” answers in chat. “Calculate 24*28” uses the Windows app. Single-digit button presses require foreground Calculator. Finish or explicitly clear a pending calculation before replacing it.

### After a verified Calculator command

```text
Now 939330
Type 123
Append 45
Now 24*28
Ab 888
Isme 20202 type karo
```

“Now” starts a fresh entry. “Append” extends the existing number. After a failed fresh number entry, JARVIS can check the display and retry up to twice.

```text
Try again
You have not typed it
You didn't type it
Do it
```

## Notepad

```text
Open Notepad
Open Notepad and type Hello Shobhit
Open Notepad and write Meeting at 5 PM
Notepad kholo aur Hello likho
Minimize Notepad
Restore Notepad
Switch to Notepad
Close Notepad
Close Notepad and save all the files
Save all and close Notepad
Save everything then close Notepad
Notepad band karo
Notepad ko save karke band karo
```

### After a verified Notepad command

```text
Type Buy milk and tea
Write Finish the assignment
Isme likho Hello Shobhit
```

Typing uses a blank editor and can create another tab. It supports up to 1,000 characters including line breaks. Text after “type” is literal. Send the save command separately.

Plain close leaves unsaved tabs open. Review your changes before clicking **Save all and close** within 45 seconds. Existing files are updated in place. Use **Cancel** to decline. A typed “yes” cannot approve it. Complete filename and overwrite dialogs in Notepad. Ask to close again if required. Bulk saving requires a single Notepad window and readable tab status.

## File Explorer

```text
Open File Explorer
Open file manager
Open my files
Open Downloads
Open Documents
Open Desktop
Open workspace
List Downloads
List files in Documents
List files
List this folder
Show my files
Go back
Open that folder
Minimize File Explorer
Restore File Explorer
Switch to File Explorer
```

File manager defaults to Downloads. “List files” shows up to 20 permitted entries from the first 200 inspected. “Go back” returns to the previous verified folder.

### Local drives and full paths

Copy a folder's path from File Explorer and paste it into JARVIS. An absolute drive path on its own opens the folder. You can also put it after a command. Quotes from Windows **Copy as path** work. Replace these example paths with folders that exist on your laptop.

```text
List drives
Open C drive
Open Home
Open Pictures
Open Music
Open Videos
Open "C:\My Projects"
Open folder C:\Users
List folders in C:\Users
List files in C:\My Projects
Sort C:\My Projects by name
Open Handout folder in C:\College
Find files named main.py in C:\My Projects
Open Handout folder on my PC
```

After opening a folder with JARVIS, use these in the same chat. “Here” refers to that verified directory, even if you change Explorer tabs yourself.

```text
List folders
Open src folder here
Find files named README.md here
Open parent folder
Go back
Open this folder
```

### Local Git repositories

```text
Open this repo
List repos
List repos here
List repositories in Downloads
List repos in "C:\My Projects"
Open the second one
Open myjarvis repo
Open Demo repo in C:\My Projects
Open repository "C:\My Projects\Demo"
List repos on my PC
```

“Open this repo” opens the Git root containing JARVIS. “List repos” searches near the last verified folder, the project and your user profile. For a different drive, give a folder path or ask to search “on my PC”. A search shows up to five matches. Choose by position within two minutes. The Git check looks for a regular .git file or directory and leaves its contents alone. Use a plain folder command for a project without this marker.

Folder browsing respects Windows permissions. Network shares, hidden dot directories, sensitive paths, links, junctions and other reparse points are excluded. Large searches can stop early. A direct local path avoids the search limit. JARVIS can list supported source filenames. It does not read their contents, run code, clone, commit or push.

### Folder search

```text
Open Handout folder for me
Open Handout from Downloads
Find Projects folder in Documents
Search for Notes folder
Open Downloads and find Handout
Downloads mein Handout kholo
Open the first one
Open the second one
Open the third one
Open the fourth one
Open the fifth one
```

A unique folder match can open directly. Use the numbered choices only when JARVIS asks which folder to open. If a search hits its limit, specify a location.

### File search

```text
Find files named handout
Find files named handout in Downloads
Search files called report in Documents
Find handout.pdf in Downloads
Find budget.xlsx in Documents
Find notes.txt in workspace
Find presentation.pptx in Desktop
Find resume.docx in Documents
Find draft.rtf in Downloads
```

Search matches file names and returns up to five paths. It leaves the files closed. In Assistant mode, choose a result within two minutes or give an exact filename or path.

~~~text
Find files named handout on my PC
Open the first file
Open report.pdf in Downloads
Open "D:\College\Course notes.pdf"
Open holiday.jpg in Pictures
Reveal file "D:\Projects\demo\main.py"
~~~

JARVIS verifies the Explorer selection before asking Windows to open a document, image, audio file or video. Partial or ambiguous searches need an explicit choice. Archives and source files can be revealed in Explorer only. Links, sensitive paths and executable files are excluded.

If a **folder** search offers related files, use one of these follow-ups to select them in Explorer.

```text
Show them
Show in Explorer
Show matching files
Show the matching PDFs in Downloads
Select the matches
Highlight the files
```

### Sorting

```text
Open Downloads and sort by size
Sort Downloads by size largest first
Sort Documents by date newest first
Sort Desktop by name ascending
Sort workspace by type descending
Sort files in Downloads by date modified oldest first
Sort by name
Arrange by type ascending
Order by size smallest first
```

Sorting changes the Explorer view and leaves files in place. Without a location it uses the recent folder. Default order is ascending for name and type, descending for size and date.

### PC care

Open **PC care** in the sidebar in Assistant mode, or use these commands.

| Command | Result |
| --- | --- |
| Check my PC | Drive space, Defender status, app errors and possible unused apps |
| Check for malware | Defender real-time protection, reported active threats and recent detections |
| Show bugs | App crashes and hangs recorded in the last seven days |
| Show unused apps | Matched desktop apps last launched through Explorer at least 90 days ago |
| Find large files | Up to ten large documents, archives and media files with **Show in Explorer** |
| Clean my storage | A preview of old temporary files with no files preselected |

Checks run about every 15 minutes while JARVIS is open. Use **Notify me of changes** to control alerts. **Check now** can reuse results collected in the last 30 seconds. Use **Windows Security** for an antivirus scan. Launch history is incomplete, so review each suggestion in **Installed apps**.

**Review temp files** checks up to 2,000 top-level entries in your user Temp folder. It offers up to 12 nonempty .tmp files created and last modified at least seven days ago. Select individual files and verify the confirmation within 45 seconds. **Deletion is permanent and skips the Recycle Bin.** A new preview replaces the old one. Changed or locked files are skipped. Personal folders are excluded from deletion. **Windows cleanup** opens Windows storage recommendations.

## More Hinglish examples

```text
Calculator kholo aur 888 type karo
Calculator kholo aur 8 guna 9 type karo
Wapas Calculator kholo
Calculator band karo
Notepad kholo
File manager kholo
Downloads kholo
Wapas jao
Ruk jao
```

## Task controls

```text
Task status
Last task status
Status
Stop
Cancel
Stop task
Ruk jao
```

During a running request use **Stop**, type “Stop” or press **Ctrl+Alt+F12** to cancel active work. Completed changes remain in place.

## Web and memory

- In the chat page use `Google Python tutorials`, `Search the web for DSA practice` or `Search web for C++ vectors`. Confirm before the browser opens the Google query.
- Use `Remember that I prefer Python` or `Remember my name is Shobhit` to save a fact locally. Use **Memory** to view or delete an entry. “Forget” directs you there.
- For greetings try `Hello`, `Hi`, `Hey` or `Hlooo`.

## AI chat and interface controls

A local model with tool support can answer questions like `What is my current RAM usage?`, `Show my CPU and GPU usage`, `How much disk space is free?`, `What is my battery percentage?`, `Which Ollama models are installed?`, `What is my name?` or `What did I tell you about my preferences?`. Available metrics depend on Windows and installed hardware. Ordinary questions, coding help and writing requests are free-form.

**Push to talk** transcribes speech into the composer for review. **Speak** reads a reply aloud. **Analyze screen** sends a chosen screenshot to a local vision model once. There is no always-listening wake word.

Only Calculator and Notepad support close. There is no general force quit, unrestricted typing, file deletion, rename, move, program installation or automatic message sending command.
