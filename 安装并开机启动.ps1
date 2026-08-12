$ErrorActionPreference = "Stop"

$appName = "电脑温度监测"
$sourceExe = Join-Path $PSScriptRoot "电脑温度监测.exe"
$installDir = Join-Path $env:LOCALAPPDATA "FloatingTemperatureMonitor"
$installedExe = Join-Path $installDir "电脑温度监测.exe"
$icon = "$installedExe,0"

if (-not (Test-Path -LiteralPath $sourceExe)) {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show("请先解压完整安装包，再运行本脚本。", $appName, "OK", "Warning") | Out-Null
    exit 1
}

New-Item -ItemType Directory -Path $installDir -Force | Out-Null
Copy-Item -LiteralPath $sourceExe -Destination $installedExe -Force

$shell = New-Object -ComObject WScript.Shell
$desktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "$appName.lnk"
$startupShortcut = Join-Path ([Environment]::GetFolderPath("Startup")) "$appName.lnk"

foreach ($shortcutPath in @($desktopShortcut, $startupShortcut)) {
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $installedExe
    $shortcut.WorkingDirectory = $installDir
    $shortcut.IconLocation = $icon
    $shortcut.Description = "透明悬浮电脑温度监测"
    $shortcut.Save()
}

Start-Process -FilePath $installedExe -WorkingDirectory $installDir
Add-Type -AssemblyName PresentationFramework
[System.Windows.MessageBox]::Show("安装完成。温度监测已启动，并会在登录 Windows 后自动运行。", $appName, "OK", "Information") | Out-Null
