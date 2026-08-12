$appName = "电脑温度监测"
$installDir = Join-Path $env:LOCALAPPDATA "FloatingTemperatureMonitor"
$desktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "$appName.lnk"
$startupShortcut = Join-Path ([Environment]::GetFolderPath("Startup")) "$appName.lnk"

Get-Process -Name "电脑温度监测" -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-Item -LiteralPath $desktopShortcut, $startupShortcut -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $installDir -Recurse -Force -ErrorAction SilentlyContinue

Add-Type -AssemblyName PresentationFramework
[System.Windows.MessageBox]::Show("电脑温度监测已卸载。", $appName, "OK", "Information") | Out-Null
