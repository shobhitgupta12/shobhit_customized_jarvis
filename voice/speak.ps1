$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8

$synth = $null
try {
    $request = [Console]::In.ReadToEnd() | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace($request.text)) {
        throw 'No text to speak.'
    }
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $synth.SelectVoice([string]$request.voice)
    $synth.Rate = [int]$request.rate
    $synth.Volume = [int]$request.volume
    $synth.Speak([string]$request.text)
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $synth) {
        $synth.Dispose()
    }
}
