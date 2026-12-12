$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech

$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = @(
    $synth.GetInstalledVoices() |
        Where-Object { $_.Enabled } |
        ForEach-Object {
            [PSCustomObject]@{
                name = $_.VoiceInfo.Name
                culture = $_.VoiceInfo.Culture.Name
            }
        }
)
$recognizers = @(
    [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
        ForEach-Object {
            [PSCustomObject]@{
                name = $_.Name
                culture = $_.Culture.Name
            }
        }
)
[PSCustomObject]@{
    voices = $voices
    recognizers = $recognizers
} | ConvertTo-Json -Compress -Depth 4
