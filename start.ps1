$ErrorActionPreference = 'Stop'
$appPython = 'C:/Users/DELL/AppData/Local/Programs/Python/Python312/pythonw.exe'
if (-not (Test-Path -LiteralPath $appPython)) { $appPython = (Get-Command pythonw.exe).Source }
Start-Process -FilePath $appPython -ArgumentList @(('"' + (Join-Path $PSScriptRoot 'app.py') + '"')) -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
