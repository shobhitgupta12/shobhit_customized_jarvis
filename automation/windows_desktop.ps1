param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("close-window","inspect-notepad","save-close-notepad",
        "open-calculator","calculator-type","calculator-calculate","calculator-append",
        "calculator-clear","calculator-press","open-notepad","notepad-type","open-folder","window-state","open-app","open-search","sort-folder","list-apps","show-files","open-discovered","open-apps-folder")]
    [string]$Action
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class JarvisWindow {
    // The child must not keep the adapter's redirected pipes alive after exit.
    [StructLayout(LayoutKind.Sequential)]
    private struct Startup {
        public int size;
        public IntPtr reserved, desktop, title;
        public int x, y, width, height, cols, rows, fill, flags;
        public short show, reservedSize;
        public IntPtr reservedBytes, input, output, error;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInfo {
        public IntPtr process, thread;
        public int processId, threadId;
    }
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    private static extern bool CreateProcess(string application, System.Text.StringBuilder command,
        IntPtr processAttributes, IntPtr threadAttributes, bool inheritHandles, uint flags,
        IntPtr environment, string directory, ref Startup startup, out ProcessInfo info);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);
    public static bool LaunchGui(string verifiedPath) {
        var startup = new Startup();
        startup.size = Marshal.SizeOf(startup);
        ProcessInfo info;
        var command = new System.Text.StringBuilder("\"" + verifiedPath + "\"");
        if (!CreateProcess(verifiedPath, command, IntPtr.Zero, IntPtr.Zero, false, 0,
            IntPtr.Zero, System.IO.Path.GetDirectoryName(verifiedPath), ref startup, out info)) return false;
        CloseHandle(info.thread);
        CloseHandle(info.process);
        return true;
    }
    private delegate bool WindowCallback(IntPtr handle, IntPtr data);
    [DllImport("user32.dll")] private static extern bool EnumWindows(WindowCallback callback, IntPtr data);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("dwmapi.dll")] private static extern int DwmGetWindowAttribute(IntPtr h, int attr, out int value, int size);
    [DllImport("user32.dll")] private static extern IntPtr MonitorFromWindow(IntPtr h, int flags);
    public static bool OnScreen(IntPtr h) {
        int cloaked;
        return IsWindowVisible(h) && IsWindowEnabled(h) && !IsIconic(h) &&
            MonitorFromWindow(h, 0) != IntPtr.Zero &&
            DwmGetWindowAttribute(h, 14, out cloaked, 4) == 0 && cloaked == 0;
    }
    public static IntPtr[] VisibleWindows() {
        var windows = new System.Collections.Generic.List<IntPtr>();
        EnumWindows(delegate(IntPtr h, IntPtr data) {
            if (IsWindowVisible(h) && IsWindowEnabled(h)) windows.Add(h);
            return true;
        }, IntPtr.Zero);
        return windows.ToArray();
    }
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
    public static bool RequestClose(IntPtr h) {
        // WM_CLOSE lets the application handle normal prompts and cancellation.
        return PostMessage(h, 0x0010, IntPtr.Zero, IntPtr.Zero);
    }
    [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsChild(IntPtr parent, IntPtr child);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint id);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, uint msg, UIntPtr w, string text, uint flags, uint timeout, out UIntPtr result);
    public static bool Empty(IntPtr h) {
        UIntPtr length;
        return SendMessageTimeout(h, 14, UIntPtr.Zero, null, 2, 500, out length) != IntPtr.Zero && length == UIntPtr.Zero;
    }
    public static bool InsertText(IntPtr editor, string text) {
        // EM_REPLACESEL enters an undoable edit. UIA ValuePattern.SetValue can
        // replace the buffer while leaving Notepad's modified flag clear.
        UIntPtr result;
        return SendMessageTimeout(editor, 0x00C2, new UIntPtr(1), text, 2, 1500, out result) != IntPtr.Zero;
    }
}
"@

$uia = [Windows.Automation.AutomationElement]
$number = '^[0-9]+(?:\.[0-9]+)?\z'
function Assert-Request {
    $keys = @{
        'open-calculator'='target_handle'
        'calculator-clear'='target_handle'
        'calculator-press'='target_handle digits'
        'calculator-type'='target_handle digits'
        'calculator-append'='target_handle digits'
        'calculator-calculate'='target_handle first operator second expected'
        'open-notepad'='target_handle'
        'notepad-type'='target_handle text'
        'window-state'='target_handle application operation'
        'close-window'='target_handle application'
        'inspect-notepad'='target_handle'
        'save-close-notepad'='target_handle snapshot'
        'open-folder'='path scope'
        'show-files'='path scope names'
        'sort-folder'='path scope column direction'
        'open-app'='target_handle name'
        'open-discovered'='target_handle registration name'
        'open-apps-folder'='target_handle'
        'open-search'='target_handle'
        'list-apps'='target_handle'
    }[$Action].Split(' ')
    if ($request -isnot [pscustomobject] -or @($request.PSObject.Properties).Count -ne $keys.Count) { throw 'INVALID' }
    foreach ($key in $keys) {
        $value = $request.$key
        if ($key -eq 'target_handle') {
            if (($value -isnot [int] -and $value -isnot [long]) -or $value -lt 0 -or $value -gt 4294967295) { throw 'INVALID' }
        } elseif ($key -eq 'names') {
            if ($value -isnot [array] -or $value.Count -lt 1 -or $value.Count -gt 5) { throw 'INVALID' }
            foreach ($name in $value) {
                if ($name -isnot [string] -or $name -match '^[.]|[\\/:*?"<>|\x00-\x1F]' -or
                    $name -notmatch '\.(pdf|txt|docx|xlsx|pptx|rtf|jpg|jpeg|png|webp|gif|bmp|mp3|mp4|wav|mkv|webm|mov|flac|zip|7z|rar|py|js|ts|jsx|tsx|html|css|md|java|c|cpp|h|hpp|go|rs|cs|sql|ipynb|toml)\z') { throw 'INVALID' }
            }
        } elseif ($value -isnot [string] -or [string]::IsNullOrWhiteSpace($value)) { throw 'INVALID' }
    }
    foreach ($key in 'digits','first','second') {
        if ($key -in $keys -and ($request.$key -notmatch $number -or $request.$key.Replace('.','').Length -gt 16)) { throw 'INVALID' }
    }
    if ($Action -eq 'open-discovered' -and ($request.target_handle -or
        $request.name -notmatch '^[\p{L}\p{N}][\p{L}\p{N} .&()+,_-]{0,95}\z' -or
        $request.registration -cnotmatch '^[a-f0-9]{64}\z')) { throw 'INVALID' }
    if ($Action -eq 'calculator-press' -and $request.digits.Length -ne 1) { throw 'INVALID' }
    if ($Action -eq 'close-window' -and $request.application -cnotin 'calculator','notepad') { throw 'INVALID' }
    if ($Action -eq 'save-close-notepad' -and (-not $request.target_handle -or
        $request.snapshot -cnotmatch '^[0-9a-f]{64}\z')) { throw 'INVALID' }
    if ($Action -eq 'calculator-calculate' -and ($request.operator -notin '+','-','*','/' -or
        $request.expected -notmatch '^-?[0-9]{1,32}(\.[0-9]{1,40})?\z' -or
        ($request.operator -eq '/' -and $request.second -notmatch '[1-9]'))) { throw 'INVALID' }
    if ($Action -eq 'window-state' -and ($request.application -notin 'calculator','notepad','file_explorer' -or
        $request.operation -notin 'minimize','restore')) { throw 'INVALID' }
    if ($Action -eq 'notepad-type' -and ($request.text.Length -gt 1000 -or
        $request.text -match '[\x00-\x08\x0B\x0C\x0E-\x1F]')) { throw 'INVALID' }
}

