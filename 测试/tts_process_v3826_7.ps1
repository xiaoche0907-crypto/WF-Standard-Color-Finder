Add-Type -AssemblyName System.Speech
$base = 'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\视频讲解_V3.8.26_过程版\voice2'
New-Item -ItemType Directory -Force -Path $base | Out-Null
$ids = @('01','02','03','04','05','06','07')
$texts = @{
 '01' = '整张色单贴进来，一行一条。'
 '02' = '点查找。'
 '03' = '先核对识别结果，再点确认并查找。'
 '04' = '默认只查测试表，不跑别的分表。'
 '05' = '结果只认绿色标准色；蓝色只是最近色。'
 '06' = '勾绿色行，点复制已选；N 是可复制图片数。'
 '07' = '测试表确实没有，才取消勾选兜底。'
}
foreach ($id in $ids) {
    $sp = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $sp.SelectVoice('Microsoft Huihui Desktop')
    $sp.Rate = 2
    $sp.Volume = 100
    $path = Join-Path $base "$id.wav"
    $sp.SetOutputToWaveFile($path)
    $sp.Speak($texts[$id])
    $sp.Dispose()
    Write-Output "$id"
}
