Add-Type -AssemblyName System.Speech
$base = 'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\视频讲解_V3.8.24\voice'
$ids = @('01','02','03','04','05','06','07')
foreach ($id in $ids) {
    $text = Get-Content -LiteralPath (Join-Path $base "$id.txt") -Raw -Encoding UTF8
    $sp = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $sp.SelectVoice('Microsoft Huihui Desktop')
    $sp.Rate = 0
    $sp.Volume = 100
    $out = Join-Path $base "$id.wav"
    $sp.SetOutputToWaveFile($out)
    $sp.Speak($text)
    $sp.Dispose()
    Write-Output "$id $out"
}