function Get-Control($window, $id) {
    $condition = [Windows.Automation.PropertyCondition]::new($uia::AutomationIdProperty, $id)
    $elements = $window.Element.FindAll('Descendants', $condition)
    if ($elements.Count -ne 1) { throw 'CONTROL_NOT_FOUND' }
    return $elements[0]
}

function Assert-Window($window) {
    $owner = [uint32]0
    [void][JarvisWindow]::GetWindowThreadProcessId($window.Handle, [ref]$owner)
    if ($owner -ne $window.Owner -or -not [JarvisWindow]::IsWindowEnabled($window.Handle) -or
        $window.Element.Current.NativeWindowHandle -ne $window.Handle.ToInt64()) { throw 'TARGET_NOT_VERIFIED' }
}

function Find-Window($app, $preferred, [switch]$Unique) {
    $pending = $null
    $found = @()
    $root = $uia::RootElement
    foreach ($element in $root.FindAll('Children',[Windows.Automation.Condition]::TrueCondition)) {
        try {
            $a = $element.Current
            if (-not $a.NativeWindowHandle -or ($preferred -and $a.NativeWindowHandle -ne $preferred)) { continue }
            if ($a.ClassName -notin 'ApplicationFrameWindow','Notepad','CabinetWClass','ExploreWClass','Windows.UI.Core.CoreWindow') { continue }
            $p = Get-Process -Id $a.ProcessId
            $ok = switch ($app) {
                calculator {
                    $a.Name -match '^Calculator(\s*-\s*Standard)?$' -and
                    ($p.Path -eq "$env:windir\System32\ApplicationFrameHost.exe" -or
                     $p.Path -like "$env:ProgramFiles\WindowsApps\Microsoft.WindowsCalculator_*\CalculatorApp.exe")
                }
                notepad {
                    $a.ClassName -eq 'Notepad' -and ($p.Path -like "$env:ProgramFiles\WindowsApps\Microsoft.WindowsNotepad_*\Notepad\Notepad.exe" -or
                    $p.Path -in "$env:windir\System32\notepad.exe","$env:windir\notepad.exe")
                }
                file_explorer {
                    $a.ClassName -in 'CabinetWClass','ExploreWClass' -and $p.Path -eq "$env:windir\explorer.exe"
                }
            }
            if ($ok) {
                $candidate = [pscustomobject]@{Element=$element; Handle=[IntPtr]$a.NativeWindowHandle; Owner=$a.ProcessId}
                if ($Unique) {
                    $found += $candidate
                    continue
                }
                if ($app -eq 'calculator') {
                    # ApplicationFrameHost may keep a frame with no application child.
                    try { [void](Get-Control $candidate 'CalculatorResults') }
                    catch {
                        if (-not $pending -or [JarvisWindow]::IsIconic($candidate.Handle)) { $pending = $candidate }
                        continue
                    }
                }
                return $candidate
            }
        } catch { continue }
    }
    if ($Unique) {
        if ($found.Count -gt 1) { throw 'MULTIPLE_WINDOWS' }
        if (-not $found.Count) { throw 'NO_WINDOW' }
        return $found[0]
    }
    return $pending
}

function Set-WindowState($window, $operation) {
    Assert-Window $window
    $minimize = $operation -eq 'minimize'
    if ($minimize) { [void][JarvisWindow]::ShowWindowAsync($window.Handle,6) }
    else {
        if ([JarvisWindow]::IsIconic($window.Handle)) {
            # Hosted Calculator can ignore SW_RESTORE after suspension.
            # Ask its own UIA provider to restore this exact frame.
            try {
                $pattern = $window.Element.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern)
                $pattern.SetWindowVisualState([Windows.Automation.WindowVisualState]::Normal)
            } catch {
                Assert-Window $window
                [void][JarvisWindow]::ShowWindowAsync($window.Handle,9)
            }
            $ready = [DateTime]::UtcNow.AddSeconds(3)
            while ([JarvisWindow]::IsIconic($window.Handle) -and [DateTime]::UtcNow -lt $ready) {
                Start-Sleep -Milliseconds 50
            }
            if ([JarvisWindow]::IsIconic($window.Handle)) { throw 'RESTORE_FAILED' }
            $window.Element = $uia::FromHandle($window.Handle)
            Assert-Window $window
        }
        [void][JarvisWindow]::SetForegroundWindow($window.Handle)
    }
    $until = [DateTime]::UtcNow.AddSeconds(1)
    do {
        if ([JarvisWindow]::IsIconic($window.Handle) -eq $minimize) {
            if ($minimize -or $operation -eq 'open' -or [JarvisWindow]::GetForegroundWindow() -eq $window.Handle) { return }
        }
        Start-Sleep -Milliseconds 40
    } while ([DateTime]::UtcNow -lt $until)
    throw 'FOCUS_CHANGED'
}

