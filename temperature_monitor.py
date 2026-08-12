import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk

try:
    import winsound
except ImportError:
    winsound = None


APP_TITLE = "电脑温度监测"
APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FloatingTemperatureMonitor"
CONFIG_PATH = APP_DIR / "config.json"
DEFAULT_THRESHOLD_C = 95
DEFAULT_INTERVAL_SEC = 5
ALERT_COOLDOWN_SEC = 300
ALERT_REQUIRED_HOT_READS = 3
READ_TIMEOUT_SEC = 10
TRANSPARENT_KEY = "#010203"
_MUTEX_HANDLE = None


@dataclass
class TemperatureReading:
    name: str
    value_c: float
    source: str


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def hidden_window_flag() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def run_powershell(script: str, timeout: int = 4) -> str:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=hidden_window_flag(),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def query_windows_thermal_counter() -> list[TemperatureReading]:
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
(Get-Counter '\Thermal Zone Information(*)\Temperature').CounterSamples |
  Select-Object InstanceName, CookedValue | ConvertTo-Json -Compress
"""
    raw = run_powershell(script)
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        data = [data]

    readings = []
    for item in data:
        try:
            value = float(item.get("CookedValue")) - 273.15
        except (TypeError, ValueError):
            continue
        if -20 <= value <= 130:
            zone = item.get("InstanceName") or "系统温区"
            readings.append(TemperatureReading(f"Windows 温区 {zone}", round(value, 1), "Windows 性能计数器"))
    return readings


def query_nvidia_smi() -> list[TemperatureReading]:
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=hidden_window_flag(),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []

    readings = []
    for line in result.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 2:
            continue
        try:
            readings.append(TemperatureReading(f"NVIDIA GPU - {parts[0]}", float(parts[1]), "nvidia-smi"))
        except ValueError:
            pass
    return readings


def collect_temperatures() -> list[TemperatureReading]:
    readings = query_windows_thermal_counter() + query_nvidia_smi()
    unique = {}
    for reading in readings:
        unique[(reading.name.lower(), round(reading.value_c, 1))] = reading
    return sorted(unique.values(), key=lambda item: item.value_c, reverse=True)


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_config(config: dict) -> None:
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def acquire_single_instance() -> bool:
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    _MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\FloatingTemperatureMonitor")
    return bool(_MUTEX_HANDLE) and ctypes.windll.kernel32.GetLastError() != 183


class TemperatureMonitorApp:
    WIDTH = 158
    HEIGHT = 50

    def __init__(self, root: tk.Tk):
        self.root = root
        self.config = load_config()
        self.threshold = int(self.config.get("threshold", DEFAULT_THRESHOLD_C))
        self.interval = int(self.config.get("interval", DEFAULT_INTERVAL_SEC))
        self.loading = False
        self.refresh_token = 0
        self.hot_read_count = 0
        self.last_alert_at = 0.0
        self.last_readings: list[TemperatureReading] = []
        self.drag_start = None
        self.details_window = None
        self.toast_window = None
        self.fade_job = None
        self.current_border = "#4b5563"

        root.title(APP_TITLE)
        try:
            root.iconbitmap(str(resource_path("temperature_monitor.ico")))
        except tk.TclError:
            pass
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.92)
        root.configure(bg=TRANSPARENT_KEY)
        if os.name == "nt":
            root.attributes("-transparentcolor", TRANSPARENT_KEY)

        self.place_window()
        self.build_ui()
        self.build_menu()
        self.bind_events()
        self.schedule_refresh(150)

    def place_window(self):
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = self.config.get("x", screen_w - self.WIDTH - 18)
        y = self.config.get("y", screen_h - self.HEIGHT - 58)
        x = max(0, min(int(x), screen_w - self.WIDTH))
        y = max(0, min(int(y), screen_h - self.HEIGHT))
        self.root.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

    def build_ui(self):
        self.canvas = tk.Canvas(
            self.root, width=self.WIDTH, height=self.HEIGHT,
            bg=TRANSPARENT_KEY, highlightthickness=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.background_item = self.canvas.create_rectangle(
            1, 1, self.WIDTH - 1, self.HEIGHT - 1,
            fill=TRANSPARENT_KEY, outline=TRANSPARENT_KEY,
        )
        self.dot_item = self.canvas.create_oval(11, 21, 19, 29, fill="#3498db", outline="")
        self.temp_shadow_item = self.canvas.create_text(
            31, 27, text="--°C", fill="#000000",
            font=("Microsoft YaHei UI", 17, "bold"), anchor="w",
        )
        self.temp_item = self.canvas.create_text(
            30, 26, text="--°C", fill="#f8fafc",
            font=("Microsoft YaHei UI", 17, "bold"), anchor="w",
        )
        self.state_shadow_item = self.canvas.create_text(
            130, 26, text="读取中", fill="#000000",
            font=("Microsoft YaHei UI", 8), anchor="center",
        )
        self.state_item = self.canvas.create_text(
            129, 25, text="读取中", fill="#e2e8f0",
            font=("Microsoft YaHei UI", 8), anchor="center",
        )

    def build_menu(self):
        self.menu = tk.Menu(self.root, tearoff=False, font=("Microsoft YaHei UI", 9))
        self.menu.add_command(label="查看详细温度", command=self.open_details)
        self.menu.add_command(label="立即刷新", command=self.refresh_now)
        self.menu.add_separator()
        threshold_menu = tk.Menu(self.menu, tearoff=False)
        self.threshold_var = tk.IntVar(value=self.threshold)
        for value in (85, 90, 95, 100):
            threshold_menu.add_radiobutton(
                label=f"{value}°C", variable=self.threshold_var, value=value,
                command=self.change_threshold,
            )
        self.menu.add_cascade(label="报警温度", menu=threshold_menu)
        self.menu.add_command(label="移到右下角", command=self.move_to_corner)
        self.menu.add_separator()
        self.menu.add_command(label="退出", command=self.quit_app)

    def bind_events(self):
        for widget in (self.root, self.canvas):
            widget.bind("<ButtonPress-1>", self.start_drag)
            widget.bind("<B1-Motion>", self.drag)
            widget.bind("<ButtonRelease-1>", self.end_drag)
            widget.bind("<Double-Button-1>", lambda _event: self.open_details())
            widget.bind("<Button-3>", self.show_menu)
            widget.bind("<Enter>", self.pointer_enter)
            widget.bind("<Leave>", self.pointer_leave)

    def pointer_enter(self, _event=None):
        if self.fade_job:
            self.root.after_cancel(self.fade_job)
            self.fade_job = None
        self.canvas.itemconfigure(self.background_item, fill="#20242b", outline=self.current_border)
        self.root.attributes("-alpha", 0.96)

    def pointer_leave(self, _event=None):
        if self.fade_job:
            self.root.after_cancel(self.fade_job)
        self.fade_job = self.root.after(250, self.fade_if_outside)

    def fade_if_outside(self):
        self.fade_job = None
        x = self.root.winfo_pointerx()
        y = self.root.winfo_pointery()
        inside = (
            self.root.winfo_x() <= x < self.root.winfo_x() + self.WIDTH
            and self.root.winfo_y() <= y < self.root.winfo_y() + self.HEIGHT
        )
        if not inside:
            self.canvas.itemconfigure(self.background_item, fill=TRANSPARENT_KEY, outline=TRANSPARENT_KEY)
            self.root.attributes("-alpha", 0.92)

    def start_drag(self, event):
        self.drag_start = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())

    def drag(self, event):
        if not self.drag_start:
            return
        start_x, start_y, window_x, window_y = self.drag_start
        self.root.geometry(f"+{window_x + event.x_root - start_x}+{window_y + event.y_root - start_y}")

    def end_drag(self, _event):
        self.drag_start = None
        self.remember_settings()

    def remember_settings(self):
        self.config.update({
            "x": self.root.winfo_x(),
            "y": self.root.winfo_y(),
            "threshold": self.threshold,
            "interval": self.interval,
        })
        save_config(self.config)

    def show_menu(self, event):
        self.menu.tk_popup(event.x_root, event.y_root)

    def move_to_corner(self):
        x = self.root.winfo_screenwidth() - self.WIDTH - 18
        y = self.root.winfo_screenheight() - self.HEIGHT - 58
        self.root.geometry(f"+{x}+{y}")
        self.remember_settings()

    def change_threshold(self):
        self.threshold = int(self.threshold_var.get())
        self.remember_settings()
        self.render(self.last_readings)

    def set_text(self, item, shadow_item, text):
        self.canvas.itemconfigure(item, text=text)
        self.canvas.itemconfigure(shadow_item, text=text)

    def set_appearance(self, color: str, border: str, state: str):
        self.current_border = border
        self.canvas.itemconfigure(self.dot_item, fill=color)
        self.set_text(self.state_item, self.state_shadow_item, state)

    def schedule_refresh(self, delay_ms=None):
        self.root.after(delay_ms if delay_ms is not None else self.interval * 1000, self.refresh)

    def refresh_now(self):
        if not self.loading:
            self.refresh()

    def refresh(self):
        if self.loading:
            return
        self.loading = True
        self.refresh_token += 1
        token = self.refresh_token
        self.set_text(self.state_item, self.state_shadow_item, "读取中")
        self.root.after(READ_TIMEOUT_SEC * 1000, lambda: self.refresh_timeout(token))
        threading.Thread(target=self.load_readings, args=(token,), daemon=True).start()

    def load_readings(self, token):
        try:
            readings = collect_temperatures()
        except Exception:
            readings = []
        self.root.after(0, lambda: self.finish_refresh(token, readings))

    def refresh_timeout(self, token):
        if token != self.refresh_token or not self.loading:
            return
        self.loading = False
        self.set_text(self.temp_item, self.temp_shadow_item, "--°C")
        self.set_appearance("#3498db", "#3b82f6", "超时")
        self.schedule_refresh()

    def finish_refresh(self, token, readings):
        if token != self.refresh_token:
            return
        self.loading = False
        self.last_readings = readings
        self.render(readings)
        self.update_details()
        self.schedule_refresh()

    def render(self, readings):
        if not readings:
            self.hot_read_count = 0
            self.set_text(self.temp_item, self.temp_shadow_item, "--°C")
            self.set_appearance("#3498db", "#3b82f6", "无数据")
            return

        hottest = readings[0]
        self.set_text(self.temp_item, self.temp_shadow_item, f"{hottest.value_c:.0f}°C")
        if hottest.value_c >= self.threshold:
            self.hot_read_count += 1
            self.set_appearance("#ef4444", "#ef4444", f"高温 {self.hot_read_count}/3")
            if self.hot_read_count >= ALERT_REQUIRED_HOT_READS:
                self.alert(hottest)
        elif hottest.value_c >= self.threshold - 10:
            self.hot_read_count = 0
            self.set_appearance("#f59e0b", "#f59e0b", "偏高")
        else:
            self.hot_read_count = 0
            self.set_appearance("#22c55e", "#4b5563", "正常")

    def alert(self, reading):
        now = time.monotonic()
        if now - self.last_alert_at < ALERT_COOLDOWN_SEC:
            return
        self.last_alert_at = now
        if winsound:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except RuntimeError:
                pass
        self.show_toast(f"持续高温 {reading.value_c:.0f}°C", "建议暂停高负载任务并检查散热")

    def show_toast(self, title, message):
        if self.toast_window and self.toast_window.winfo_exists():
            self.toast_window.destroy()
        toast = tk.Toplevel(self.root)
        self.toast_window = toast
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.configure(bg="#7f1d1d")
        width, height = 286, 76
        x = max(8, self.root.winfo_x() + self.WIDTH - width)
        y = max(8, self.root.winfo_y() - height - 8)
        toast.geometry(f"{width}x{height}+{x}+{y}")
        tk.Label(toast, text=title, bg="#7f1d1d", fg="white", font=("Microsoft YaHei UI", 11, "bold"), anchor="w").pack(fill="x", padx=12, pady=(10, 0))
        tk.Label(toast, text=message, bg="#7f1d1d", fg="#fee2e2", font=("Microsoft YaHei UI", 9), anchor="w").pack(fill="x", padx=12, pady=(3, 8))
        toast.after(6000, toast.destroy)

    def open_details(self):
        if self.details_window and self.details_window.winfo_exists():
            self.details_window.deiconify()
            self.details_window.lift()
            return
        window = tk.Toplevel(self.root)
        self.details_window = window
        window.title("温度详情")
        window.geometry("690x390")
        window.minsize(560, 320)

        top = ttk.Frame(window, padding=(14, 12))
        top.pack(fill="x")
        ttk.Label(top, text="传感器温度", font=("Microsoft YaHei UI", 15, "bold")).pack(side="left")
        ttk.Label(top, text=f"报警温度 {self.threshold}°C", font=("Microsoft YaHei UI", 9)).pack(side="right")

        self.details_tree = ttk.Treeview(window, columns=("temp", "source"), show="headings")
        self.details_tree.heading("temp", text="温度")
        self.details_tree.heading("source", text="传感器")
        self.details_tree.column("temp", width=100, anchor="center")
        self.details_tree.column("source", width=520, anchor="w")
        self.details_tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.update_details()

    def update_details(self):
        if not self.details_window or not self.details_window.winfo_exists():
            return
        for item in self.details_tree.get_children():
            self.details_tree.delete(item)
        if not self.last_readings:
            self.details_tree.insert("", "end", values=("--", "暂时没有读到 Windows 温区数据，稍后自动重试"))
            return
        for reading in self.last_readings:
            self.details_tree.insert("", "end", values=(f"{reading.value_c:.1f}°C", reading.name))

    def quit_app(self):
        self.remember_settings()
        self.root.destroy()


def main():
    if not acquire_single_instance():
        return
    root = tk.Tk()
    TemperatureMonitorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
