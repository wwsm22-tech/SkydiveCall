param([string]$Python = 'python')
$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & $Python -B fetch_models.py
    if ($LASTEXITCODE -ne 0) { throw 'Model verification failed.' }
    # Reuse the shipped helper when it still matches, so the approved file never changes needlessly.
    $file=Join-Path $PSScriptRoot 'voice_bridge.py'
    $src=[IO.File]::ReadAllText($file)
    if ($src -notmatch "EXPECTED='[0-9a-f]{64}'") { throw 'Missing hash field' }
    $known=(Test-Path -LiteralPath .\VoiceButton.exe) -and $src.Contains("EXPECTED='"+(Get-FileHash -LiteralPath .\VoiceButton.exe -Algorithm SHA256).Hash.ToLowerInvariant()+"'")
    if (-not $known) {
    $fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"; $argsCC=@('/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',"/reference:$fw\WPF\UIAutomationClient.dll","/reference:$fw\WPF\UIAutomationTypes.dll","/reference:$fw\WPF\WindowsBase.dll");& "$fw\csc.exe" @argsCC /out:VoiceButton.exe VoiceButton.cs
    if ($LASTEXITCODE -ne 0) { throw 'VoiceButton build failed.' }
    $hash=(Get-FileHash -LiteralPath .\VoiceButton.exe -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($file,($src -replace "EXPECTED='[0-9a-f]{64}'","EXPECTED='$hash'"),[Text.UTF8Encoding]::new($false))
    }
    & $Python -B -m PyInstaller --noconfirm --log-level WARN .\SkydiveCall.spec
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
    $target=Join-Path $PSScriptRoot 'dist\SkydiveCall'
    Get-ChildItem -File | Where-Object { $_.Extension -in '.html','.txt' -and $_.Name -ne 'requirements-build.txt' } | Copy-Item -Destination $target
    Copy-Item -LiteralPath '.\licenses' -Destination $target -Recurse -Force
    $test=Start-Process -FilePath (Join-Path $target 'SkydiveCall.exe') -WorkingDirectory $target -ArgumentList '--check' -WindowStyle Hidden -PassThru -Wait
    if ($test.ExitCode -ne 0) { throw 'Offline check failed' }
    Write-Output 'Verified dist\SkydiveCall'
} finally { Pop-Location }