function Get-ReadyWindow($app) {
    $window = Find-Window $app $request.target_handle
    if (-not $window) {
        if ($request.target_handle -or $Action -in 'window-state','calculator-append','calculator-press','calculator-clear') { throw 'TARGET_NOT_VERIFIED' }
        $exe = @{calculator='calc.exe';notepad='notepad.exe'}[$app]
        Start-Process -FilePath "$env:windir\System32\$exe"
        $until = [DateTime]::UtcNow.AddSeconds(8)
        do {
            Start-Sleep -Milliseconds 100
            $window = Find-Window $app 0
        } while (-not $window -and [DateTime]::UtcNow -lt $until)
        if (-not $window) { throw 'WINDOW_NOT_READY' }
    }
    if ($Action -eq 'open-discovered' -and ($request.target_handle -or
        $request.registration -cnotmatch '^[a-f0-9]{64}\z')) { throw 'INVALID' }
    if ($Action -eq 'calculator-press' -and [JarvisWindow]::GetForegroundWindow() -ne $window.Handle) { throw 'FOCUS_CHANGED' }
    if ($Action -ne 'window-state') { Set-WindowState $window 'open' }
    return $window
}

function Invoke-Button($window, $control, $owner) {
    $a = $control.Current
    if ($a.ControlType -ne [Windows.Automation.ControlType]::Button -or $a.ProcessId -ne $owner -or
        -not $a.IsEnabled -or $a.IsOffscreen -or $a.IsPassword) { throw 'CONTROL_NOT_FOUND' }
    $pattern = $control.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern)
    Assert-Window $window
    if ($Action -eq 'open-discovered' -and ($request.target_handle -or
        $request.registration -cnotmatch '^[a-f0-9]{64}\z')) { throw 'INVALID' }
    if ($Action -eq 'calculator-press' -and [JarvisWindow]::GetForegroundWindow() -ne $window.Handle) { throw 'FOCUS_CHANGED' }
    $pattern.Invoke()
}

function Read-Display($display) {
    $value = ($display.Current.Name -replace '^Display is\s+', '').Trim().Replace([char]0x2212,[char]45)
    $format = [Globalization.CultureInfo]::CurrentCulture.NumberFormat
    if ($format.NumberGroupSeparator) { $value = $value.Replace($format.NumberGroupSeparator,'') }
    $value = $value.Replace($format.NumberDecimalSeparator,'.')
    if ($value -notmatch '^-?[0-9]+(?:\.[0-9]*)?\z') { throw 'DISPLAY_UNAVAILABLE' }
    return $value
}

function Invoke-Calculator($window) {
    $until = [DateTime]::UtcNow.AddSeconds(4)
    do {
        Assert-Window $window
        try {
            $display = Get-Control $window 'CalculatorResults'
            $owner = $display.Current.ProcessId
            if ((Get-Process -Id $owner).Path -notlike "$env:ProgramFiles\WindowsApps\Microsoft.WindowsCalculator_*\CalculatorApp.exe") { throw 'TARGET_NOT_VERIFIED' }
            [void](Get-Control $window 'StandardOperators')
            [void](Get-Control $window 'num0Button')
            # Some builds omit the expression node entirely when the line is empty.
            $lines = $window.Element.FindAll('Descendants',
                [Windows.Automation.PropertyCondition]::new($uia::AutomationIdProperty,'CalculatorExpression'))
            if ($lines.Count -gt 1) { throw 'CONTROL_NOT_FOUND' }
            $expression = if ($lines.Count) { $lines[0] } else { $null }
            $before = Read-Display $display
            break
        } catch {
            if ([DateTime]::UtcNow -ge $until) { throw 'CONTROL_NOT_FOUND' }
            $window.Element = $uia::FromHandle($window.Handle)
            Start-Sleep -Milliseconds 100
        }
    } while ($true)
    $expr = ([string]$expression.Current.Name -replace '^Expression is\s*','').Trim()
    $result = @{verified=$true; handle=$window.Handle.ToInt64(); display=$before;
                active=([JarvisWindow]::GetForegroundWindow() -eq $window.Handle)}
    if ($Action -in 'open-calculator','window-state') { return $result }
    if ($expr -and $expr -notmatch '=$' -and $Action -ne 'calculator-clear') { throw 'UNFINISHED' }
    if ($Action -eq 'close-window') { return $result }
    $buttons = @{'+'='plusButton';'-'='minusButton';'*'='multiplyButton';'/'='divideButton';'='='equalButton';'.'='decimalSeparatorButton'}
    $clear = $true
    switch ($Action) {
        'calculator-type' { $keys=$request.digits; $expected=$keys }
        'calculator-clear' { $keys=''; $expected='0' }
        'calculator-calculate' { $keys=$request.first+$request.operator+$request.second+'='; $expected=$request.expected }
        default {
            if ($expr -or $before.StartsWith('-')) { throw 'UNFINISHED' }
            $clear=$false
            $keys=$request.digits
            $expected=$before+$keys
            if ($expected -notmatch $number -or $expected.Replace('.','').Length -gt 16) { throw 'INVALID' }
        }
    }
    # Resolve all required buttons before clearing or changing the display.
    $controls = @{}
    foreach ($ch in $keys.ToCharArray()) {
        $key=[string]$ch
        if (-not $controls.ContainsKey($key)) {
            $id = if ($buttons.ContainsKey($key)) { $buttons[$key] } else { "num$($key)Button" }
            $controls[$key] = Get-Control $window $id
        }
    }
    if ($clear) { Invoke-Button $window (Get-Control $window 'clearButton') $owner }
    foreach ($ch in $keys.ToCharArray()) { Invoke-Button $window $controls[[string]$ch] $owner }
    $until = [DateTime]::UtcNow.AddSeconds(2)
    do {
        Assert-Window $window
        $actual = Read-Display $display
        if ($Action -eq 'calculator-calculate') {
            try { $expression = Get-Control $window 'CalculatorExpression' }
            catch { $expression = $null }
        }
        if (($actual -replace '^0+(?=\d)','') -eq ($expected -replace '^0+(?=\d)','') -and
            ($Action -ne 'calculator-calculate' -or ($expression -and $expression.Current.Name.Trim().EndsWith('=')))) {
            $result.display=$actual
            return $result
        }
        Start-Sleep -Milliseconds 40
    } while ([DateTime]::UtcNow -lt $until)
    throw 'VERIFICATION_FAILED'
}

