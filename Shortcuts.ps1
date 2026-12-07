$ErrorActionPreference = 'Stop'
$Desktop = [Environment]::GetFolderPath('Desktop')
$Shell = New-Object -ComObject WScript.Shell
foreach ($Item in @(@('Panasonic Air Control',''),@('Panasonic AC On','--on'),@('Panasonic AC Off','--off'))) {
    $Link = $Shell.CreateShortcut((Join-Path $Desktop ($Item[0] + '.lnk')))
    $Link.TargetPath = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
    $Link.Arguments = '"' + (Join-Path $PSScriptRoot 'control.py') + '" ' + $Item[1]
    $Link.WorkingDirectory = $PSScriptRoot
    $Link.Save()
}
