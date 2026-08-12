$ErrorActionPreference = "Stop"
$python = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "py" }

& $python -m pip install --upgrade pyinstaller
& $python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "电脑温度监测" `
    --icon "temperature_monitor.ico" `
    --add-data "temperature_monitor.ico;." `
    "temperature_monitor.py"