function Get-Editor($window) {
    $condition = [Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,[int]$window.Owner)
    $editors = @(
        foreach ($control in $window.Element.FindAll('Descendants',$condition)) {
            $a = $control.Current
            if ($a.ClassName -in 'RichEditD2DPT','Edit' -and $a.ControlType -in
                [Windows.Automation.ControlType]::Document,[Windows.Automation.ControlType]::Edit -and
                $a.IsEnabled -and -not $a.IsOffscreen -and -not $a.IsPassword -and
                [JarvisWindow]::IsChild($window.Handle,[IntPtr]$a.NativeWindowHandle)) {
                $control
            }
        }
    )
    if ($editors.Count -eq 1) { return $editors[0] }
}

function Invoke-Notepad($window) {
    $until = [DateTime]::UtcNow.AddSeconds(5)
    $added = $false
    do {
        Assert-Window $window
        $editor = Get-Editor $window
        if ($editor) {
            $h = [IntPtr]$editor.Current.NativeWindowHandle
            $vp = $editor.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
            if ([JarvisWindow]::Empty($h) -and -not $vp.Current.IsReadOnly -and $vp.Current.Value.Length -eq 0) {
                if ($Action -eq 'notepad-type') {
                    Assert-Window $window
                    if (-not [JarvisWindow]::IsChild($window.Handle,$h) -or $editor.Current.IsOffscreen -or
                        $vp.Current.IsReadOnly -or -not [JarvisWindow]::Empty($h)) { throw 'NOT_BLANK' }
                    if (-not [JarvisWindow]::InsertText($h, $request.text)) { throw 'VERIFICATION_FAILED' }
                    $until = [DateTime]::UtcNow.AddSeconds(2)
                    do {
                        $actual = $vp.Current.Value -replace '\r\n?',[string][char]10
                        $expected = $request.text -replace '\r\n?',[string][char]10
                        if ([string]::Equals($actual,$expected,[StringComparison]::Ordinal)) {
                            $state = Get-NotepadState $window
                            if ($state.selectedModified) { break }
                        }
                        if ([DateTime]::UtcNow -ge $until) { throw 'VERIFICATION_FAILED' }
                        Start-Sleep -Milliseconds 50
                    } while ($true)
                }
                return @{verified=$true;handle=$window.Handle.ToInt64()}
            }
            if (-not $added) {
                $add = Get-Control $window 'AddButton'
                if ($add.Current.Name -notmatch '^Add (New )?Tab$') { throw 'NOT_BLANK' }
                Invoke-Button $window $add $window.Owner
                $added = $true
            }
        }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $until)
    throw 'NOT_BLANK'
}

function Get-NotepadState($window) {
    Assert-Window $window
    $list = Get-Control $window 'TabListView'
    $tabs = $list.FindAll('Descendants',[Windows.Automation.PropertyCondition]::new(
        $uia::ControlTypeProperty,[Windows.Automation.ControlType]::TabItem))
    if (-not $tabs.Count -or $tabs.Count -gt 64) { throw 'TAB_STATE_UNKNOWN' }
    $dirty = 0
    $selectedModified = $false
    $ids = @()
    $labels = @()
    foreach ($tab in $tabs) {
        $a = $tab.Current
        if ($a.ProcessId -ne $window.Owner) { throw 'TARGET_NOT_VERIFIED' }
        if ($a.Name -cmatch '\. Modified\.\z') {
            $dirty++
            if ($tab.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Current.IsSelected) {
                $selectedModified = $true
            }
        }
        elseif ($a.Name -cnotmatch '\. Unmodified\.\z') { throw 'TAB_STATE_UNKNOWN' }
        $ids += ($tab.GetRuntimeId() -join ',')
        $labels += $a.Name
    }
    if (@($ids | Select-Object -Unique).Count -ne $tabs.Count) { throw 'TAB_STATE_UNKNOWN' }
    # Only a digest leaves the process. Never return document or tab titles.
    $identity = "$($window.Owner)|$($window.Handle)|$($ids -join ';')"
    $bytes = [Text.Encoding]::UTF8.GetBytes($identity + '|' + ($labels | ConvertTo-Json -Compress))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $stamp = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
    return @{tabs=$tabs.Count;modified=$dirty;snapshot=$stamp;identity=$identity;selectedModified=$selectedModified}
}

