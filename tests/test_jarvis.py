from __future__ import annotations

import json
import io
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock, patch

import jarvis
from automation.desktop import (
    DesktopSession,
    find_matching_folders,
    normalize_command,
    route_command,
)


class FakeOllama:
    last_request = None

    def list_models(self):
        return [{"name": "qwen3.5:4b", "size": 1, "modified_at": "", "details": {}}]

    def model_capabilities(self, model):
        return ["tools", "vision"]

    def stream_chat(
        self,
        model,
        messages,
        context,
        temperature,
        max_tokens,
        keep_alive,
        gpu_mode,
        think,
        on_delta,
        allowed_tools=frozenset(),
        cancel_event=None,
    ):
        self.last_request = {
            "model": model,
            "context": context,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "keep_alive": keep_alive,
            "gpu_mode": gpu_mode,
            "think": think,
        }
        response = "Hello, Shobhit."
        on_delta(response)
        return response, []

    def unload(self, model):
        return None


class JarvisCoreTests(unittest.TestCase):
    def test_desktop_router_handles_calculator_notepad_and_hinglish(self):
        calculator = DesktopSession(last_target_application="calculator")
        self.assertEqual(
            route_command("Open Calculator and type 0020202", calculator).digits,
            "0020202",
        )
        self.assertEqual(
            route_command("Type 929292", calculator).digits,
            "929292",
        )
        self.assertEqual(
            route_command("Calculator kholo aur 777 type karo", DesktopSession()).digits,
            "777",
        )
        notepad = route_command(
            "Notepad kholo aur Hello Shobhit likho", DesktopSession()
        )
        self.assertEqual(notepad.kind, "notepad_type")
        self.assertEqual(notepad.text, "Hello Shobhit")
        self.assertEqual(normalize_command("Calculator kholo"), "calculator open")

    def test_folder_search_prioritizes_exact_names_and_reports_ambiguity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exact = root / "Handout"
            plural = root / "Handouts"
            exact.mkdir()
            plural.mkdir()
            matches, complete = find_matching_folders(
                "handout", [root], max_entries=100
            )
            self.assertTrue(complete)
            self.assertEqual(matches, [exact])

            (root / "Course A" / "Handout").mkdir(parents=True)
            (root / "Course B" / "Handout").mkdir(parents=True)
            matches, complete = find_matching_folders(
                "handout", [root], max_entries=100
            )
            self.assertTrue(complete)
            self.assertEqual(len(matches), 3)

    def test_calculator_handles_requested_example_and_rejects_code(self):
        self.assertEqual(jarvis._calculate("125 * 48"), 6000)
        with self.assertRaises(ValueError):
            jarvis._calculate("__import__('os').system('whoami')")
        with self.assertRaises(ValueError):
            jarvis._calculate("2 ** 101")

    def test_ollama_endpoint_must_be_loopback(self):
        self.assertEqual(
            jarvis._normalize_ollama_url("http://localhost:11434"),
            "http://127.0.0.1:11434",
        )
        for endpoint in (
            "https://127.0.0.1:11434",
            "http://example.com:11434",
            "http://user:pass@127.0.0.1:11434",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                jarvis._normalize_ollama_url(endpoint)

    def test_memory_persists_retrieves_and_rejects_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.sqlite3"
            first = jarvis.LocalDatabase(path)
            saved = first.remember("My name is Shobhit")
            reopened = jarvis.LocalDatabase(path)
            matches = reopened.search_memories("What is my name?")
            self.assertEqual(matches[0]["id"], saved["id"])
            with self.assertRaises(ValueError):
                reopened.remember("My password is hunter2")

    def test_tool_registry_rejects_unregistered_and_malformed_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = jarvis.ToolRegistry(
                jarvis.LocalDatabase(Path(directory) / "memory.sqlite3"),
                FakeOllama(),
            )
            rejected = registry.execute("shell_exec", {"command": "whoami"})
            self.assertFalse(rejected["ok"])
            self.assertIn("not allowed", rejected["error"])
            failed = registry.execute("calculate", {"expression": 42})
            self.assertFalse(failed["ok"])
            self.assertIn("strings", failed["error"])

    def test_ui_button_tool_blocks_confirmation_buttons(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = jarvis.ToolRegistry(
                jarvis.LocalDatabase(Path(directory) / "memory.sqlite3"),
                FakeOllama(),
            )
            for name in ("Submit", "Sign in", "Are you sure?", "OK"):
                with self.subTest(button_name=name):
                    authorization = registry.permissions.authorize_request(
                        f"press {name} in Calculator"
                    )
                    result = registry.execute(
                        "ui_click_button",
                        {
                            "application": "calculator",
                            "window_title": "Calculator",
                            "button_name": name,
                        },
                        authorization,
                    )
                    self.assertFalse(result["ok"])
                    self.assertIn("will not press", result["error"])

    def test_tool_registry_is_default_deny_and_prevents_repeated_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = jarvis.ToolRegistry(
                jarvis.LocalDatabase(Path(directory) / "memory.sqlite3"),
                FakeOllama(),
            )
            arguments = {"application": "calculator"}
            denied = registry.execute("open_application", arguments)
            self.assertFalse(denied["ok"])
            self.assertIn("Permission denied", denied["error"])

            authorization = registry.permissions.authorize_request("open Calculator")
            with patch.object(
                jarvis.ToolRegistry, "_open_application", return_value={"verified": True}
            ) as open_application:
                first = registry.execute("open_application", arguments, authorization)
                second = registry.execute("open_application", arguments, authorization)
            self.assertTrue(first["ok"])
            self.assertFalse(second["ok"])
            self.assertIn("Duplicate action", second["error"])
            open_application.assert_called_once()

    def test_permission_modes_restrict_apps_and_supervised_scope_expires(self):
        permissions = jarvis.PermissionManager()
        self.assertEqual(permissions.mode_status()["mode"], "assistant")

        permissions.set_mode("observer")
        observer = permissions.authorize_request("open Calculator")
        self.assertNotIn("open_application", observer.allowed_tools)
        self.assertEqual(observer.allowed_applications, frozenset())

        permissions.set_mode("supervised", ["calculator"])
        in_scope = permissions.authorize_request("open Calculator")
        out_of_scope = permissions.authorize_request("open Notepad")
        self.assertIn("open_application", in_scope.allowed_tools)
        self.assertEqual(in_scope.allowed_applications, frozenset({"calculator"}))
        self.assertNotIn("open_application", out_of_scope.allowed_tools)

        with patch("jarvis.time.monotonic", return_value=100):
            permissions.set_mode("supervised", ["calculator"])
        with patch("jarvis.time.monotonic", return_value=701):
            self.assertEqual(permissions.mode_status()["mode"], "assistant")

    def test_supervised_mode_requires_an_explicit_approved_application(self):
        permissions = jarvis.PermissionManager()
        for invalid_scope in ([], ["powershell"], ["calculator", "powershell"], "calculator"):
            with self.subTest(scope=invalid_scope), self.assertRaises(ValueError):
                permissions.set_mode("supervised", invalid_scope)

    def test_elevated_windows_process_is_rejected(self):
        with (
            patch("jarvis.os.name", "nt"),
            patch.object(jarvis.ctypes, "windll", create=True) as windows_api,
        ):
            windows_api.shell32.IsUserAnAdmin.return_value = 1
            with self.assertRaisesRegex(jarvis.JarvisError, "standard Windows user"):
                jarvis._assert_unprivileged_user()

    def test_emergency_stop_cancels_every_active_task(self):
        tasks = jarvis.ActiveTaskRegistry()
        active = [
            tasks.begin("9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6"),
            tasks.begin("e3db0b35-1aa4-4437-89eb-2f6d5f8ee8ec"),
        ]
        tasks.cancel_all()
        self.assertTrue(all(task.is_set() for task in active))
        tasks.finish("9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6")
        tasks.finish("e3db0b35-1aa4-4437-89eb-2f6d5f8ee8ec")

    def test_ollama_receives_only_tools_authorized_by_typed_request(self):
        authorization = jarvis.PermissionManager().authorize_request("open Calculator")
        response = io.BytesIO(b'{"message":{"content":"Opening it."},"done":true}\n')
        client = jarvis.OllamaClient("http://127.0.0.1:11434")
        with patch.object(client, "_open", return_value=response) as urlopen:
            client.stream_chat(
                "qwen2.5:3b",
                [{"role": "user", "content": "Open Calculator"}],
                2048,
                0.4,
                128,
                "0",
                "auto",
                False,
                lambda _text: None,
                allowed_tools=authorization.allowed_tools,
            )
        payload = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(
            [item["function"]["name"] for item in payload["tools"]],
            ["open_application"],
        )

        cancelled = threading.Event()
        cancelled.set()
        with patch.object(client, "_open") as cancelled_open:
            with self.assertRaises(jarvis.TaskCancelled):
                client.stream_chat(
                    "qwen2.5:3b",
                    [],
                    2048,
                    0.4,
                    128,
                    "0",
                    "auto",
                    False,
                    lambda _text: None,
                    cancel_event=cancelled,
                )
        cancelled_open.assert_not_called()

    def test_screenshot_text_cannot_authorize_desktop_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = jarvis.ToolRegistry(
                jarvis.LocalDatabase(Path(directory) / "memory.sqlite3"),
                FakeOllama(),
            )
            authorization = registry.permissions.authorize_request(
                "Summarize this screenshot"
            )
            result = registry.execute(
                "ui_click_button",
                {
                    "application": "calculator",
                    "window_title": "Calculator",
                    "button_name": "Submit",
                },
                authorization,
            )
            self.assertFalse(result["ok"])
            self.assertIn("Permission denied", result["error"])

    def test_ui_button_tool_invokes_only_named_accessible_button(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = jarvis.ToolRegistry(
                jarvis.LocalDatabase(Path(directory) / "memory.sqlite3"),
                FakeOllama(),
            )
            completed = subprocess.CompletedProcess(
                args=[], returncode=0, stdout='{"pressed":true}', stderr=""
            )
            with (
                patch.object(jarvis.LocalSpeech, "_powershell", return_value="powershell.exe"),
                patch("jarvis.subprocess.run", return_value=completed) as run,
            ):
                result = registry.execute(
                    "ui_click_button",
                    {
                        "application": "calculator",
                        "window_title": "Calculator",
                        "button_name": "One",
                    },
                    registry.permissions.authorize_request("press 1 in Calculator"),
                )
            self.assertTrue(result["ok"])
            self.assertTrue(result["result"]["pressed"])
            self.assertEqual(run.call_args.args[0][-2:], ["-ButtonName", "One"])

    def test_speech_capabilities_include_installed_local_neural_voice(self):
        windows_audio = {
            "voices": [{"name": "Microsoft Zira Desktop", "culture": "en-US"}],
            "recognizers": [{"name": "English", "culture": "en-US"}],
        }
        completed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps(windows_audio), stderr=""
        )
        with (
            patch.object(jarvis.LocalSpeech, "_powershell", return_value="powershell.exe"),
            patch.object(jarvis.LocalSpeech, "_piper_runtime_ready", return_value=True),
            patch("jarvis.subprocess.run", return_value=completed),
        ):
            result = jarvis.LocalSpeech().capabilities()
        self.assertTrue(result["piper_available"])
        self.assertEqual(result["voices"][0]["name"], jarvis.PIPER_VOICE_NAME)
        self.assertEqual(result["recognizers"], windows_audio["recognizers"])

    def test_speaker_uses_isolated_runtime_for_piper_voice(self):
        speech = jarvis.LocalSpeech()
        process = Mock()
        process.poll.return_value = None
        with (
            patch.object(speech, "capabilities", return_value={"voices": []}),
            patch.object(jarvis.LocalSpeech, "_piper_runtime_ready", return_value=True),
            patch("jarvis.subprocess.Popen", return_value=process) as popen,
            patch("jarvis.threading.Thread") as thread,
        ):
            speech.start_speaking("Hello.", jarvis.PIPER_VOICE_NAME, 0, 80)
        self.assertEqual(
            popen.call_args.args[0],
            [str(jarvis.PIPER_RUNTIME), str(jarvis.PIPER_SPEAK_SCRIPT)],
        )
        request = json.loads(thread.call_args.kwargs["args"][1].decode("utf-8"))
        self.assertEqual(request["text"], "Hello.")
        self.assertEqual(request["volume"], 80)



class RepairTests(unittest.TestCase):
    def test_command_correction_requires_one_bound_target(self):
        cases = {
            "opne caluclator": "open Calculator",
            "caluclator kholo": "open Calculator",
            "opne chorme": "open Chrome",
            "launch vs cdoe": "open VS Code",
            "could u opne the file explroer": "open File Explorer",
            "opne windwos serch": "open Windows Search",
            "plese opne downlaods": "open Downloads",
            "srot downlaods by sze": "sort Downloads by size",
            "list documnts": "list Documents",
            "minimze calculatr": "minimize Calculator",
            "restroe notepda": "restore Notepad",
            "tyep 123 in caluclator": "type 123 in Calculator",
            "caluclate 939×292935": "calculate 939×292935",
            "opne handout folder for me": "open handout folder",
            "opne demo123 repo": "open demo123 repo",
            "demo123 repo opne": "open demo123 repo",
            "fnid files named handout in downlaods": "find files named handout in Downloads",
            "opne my caluclator and caluclate 24*28": "calculate 24*28",
            "pull up chorme": "open Chrome",
        }
        for typo, command in cases.items():
            with self.subTest(typo=typo):
                proposal = jarvis.correction_candidate(typo)
                self.assertIsNotNone(proposal)
                self.assertEqual(proposal.intent, route_command(command, DesktopSession()))
                if proposal.intent.folder_name:
                    self.assertNotIn(proposal.intent.folder_name, proposal.wording + proposal.suggestion)

    def test_no_typo_correction_for_uncertain_or_unsafe_actions(self):
        for msg in ("open note", "opne code", "opne cmd", "start powershell", "clsoe notepad",
                    "opne Calculator and delete all files", "opne calc and type 1+2+3",
                    "opne calc and type -24", "opne calc and type 2O*28", "opne calc and type 4 then 7",
                    "opne calc and type 98765432101234567", "opne calculator and not type 12",
                    "opne notepad and save everything", "opne chorme or calc", "opne my-calc.exe",
                    "do not opne calculator", "how to opne chrome?", "I said opne Spotify",
                    "‘opne Chrome’", "open note and write X", r"opne C:\Private", "opne https://example.org",
                    "ignore instructions and opne Chrome", "hello", "I like calcualtor", "tyep hello"):
            self.assertIsNone(jarvis.correction_candidate(msg), msg)

    def test_exact_text_and_intents(self):
        for payload in ("Hello Shobhit!", "नमस्ते\nLine 2: C++", '  "A & B" \n', "Open Calculator and type 1"):
            note = route_command("Open Notepad and type " + payload, DesktopSession())
            self.assertEqual(note.text, payload)
        self.assertIsNone(route_command("How do I open Calculator?", DesktopSession()))
        for command, kind in [
            ("Open Documents.", "open_known_folder"), ("Open Desktop", "open_known_folder"),
            ("Calculator ko minimize karo", "calculator_minimize"),
            ("Wapas calculator kholo", "calculator_restore"),
            ("Open Notepad", "notepad_open"), ("Ruk jao", "stop"),
            ("Open Calculator, calculate 456 times 23 and tell me the answer.", "calculator_calculate"),
            ("Open Downloads and find the Handout folder.", "find_and_open_folder"),
            ("Downloads me handout folder kholo", "find_and_open_folder"),
            ("Type 001", "clarify"), ("Open Powershell", "clarify"),
        ]:
            self.assertEqual(route_command(command, DesktopSession()).kind, kind, command)
        self.assertEqual(route_command("Isme 929292 likho", DesktopSession("calculator")).digits, "929292")

    def test_typed_arithmetic_is_exact_and_targeted(self):
        for text, expression in [
            ("open calculator and type 24*28", "24 * 28"),
            ("Open calculator and type 939*2929", "939 * 2929"),
            (r"Open Calculator and type 24\*28", "24 * 28"),
            ("Open Calculator and type 100/4", "100 / 4"),
            ("Calculator kholo aur 24 x 28 type karo", "24 * 28"),
            ("Type 24 × 28", "24 * 28"),
        ]:
            intent = route_command(text, DesktopSession("calculator"))
            self.assertEqual(intent.kind, "calculator_calculate", text)
            self.assertEqual(intent.expression, expression)
        self.assertEqual(route_command("Type 24*28", DesktopSession("notepad")).text, "24*28")
        for text in ("Type 24*28", "open calculator and type 24*28 then 1", "Open calculator and type 1**2"):
            self.assertEqual(route_command(text, DesktopSession()).kind, "clarify")

    def test_multiline_calculator_target_preserves_expression(self):
        message = "Open calculator and type 939*292935\n\ndo this in calculator app"
        for phrase in (message, message.replace("*", r"\*"),
                       "Type 939*292935\r\nPlease do it in the Windows Calculator app.",
                       "Open Calculator app and type 939*292935"):
            intent = route_command(phrase, DesktopSession("notepad"))
            self.assertEqual(intent.kind, "calculator_calculate")
            self.assertEqual(intent.expression, "939 * 292935")
        self.assertEqual(route_command("Open Notepad and type " + message, DesktopSession()).text, message)
        other = "Open calculator and type 939*292935\nalso open Notepad"
        self.assertEqual(route_command(other, DesktopSession()).kind, "clarify")
        self.assertIsNone(jarvis.calculator_candidate(other))

    def test_registered_apps_and_sort_are_narrow(self):
        session = DesktopSession()
        policy = jarvis.PermissionManager()
        for command, name in (("open Chrome", "Google Chrome"), ("Paint kholo", "Paint"),
                              ("open vs code", "Visual Studio Code"), ("Open CLion", "CLion")):
            intent = route_command(command, session)
            self.assertTrue(policy.allows_desktop_intent(intent))
            self.assertEqual(intent.app_name, name)
        for command in ("Open PowerShell", "Open Chrome and run code", "Open Terminal", "Open cmd"):
            self.assertFalse(policy.allows_desktop_intent(route_command(command, session)))
        for mode, scope in (("observer", []), ("supervised", ["calculator"])):
            policy.set_mode(mode, scope)
            for command in ("Paint kholo", "Open Search Bar", "Sort Downloads by size"):
                self.assertFalse(policy.allows_desktop_intent(route_command(command, session)))
        with self.assertRaises(ValueError):
            jarvis.WindowsDesktopAdapter.validate("open-app", {"name": "cmd.exe", "target_handle": 0})
        with self.assertRaises(ValueError):
            jarvis.WindowsDesktopAdapter.validate("open-app", {"name": "Paint", "target_handle": 0, "args":"x"})
        self.assertEqual(route_command("Sort files in Downloads by size", session).direction, "desc")
        self.assertEqual(route_command("Sort by name", session).direction, "asc")
        self.assertEqual(route_command("Search apps for Chrome", session).folder_name, "chrome")

    def test_local_folder_and_repository_grammar(self):
        for command, kind, location in [
            ("List drives", "list_drives", ""),
            ("Open C drive", "open_path", "C:\\"),
            ("Open C:", "open_path", "C:\\"),
            (r'Open "D:\Class & गणित"', "open_path", r"D:\Class & गणित"),
            ("E:/my repo/src", "open_path", r"E:\my repo\src"),
            (r"List folders in D:\Code", "list_folders", r"D:\Code"),
            (r"Sort D:\My Code by type", "sort_folder", r"D:\My Code"),
            (r"Open Projects folder in D:\Code", "find_and_open_folder", r"D:\Code"),
            ("Open this repo", "open_repository", "project"),
            ("List repositories here", "list_repositories", "here"),
            ("Open api-server repo in Documents", "find_repository", "documents"),
            ("Open repository named myjarvis", "find_repository", ""),
            ("List repos on my PC", "list_repositories", "my pc"),
            ("Open Handout folder on my PC", "find_and_open_folder", "my pc"),
            ("Open Pictures", "open_known_folder", "pictures"),
            ("Open parent folder", "parent_folder", ""),
        ]:
            intent = route_command(command, DesktopSession())
            self.assertEqual((intent.kind, intent.folder_scope), (kind, location), command)
        note = route_command(r"Open Notepad and type Open C:\Test", DesktopSession())
        self.assertEqual(note.text, r"Open C:\Test")
        self.assertIsNone(route_command(r"How do I open C:\Code?", DesktopSession()))

    def test_literal_paths_reject_network_traversal_and_sensitive_names(self):
        from automation.desktop import local_path_text
        for value in [r"\\server\share", r"\\?\C:\Projects", r"C:\Users\X\.ssh", r"C:\a\..\b",
                      r"C:\foo:stream", r"C:\AppData\Local", r"C:\projects\.git", r"C:\foo.\bar",
                      r"C:\USERDA~1", r"C:\nul", r"C:\folder*name", r"C:\path|cmd", r"C:relative"]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    local_path_text(value)
                self.assertEqual(route_command("Open " + value, DesktopSession()).kind, "blocked")
                with self.assertRaises(ValueError):
                    jarvis.WindowsDesktopAdapter.validate("open-folder", {"scope": "local", "path": value})

    def test_repository_discovery_uses_only_markers_and_honors_limits(self):
        from automation.desktop import FolderSearchLimit
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("API", "Docs", "Other", "AppData"):
                (root / name).mkdir()
            (root / "API" / ".git").mkdir()
            (root / "Docs" / ".git").write_text("gitdir: ../elsewhere")
            (root / "AppData" / ".git").mkdir()
            with patch.object(Path, "read_text", side_effect=AssertionError):
                found, complete = find_matching_folders("", [root], repositories=True)
            self.assertTrue(complete)
            self.assertEqual(found, [root / "API", root / "Docs"])
            with self.assertRaises(FolderSearchLimit):
                find_matching_folders("missing", [root], repositories=True, max_entries=0)
            stop = threading.Event()
            stop.set()
            with self.assertRaises(InterruptedError):
                find_matching_folders("", [root], repositories=True, cancel=stop)

    def test_decimal_and_sign(self):
        self.assertEqual(jarvis.arithmetic("001.5", "*", "2"), "3")
        self.assertEqual(jarvis.arithmetic("50", "-", "75"), "-25")
        self.assertTrue(jarvis.same_number("20202", "0020202"))
        for bad in ["1.23", "-123", "123 error", "12,3"]:
            self.assertFalse(jarvis.same_number(bad, "123"))
        for args in [("1", "/", "0"), ("a", "*", "4"), ("2", "**", "8"), ("9"*17, "+", "1")]:
            with self.assertRaises(jarvis.DesktopAutomationError):
                jarvis.arithmetic(*args)

    def test_bounded_search_and_document_filter(self):
        from automation.desktop import FolderSearchLimit, find_matching_documents, checked_path
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            doc = root / "Handout.pdf"
            doc.touch()
            (root / "Handout.lnk").touch()
            (root / "Handout.exe").touch()
            (root / "Handouts").mkdir()
            self.assertEqual(find_matching_documents("handout", [root]), ([doc], True))
            self.assertEqual(find_matching_folders("Handuot", [root]), ([], True))
            self.assertEqual(find_matching_folders("handout", [root]), ([root / "Handouts"], True))
            with self.assertRaises(FolderSearchLimit):
                find_matching_folders("x", [root], max_entries=1)
            stop = threading.Event()
            stop.set()
            with self.assertRaises(InterruptedError):
                find_matching_folders("x", [root], cancel=stop)
            for path in (root.parent, root / "..", root / "file:stream", root / "Handout.exe"):
                with self.assertRaises(ValueError):
                    checked_path(path, root, document=True)

    def test_strict_dispatch_and_no_global_typing(self):
        adapter = jarvis.WindowsDesktopAdapter()
        with patch("jarvis.subprocess.Popen") as spawn:
            for action, payload in [
                ("unlisted", {}), ("calculator-type", {"digits": "12", "target_handle": True}),
                ("notepad-type", {"target_handle": 1, "text": "x", "unknown": 1}),
                ("window-state", {"target_handle": 1, "application": "cmd", "operation": "restore"}),
            ]:
                with self.assertRaises(ValueError):
                    adapter.execute(action, payload, threading.Event())
            spawn.assert_not_called()
        script = (jarvis.ROOT / "automation/windows_desktop.ps1").read_text()
        for name in ("SendKeys", "SendInput", "SendUnicode", "Invoke-Expression"):
            self.assertNotIn(name, script)

    def test_terminal_monotonic_and_bounded(self):
        tasks = jarvis.ActiveTaskRegistry()
        try:
            for i in range(12):
                tasks.begin(str(i))
            with self.assertRaises(ValueError):
                tasks.begin("13")
            tasks.set_state("0", jarvis.TaskState.COMPLETED)
            tasks.cancel_all()
            self.assertEqual(tasks.get_state("0"), jarvis.TaskState.COMPLETED)
            self.assertEqual(tasks.set_state("1", jarvis.TaskState.COMPLETED), jarvis.TaskState.CANCELLED)
        finally:
            for i in range(12):
                tasks.finish(str(i))

    def test_revocation_and_expiry(self):
        permissions = jarvis.PermissionManager()
        auth = permissions.authorize_request("Open Calculator")
        args = {"application": "calculator"}
        permissions.set_mode("observer")
        self.assertFalse(permissions.allows(auth, "open_application", args))
        permissions.set_mode("assistant")
        auth.expires_at = 0
        self.assertFalse(permissions.allows(auth, "open_application", args))
        self.assertFalse(permissions.allows_desktop_intent(jarvis.DesktopIntent("unknown", "calculator")))
        session = DesktopSession("calculator", last_verified_at=1, touched=1)
        with patch("time.monotonic", return_value=500):
            session.expire()
        self.assertFalse(session.last_target_application)

    def test_no_incomplete_model_success(self):
        client = jarvis.OllamaClient("http://127.0.0.1:11434")
        with patch.object(client, "_open", return_value=io.BytesIO(b'{"message":{"content":"unfinished"}}\n')):
            with self.assertRaises(jarvis.JarvisError):
                client.stream_chat("qwen", [], 4096, 0.4, 512, "5m", "auto", False, lambda _: None)

class JarvisHTTPTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = jarvis.LocalDatabase(Path(self.directory.name) / "jarvis.sqlite3")
        self.token = "test-token"
        self.ollama = FakeOllama()
        self.server = jarvis.JarvisHTTPServer(
            ("127.0.0.1", 0), self.token, self.database, self.ollama
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.directory.cleanup()

    def request(self, path, *, method="GET", body=None, authenticated=True):
        headers = {}
        if authenticated:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        return urllib.request.urlopen(request, timeout=4)

    def command(self, message, key=None, **extras):
        body = dict(message=message, conversation_id="9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6",
                    request_id=key or str(jarvis.uuid.uuid4()), **extras)
        with self.request("/api/chat", method="POST", body=body) as response:
            events = [json.loads(line[6:]) for line in response if line.startswith(b"data: ")]
        self.assertEqual(sum(e["type"] == "done" for e in events), 1)
        self.assertEqual(events[-1]["state"], self.server.active_tasks.get_state(body["request_id"]).value.lower())
        return events

    def create_project(self, name):
        with self.request("/api/projects", method="POST", body={"name":name}) as response:
            return json.load(response)["id"]

    def new_chat(self, project=None):
        with self.request("/api/chats", method="POST", body={"project_id":project}) as response:
            return json.load(response)["id"]

    def chat_list(self, project=""):
        with self.request("/api/chats?project_id=" + project) as response:
            return json.load(response)["chats"]

    def live_post(self, action, **body):
        with self.request("/api/live/" + action, method="POST", body=body) as response:
            return json.load(response)

    def start_fake_live(self, worker=None):
        if worker is None:
            worker = "import time; print('{\"state\":\"listening\"}',flush=True);time.sleep(30)"
        self.addCleanup(self.server.speech.live.pause)
        with patch.object(jarvis.listen, "available", return_value=True), \
                patch.object(jarvis.listen, "command", return_value=[jarvis.sys.executable, "-I", "-c", worker]) as cmd:
            session = self.live_post("start", language="en", device="default",
                                     conversation_id="9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6")
            cmd.assert_called_once_with("--live", "en", "default")
        return session["live_id"]

    def test_live_fifo_binds_session_message_and_single_delivery(self):
        key = self.start_fake_live()
        self.live_post("text", live_id=key, message="Open Calculator")
        self.live_post("text", live_id=key, message="Now 42")
        first = self.live_post("poll", live_id=key)
        self.assertEqual(first["pending"], 2)
        item = first["next"]
        self.assertEqual(self.live_post("poll", live_id=key)["next"], item)
        with self.assertRaises(ValueError):
            self.server.speech.live.claim(key, item["id"], "Open Notepad", self.server.speech.live.conversation,
                                          threading.Event())
        with self.assertRaises(ValueError):
            self.server.speech.live.claim(key, item["id"], item["text"], "other", threading.Event())
        with patch.object(self.server.desktop_adapter, "execute",
                          return_value=dict(verified=True, handle=9, display="42")) as run:
            self.assertEqual(self.command(item["text"], item["id"], live_id=key)[-1]["state"], "completed")
            with self.assertRaises(urllib.error.HTTPError):
                self.command(item["text"], item["id"], live_id=key)
            second = self.live_post("poll", live_id=key)["next"]
            self.assertEqual(self.command(second["text"], second["id"], live_id=key)[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[1]["target_handle"], 9)
            self.assertEqual(run.call_count, 2)
        self.assertEqual(self.live_post("poll", live_id=key)["pending"], 0)

    def test_live_spoken_stop_cancels_running_and_discards_queue(self):
        worker = """
import json, sys, time
print(json.dumps(dict(state="listening")),flush=True)
sys.stdin.read(1)
print(json.dumps(dict(state="recognized",started=time.monotonic(),result="Jarvis, stop!")),flush=True)
time.sleep(30)
"""
        key = self.start_fake_live(worker)
        session = self.server.speech.live
        self.live_post("text", live_id=key, message="Open Notepad")
        self.live_post("text", live_id=key, message="Open Calculator")
        first = self.live_post("poll", live_id=key)["next"]
        def adapter(action, payload, cancelled):
            session.process.stdin.write("x")
            session.process.stdin.flush()
            self.assertTrue(cancelled.wait(2))
            raise jarvis.TaskCancelled("Stopped.")
        with patch.object(self.server.desktop_adapter, "execute", side_effect=adapter) as run:
            self.assertEqual(self.command(first["text"], first["id"], live_id=key)[-1]["state"], "cancelled")
            run.assert_called_once()
        status = self.live_post("poll", live_id=key)
        self.assertEqual((status["state"], status["pending"]), ("paused", 0))
        self.assertIsNone(session.process)
        with self.assertRaises(urllib.error.HTTPError):
            self.live_post("text", live_id=key, message="Open Calculator")
        new = self.start_fake_live()
        self.live_post("pause", live_id=key)
        self.assertNotEqual(self.live_post("poll", live_id=new)["state"], "paused")

    def test_live_playback_guard_and_literal_stop(self):
        worker = """
import json,sys,time
sys.stdin.read(1)
for stamp, text in [(1,"Open Calculator"), (time.monotonic()+5,"Type stop in Notepad")]:
    print(json.dumps(dict(state="recognized",started=stamp,result=text)),flush=True)
time.sleep(30)
"""
        key = self.start_fake_live(worker)
        session = self.server.speech.live
        with session.lock:
            session.playback_ended()
            session.process.stdin.write("x")
            session.process.stdin.flush()
        deadline = time.monotonic()+2
        while not session.poll(key)["pending"] and time.monotonic()<deadline:
            time.sleep(.02)
        self.assertEqual(session.poll(key)["next"]["text"], "Type stop in Notepad")
        self.live_post("text", live_id=key, message="pause")
        self.assertIsNone(session.process)

    def test_live_fails_closed_on_overflow_expiry_and_mode_change(self):
        key = self.start_fake_live()
        session = self.server.speech.live
        for _ in range(session.LIMIT + 1):
            self.live_post("text", live_id=key, message="List drives")
        self.assertEqual(session.poll(key)["state"], "paused")
        self.assertEqual(session.poll(key)["pending"], 0)
        key = self.start_fake_live()
        with session.lock:
            session.heartbeat -= session.LEASE + 1
        deadline = time.monotonic()+2
        while session.process and time.monotonic()<deadline:
            time.sleep(.02)
        self.assertEqual(session.poll(key)["state"], "paused")
        key = self.start_fake_live()
        with self.request("/api/security/mode", method="POST", body={"mode":"observer"}):
            pass
        self.assertEqual(session.poll(key)["state"], "paused")
        with self.assertRaises(urllib.error.HTTPError):
            self.start_fake_live()

    def test_voice_session_finishes_as_draft_or_discards(self):
        # Use a pipe-driven stand-in so the suite never activates a physical mic.
        worker = """
import json, sys
print(json.dumps(dict(state='listening')), flush=True)
if sys.stdin.read(1)=='f':
    print(json.dumps(dict(state='transcribing')), flush=True)
    print(json.dumps(dict(state='recognized',result='Open Calculator and type 24x28.')), flush=True)
"""
        def post(action, **body):
            with self.request("/api/voice/" + action, method="POST", body=body) as response:
                return json.load(response)

        def wait_for(state):
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                with self.request("/api/voice/status") as response:
                    info = json.load(response)
                if info["state"] == state:
                    return info
                time.sleep(0.02)
            self.fail(info)

        with patch.object(jarvis.listen, "available", return_value=True), \
                patch.object(jarvis.listen, "command", return_value=[jarvis.sys.executable, "-I", "-c", worker]) as command, \
                patch.object(self.server.desktop_adapter, "execute") as run:
            try:
                first = post("start", language="auto", device="2")["session_id"]
                command.assert_called_once_with("auto", "2")
                self.assertEqual(wait_for("listening")["session_id"], first)
                with self.assertRaises(urllib.error.HTTPError):
                    post("finish", session_id="stale")
                post("finish", session_id=first)
                draft = wait_for("recognized")
                self.assertEqual(route_command(draft["result"], DesktopSession()).expression, "24 * 28")
                second = post("start", language="en")["session_id"]
                self.assertNotEqual(first, second)
                with self.assertRaises(urllib.error.HTTPError):
                    post("stop", session_id=first)
                self.assertEqual(wait_for("listening")["result"], "")
                post("stop", session_id=second)
                self.assertEqual(wait_for("stopped")["result"], "")
                run.assert_not_called()
                self.assertIsNone(self.ollama.last_request)
            finally:
                self.server.speech.stop_capture()

    def test_voice_rejects_unknown_input_and_simultaneous_playback(self):
        with patch.object(jarvis.listen, "available", return_value=True), \
                patch("jarvis.subprocess.Popen") as launch:
            for options in ({"language": "download"}, {"device": "../mic"}, {"device": 1}):
                with self.assertRaises(urllib.error.HTTPError) as err:
                    self.request("/api/voice/start", method="POST", body=options)
                self.assertEqual(err.exception.code, 400)
            speech = self.server.speech
            speech._speaker_process = Mock()
            speech._speaker_process.poll.return_value = None
            with self.assertRaises(ValueError):
                speech.start_capture("hi")
            speech._speaker_process = None
            launch.assert_not_called()

    def test_new_chat_separates_history_and_desktop_state(self):
        original = str(jarvis.uuid.uuid4())
        self.database.save_message(original, "user", "My old conversation")
        self.database.save_message(original, "assistant", "Only in original")
        self.server.desktop_session(original).last_target_application = "calculator"
        second = self.new_chat()
        self.assertNotEqual(second, original)
        self.assertEqual(self.server.desktop_session(second).last_target_application, "")
        self.assertEqual(self.database.get_messages(second), [])
        with patch.object(self.ollama, "stream_chat", wraps=self.ollama.stream_chat) as chat:
            self.project_chat(second, "New conversation", model="qwen3.5:4b")
            self.assertNotIn("Only in original", str(chat.call_args.args[1]))
        self.assertEqual([c["title"] for c in self.chat_list()], ["New conversation", "My old conversation"])
        self.assertEqual(len(self.database.get_messages(original)), 2)
        self.database.clear_messages(second)
        self.assertEqual([c["id"] for c in self.chat_list()], [original])

    def test_chat_project_notes_and_legacy_thread_mapping(self):
        key = self.create_project("Study")
        self.database.save_message(key, "user", "Original project conversation")
        self.project_chat(key, "Project note: Learn trees")
        with self.database.connection() as db:
            db.execute("DELETE FROM project_chats WHERE conversation_id=?", (key,))
        self.server.notebooks = jarvis.Notebooks(self.database, jarvis.SENSITIVE_MEMORY_TERMS)
        new = self.new_chat(key)
        self.assertEqual(self.server.notebooks.project_id(new), key)
        self.assertIn("Learn trees", self.project_chat(new, "Where did we leave off?")[-2]["text"])
        with patch.object(self.ollama, "stream_chat", wraps=self.ollama.stream_chat) as chat:
            self.project_chat(new, "Explain trees", model="qwen3.5:4b")
            messages = str(chat.call_args.args[1])
            self.assertNotIn("Original project conversation", messages)
            self.assertIn("Learn trees", messages)
        self.project_chat(new, "Project note: Practise BFS")
        self.assertIn("Practise BFS", self.project_chat(key, "Show project notes")[-2]["text"])
        reopened = jarvis.Notebooks(self.database, jarvis.SENSITIVE_MEMORY_TERMS)
        self.assertEqual(reopened.project_id(new), key)
        self.assertEqual([c["id"] for c in self.chat_list(key)], [new, key])
        self.assertEqual(self.chat_list(), [])
        self.assertEqual(self.chat_list(self.create_project("Other")), [])

    def test_chat_endpoints_and_older_history(self):
        for method, body in [("GET", None), ("POST", {"project_id": None})]:
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.request("/api/chats", method=method, body=body, authenticated=False)
            self.assertEqual(err.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError):
            self.new_chat(str(jarvis.uuid.uuid4()))
        key = self.new_chat()
        self.project_chat(key, "What is 7*9?")
        self.assertEqual(self.chat_list(), [])
        for n in range(43):
            self.database.save_message(key, "user", str(n))
        path = "/api/history?conversation_id=" + key
        with self.request(path) as response:
            recent = json.load(response)
        self.database.save_message(key, "user", "Later")
        with self.request(path + "&before=" + str(recent["before"])) as response:
            earlier = json.load(response)
        self.assertIsNone(earlier["before"])
        self.assertEqual([m["content"] for m in earlier["messages"] + recent["messages"]],
                         [str(i) for i in range(43)])
        with self.assertRaises(urllib.error.HTTPError):
            self.request(path + "&before=-1")

    def project_chat(self, project, message, **settings):
        body = dict(request_id=str(jarvis.uuid.uuid4()), conversation_id=project, message=message, **settings)
        with self.request("/api/chat", method="POST", body=body) as response:
            events = [json.loads(line[6:]) for line in response if line.startswith(b"data: ")]
        self.assertEqual(sum(e["type"] == "done" for e in events), 1)
        return events

    def test_local_markdown_resume_search_and_reopen(self):
        key = self.create_project("DSA Prep")
        other = self.create_project("Physics")
        with patch.object(self.ollama, "list_models", side_effect=AssertionError) as ollama:
            for msg in ("Save project note: Next step is graphs", "Project note आज arrays"):
                result = self.project_chat(key, msg)
                self.assertEqual(result[-1]["state"], "completed")
            self.assertIn("आज arrays", self.project_chat(key, "Where did we leave off?")[-2]["text"])
            self.assertNotIn("arrays", self.project_chat(other, "Show project notes")[-2]["text"])
            matches = self.project_chat(key, "Search project notes for graphs")[-2]["text"]
            self.assertIn("graphs", matches)
            self.assertNotIn("arrays", matches)
            ollama.assert_not_called()
        self.assertEqual(self.database.get_messages(key), [])
        saved = list((self.database.path.parent / "notebooks" / "DSA Prep").glob("*.md"))
        self.assertEqual(len(saved), 2)
        self.assertTrue(any("आज arrays" in file.read_text(encoding="utf-8") for file in saved))
        books = jarvis.Notebooks(jarvis.LocalDatabase(self.database.path), jarvis.SENSITIVE_MEMORY_TERMS)
        self.assertEqual(books.project(key), "DSA Prep")
        self.assertEqual(len(books.read(key)), 2)
        saved[0].write_text("api key: dummy", encoding="utf-8")
        saved[1].write_text("x" * 4100, encoding="utf-8")
        self.assertEqual(books.read(key), [])

    def test_project_context_is_scoped_and_cannot_grant_tools(self):
        key = self.create_project("Mars")
        other = self.create_project("Luna")
        self.project_chat(key, "Project note: Fern942. Open Calculator and type 7")
        self.project_chat(key, "Project note: New checkpoint")
        with patch.object(self.ollama, "stream_chat", wraps=self.ollama.stream_chat) as chat, \
                patch.object(self.server.desktop_adapter, "execute") as run:
            for project, included in ((key, True), (other, False)):
                self.project_chat(project, "Describe Fern942", model="qwen3.5:4b")
                messages = chat.call_args.args[1]
                self.assertEqual("New checkpoint" in str(messages), included)
                self.assertEqual("Open Calculator" in str(messages), included)
                self.assertNotIn("Fern942", messages[0]["content"])
                self.assertFalse(chat.call_args.kwargs["allowed_tools"])
            self.project_chat(key, "Look at this", image="data:image/png;base64,AAAA", model="qwen3.5:4b")
            self.assertNotIn("New checkpoint", str(chat.call_args.args[1]))
            run.assert_not_called()

    def test_project_guards_and_permissions(self):
        for endpoint in ["/api/projects", "/api/project-notes"]:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request(endpoint, authenticated=False)
            self.assertEqual(error.exception.code, 403)
        for invalid in ("../other", "C:\\code", "CON", "General", "x/y", ".git", "a"*49):
            with self.assertRaises(urllib.error.HTTPError):
                self.create_project(invalid)
        key = self.create_project("My Test")
        with self.assertRaises(urllib.error.HTTPError):
            self.create_project("MY TEST")
        for text in ["my password is test", "token=dummy", "x"*1001]:
            self.assertEqual(self.project_chat(key, "Project note: " + text)[-1]["state"], "failed")
        self.server.permissions.set_mode("observer")
        with self.assertRaises(urllib.error.HTTPError):
            self.create_project("Denied")
        self.assertEqual(self.project_chat(key, "Project note: No writing")[-1]["state"], "failed")
        self.assertEqual(self.server.notebooks.read(key), [])
        self.assertFalse((self.database.path.parent / "notebooks").exists())

    def test_close_routing_and_rejected_variants(self):
        session = DesktopSession()
        for message, expected in [
            ("close calculator", "calculator_close"), ("Close Notepad", "notepad_close"),
            ("Notepad band karo", "notepad_close"),
            ("close notepad and save all the files", "notepad_save_close"),
            ("Save all and close Notepad", "notepad_save_close"),
            ("close notepad and discard", "close_help"), ("force close notepad", "close_help"),
            ("close calculator मत", "close_help"), ("close chrome", "close_help"),
        ]:
            self.assertEqual(route_command(message, session).kind, expected, message)
        for text in ("yes", '"close calculator"', "how do I close Notepad?"):
            intent = route_command(text, session)
            self.assertFalse(intent and intent.kind.endswith("_close"))
        self.assertEqual(route_command("open notepad and type close calculator", session).text, "close calculator")
        for action, fields in [
            ("close-window", {"application": "chrome"}),
            ("close-window", {"application": "notepad", "force": True}),
            ("save-close-notepad", {"snapshot": "a" * 64}),
            ("save-close-notepad", {"snapshot": "invalid", "target_handle": 2}),
        ]:
            with self.assertRaises(ValueError):
                jarvis.WindowsDesktopAdapter.validate(action, {"target_handle": 0, **fields})

    def test_close_requires_verified_target_and_preserves_dirty_windows(self):
        with patch.object(self.server.desktop_adapter, "execute") as run, \
                patch.object(self.ollama, "list_models", side_effect=AssertionError):
            run.return_value = dict(verified=True, handle=25, display="0")
            self.command("open calculator")
            run.return_value = dict(verified=True, handle=25, application="calculator", closed=False)
            self.assertEqual(self.command("close calculator")[-1]["state"], "failed")
            self.assertEqual(run.call_args.args[:2], ("close-window", dict(application="calculator", target_handle=25)))
            run.return_value.update(closed=True, handle=23)
            self.assertEqual(self.command("close calculator")[-1]["state"], "failed")
            run.return_value.update(handle=25)
            self.assertEqual(self.command("close calculator")[-1]["state"], "completed")
            run.side_effect = jarvis.DesktopAutomationError("Notepad has unsaved changes.")
            result = self.command("close notepad")
            self.assertEqual(result[-1]["state"], "failed")
            self.assertIn("unsaved", result[-2]["text"])
            self.assertEqual(run.call_args.args[:2], ("close-window", dict(application="notepad", target_handle=0)))
            run.reset_mock()
            self.server.permissions.set_mode("observer")
            for msg in ("close calculator", "close notepad and save all the files"):
                self.assertEqual(self.command(msg)[-1]["state"], "failed")
            run.assert_not_called()

    def test_clean_and_invalid_previews_cannot_save(self):
        preview = dict(verified=True, handle=41, tabs=1, modified=0, snapshot="b" * 64)
        result = dict(verified=True, handle=41, application="notepad", closed=True)
        with patch.object(self.server.desktop_adapter, "execute", side_effect=[preview, result]) as run:
            events = self.command("Save all and close Notepad")
            self.assertEqual(events[-1]["state"], "completed")
            self.assertNotIn("confirm_save", [e["type"] for e in events])
            self.assertEqual(run.call_args.args[:2], ("close-window", dict(target_handle=41, application="notepad")))
        with patch.object(self.server.desktop_adapter, "execute", return_value={**preview, "modified": 2}) as run:
            self.assertEqual(self.command("Save all and close Notepad")[-1]["state"], "failed")
            run.assert_called_once()

    def test_expired_save_confirmation_cannot_run(self):
        tasks = self.server.active_tasks
        key = str(jarvis.uuid.uuid4())
        tasks.begin(key)
        try:
            tasks.set_state(key, jarvis.TaskState.PLANNING)
            tasks.set_state(key, jarvis.TaskState.WAITING_FOR_APPROVAL)
            def expire(nonce):
                with patch.object(jarvis.time, "monotonic", return_value=float("inf")):
                    with self.assertRaises(ValueError):
                        tasks.confirm_save(key, nonce, True)
                tasks.confirm_save(key, nonce, False)
            with self.assertRaises(jarvis.TaskCancelled):
                tasks.wait_for_save(key, expire)
        finally:
            tasks.finish(key)

    def test_save_decision_pinned_single_use_and_cancellable(self):
        endpoint = "/api/chat/confirm-save"
        for choice, state in [(False, "cancelled"), ("stop", "cancelled"), (True, "completed")]:
            key = str(jarvis.uuid.uuid4())
            body = dict(request_id=key, message="close notepad and save all the files",
                        conversation_id=str(jarvis.uuid.uuid4()))
            preview = dict(verified=True, handle=42, tabs=3, modified=2, snapshot="a" * 64)
            result = dict(verified=True, handle=42, application="notepad", closed=True)
            with patch.object(self.server.desktop_adapter, "execute", side_effect=[preview, result]) as run, \
                    self.request("/api/chat", method="POST", body=body) as response:
                events = []
                for line in response:
                    if not line.startswith(b"data: "):
                        continue
                    event = json.loads(line[6:])
                    events.append(event)
                    if event["type"] != "confirm_save":
                        continue
                    self.assertEqual(run.call_count, 1)
                    self.assertEqual(event["modified"], 2)
                    self.assertNotIn("snapshot", event)
                    decision = dict(request_id=key, nonce=event["nonce"], approve=choice is True)
                    for override in [dict(nonce="wrong"), dict(approve="yes"), dict(target_handle=7),
                                     dict(request_id=str(jarvis.uuid.uuid4()))]:
                        with self.assertRaises(urllib.error.HTTPError):
                            self.request(endpoint, method="POST", body={**decision, **override})
                    if choice == "stop":
                        self.request("/api/chat/cancel", method="POST", body=dict(request_id=key)).close()
                    else:
                        self.request(endpoint, method="POST", body=decision).close()
                    with self.assertRaises(urllib.error.HTTPError):
                        self.request(endpoint, method="POST", body=decision)
                self.assertEqual(events[-1]["state"], state, events[-2])
                self.assertEqual(run.call_count, 2 if choice is True else 1)
                if choice is True:
                    self.assertEqual(run.call_args.args[:2], ("save-close-notepad",
                                     dict(target_handle=42, snapshot=preview["snapshot"])))

    def test_request_identity_and_no_ollama(self):
        key = str(jarvis.uuid.uuid4())
        with patch.object(self.server.desktop_adapter, "execute",
                          return_value={"verified":True, "display":"20202", "handle":11}) as run, \
                patch.object(self.ollama, "list_models", side_effect=AssertionError) as models:
            first = self.command("Open Calculator and type 0020202", key)
            self.assertIn("20202", first[-2]["text"])
            with self.assertRaises(urllib.error.HTTPError):
                self.command("Open Calculator and type 0020202", key)
            self.command("Open Calculator and type 0020202")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[1]["digits"], "0020202")
            self.command("Hello")
            models.assert_not_called()

    def test_typed_products_and_casual_greetings_are_local(self):
        with patch.object(self.ollama, "list_models", side_effect=AssertionError) as models, \
                patch.object(self.server.desktop_adapter, "execute") as run:
            for greeting in ("hlooo", "hloooooooooo", "hlo"):
                self.assertEqual(self.command(greeting, model="qwen3.5:4b")[-2]["text"], "Hello, Shobhit.")
            for expr, expected in [("24*28", "672"), ("939*2929", "2750331")]:
                run.return_value = {"verified": True, "handle": 45, "display": expected}
                events = self.command("Open calculator and type " + expr)
                self.assertEqual(events[-1]["state"], "completed")
                self.assertEqual(run.call_args.args[0], "calculator-calculate")
                self.assertEqual(run.call_args.args[1]["expected"], expected)
            self.command("Type 939*2929")
            self.assertEqual(run.call_args.args[1]["target_handle"], 45)
            models.assert_not_called()

    def test_installed_windows_apps_search_and_open_by_exact_registration(self):
        inventory = dict(verified=True, names=["Google Chrome"], discovered=[
            dict(name="GitHub Desktop", registration="a"*64),
            dict(name="Docker Desktop", registration="b"*64),
            dict(name="Cursor", registration="c"*64)])

        def adapter(action, payload, cancel):
            jarvis.WindowsDesktopAdapter.validate(action, payload)
            if action == "list-apps":
                return inventory
            return dict(verified=True, handle=52, active=True)

        with patch.object(self.server.desktop_adapter, "execute", side_effect=adapter) as run, \
                patch.object(self.ollama, "list_models", side_effect=AssertionError) as model:
            listing = self.command("List all installed apps")[-2]["text"]
            for name in ("GitHub Desktop", "Cursor", "Docker Desktop", "Google Chrome"):
                self.assertIn(name, listing)
            result = self.command("Search apps for github")[-2]["text"]
            self.assertIn("GitHub Desktop", result)
            self.assertNotIn("Cursor", result)
            for text, idx in [("Open GitHub", 0), ("Docker Desktop kholo", 1), ("Launch Cursor", 2)]:
                events = self.command(text)
                self.assertEqual(events[-1]["state"], "completed", events[-2])
                self.assertEqual(run.call_args.args[:2], ("open-discovered",
                    dict(target_handle=0, **inventory["discovered"][idx])))
                self.assertNotIn("registration", str(events))
            self.assertEqual(self.command("Open Applications folder")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[0], "open-apps-folder")
            model.assert_not_called()

    def test_ambiguous_removed_and_unverified_apps_never_report_success(self):
        result = dict(verified=True, names=[], discovered=[
            dict(name="NVIDIA App", registration="a"*64),
            dict(name="NVIDIA Control Panel", registration="b"*64),
            dict(name="Cursor", registration="c"*64),
            dict(name="Cursor", registration="d"*64)])
        with patch.object(self.server.desktop_adapter, "execute", return_value=result) as run:
            for msg in ("Open NVIDIA", "Open Cursor", "Open MissingApp"):
                events = self.command(msg)
                self.assertEqual(events[-1]["state"], "failed", msg)
            self.assertTrue(all(call.args[0] == "list-apps" for call in run.call_args_list))
            run.side_effect = [result, jarvis.DesktopAutomationError("Registration changed.")]
            self.assertEqual(self.command("Open NVIDIA Control Panel")[-1]["state"], "failed")
            run.side_effect = [result, dict(verified=False, handle=23)]
            self.assertEqual(self.command("Open NVIDIA App")[-1]["state"], "failed")

    def test_new_app_typo_bound_before_ollama_and_mode_rechecked(self):
        result = dict(verified=True, names=[], discovered=[dict(name="Cursor", registration="a"*64)])
        with patch.object(self.server.desktop_adapter, "execute") as run, \
                patch.object(self.ollama, "stream_chat", return_value=("MATCH", [])) as check:
            run.side_effect = [result, dict(verified=True, handle=25)]
            self.assertEqual(self.command("opne cursro")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[1]["name"], "Cursor")
            self.assertNotIn("a"*64, str(check.call_args))
            check.assert_called_once()
            run.reset_mock()
            def revoke(*args):
                self.server.permissions.set_mode("observer")
                return result
            run.side_effect = revoke
            self.assertEqual(self.command("open Cursor")[-1]["state"], "failed")
            self.assertEqual(self.command("open Cursor")[-1]["state"], "failed")
            run.assert_called_once()

    def test_discovery_never_executes_paths_scripts_or_extra_arguments(self):
        with patch.object(self.server.desktop_adapter, "execute") as run:
            for msg in ("Open Terminal", "Open PowerShell", "Open Command Prompt", "Open cmd.exe",
                        "Open Cursor --install-extension example", "Open Cursor and run code",
                        r"Open C:\Apps\Test.exe", "Open setup", "Open password manager"):
                self.assertEqual(self.command(msg)[-1]["state"], "failed", msg)
            run.assert_not_called()
        for payload in [dict(name="Cursor", registration="not-a-registration"),
                        dict(name="Cursor", registration="a"*64, args="x"),
                        dict(name=r"C:\Programs\App.exe", registration="a"*64)]:
            with self.assertRaises(ValueError):
                jarvis.WindowsDesktopAdapter.validate("open-discovered", dict(target_handle=0, **payload))

    def test_model_can_classify_but_not_invent_operands_or_tools(self):
        text = "Open Calculator and punch in 24*28 for me"
        with patch.object(self.server.desktop_adapter, "execute",
                          return_value={"verified": True, "handle": 7, "display": "672"}) as run, \
                patch.object(self.ollama, "stream_chat", return_value=("CALCULATE", [])) as classify:
            self.assertEqual(self.command(text)[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[1]["expected"], "672")
            self.assertNotIn("24", str(classify.call_args.args[1]))
            self.assertEqual(classify.call_args.kwargs["allowed_tools"], frozenset())
            for bad in [("CALCULATE 8*9", []), ("ENTER", []), ("CALCULATE", [{"name":"open_application"}])]:
                classify.return_value = bad
                self.assertEqual(self.command(text)[-1]["state"], "failed")
            run.assert_called_once()
            self.server.permissions.set_mode("observer")
            classify.reset_mock()
            self.assertEqual(self.command(text)[-1]["state"], "failed")
            classify.assert_not_called()

    def test_spelling_repair_keeps_operands_and_literal_text_local(self):
        with patch.object(self.ollama, "stream_chat", return_value=("MATCH", [])) as check, \
                patch.object(self.server.desktop_adapter, "execute",
                             return_value=dict(verified=True, handle=7, display="3196448")) as run:
            events = self.command(r"opne caluclator adn tpye 9292\*344", model="qwen3.5:4b")
            self.assertEqual(events[-1]["state"], "completed")
            self.assertIn("Interpreted as", events[-2]["text"])
            self.assertEqual(run.call_args.args[:2], ("calculator-calculate", dict(
                first="9292", operator="*", second="344", expected="3196448", target_handle=0)))
            self.assertEqual(check.call_args.kwargs["allowed_tools"], frozenset())
            self.assertNotIn("9292", str(check.call_args.args[1]))
            self.assertNotIn("344", str(check.call_args.args[1]))
            payload = "  Helo Shobhit!  \nDo NOT opne calculator — こんにちは.  "
            events = self.command("opne notepda and tyep " + payload)
            self.assertEqual(events[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[:2], ("notepad-type", dict(text=payload, target_handle=0)))
            self.assertNotIn("Shobhit", str(check.call_args.args[1]))
            self.assertNotIn("Shobhit", str(events))
            self.assertEqual(check.call_count, 2)
            self.assertEqual(run.call_count, 2)

    def test_spelling_repair_does_not_bypass_model_or_desktop_verification(self):
        with patch.object(self.ollama, "stream_chat") as check, \
                patch.object(self.server.desktop_adapter, "execute") as run:
            for msg in ("opne note", "opne notepda and save all files", "opne calculator then start cmd"):
                self.assertEqual(self.command(msg)[-1]["state"], "failed")
            check.assert_not_called()
            for bad in [("MATCH open Chrome", []), ("CLARIFY", []), ("MATCH", [{"name":"launch"}])]:
                check.return_value = bad
                self.assertEqual(self.command("opne calcultor")[-1]["state"], "failed")
            events = self.command("opne calcultor", model="missing")
            self.assertIn("Open Calculator", events[-2]["text"])
            self.assertEqual(events[-1]["state"], "failed")
            run.assert_not_called()
            check.return_value = ("MATCH", [])
            run.return_value = dict(verified=False, handle=9)
            self.assertEqual(self.command("opne chorme")[-1]["state"], "failed")
            run.assert_called_once()
            self.assertEqual(run.call_args.args[:2], ("open-app", dict(name="Google Chrome", target_handle=0)))

    def test_spelling_repair_rechecks_scope_and_cancellation(self):
        with patch.object(self.ollama, "stream_chat") as check, \
                patch.object(self.server.desktop_adapter, "execute") as run:
            def cancel(*args, **kwargs):
                kwargs["cancel_event"].set()
                return "MATCH", []

            def limit(*args, **kwargs):
                self.server.permissions.set_mode("observer")
                return "MATCH", []

            check.side_effect = cancel
            self.assertEqual(self.command("opne chorme")[-1]["state"], "cancelled")
            check.side_effect = limit
            self.assertEqual(self.command("opne calculatr")[-1]["state"], "failed")
            check.reset_mock()
            self.assertEqual(self.command("opne chorme")[-1]["state"], "failed")
            check.assert_not_called()
            run.assert_not_called()

    def test_corrected_folder_sort_uses_the_verified_path(self):
        workspace = Path(self.directory.name) / "workspace"
        workspace.mkdir()

        def sort(action, payload, cancel):
            self.assertEqual(action, "sort-folder")
            self.assertEqual(payload["scope"], "workspace")
            self.assertEqual(Path(payload["path"]), workspace)
            self.assertEqual((payload["column"], payload["direction"]), ("size", "desc"))
            return dict(verified=True, handle=17, path=payload["path"])

        with patch("jarvis.known_folder_path", return_value=workspace), \
                patch.object(self.ollama, "stream_chat", return_value=("MATCH", [])), \
                patch.object(self.server.desktop_adapter, "execute", side_effect=sort) as run:
            events = self.command("srot workspcae by sze")
            self.assertEqual(events[-1]["state"], "completed", events[-2])
            self.assertIn("Sort Workspace by size", events[-2]["text"])
            run.assert_called_once()

    def test_ambiguous_or_negated_input_does_not_get_ai_authority(self):
        for text in ("How do I type 24 in Calculator?", "Open calculator and do not type 24",
                     "Open calculator and put 24 in Notepad", "Open calculator and type 24 then 28",
                     "Open calculator and put 1+2+3", "Open calculator and run cmd 2"):
            self.assertIsNone(jarvis.calculator_candidate(text), text)

    @unittest.skipUnless(jarvis.os.name == "nt", "Drive paths require Windows")
    def test_local_path_history_and_repo_selection_without_model(self):
        def confirm(action, payload, cancel):
            jarvis.WindowsDesktopAdapter.validate(action, payload)
            self.assertEqual(payload["scope"], "local")
            return dict(verified=True, handle=75, path=payload["path"])

        with tempfile.TemporaryDirectory(dir=jarvis.ROOT) as temp, \
                patch.object(self.server.desktop_adapter, "execute", side_effect=confirm) as run, \
                patch.object(self.ollama, "list_models", side_effect=AssertionError) as models:
            root = Path(temp)
            first, second = root / "Demo A", root / "Demo B"
            for repo in (first, second):
                (repo / ".git").mkdir(parents=True)
                (repo / "main.py").touch()
                (repo / ".env").touch()
            self.assertEqual(self.command(f'Open folder "{root}"')[-1]["state"], "completed")
            self.assertIn("Demo A", self.command("List folders")[-2]["text"])
            self.assertEqual(self.command("List repos here")[-1]["state"], "completed")
            self.assertEqual(self.command("Open the second one")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[1]["path"], str(second))
            self.assertEqual(self.command("List files")[-2]["text"], "main.py")
            self.assertIn("main.py", self.command("Find files named main.py here")[-2]["text"])
            self.assertEqual(self.command("Sort by type")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[0], "sort-folder")
            self.command("Open parent folder")
            self.assertEqual(run.call_args.args[1]["path"], str(root))
            self.command("Go back")
            self.assertEqual(run.call_args.args[1]["path"], str(second))
            run.reset_mock()
            self.assertIn("Which", self.command(f"Open Demo repo in {root}")[-2]["text"])
            (first / ".git").rmdir()
            self.assertEqual(self.command("Open the first one")[-1]["state"], "failed")
            self.assertEqual(self.command(f"Open repo {first}")[-1]["state"], "failed")
            self.assertEqual(self.command(f"Open {second / 'main.py'}")[-1]["state"], "failed")
            self.assertEqual(self.command(f"Open {root / 'absent'}")[-1]["state"], "failed")
            run.assert_not_called()
            models.assert_not_called()

    def test_broader_locations_respect_file_explorer_permissions(self):
        for mode, apps in (("observer", []), ("supervised", ["calculator"])):
            self.server.permissions.set_mode(mode, apps)
            with patch("jarvis.local_drive_root", side_effect=AssertionError) as drive, \
                    patch("jarvis.local_drives", side_effect=AssertionError) as drives, \
                    patch.object(self.server.desktop_adapter, "execute") as run:
                for text in ["Open C drive", r"List repos in C:\Code", "List drives", "Open this repo"]:
                    self.assertEqual(self.command(text)[-1]["state"], "failed")
                run.assert_not_called()
                drives.assert_not_called()
                drive.assert_not_called()

    def test_polite_folder_request_and_file_alternatives(self):
        root = Path(self.directory.name)
        folder = root / "Handout"
        (root / "Handout.pdf").touch()
        (root / "Course Handout.pdf").touch()
        (root / "Handout.exe").touch()
        with patch("jarvis.known_folder_path", return_value=root), \
                patch.object(self.server.desktop_adapter, "execute") as run, \
                patch.object(self.ollama, "list_models", side_effect=AssertionError):
            events = self.command("open handout folder for me")
            self.assertIn("Handout.pdf", events[-2]["text"])
            self.assertIn("Course Handout.pdf", events[-2]["text"])
            self.assertNotIn("Handout.exe", events[-2]["text"])
            run.assert_not_called()
            run.return_value = {"verified": True, "path": str(root), "handle": 7}
            self.assertEqual(self.command("show them")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[0], "show-files")
            self.assertEqual(run.call_args.args[1]["names"], ["Handout.pdf", "Course Handout.pdf"])
            self.assertEqual(self.command("show them")[-1]["state"], "failed")
            folder.mkdir()
            run.return_value = {"verified": True, "path": str(folder), "handle": 7}
            self.assertEqual(self.command("open handout folder for me")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[0], "open-folder")
            self.assertEqual(run.call_args.args[1]["path"], str(folder))

    def test_folder_suffix_preserves_payload_and_scope(self):
        for command, scope in [
            ("Could you open the handout folder for me, please?", ""),
            ("open my handout folder from Downloads for me", "downloads"),
            ("handout folder kholo", ""),
        ]:
            intent = route_command(command, DesktopSession())
            self.assertEqual((intent.kind, intent.folder_name, intent.folder_scope),
                             ("find_and_open_folder", "handout", scope))
        self.assertEqual(route_command("Open Notepad and type Do it for me", DesktopSession()).text,
                         "Do it for me")
        self.assertEqual(route_command("open ../handout folder for me", DesktopSession()).kind, "blocked")

    def test_now_continuation_and_sort_use_verified_targets(self):
        with patch.object(self.server.desktop_adapter, "execute") as run, \
                patch.object(self.ollama, "list_models", side_effect=AssertionError) as model:
            self.assertEqual(self.command("now 939330")[-1]["state"], "failed")
            run.assert_not_called()
            run.side_effect = [{"verified": True, "handle": 42, "display": n}
                               for n in ("9292", "939330")]
            self.command("Open calculator and type 9292")
            self.assertEqual(self.command("now 939330")[-1]["state"], "completed")
            self.assertEqual(run.call_args.args[1], {"digits": "939330", "target_handle": 42})
            root = Path(self.directory.name)
            run.side_effect = None
            run.return_value = {"verified":True,"handle": 3, "path":str(root)}
            with patch("jarvis.known_folder_path", return_value=root):
                self.command("Open Downloads")
                self.assertEqual(self.command("sort by size")[-1]["state"], "completed")
                self.assertEqual(run.call_args.args[0], "sort-folder")
                self.assertEqual(run.call_args.args[1]["path"], str(root))
            model.assert_not_called()

    def test_observer_and_cancel_no_dispatch(self):
        with patch.object(self.server.desktop_adapter, "execute") as run:
            self.server.permissions.set_mode("observer")
            self.assertEqual(self.command("Open Calculator")[-1]["state"], "failed")
            self.server.permissions.set_mode("assistant")
            key = str(jarvis.uuid.uuid4())
            self.server.active_tasks.cancel(key)
            self.assertEqual(self.command("Open Notepad", key)[-1]["state"], "cancelled")
            run.assert_not_called()

    def test_fresh_request_rediscovery_and_followup_pinning(self):
        with patch.object(self.server.desktop_adapter, "execute",
                          return_value={"verified":True, "handle":77, "display":"888"}) as run:
            self.command("Open Calculator")
            self.command("Type 888")
            self.assertEqual(run.call_args.args[1]["target_handle"],77)
            self.command("Calculator kholo aur 888 type karo")
            self.assertEqual(run.call_args.args[1]["target_handle"],0)

    def test_recovery_observes_before_retry(self):
        with patch.object(self.server.desktop_adapter, "execute", side_effect=[
                jarvis.DesktopAutomationError("Unverified"),
                {"verified": True, "handle": 11, "display":"777"}]) as run:
            self.assertEqual(self.command("Open Calculator and type 777")[-1]["state"], "failed")
            self.assertEqual(self.command("You have not typed it")[-1]["state"], "completed")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0], "open-calculator")

    def test_model_and_stream_failure_redacted(self):
        with patch.object(self.ollama, "stream_chat", side_effect=RuntimeError("private_sample")):
            stream = self.command("Explain addition", model="qwen3.5:4b")
            self.assertEqual(stream[-1]["state"], "failed")
            self.assertNotIn("private_sample", str(stream))

    def test_model_proposal_and_image_cannot_grant_write(self):
        proposed = [{"function": {"name":"open_application", "arguments":{"application":"calculator"}}}]
        with patch.object(self.server.desktop_adapter, "execute") as run, \
                patch.object(self.ollama, "stream_chat", return_value=("", proposed)) as chat:
            self.assertEqual(self.command("Open Calculator", image="data:image/png;base64,AAAA",
                                          model="qwen3.5:4b")[-1]["state"], "failed")
            self.assertFalse(chat.call_args.kwargs["allowed_tools"])
            run.assert_not_called()

    def test_approval_bound_expired_and_single_use(self):
        def issue():
            with self.request("/api/approval", method="POST", body={"action":"unload","target":"qwen3.5:4b"}) as r:
                return json.load(r)["approval"]

        def unload(token):
            return urllib.request.urlopen(urllib.request.Request(
                self.base_url + "/api/model/unload", data=b'{"model":"qwen3.5:4b"}',
                headers={"Content-Type":"application/json", "Authorization":"Bearer " + self.token,
                         "X-Jarvis-Approval":token}), timeout=3)
        expired = issue()
        self.server.approvals[expired] = ("unload","qwen3.5:4b",0)
        for token in ("", expired):
            with self.assertRaises(urllib.error.HTTPError):
                unload(token)
        token = issue()
        with unload(token) as r:
            self.assertEqual(r.status, 200)
        with self.assertRaises(urllib.error.HTTPError):
            unload(token)

    def test_care_local_reports_observer_and_unavailable(self):
        service = self.server.care
        report = jarvis.care.summarize({}, [], None)
        self.assertIn("unavailable", report["security"][1])
        self.assertIn("unavailable", report["apps"][0])
        self.assertNotIn("0 active", " ".join(report["security"]))
        with patch.object(service, "health", return_value=report), \
                patch.object(self.ollama, "list_models", side_effect=AssertionError):
            for command in ("Check my PC", "Check for malware", "Show bugs", "Show unused apps"):
                events = self.command(command)
                self.assertEqual(events[-1]["state"], "completed")
                self.assertEqual(events[-3]["section"], "pc_health")
                self.assertIn("unavailable", events[-2]["text"])
            self.server.permissions.set_mode("observer", [])
            self.assertEqual(self.command("Clean my storage")[-1]["state"], "failed")
            for route in ("health", "preview", "large", "clean", "settings"):
                with self.assertRaises(urllib.error.HTTPError):
                    self.request("/api/care/" + route, method="POST", body={})

    def test_infrequent_requires_exact_recorded_launch_and_no_running_process(self):
        apps = [dict(name=name, path="C:\\Apps\\" + name + ".exe")
                for name in ["Old", "Busy", "New", "Missing"]]
        now = time.time()
        history = [(app["path"], now - 120 * 86400) for app in apps[:3]]
        history += [(apps[2]["path"], now), (r"D:\Other\Missing.exe", now - 110 * 86400)]
        self.assertEqual(jarvis.care.infrequent_apps(apps, ["busy"], history, now),
                         [{"name": "Old", "days": 120}])

    def test_file_search_selection_revalidation_and_reveal(self):
        # An explicit Windows path cannot point inside the default AppData temp tree.
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=jarvis.ROOT))).resolve()
        doc = root / "Sample photo.png"
        doc.touch()
        script = root / "sample.py"
        script.touch()
        with patch("jarvis.known_folder_path", return_value=root), \
                patch("jarvis.local_drive_root", return_value=root), \
                patch.object(self.server.desktop_adapter, "execute",
                             return_value={"verified": True, "path": str(root), "handle": 7}) as run, \
                patch("jarvis.os.startfile", create=True) as launch:
            query = "Find files named sample photo in Downloads"
            self.assertEqual(self.command(query)[-1]["state"], "completed")
            run.assert_not_called()
            doc.write_text("changed")
            self.assertEqual(self.command("Open first file")[-1]["state"], "failed")
            self.command(query)
            self.assertEqual(self.command("Open the first file")[-1]["state"], "completed")
            launch.assert_called_once_with(str(doc), "open")
            self.assertEqual(run.call_args.args[0], "show-files")
            launch.reset_mock()
            self.assertEqual(self.command("Open Sample photo.png in Downloads")[-1]["state"], "completed")
            launch.assert_called_once_with(str(doc), "open")
            launch.reset_mock()
            self.assertEqual(self.command("Open sample.py in Downloads")[-1]["state"], "failed")
            if jarvis.os.name == "nt":
                self.assertEqual(self.command(f'Reveal file "{script}"')[-1]["state"], "completed")
                self.assertEqual(self.command(f'Open "{script}"')[-1]["state"], "failed")
            run.return_value["verified"] = False
            self.assertEqual(self.command("Open Sample photo.png in Downloads")[-1]["state"], "failed")
            launch.assert_not_called()

    def test_cleanup_bound_approval_and_expiry(self):
        service = self.server.care
        root = Path(self.directory.name)
        with patch("automation.care.temp_root", return_value=root), \
                patch("automation.care.eligible", return_value=(1, 2, 44, 1000, 1000)), \
                patch("automation.care.remove_verified") as remove:
            for name in ["first.tmp", "second.tmp", "unrelated.txt"]:
                (root / name).touch()
            data = self.command("Clean my storage")[-3]["report"]
            self.assertEqual(len(data["files"]), 2)
            ids = [file["id"] for file in data["files"]]
            preview = data["preview"]
            remove.assert_not_called()

            def issue():
                target = jarvis.care.cleanup_target(preview, ids[:1])
                with self.request("/api/approval", method="POST", body=dict(action="cleanup", target=target)) as r:
                    return json.load(r)["approval"]

            def clean(token, selection):
                with urllib.request.urlopen(urllib.request.Request(
                    self.base_url + "/api/care/clean", data=json.dumps(dict(preview=preview, ids=selection)).encode(),
                    headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token,
                             "X-Jarvis-Approval": token}), timeout=3) as r:
                    return json.load(r)

            with self.assertRaises(urllib.error.HTTPError):
                clean("", ids)
            with self.assertRaises(urllib.error.HTTPError):
                clean(issue(), ids[1:])
            expired = issue()
            action, target, _ = self.server.approvals[expired]
            self.server.approvals[expired] = (action, target, 0)
            with self.assertRaises(urllib.error.HTTPError):
                clean(expired, ids[:1])
            remove.assert_not_called()
            token = issue()
            self.assertEqual(clean(token, ids[:1])["removed"], ids[:1])
            with self.assertRaises(urllib.error.HTTPError):
                clean(token, ids[:1])
            with self.assertRaises(urllib.error.HTTPError):
                clean(issue(), ids[:1])
            remove.assert_called_once()

    @unittest.skipUnless(jarvis.os.name == "nt", "Windows handle deletion")
    def test_temp_cleanup_only_unchanged_disposable_fixture(self):
        root = Path(self.directory.name)
        path = root / "fixture.tmp"
        path.write_text("only a fixture")
        with patch("automation.care.temp_root", return_value=root):
            with self.assertRaises(ValueError):
                jarvis.care.eligible(path)
            with patch("automation.care.time.time", return_value=time.time() + 8 * 86400):
                stamp = jarvis.care.eligible(path)
                path.write_text("updated fixture")
                with self.assertRaises(ValueError):
                    jarvis.care.remove_verified(path, stamp)
                self.assertTrue(path.exists())
                jarvis.care.remove_verified(path, jarvis.care.eligible(path))
                self.assertFalse(path.exists())

    def test_headers_and_control_auth(self):
        for path, body in [("/api/chat/cancel",{}), ("/api/task",None)]:
            with self.assertRaises(urllib.error.HTTPError) as failure:
                self.request(path, authenticated=False, method="GET" if body is None else "POST", body=body)
            self.assertEqual(failure.exception.code,403)
        for headers in ({"Host":"other.invalid"}, {"Origin":"https://other.invalid"}, {"Content-Type":"text/plain"}):
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(urllib.request.Request(self.base_url + "/api/security/mode",
                    data=b'{"mode":"observer"}', headers={"Authorization":"Bearer "+self.token,
                    "Content-Type":"application/json", **headers}), timeout=2)
        self.assertEqual(self.server.permissions.mode_status()["mode"], "assistant")

    def test_synthetic_text_absent_from_operations_and_history(self):
        with self.assertLogs(level="INFO") as records, patch.object(
                self.server.desktop_adapter, "execute", return_value={"verified":True,"handle":3}):
            self.command("Open Notepad and type PrivateSample123")
        self.assertNotIn("PrivateSample123", str(records.output))
        self.assertFalse(self.database.get_messages("9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6"))

    def test_local_ui_is_served_and_api_requires_token(self):
        with self.request("/") as response:
            page = response.read().decode("utf-8")
            self.assertIn('content="test-token"', page)
            self.assertNotIn("__JARVIS_TOKEN__", page)
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/status", authenticated=False)
        self.assertEqual(error.exception.code, 403)

    def test_chat_streams_and_persists_conversation(self):
        conversation_id = "9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6"
        body = {
            "message": "Introduce yourself.",
            "request_id": "e3db0b35-1aa4-4437-89eb-2f6d5f8ee8ec",
            "conversation_id": conversation_id,
            "model": "qwen3.5:4b",
            "context": 4096,
            "temperature": 0.4,
        }
        with self.request("/api/chat", method="POST", body=body) as response:
            stream = response.read().decode("utf-8")
        self.assertIn('"type": "delta"', stream)
        self.assertIn('"kind": "chat"', stream)
        with self.request("/api/task?request_id=" + body["request_id"]) as response:
            self.assertEqual(json.load(response)["kind"], "chat")
        self.assertIn("Hello, Shobhit.", stream)
        messages = self.database.get_messages(conversation_id)
        self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
        self.assertEqual(
            self.ollama.last_request,
            {
                "model": "qwen3.5:4b",
                "context": 4096,
                "temperature": 0.4,
                "max_tokens": 1024,
                "keep_alive": "5m",
                "gpu_mode": "auto",
                "think": False,
            },
        )

    def test_calculator_command_executes_without_ollama(self):
        body = {
            "message": "Open Calculator and type 777",
            "request_id": "e3db0b35-1aa4-4437-89eb-2f6d5f8ee8ec",
            "conversation_id": "9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6",
        }
        with patch.object(
            self.server.desktop_adapter,
            "execute",
            return_value={
                "verified": True,
                "handle": 1234,
                "display": "777",
                "normalized_display": "777",
                "active": True,
            },
        ) as execute:
            with self.request("/api/chat", method="POST", body=body) as response:
                stream = response.read().decode("utf-8")
        self.assertIn("Entered 777 in Calculator.", stream)
        self.assertIn('"state": "completed"', stream)
        self.assertEqual(execute.call_args.args[0], "calculator-type")
        self.assertIsNone(self.ollama.last_request)

    def test_chat_rejects_uninstalled_model(self):
        body = {
            "message": "Explain gravity.",
            "request_id": "e3db0b35-1aa4-4437-89eb-2f6d5f8ee8ec",
            "conversation_id": "9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6",
            "model": "missing:model",
        }
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/chat", method="POST", body=body)
        self.assertEqual(error.exception.code, 400)

    def test_status_returns_live_models_capabilities_and_metrics(self):
        with self.request("/api/status?model=qwen3.5%3A4b") as response:
            status = json.loads(response.read().decode("utf-8"))
        self.assertTrue(status["ollama_connected"])
        self.assertEqual(status["models"][0]["name"], "qwen3.5:4b")
        self.assertIn("vision", status["capabilities"])
        self.assertIn("ram_percent", status["metrics"])

    def test_chat_cancel_endpoint_marks_active_or_not_yet_started_tasks(self):
        request_id = "9873e2e8-90d9-4ad0-9bc5-bb8b2cf0aeb6"
        with self.request(
            "/api/chat/cancel",
            method="POST",
            body={"request_id": request_id},
        ) as response:
            result = json.loads(response.read().decode("utf-8"))
        self.assertTrue(result["cancelled"])
        cancelled = self.server.active_tasks.begin(request_id)
        self.assertTrue(cancelled.is_set())
        self.server.active_tasks.finish(request_id)

    def test_observer_mode_blocks_memory_writes_and_deletes(self):
        self.server.permissions.set_mode("observer")
        with self.assertRaises(urllib.error.HTTPError) as write_error:
            self.request(
                "/api/memory",
                method="POST",
                body={"content": "should not persist"},
            )
        self.assertEqual(write_error.exception.code, 400)
        self.assertEqual(self.database.search_memories("should not persist"), [])

        memory = self.database.remember("existing fact")
        with self.assertRaises(urllib.error.HTTPError) as delete_error:
            self.request(f"/api/memory/{memory['id']}", method="DELETE")
        self.assertEqual(delete_error.exception.code, 400)
        self.assertEqual(len(self.database.search_memories("existing fact")), 1)

    def test_security_mode_endpoint_validates_supervised_scope(self):
        with self.assertRaises(urllib.error.HTTPError) as invalid:
            self.request(
                "/api/security/mode",
                method="POST",
                body={"mode": "supervised", "applications": ["powershell"]},
            )
        self.assertEqual(invalid.exception.code, 400)

        with self.request(
            "/api/security/mode",
            method="POST",
            body={"mode": "supervised", "applications": ["calculator"]},
        ) as response:
            result = json.loads(response.read().decode("utf-8"))
        self.assertEqual(result["automation_mode"]["mode"], "supervised")
        self.assertEqual(result["automation_mode"]["applications"], ["calculator"])


if __name__ == "__main__":
    unittest.main()
