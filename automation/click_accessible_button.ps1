param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("calculator")]
    [string]$Application,

    [Parameter(Mandatory = $true)]
    [ValidateLength(1, 120)]
    [string]$WindowTitle,

    [Parameter(Mandatory = $true)]
    [ValidateLength(1, 80)]
    [string]$ButtonName
)

$ErrorActionPreference = "Stop"

try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class JarvisForegroundWindow {
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr handle, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr handle, out uint processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetClassName(IntPtr handle, StringBuilder className, int count);
}
"@

    $handle = [JarvisForegroundWindow]::GetForegroundWindow()
    if ($handle -eq [IntPtr]::Zero) {
        throw "There is no foreground window."
    }

    $titleBuffer = New-Object System.Text.StringBuilder 512
    [void][JarvisForegroundWindow]::GetWindowText($handle, $titleBuffer, $titleBuffer.Capacity)
    $actualTitle = $titleBuffer.ToString()
    if (-not [string]::Equals($actualTitle, $WindowTitle, [StringComparison]::OrdinalIgnoreCase)) {
        throw "The foreground window is '$actualTitle', not '$WindowTitle'. Focus the intended window and try again."
    }

    $processId = [uint32]0
    [void][JarvisForegroundWindow]::GetWindowThreadProcessId($handle, [ref]$processId)
    $process = Get-Process -Id $processId -ErrorAction Stop
    $classBuffer = New-Object System.Text.StringBuilder 256
    [void][JarvisForegroundWindow]::GetClassName($handle, $classBuffer, $classBuffer.Capacity)
    $windowClass = $classBuffer.ToString()
    if ($actualTitle -ne "Calculator" -or $process.ProcessName -notin "CalculatorApp","ApplicationFrameHost" -or
        $ButtonName -notmatch '^(?:Zero|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|[0-9])\z') {
        throw "Unapproved control."
    }

    $window = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
    if ($null -eq $window) {
        throw "Windows did not expose the foreground window to UI Automation."
    }

    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Button
    )
    $buttons = $window.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        $condition
    )
    $matchingButtons = @(
        foreach ($button in $buttons) {
            if (
                [string]::Equals(
                    $button.Current.Name,
                    $ButtonName,
                    [StringComparison]::OrdinalIgnoreCase
                ) -and $button.Current.IsEnabled -and -not $button.Current.IsOffscreen
            ) {
                $button
            }
        }
    )

    if ($matchingButtons.Count -ne 1) {
        throw "Expected one visible, enabled button named '$ButtonName' in '$WindowTitle'; found $($matchingButtons.Count)."
    }

    $pattern = $null
    $supportsInvoke = $matchingButtons[0].TryGetCurrentPattern(
        [System.Windows.Automation.InvokePattern]::Pattern,
        [ref]$pattern
    )
    if (-not $supportsInvoke) {
        throw "The button '$ButtonName' does not support a safe Invoke action."
    }

    $selected = $matchingButtons[0].Current
    if ($selected.AutomationId -notmatch '^num[0-9]Button$' -or
        (Get-Process -Id $selected.ProcessId).Path -notlike "$env:ProgramFiles\WindowsApps\Microsoft.WindowsCalculator_*\CalculatorApp.exe" -or
        [JarvisForegroundWindow]::GetForegroundWindow() -ne $handle) { throw "Unverified control." }
    $pattern.Invoke()
    @{
        pressed = $true
        window_title = $actualTitle
        button_name = $ButtonName
    } | ConvertTo-Json -Compress
}
catch {
    [Console]::Error.WriteLine("Control not verified.")
    exit 1
}