function Save-NotepadTabs($window, $before) {
    # Save is sufficient for a single tab. Never apply a bulk command across windows.
    $command = if ($before.tabs -eq 1) { 'Save' } else { 'Save all' }
    if ($before.tabs -gt 1) { [void](Find-Window 'notepad' 0 -Unique) }
    $menu = Get-Control $window 'File'
    if ($menu.Current.ProcessId -ne $window.Owner -or $menu.Current.ControlType -ne
        [Windows.Automation.ControlType]::MenuItem) { throw 'CONTROL_NOT_FOUND' }
    $pattern = $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    $pattern.Expand()
    $invoked = $false
    try {
        $until = [DateTime]::UtcNow.AddSeconds(2)
        do {
            $buttons = @($window.Element.FindAll('Descendants',[Windows.Automation.PropertyCondition]::new(
                $uia::NameProperty,$command)) | Where-Object {
                    $_.Current.ControlType -eq [Windows.Automation.ControlType]::MenuItem -and
                    $_.Current.ProcessId -eq $window.Owner -and $_.Current.IsEnabled -and -not $_.Current.IsOffscreen
                })
            if ($buttons.Count -eq 1) { break }
            Start-Sleep -Milliseconds 50
        } while ([DateTime]::UtcNow -lt $until)
        if ($buttons.Count -ne 1) { throw 'CONTROL_NOT_FOUND' }
        $save = $buttons[0].GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern)
        if ((Get-NotepadState $window).snapshot -cne $request.snapshot) { throw 'TABS_CHANGED' }
        $save.Invoke()
        $invoked = $true
    } finally {
        if (-not $invoked) { try { $pattern.Collapse() } catch {} }
    }
    $until = [DateTime]::UtcNow.AddSeconds(15)
    do {
        Start-Sleep -Milliseconds 150
        if (-not [JarvisWindow]::IsWindowEnabled($window.Handle)) { throw 'SAVE_DIALOG' }
        $after = Get-NotepadState $window
        if ($after.identity -ne $before.identity) { throw 'TABS_CHANGED' }
        if (-not $after.modified) { return $after }
    } while ([DateTime]::UtcNow -lt $until)
    throw 'SAVE_UNVERIFIED'
}

function Invoke-WindowClose {
    $app = if ($Action -eq 'close-window') { $request.application } else { 'notepad' }
    # Never use Get-ReadyWindow here. Closing must never launch a new app.
    $window = Find-Window $app $request.target_handle -Unique
    Assert-Window $window
    if ([JarvisWindow]::IsIconic($window.Handle)) { Set-WindowState $window 'open' }
    $handle = $window.Handle.ToInt64()
    if ($app -eq 'notepad') {
        $state = Get-NotepadState $window
        if ($Action -eq 'inspect-notepad') {
            if ($state.modified -and $state.tabs -gt 1) { [void](Find-Window 'notepad' 0 -Unique) }
            return @{verified=$true;handle=$handle;tabs=$state.tabs;modified=$state.modified;snapshot=$state.snapshot}
        }
        if ($Action -eq 'save-close-notepad') {
            if ($state.snapshot -cne $request.snapshot) { throw 'TABS_CHANGED' }
            if ($state.modified) { $state = Save-NotepadTabs $window $state }
        }
        if ($state.modified) { throw 'UNSAVED' }
        $final = Get-NotepadState $window
        if ($final.modified -or $final.snapshot -cne $state.snapshot) { throw 'TABS_CHANGED' }
    } else {
        # A restored frame can appear several seconds before the app controls.
        [void](Invoke-Calculator $window)
    }
    Assert-Window $window
    if (-not [JarvisWindow]::RequestClose($window.Handle)) { throw 'CLOSE_UNVERIFIED' }
    $until = [DateTime]::UtcNow.AddSeconds(4)
    do {
        if (-not [JarvisWindow]::IsWindow($window.Handle)) {
            return @{verified=$true;closed=$true;handle=$handle;application=$app}
        }
        Start-Sleep -Milliseconds 80
    } while ([DateTime]::UtcNow -lt $until)
    throw 'CLOSE_UNVERIFIED'
}

function Get-AppIdentifier($app) {
    if ($app.id -eq 'local:CLion 2025.2.3/bin/clion64.exe') {
        return "$env:LOCALAPPDATA\Programs\CLion 2025.2.3\bin\clion64.exe"
    }
    return $app.id
}

function Test-DesktopProgram([string]$exe) {
    if ($exe -notmatch '^[a-z]:\\[^:*?"<>|/\x00-\x1f]+\.exe\z' -or
        $exe -match '\\\.|[. ]\\|~[0-9]|\\(temp|downloads|startup|cache|scripts)\\' -or
        [IO.Path]::GetFullPath($exe) -ne $exe) { return $false }
    $roots = @($env:ProgramFiles, [Environment]::GetFolderPath('ProgramFilesX86'),
        "$env:LOCALAPPDATA\Programs", "$env:LOCALAPPDATA\MongoDBCompass", "$env:LOCALAPPDATA\OpenJarvis",
        "$env:LOCALAPPDATA\OpenClawTray", "$env:APPDATA\TeraBox",
        "$env:ProgramData\$env:USERNAME\GitHubDesktop", "$env:ProgramData\$env:USERNAME\Postman")
    $ok = $false
    foreach ($root in $roots) {
        if ($root -and $exe.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)) { $ok = $true; break }
    }
    if ($exe -in @("$env:windir\System32\charmap.exe","$env:windir\System32\msinfo32.exe",
            "$env:windir\System32\taskmgr.exe","$env:windir\System32\magnify.exe",
            "$env:windir\System32\LiveCaptions.exe","$env:windir\System32\osk.exe",
            "$env:windir\System32\resmon.exe")) { $ok = $true }
    if (-not $ok -or $exe -match '\\WindowsApps\\|\\(unins.*|setup.*|update.*|.*installer|cmd|pythonw?[0-9.]*|node|git-bash|git-cmd|wsl|bash|sh|pwsh|powershell.*|wt|mysqlsh?|rscript|javaw?|ruby|perl|dotnet|mshta|wscript|cscript|rundll32|regsvr32|msiexec|explorer|chrome_proxy)\.exe$') { return $false }
    $file = [IO.FileInfo]::new($exe)
    if (-not $file.Exists -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
    $dir = $file.Directory
    while ($dir) {
        if (-not $dir.Exists -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
        $dir = $dir.Parent
    }
    # Require a Windows GUI binary, never a console program or script host.
    $reader = [IO.BinaryReader]::new([IO.File]::Open($exe,'Open','Read','ReadWrite'))
    try {
        if ($reader.ReadUInt16() -ne 0x5A4D) { return $false }
        $reader.BaseStream.Position = 60
        $header = $reader.ReadInt32()
        if ($header -lt 64 -or $header -gt $reader.BaseStream.Length - 94) { return $false }
        $reader.BaseStream.Position = $header
        if ($reader.ReadUInt32() -ne 0x4550) { return $false }
        $reader.BaseStream.Position = $header + 92
        return ($reader.ReadUInt16() -eq 2)
    } finally { $reader.Dispose() }
}

function Get-LaunchTargets($apps, $catalog, [string]$onlyName = '') {
    $reserved = @('Notepad','Calculator','File Explorer') + @($catalog.name)
    $known = @($catalog | ForEach-Object { Get-AppIdentifier $_ })
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        foreach ($item in $apps.Items()) {
            try {
                $name = [string]$item.Name
                if ($onlyName -and $name -ne $onlyName) { continue }
                $id = [string]$item.Path
                if (-not $id -or $id -in $known -or $name -in $reserved -or
                    $name -notmatch '^[\p{L}\p{N}][\p{L}\p{N} .&()+,_-]{0,95}\z') { continue }
                $exe = [string]$item.ExtendedProperty('System.Link.TargetParsingPath')
                $packagePath = ''
                $version = ''
                if ("$name $id $exe" -match 'password|credential|keepass|bitwarden|lastpass|1password|vault|authenticat|wallet|private key|powershell|terminal|command prompt|remote desktop|quick.?assist|anydesk|teamviewer|rustdesk|uninstall|install(er| manager)|troubleshoot|power.?automate|recovery|reset preferences|setup|^run ') { continue }
                if ($id -match '^([A-Za-z0-9.-]+)_([a-z0-9]+)![A-Za-z0-9.]+\z') {
                    $family = $item.ExtendedProperty('System.AppUserModel.PackageFamilyName')
                    $version = [string]$item.ExtendedProperty('System.AppUserModel.PackageFullName')
                    if (-not $version -or $family -ne $id.Split('!')[0] -or
                        $item.ExtendedProperty('System.AppUserModel.ID') -ne $id) { continue }
                    $packagePath = "$env:ProgramFiles\WindowsApps\$($Matches[1])_*_$($Matches[2])\*"
                    $exe = ''
                    if ($id -eq 'windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel') {
                        $packagePath = "$env:windir\ImmersiveControlPanel\SystemSettings.exe"
                    } elseif ($id -match '^MicrosoftWindows\.Client\.') { continue }
                } else {
                    if ($item.ExtendedProperty('System.Link.Arguments') -and
                        $exe -notin @("$env:windir\System32\taskmgr.exe","$([Environment]::GetFolderPath('ProgramFilesX86'))\Windows Media Player\wmplayer.exe")) { continue }
                    if (-not (Test-DesktopProgram $exe)) { continue }
                    $file = [IO.FileInfo]::new($exe)
                    $version = "$($file.Length):$($file.LastWriteTimeUtc.Ticks)"
                }
                $bytes = [Text.Encoding]::UTF8.GetBytes("$name|$id|$exe|$version")
                $key = [BitConverter]::ToString($hash.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()
                [pscustomobject]@{name=$name; registration=$key; exe=$exe; packagePath=$packagePath; item=$item}
            } catch { continue }
        }
    } finally { $hash.Dispose() }
}

function Get-RegisteredApps {
    $catalog = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'apps.json') | ConvertFrom-Json
    $apps = (New-Object -ComObject Shell.Application).NameSpace('shell:AppsFolder')
    $names = @(foreach ($app in $catalog) {
        $identifier = Get-AppIdentifier $app
        $item = $apps.ParseName($identifier)
        if ($item -and $item.Path -eq $identifier) { $app.name }
    })
    $extra = @(Get-LaunchTargets $apps $catalog | ForEach-Object {
        @{name=$_.name;registration=$_.registration}
    })
    $dedicated = @($apps.Items() | ForEach-Object {
        if ($_.Name -in 'Calculator','Notepad','File Explorer') { $_.Name }
    })
    return @{verified=$true;names=($names + $dedicated);discovered=$extra}
}

function Open-DiscoveredApp {
    $catalog = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'apps.json') | ConvertFrom-Json
    $apps = (New-Object -ComObject Shell.Application).NameSpace('shell:AppsFolder')
    $targets = @(Get-LaunchTargets $apps $catalog $request.name)
    $found = @($targets | Where-Object { $_.registration -ceq $request.registration })
    if ($found.Count -ne 1 -or @($targets | Where-Object { $_.name -eq $found[0].name }).Count -ne 1) {
        throw 'APP_NOT_FOUND'
    }
    $app = $found[0]
    return Open-AppWindow $app.item $app.exe $app.packagePath
}

function Open-ApplicationsFolder {
    $shell = New-Object -ComObject Shell.Application
    $folder = $shell.NameSpace('shell:AppsFolder')
    if (-not $folder) { throw 'APP_NOT_FOUND' }
    [void]$shell.Open($folder.Self)
    $until = [DateTime]::UtcNow.AddSeconds(6)
    do {
        foreach ($window in $shell.Windows()) {
            try {
                if ($window.FullName -eq "$env:windir\explorer.exe" -and $window.HWND -and
                    $window.Document.Folder.Self.Path -eq $folder.Self.Path) {
                    return @{verified=$true;handle=[long]$window.HWND}
                }
            } catch { continue }
        }
        Start-Sleep -Milliseconds 120
    } while ([DateTime]::UtcNow -lt $until)
    throw 'EXPLORER_FAILED'
}

function Open-RegisteredApp {
    $catalog = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'apps.json') | ConvertFrom-Json
    $choices = @($catalog | Where-Object { $_.name -ceq $request.name })
    if ($choices.Count -ne 1) { throw 'INVALID' }
    $app = $choices[0]
    $shell = New-Object -ComObject Shell.Application
    $app.id = Get-AppIdentifier $app
    $item = $shell.NameSpace('shell:AppsFolder').ParseName($app.id)
    if (-not $item -or $item.Path -ne $app.id) { throw 'APP_NOT_FOUND' }
    if ($app.exe) {
        $exe = $item.ExtendedProperty('System.Link.TargetParsingPath')
        if ($app.exe -notmatch '^[A-Za-z0-9 ./-]+\.exe$' -or $app.exe.Contains('..') -or -not $exe) { throw 'INVALID' }
        $roots = @($env:ProgramFiles, [Environment]::GetFolderPath('ProgramFilesX86'))
        if ($app.name -in 'Visual Studio Code','CLion') { $roots += "$env:LOCALAPPDATA\Programs" }
        $approved = @($roots | Where-Object { $_ } | ForEach-Object { [IO.Path]::GetFullPath((Join-Path $_ $app.exe)) })
        if ($exe -notin $approved -or -not [IO.File]::Exists($exe)) { throw 'APP_NOT_FOUND' }
        $dir = [IO.FileInfo]::new($exe)
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'INVALID' }
        $dir = $dir.Directory
        while ($dir) {
            if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'INVALID' }
            $dir = $dir.Parent
        }
    } else {
        if ($app.id -notmatch '^([A-Za-z0-9.-]+)_([a-z0-9]+)![A-Za-z0-9.]+$') { throw 'INVALID' }
        $packagePath = "$env:ProgramFiles\WindowsApps\$($Matches[1])_*_$($Matches[2])\*"
    }
    return Open-AppWindow $item $exe $packagePath
}

function Open-AppWindow($item, [string]$exe, [string]$packagePath) {
    if (-not $exe -and -not $packagePath) { throw 'INVALID' }
    $until = [DateTime]::UtcNow.AddSeconds(9)
    $started = $false
    do {
        # Filter by process first. Querying accessibility providers for every
        # unrelated window can block the launch on a busy desktop.
        foreach ($handle in [JarvisWindow]::VisibleWindows()) {
            try {
                $owner = [uint32]0
                [void][JarvisWindow]::GetWindowThreadProcessId($handle, [ref]$owner)
                if (-not $owner) { continue }
                $p = [Diagnostics.Process]::GetProcessById($owner)
                try { $image = $p.MainModule.FileName } finally { $p.Dispose() }
                if ($exe) {
                    if ($image -ne $exe) { continue }
                } elseif ($image -notlike $packagePath) {
                    if ($image -ne "$env:windir\System32\ApplicationFrameHost.exe") { continue }
                    $element = $uia::FromHandle($handle)
                    $child = $element.FindFirst('Descendants',[Windows.Automation.PropertyCondition]::new(
                        $uia::ClassNameProperty,'Windows.UI.Core.CoreWindow'))
                    if (-not $child -or (Get-Process -Id $child.Current.ProcessId).Path -notlike $packagePath) { continue }
                }
                if ([JarvisWindow]::IsIconic($handle)) { [void][JarvisWindow]::ShowWindowAsync($handle,9) }
                [void][JarvisWindow]::SetForegroundWindow($handle)
                Start-Sleep -Milliseconds 300
                $current = [uint32]0
                [void][JarvisWindow]::GetWindowThreadProcessId($handle, [ref]$current)
                if ($current -ne $owner -or -not [JarvisWindow]::OnScreen($handle)) { continue }
                return @{verified=$true;handle=$handle.ToInt64();active=([JarvisWindow]::GetForegroundWindow() -eq $handle)}
            } catch { continue }
        }
        if (-not $started) {
            if ($exe) {
                if (-not [JarvisWindow]::LaunchGui($exe)) { throw 'APP_NOT_FOUND' }
            }
            else { [void]$item.InvokeVerb('open') }
            $started = $true
        }
        Start-Sleep -Milliseconds 160
    } while ([DateTime]::UtcNow -lt $until)
    throw 'APP_UNVERIFIED'
}

function Open-WindowsSearch {
    $bar = $uia::RootElement.FindFirst('Children',[Windows.Automation.PropertyCondition]::new($uia::ClassNameProperty,'Shell_TrayWnd'))
    if (-not $bar -or (Get-Process -Id $bar.Current.ProcessId).Path -ne "$env:windir\explorer.exe") { throw 'TARGET_NOT_VERIFIED' }
    $button = Get-Control ([pscustomobject]@{Element=$bar}) 'SearchButton'
    $a = $button.Current
    if ($a.ProcessId -ne $bar.Current.ProcessId -or $a.ClassName -ne 'ToggleButton' -or $a.IsOffscreen -or -not $a.IsEnabled) { throw 'CONTROL_NOT_FOUND' }
    $toggle = $button.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern)
    if ($toggle.Current.ToggleState -eq 'Off') { $toggle.Toggle() }
    $until = [DateTime]::UtcNow.AddSeconds(3)
    do {
        if ($toggle.Current.ToggleState -eq 'On') { return @{verified=$true;handle=$bar.Current.NativeWindowHandle} }
        Start-Sleep -Milliseconds 60
    } while ([DateTime]::UtcNow -lt $until)
    throw 'VERIFICATION_FAILED'
}

function Open-VerifiedFolder {
    $shell = New-Object -ComObject Shell.Application
    if ($Action -eq 'sort-folder') {
        $property = @{name='System.ItemNameDisplay';date='System.DateModified';size='System.Size';type='System.ItemTypeText'}[$request.column]
        if (-not $property -or $request.direction -notin 'asc','desc') { throw 'INVALID' }
        $prefix = if ($request.direction -eq 'desc') { '-' } else { '' }
        $sort = "prop:$prefix$property;"
    }
    $root = switch ($request.scope) {
        'downloads' { $shell.NameSpace('shell:Downloads').Self.Path }
        'documents' { [Environment]::GetFolderPath('MyDocuments') }
        'desktop' { [Environment]::GetFolderPath('DesktopDirectory') }
        'workspace' { Join-Path (Split-Path $PSScriptRoot -Parent) 'data\workspace' }
        'local' {
            if ($request.path -notmatch '^[a-z]:\\[^:*?"<>|/]*\z' -or $request.path.Length -gt 1024 -or
                $request.path -match '\\\\|~\d+(?:\.|\\|$)|password|credential|private.?key|secret|token|wallet' -or
                $request.path -match '\\(appdata|cookies|user data|login data|protect|vault|sam|programdata|\$recycle\.bin|system volume information)(\\|$)' -or
                $request.path -match '\\(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|\\|$)') { throw 'INVALID' }
            $drive = [IO.DriveInfo]::new($request.path.Substring(0,3))
            if ([int]$drive.DriveType -notin 2,3,5,6) { throw 'INVALID' }
            $drive.RootDirectory.FullName
        }
        default { throw 'INVALID' }
    }
    $path = $request.path
    if (-not $root -or $path -notmatch '^[A-Za-z]:\\[^:/]*\z' -or
        $path -match '\\\.|[. ](\\|$)|[\x00-\x1F]' -or
        [IO.Path]::GetFullPath($path) -ne $path -or
        ($path -ne $root -and -not $path.StartsWith($root.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase))) { throw 'INVALID' }
    $dir = [IO.DirectoryInfo]::new($path)
    while ($dir) {
        if (-not $dir.Exists -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'INVALID' }
        $dir = $dir.Parent
    }
    if ($Action -eq 'show-files') {
        foreach ($name in $request.names) {
            $file = [IO.FileInfo]::new([IO.Path]::Combine($path,$name))
            if (-not $file.Exists -or $file.DirectoryName -ne $path -or
                ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'INVALID' }
        }
    }
    [void]$shell.Open($path)
    $until = [DateTime]::UtcNow.AddSeconds(8)
    do {
        foreach ($window in $shell.Windows()) {
            try {
                if ($window.FullName -eq "$env:windir\explorer.exe" -and $window.HWND -and
                    $window.Document.Folder.Self.Path.TrimEnd('\') -eq $path.TrimEnd('\')) {
                    if ($Action -eq 'show-files') {
                        $view = $window.Document
                        $flags = 29 # Select, deselect others, ensure visible and focus.
                        foreach ($name in $request.names) {
                            $item = $view.Folder.ParseName($name)
                            if (-not $item -or $item.IsLink -or $item.IsFolder -or
                                $item.Path -ne [IO.Path]::Combine($path,$name)) { throw 'INVALID' }
                            [void]$view.SelectItem($item, $flags)
                            $flags = 1
                        }
                        $selected = @($view.SelectedItems() | ForEach-Object { [IO.Path]::GetFileName($_.Path) })
                        if ($selected.Count -ne $request.names.Count -or
                            @($request.names | Where-Object { $_ -notin $selected }).Count -or
                            $view.Folder.Self.Path.TrimEnd('\') -ne $path.TrimEnd('\')) { continue }
                    }
                    if ($Action -eq 'sort-folder') {
                        $view = $window.Document
                        if ($view.Folder.Self.Path.TrimEnd('\') -ne $path.TrimEnd('\')) { continue }
                        $view.SortColumns = $sort
                        if ($view.SortColumns -ne $sort -or $view.Folder.Self.Path.TrimEnd('\') -ne $path.TrimEnd('\')) { continue }
                    }
                    return @{verified=$true;handle=[long]$window.HWND;path=$path}
                }
            } catch { continue }
        }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $until)
    throw 'EXPLORER_FAILED'
}

try {
    $encoded = [Console]::In.ReadToEnd().Trim()
    if ($encoded.Length -gt 16000) { throw 'INVALID' }
    $request = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded)) | ConvertFrom-Json
    Assert-Request
    $result = switch ($Action) {
        {$_ -in 'close-window','inspect-notepad','save-close-notepad'} { Invoke-WindowClose }
        'window-state' {
            $window = Get-ReadyWindow $request.application
            if ($request.application -eq 'calculator' -and $request.operation -eq 'minimize') {
                [void](Invoke-Calculator $window)
            }
            Set-WindowState $window $request.operation
            if ($request.application -eq 'calculator' -and $request.operation -eq 'restore') {
                [void](Invoke-Calculator $window)
            }
            Assert-Window $window
            @{verified=$true;handle=$window.Handle.ToInt64()}
        }
        'list-apps' { Get-RegisteredApps }
        'open-app' { Open-RegisteredApp }
        'open-discovered' { Open-DiscoveredApp }
        'open-apps-folder' { Open-ApplicationsFolder }
        'open-search' { Open-WindowsSearch }
        'sort-folder' { Open-VerifiedFolder }
        'open-folder' { Open-VerifiedFolder }
        'show-files' { Open-VerifiedFolder }
        {$_ -in 'open-notepad','notepad-type'} { Invoke-Notepad (Get-ReadyWindow 'notepad') }
        default { Invoke-Calculator (Get-ReadyWindow 'calculator') }
    }
    $result | ConvertTo-Json -Compress -Depth 4
} catch {
    $code = $_.Exception.Message
    if ($code -cnotmatch '^[A-Z_]{3,32}$') { $code = 'AUTOMATION_FAILED' }
    [Console]::Error.WriteLine($code)
    exit 1
}
