# -----------------------------------------------------------------------------
# <JIT KBC Solver: Julia-Engine | Kemeny-Based Centrality Solver>
# Copyright (C) 2026 Diego Altafini
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
# -----------------------------------------------------------------------------

import os
import sys

# Enable Windows DPI awareness at the very start to eliminate font and window blurriness
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2) # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import time
import shutil
import secrets
import subprocess
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox

# Global variables for process management
server_process = None
server_port = 8000
running = True
session_token = secrets.token_hex(32)

python_executable_path = None

def get_python_cmd(force_refresh=False):
    global python_executable_path
    if force_refresh:
        python_executable_path = None
    elif python_executable_path:
        return python_executable_path

    # If bundled, sys.executable is the launcher exe, not python.
    # Otherwise, sys.executable is python itself.
    if not getattr(sys, "frozen", False):
        try:
            subprocess.check_call([sys.executable, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            python_executable_path = sys.executable
            return sys.executable
        except Exception:
            pass
    
    # 1. Try standard path commands using shutil.which (cleanly resolves PATH without invoking a shell)
    for cmd in ["python3", "python"]:
        resolved = shutil.which(cmd)
        if resolved:
            if sys.platform == "win32" and not resolved.lower().endswith("python.exe"):
                continue
            try:
                subprocess.check_call([resolved, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                python_executable_path = resolved
                return resolved
            except Exception:
                pass

    # 2. Try direct commands without shell
    for cmd in ["python3", "python"]:
        try:
            subprocess.check_call([cmd, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            python_executable_path = cmd
            return cmd
        except Exception:
            pass

    # 3. Fallback scan standard local directories for current user and system (without scanning other user profiles)
    if sys.platform == "win32":
        import glob
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        userprofile = os.environ.get("USERPROFILE", "")
        program_files = os.environ.get("ProgramFiles", "")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", "")
        
        dir_candidates = []
        if userprofile:
            dir_candidates.extend(glob.glob(os.path.join(userprofile, "AppData", "Local", "Programs", "Python", "Python*", "python.exe")))
            dir_candidates.append(os.path.join(userprofile, "AppData", "Local", "Microsoft", "WindowsApps", "python.exe"))
        if local_appdata:
            dir_candidates.extend(glob.glob(os.path.join(local_appdata, "Programs", "Python", "Python*", "python.exe")))
            dir_candidates.append(os.path.join(local_appdata, "Microsoft", "WindowsApps", "python.exe"))
        if program_files:
            dir_candidates.extend(glob.glob(os.path.join(program_files, "Python*", "python.exe")))
        if program_files_x86:
            dir_candidates.extend(glob.glob(os.path.join(program_files_x86, "Python*", "python.exe")))

        for p in dir_candidates:
            if os.path.exists(p):
                # Ensure it's not a store redirection dummy (which has 0 bytes or fails execution)
                if os.path.getsize(p) == 0:
                    continue
                try:
                    subprocess.check_call([p, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    python_executable_path = p
                    return p
                except Exception:
                    continue

    elif sys.platform == "darwin":
        import glob
        dir_candidates = [
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
            os.path.expanduser("~/miniconda3/bin/python3"),
            os.path.expanduser("~/miniconda3/bin/python"),
            os.path.expanduser("~/anaconda3/bin/python3"),
            os.path.expanduser("~/anaconda3/bin/python"),
            os.path.expanduser("~/.pyenv/shims/python3"),
            os.path.expanduser("~/.local/bin/python3"),
        ]
        dir_candidates.extend(glob.glob("/opt/homebrew/opt/python@3.*/bin/python3"))
        dir_candidates.extend(glob.glob("/Library/Frameworks/Python.framework/Versions/3.*/bin/python3"))
        for p in dir_candidates:
            if os.path.exists(p):
                try:
                    subprocess.check_call([p, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    python_executable_path = p
                    return p
                except Exception:
                    continue
    else: # Linux
        import glob
        dir_candidates = [
            "/usr/bin/python3",
            "/usr/local/bin/python3",
            os.path.expanduser("~/.local/bin/python3"),
            os.path.expanduser("~/miniconda3/bin/python3"),
            os.path.expanduser("~/miniconda3/bin/python"),
            os.path.expanduser("~/anaconda3/bin/python3"),
            os.path.expanduser("~/anaconda3/bin/python"),
            os.path.expanduser("~/.pyenv/shims/python3"),
        ]
        dir_candidates.extend(glob.glob("/usr/bin/python3.*"))
        dir_candidates.extend(glob.glob("/usr/local/bin/python3.*"))
        for p in dir_candidates:
            if os.path.exists(p):
                try:
                    subprocess.check_call([p, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    python_executable_path = p
                    return p
                except Exception:
                    continue

    python_executable_path = "python3" if sys.platform != "win32" else "python"
    return python_executable_path

def open_file_cross_platform(path):
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass

def resource_path(relative_path):
    base_paths = []
    bundled_path = getattr(sys, "_MEIPASS", None)
    if bundled_path:
        base_paths.append(bundled_path)

    base_paths.extend([
        os.path.dirname(os.path.realpath(sys.argv[0])),
        os.path.dirname(os.path.realpath(__file__)),
        os.getcwd()
    ])

    for base_path in base_paths:
        candidate = os.path.join(base_path, relative_path)
        if os.path.exists(candidate):
            return candidate

    return os.path.join(base_paths[0], relative_path)

def kill_process_tree(process):
    if not process:
        return
    # Attempt graceful HTTP shutdown request first
    try:
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{server_port}/shutdown?token={session_token}", method="POST")
        req.add_header("X-KBC-Auth", session_token)
        with urllib.request.urlopen(req, timeout=0.2) as response:
            response.read()
        time.sleep(0.2)
    except Exception:
        pass

    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False
            )
        except Exception:
            try:
                process.terminate()
            except Exception:
                pass
    else:
        try:
            # On macOS/Linux, try to kill process and its children using pgrep and os.kill
            pids = [str(process.pid)]
            try:
                children_out = subprocess.check_output(["pgrep", "-P", str(process.pid)]).decode()
                pids.extend(children_out.strip().split())
            except Exception:
                pass
            
            for pid in pids:
                try:
                    import signal
                    os.kill(int(pid), signal.SIGKILL)
                except Exception:
                    pass
        except Exception:
            try:
                process.terminate()
            except Exception:
                pass

def draw_rounded_rect(canvas, x1, y1, x2, y2, radius=12, **kwargs):
    points = [
        x1 + radius, y1,
        x2 - radius, y1,
        x2, y1,
        x2, y1 + radius,
        x2, y2 - radius,
        x2, y2,
        x2 - radius, y2,
        x1 + radius, y2,
        x1, y2,
        x1, y2 - radius,
        x1, y1 + radius,
        x1, y1
    ]
    return canvas.create_polygon(points, **kwargs, smooth=True)

def create_rounded_panel(parent, width, bg_color, border_color, radius=14):
    canvas = tk.Canvas(parent, width=width, height=1, bg=parent["bg"], highlightthickness=0, bd=0)
    canvas.pack(fill="x", pady=2)
    inner_frame = tk.Frame(canvas, bg=bg_color, bd=0, highlightthickness=0)
    window_id = canvas.create_window(8, 8, window=inner_frame, anchor="nw", width=width-16)
    
    # Store attributes for manual height updates
    inner_frame.panel_width = width
    inner_frame.panel_bg_color = bg_color
    inner_frame.panel_border_color = border_color
    inner_frame.panel_radius = radius
    inner_frame.window_id = window_id
    
    return inner_frame

def update_panel_height(inner_frame):
    inner_frame.winfo_toplevel().update()
    req_height = inner_frame.winfo_reqheight()
    # Make the card canvas height fit the inner frame height with exactly 8px top and bottom padding (total 16px)
    canvas_height = req_height + 16
    canvas = inner_frame.master
    canvas.configure(height=canvas_height)
    
    # Update the window item height to match the frame size exactly
    canvas.itemconfig(inner_frame.window_id, height=req_height)
    
    # Force another update so the packer recalculates positions of cards and controls
    inner_frame.winfo_toplevel().update()
    
    canvas.delete("bg_rect")
    draw_rounded_rect(
        canvas, 
        1, 1, 
        inner_frame.panel_width-2, 
        canvas_height-2, 
        inner_frame.panel_radius, 
        fill=inner_frame.panel_bg_color, 
        outline=inner_frame.panel_border_color, 
        width=1, 
        tags="bg_rect"
    )
    canvas.tag_lower("bg_rect")

julia_executable_path = "julia"
def check_julia_installed():
    global julia_executable_path
    
    # 1. Try resolving using shutil.which to get the absolute path without spawning a shell
    path = shutil.which("julia")
    if path and os.path.exists(path):
        try:
            subprocess.check_call([path, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            julia_executable_path = path
            return True
        except Exception:
            pass

    # 2. Try direct call without shell
    try:
        subprocess.check_call(
            ["julia", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        julia_executable_path = "julia"
        return True
    except Exception:
        pass

    # 3. Fallback search in standard local directories (without multi-user scanning)
    if sys.platform == "win32":
        import glob
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        userprofile = os.environ.get("USERPROFILE", "")
        program_files = os.environ.get("ProgramFiles", "")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", "")
        
        candidates = []
        if userprofile:
            candidates.append(os.path.join(userprofile, ".juliaup", "bin", "julia.exe"))
            candidates.append(os.path.join(userprofile, "AppData", "Local", "Microsoft", "WindowsApps", "julia.exe"))
            candidates.extend(glob.glob(os.path.join(userprofile, "AppData", "Local", "Programs", "Julia-*", "bin", "julia.exe")))
        if local_appdata:
            candidates.append(os.path.join(local_appdata, "Microsoft", "WindowsApps", "julia.exe"))
            candidates.extend(glob.glob(os.path.join(local_appdata, "Programs", "Julia-*", "bin", "julia.exe")))
        if program_files:
            candidates.extend(glob.glob(os.path.join(program_files, "Julia-*", "bin", "julia.exe")))
            candidates.append(os.path.join(program_files, "Julia", "bin", "julia.exe"))
        if program_files_x86:
            candidates.extend(glob.glob(os.path.join(program_files_x86, "Julia-*", "bin", "julia.exe")))

        for path in candidates:
            if os.path.exists(path):
                try:
                    subprocess.check_call(
                        [path, "--version"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    julia_executable_path = path
                    return True
                except Exception:
                    continue
                    
    elif sys.platform == "darwin":
        import glob
        candidates = [
            os.path.expanduser("~/.juliaup/bin/julia"),
            "/opt/homebrew/bin/julia",
            "/usr/local/bin/julia",
            os.path.expanduser("~/bin/julia"),
            os.path.expanduser("~/.local/bin/julia"),
        ]
        candidates.extend(glob.glob("/Applications/Julia-*.app/Contents/Resources/julia/bin/julia"))
        candidates.extend(glob.glob("/Applications/Julia.app/Contents/Resources/julia/bin/julia"))
        candidates.extend(glob.glob(os.path.expanduser("~/Applications/Julia-*.app/Contents/Resources/julia/bin/julia")))
        candidates.extend(glob.glob(os.path.expanduser("~/Applications/Julia.app/Contents/Resources/julia/bin/julia")))
        candidates.extend(glob.glob("/Applications/Julia-*.app/Contents/MacOS/Julia"))
        for path in candidates:
            if os.path.exists(path):
                try:
                    subprocess.check_call(
                        [path, "--version"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    julia_executable_path = path
                    return True
                except Exception:
                    continue

    else: # Linux / other Unix
        import glob
        candidates = [
            os.path.expanduser("~/.juliaup/bin/julia"),
            os.path.expanduser("~/.local/bin/julia"),
            os.path.expanduser("~/bin/julia"),
            "/usr/bin/julia",
            "/usr/local/bin/julia",
            "/snap/bin/julia",
        ]
        candidates.extend(glob.glob("/opt/julia*/bin/julia"))
        candidates.extend(glob.glob(os.path.expanduser("~/julia*/bin/julia")))
        candidates.extend(glob.glob(os.path.expanduser("~/.local/share/julia*/bin/julia")))
        for path in candidates:
            if os.path.exists(path):
                try:
                    subprocess.check_call(
                        [path, "--version"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    julia_executable_path = path
                    return True
                except Exception:
                    continue

    return False

# Installation helper functions are now integrated directly inside the unified Setup Wizard.

def check_python_dependencies(requirements_path):
    py_cmd = get_python_cmd()
    try:
        subprocess.check_call(
            [py_cmd, "-c", "import geopandas, pandas, shapely, pyarrow"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def install_dependencies(requirements_path):
    py_cmd = get_python_cmd()
    try:
        subprocess.check_call(
            [py_cmd, "-m", "pip", "install", "-r", requirements_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        try:
            subprocess.check_call(
                [py_cmd, "-m", "pip", "install", "--break-system-packages", "-r", requirements_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            return True
        except Exception:
            return False

def create_gui(script_dir):
    global server_process, server_port, running
    
    root = tk.Tk()
    root.title("JIT KBC Solver Launcher")
    
    # Center the window on the screen
    window_width = 750
    window_height = 800
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    pos_x = (screen_width - window_width) // 2
    pos_y = (screen_height - window_height) // 2
    root.geometry(f"{window_width}x{window_height}+{pos_x}+{pos_y}")
    root.resizable(False, False)
    
    # Enable Windows Immersive Dark Mode for the OS Title Bar
    if sys.platform == "win32":
        try:
            import ctypes
            root.update()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            value = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass

    # Setup ttk styles for modern dark aesthetic
    style = ttk.Style()
    style.theme_use("clam")
    
    # Color scheme
    bg_color = "#020617" # Matches rich dark blue
    card_bg = "#070b1c"  # Matches CSS --card-bg opacity mixed over #020617
    border_color = "#111525" # Matches CSS --card-border opacity mixed over #020617
    accent = "#0ea5e9"   # Sky blue accent
    text_color = "#f3f4f6"
    muted = "#9ca3af"
    done_color = "#10b981"
    
    root.configure(bg=bg_color)
    
    # Styles config
    style.configure("TFrame", background=bg_color)
    
    style.configure("Title.TLabel", background=bg_color, foreground=text_color, font=("Segoe UI", 16, "bold"))
    style.configure("Sub.TLabel", background=bg_color, foreground=muted, font=("Segoe UI", 9))
    style.configure("StatusLabel.TLabel", background=bg_color, foreground=muted, font=("Segoe UI", 9, "bold"))
    style.configure("StatusVal.TLabel", background=bg_color, foreground="#f59e0b", font=("Segoe UI", 9, "bold"))
    style.configure("Info.TLabel", background=card_bg, foreground=muted, font=("Segoe UI", 9))
    style.configure("Bullet.TLabel", background=card_bg, foreground=accent, font=("Segoe UI", 9, "bold"))
    style.configure("SpecTitle.TLabel", background=card_bg, foreground=text_color, font=("Segoe UI", 9, "bold"))
    style.configure("SpecDesc.TLabel", background=card_bg, foreground=muted, font=("Segoe UI", 9))
    style.configure("CardSub.TLabel", background=card_bg, foreground=text_color, font=("Segoe UI", 9, "bold"))
    
    # Configure buttons with flat design, matching border colors to backgrounds to eliminate retro bevels
    style.configure("Accent.TButton", background=accent, foreground="white", font=("Segoe UI", 10, "bold"), borderwidth=0, relief="flat", bordercolor=accent, lightcolor=accent, darkcolor=accent)
    style.map("Accent.TButton", 
              background=[("active", "#0284c7"), ("disabled", "#101322")],
              foreground=[("disabled", "#5c5f78")],
              bordercolor=[("disabled", "#101322")],
              lightcolor=[("disabled", "#101322")],
              darkcolor=[("disabled", "#101322")])
    
    style.configure("Danger.TButton", background="#ef4444", foreground="white", font=("Segoe UI", 10, "bold"), borderwidth=0, relief="flat", bordercolor="#ef4444", lightcolor="#ef4444", darkcolor="#ef4444")
    style.map("Danger.TButton", 
              background=[("active", "#dc2626"), ("disabled", "#1c1e30")],
              foreground=[("disabled", "#5c5f78")],
              bordercolor=[("disabled", "#1c1e30")],
              lightcolor=[("disabled", "#1c1e30")],
              darkcolor=[("disabled", "#1c1e30")])
              
    style.configure("Neutral.TButton", background="#1e293b", foreground="white", font=("Segoe UI", 10, "bold"), borderwidth=0, relief="flat", bordercolor="#1e293b", lightcolor="#1e293b", darkcolor="#1e293b")
    style.map("Neutral.TButton", 
              background=[("active", "#334155"), ("disabled", "#101322")],
              foreground=[("disabled", "#5c5f78")],
              bordercolor=[("disabled", "#101322")],
              lightcolor=[("disabled", "#101322")],
              darkcolor=[("disabled", "#101322")])

    # Layout elements
    header_frame = ttk.Frame(root, padding=(18, 10, 18, 4))
    header_frame.pack(fill="x")
    
    # Left container for title/subtitle
    left_header = ttk.Frame(header_frame)
    left_header.pack(side="left", fill="both", expand=True)
    
    title_label = ttk.Label(left_header, text="JIT KBC SOLVER", style="Title.TLabel")
    title_label.pack(anchor="w")
    
    sub_label = ttk.Label(left_header, text="A software tool to calculate a network measure", style="Sub.TLabel")
    sub_label.pack(anchor="w", pady=2)
    
    # Clickable Julia logo on the right.
    logo_path = resource_path("Julia_Programming_Language.png")
    if not os.path.exists(logo_path):
        logo_path = resource_path("Julia Programming Language.png")
    try:
        logo_photo = tk.PhotoImage(file=logo_path)
        # Subsample to a smaller size so it aligns neatly with title/subtitle height
        logo_photo = logo_photo.subsample(4, 4)

        logo_label = tk.Label(
            header_frame,
            image=logo_photo,
            bg=bg_color,
            highlightthickness=0,
            bd=0,
            cursor="hand2"
        )
        logo_label.image = logo_photo
        logo_label.pack(side="right", padx=8, pady=4)
        logo_label.bind("<Button-1>", lambda e: webbrowser.open("https://julialang.org/"))
    except Exception:
        logo_canvas = tk.Canvas(header_frame, width=80, height=50, bg=bg_color, highlightthickness=0, cursor="hand2")
        logo_canvas.pack(side="right", padx=8, pady=4)

        # Fallback vector dots if the PNG asset is unavailable.
        r = 6  # radius
        logo_canvas.create_oval(40-r, 12-r, 40+r, 12+r, fill="#389826", outline="")
        logo_canvas.create_oval(25-r, 26-r, 25+r, 26+r, fill="#4063D8", outline="")
        logo_canvas.create_oval(55-r, 26-r, 55+r, 26+r, fill="#9558B2", outline="")
        logo_canvas.create_oval(40-r, 38-r, 40+r, 38+r, fill="#CB3C33", outline="")
        logo_canvas.bind("<Button-1>", lambda e: webbrowser.open("https://julialang.org/"))
    
    # Outer frame to hold our panels with padding
    main_body = tk.Frame(root, bg=bg_color)
    main_body.pack(fill="both", expand=True, padx=18, pady=(0, 10))
    
    card_width = 714
    
    # Area 1: Server Status Panel (No bounding box)
    status_panel = tk.Frame(main_body, bg=bg_color)
    status_panel.pack(fill="x", pady=(2, 4))
    
    status_lbl = ttk.Label(status_panel, text="SERVER STATUS:", style="StatusLabel.TLabel")
    status_lbl.pack(anchor="w")
    
    status_info_row = tk.Frame(status_panel, bg=bg_color)
    status_info_row.pack(anchor="w", fill="x", pady=(2, 0))
    
    status_dot_canvas = tk.Canvas(status_info_row, width=12, height=12, bg=bg_color, highlightthickness=0, bd=0)
    status_dot_canvas.pack(side="left", padx=(0, 8), pady=3)
    status_dot = status_dot_canvas.create_oval(1, 1, 11, 11, fill="#f59e0b", outline="")
    
    status_val = ttk.Label(status_info_row, text="Ready to launch engine - Please start the server", style="StatusVal.TLabel")
    status_val.pack(side="left")
    
    # Helper functions for links
    def open_readme(event=None):
        try:
            readme_path = resource_path("README.md")
            if os.path.exists(readme_path):
                open_file_cross_platform(readme_path)
            else:
                local_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "README.md")
                if os.path.exists(local_path):
                    open_file_cross_platform(local_path)
        except Exception:
            pass
            
    def open_cla(event=None):
        try:
            cla_path = resource_path("CLA.md")
            if os.path.exists(cla_path):
                open_file_cross_platform(cla_path)
            else:
                local_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "CLA.md")
                if os.path.exists(local_path):
                    open_file_cross_platform(local_path)
        except Exception:
            pass

    # Area 2: System Description Panel (auto-sizing)
    desc_panel = create_rounded_panel(main_body, card_width, card_bg, border_color)
    
    title_lbl = ttk.Label(desc_panel, text="SYSTEM FEATURES", style="CardSub.TLabel")
    title_lbl.pack(anchor="w", pady=(0, 2))
    
    desc_para = (
        "The Kemeny-Based Centrality (KBC) measures the topological importance of individual connections within a graph." 
        "It identifies the network's redundancy patterns and structural bottlenecks, evaluating how non-connectivity"
        "increases when edges are removed, translating this into an overview of systemic vulnerabilities. \n\n" 
        "This high-performance Julia engine solver makes the KBC computation accessible. It handles spatial (GIS) data" 
        "(LineString features in GeoPackage, GeoJSON, or GeoParquet formats) by extracting point coordinates natively"
        "while also having tabular support for CSV datasets. It also introduces new QoL features, such as degree-2 vertex"
        "reduction, selectable regularization factors, and log1p/min-max normalizations to allow clearer data outputs."
    )
    
    desc_lbl = tk.Label(
        desc_panel,
        text=desc_para,
        justify="left",
        anchor="nw",
        bg=card_bg,
        fg=muted,
        font=("Segoe UI", 9),
        wraplength=690
    )
    desc_lbl.pack(anchor="w", fill="x", pady=(0, 2))
    
    # Clickable README link inside features box
    readme_lbl = tk.Label(
        desc_panel, 
        text="View Documentation (README.md)", 
        fg=accent, 
        bg=card_bg, 
        font=("Segoe UI", 9, "underline"), 
        cursor="hand2"
    )
    readme_lbl.pack(anchor="w", pady=(0, 2))
    readme_lbl.bind("<Button-1>", open_readme)
    update_panel_height(desc_panel)

    # Area 2b: License Agreement Panel (auto-sizing)
    license_panel = create_rounded_panel(main_body, card_width, card_bg, border_color)
    
    license_title = ttk.Label(license_panel, text="LICENSE AGREEMENT", style="CardSub.TLabel")
    license_title.pack(anchor="w", pady=(0, 2))
    
    license_txt_widget = tk.Text(
        license_panel,
        bg=card_bg,
        fg=muted,
        font=("Segoe UI", 9),
        wrap="word",
        bd=0,
        highlightthickness=0,
        height=13,
        padx=0,
        pady=0
    )
    
    # Configure the link tag stylings and hover cursors
    license_txt_widget.tag_configure("gnu_link", foreground=accent, font=("Segoe UI", 9, "underline"))
    license_txt_widget.tag_bind("gnu_link", "<Button-1>", lambda e: webbrowser.open("https://www.gnu.org/licenses/"))
    license_txt_widget.tag_bind("gnu_link", "<Enter>", lambda e: license_txt_widget.config(cursor="hand2"))
    license_txt_widget.tag_bind("gnu_link", "<Leave>", lambda e: license_txt_widget.config(cursor=""))
    
    license_txt_widget.tag_configure("cla_link", foreground=accent, font=("Segoe UI", 9, "underline"))
    license_txt_widget.tag_bind("cla_link", "<Button-1>", open_cla)
    license_txt_widget.tag_bind("cla_link", "<Enter>", lambda e: license_txt_widget.config(cursor="hand2"))
    license_txt_widget.tag_bind("cla_link", "<Leave>", lambda e: license_txt_widget.config(cursor=""))
    
    license_txt_widget.insert("1.0", "JIT KBC Solver: Julia-Engine | Kemeny-Based Centrality Solver\n")
    license_txt_widget.insert("end", "Copyright (C) 2026 Diego Altafini\n\n")
    
    # Paragraph 1
    license_txt_widget.insert("end", "This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.\n\n")
    
    # Paragraph 2
    license_txt_widget.insert("end", "The JIT KBC Solver is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU Affero General Public License for more details. You should have received a copy of the license along with this program. If not, see ")
    license_txt_widget.insert("end", "https://www.gnu.org/licenses/", "gnu_link")
    license_txt_widget.insert("end", ".\n\n")
    
    # Paragraph 3
    license_txt_widget.insert("end", "If you wish to contribute to or fork this project, please read the")
    license_txt_widget.insert("end", " Contributor License Agreement (CLA)", "cla_link")
    license_txt_widget.insert("end", ".")
    
    license_txt_widget.configure(state="disabled")
    license_txt_widget.pack(anchor="w", fill="x")
    update_panel_height(license_panel)
        
    # Area 3: Commands & Process Controls Panel (No bounding box)
    controls_panel = tk.Frame(main_body, bg=bg_color)
    controls_panel.pack(fill="x", pady=(12, 12))
    
    # Centered container for buttons (horizontally centered)
    buttons_container = tk.Frame(controls_panel, bg=bg_color)
    buttons_container.pack(anchor="center")
    
    btn_launch = ttk.Button(buttons_container, text="Start Server", style="Accent.TButton", width=18)
    btn_launch.pack(side="left", padx=6, ipady=2)
    
    btn_browser = ttk.Button(buttons_container, text="Open Dashboard", style="Accent.TButton", state="disabled", width=18)
    btn_browser.pack(side="left", padx=6, ipady=2)
    
    btn_stop_engine = ttk.Button(buttons_container, text="Stop Engine", style="Danger.TButton", state="disabled", width=18)
    btn_stop_engine.pack(side="left", padx=6, ipady=2)
    
    btn_exit = ttk.Button(buttons_container, text="Exit", style="Neutral.TButton", width=18)
    btn_exit.pack(side="left", padx=6, ipady=2)

    # State management functions
    def set_state_idle():
        global server_process
        server_process = None
        status_val.configure(text="Ready to launch engine - Please start the server", foreground="#f59e0b")
        status_dot_canvas.itemconfig(status_dot, fill="#f59e0b")
        btn_launch.configure(text="Start Server")
        btn_launch.state(["!disabled"])
        btn_browser.state(["disabled"])
        btn_stop_engine.state(["disabled"])
        btn_exit.state(["!disabled"])

    def set_state_starting(phase_text="Starting local server..."):
        status_val.configure(text=phase_text, foreground="#f59e0b")
        status_dot_canvas.itemconfig(status_dot, fill="#f59e0b")
        btn_launch.configure(text="Starting...")
        btn_launch.state(["disabled"])
        btn_browser.state(["disabled"])
        btn_stop_engine.state(["!disabled"])
        btn_exit.state(["!disabled"])

    def set_state_running(port):
        status_val.configure(text=f"Running on http://127.0.0.1:{port}", foreground=done_color)
        status_dot_canvas.itemconfig(status_dot, fill=done_color)
        btn_launch.configure(text="Server Running")
        btn_launch.state(["disabled"])
        btn_browser.state(["!disabled"])
        btn_stop_engine.state(["!disabled"])
        btn_exit.state(["!disabled"])
        
    def open_browser():
        webbrowser.open(f"http://127.0.0.1:{server_port}/?token={session_token}")
        
    btn_browser.configure(command=open_browser)
    
    def start_server_action():
        global server_process, running
        set_state_starting("Configuring dependencies...")
        
        solver_py = os.path.join(script_dir, "kemeny_solver.py")
        popen_kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        
        def run_setup_and_start():
            # 1. Automatically instantiate and precompile Julia project package environment
            root.after(0, lambda: status_val.configure(text="Instantiating Julia modules..."))
            extra_env = os.environ.copy()
            if os.path.isabs(julia_executable_path):
                extra_env["PATH"] = os.path.dirname(julia_executable_path) + os.pathsep + extra_env.get("PATH", "")
            try:
                subprocess.check_call(
                    [julia_executable_path, "--project=" + script_dir, "-e", "using Pkg; Pkg.instantiate(); Pkg.precompile()"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=extra_env,
                    **popen_kwargs
                )
            except Exception:
                pass
                
            # 2. Boot the actual Python Server
            root.after(0, lambda: status_val.configure(text="Starting local server..."))
            try:
                py_cmd = get_python_cmd()
                env = os.environ.copy()
                env["JIT_LAUNCHER_PID"] = str(os.getpid())
                env["JULIA_EXECUTABLE_PATH"] = julia_executable_path
                env["KBC_SESSION_TOKEN"] = session_token
                extra_paths = []
                if os.path.isabs(julia_executable_path):
                    extra_paths.append(os.path.dirname(julia_executable_path))
                if os.path.isabs(py_cmd):
                    extra_paths.append(os.path.dirname(py_cmd))
                if extra_paths:
                    env["PATH"] = os.pathsep.join(extra_paths) + os.pathsep + env.get("PATH", "")
                server_process = subprocess.Popen(
                    [py_cmd, "-u", solver_py, "--gui"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    env=env,
                    **popen_kwargs
                )
            except Exception as e:
                root.after(0, lambda: status_val.configure(text=f"Failed to start: {e}", foreground="#ef4444"))
                root.after(0, set_state_idle)
                return

            # Read stdout thread to capture dynamic port bindings
            while running and server_process:
                line = server_process.stdout.readline()
                if not line:
                    break
                
                if "Booting local web server on port" in line:
                    try:
                        parts = line.split("port")
                        port_str = parts[1].strip().replace("...", "")
                        server_port = int(port_str)
                        root.after(0, lambda p=server_port: set_state_running(p))
                    except Exception:
                        pass
                        
                if "Traceback" in line or "Error" in line:
                    root.after(0, lambda l=line: status_val.configure(text=f"Warning: {l[:40]}...", foreground="#f59e0b"))
                    
            if running:
                root.after(0, set_state_idle)

        threading.Thread(target=run_setup_and_start, daemon=True).start()

    btn_launch.configure(command=start_server_action)
    
    def stop_server_and_engine_action():
        global server_process
        if server_process:
            status_val.configure(text="Terminating all processes...", foreground="#ef4444")
            status_dot_canvas.itemconfig(status_dot, fill="#ef4444")
            kill_process_tree(server_process)
            server_process = None
        set_state_idle()
            
    btn_stop_engine.configure(command=stop_server_and_engine_action)
    
    def exit_action():
        global running
        running = False
        if server_process:
            kill_process_tree(server_process)
        root.destroy()
        
    btn_exit.configure(command=exit_action)
    root.protocol("WM_DELETE_WINDOW", exit_action)
    
    # Schedule layout updates shortly after startup to ensure final mapped sizes fit perfectly
    root.after(100, lambda: update_panel_height(desc_panel))
    root.after(100, lambda: update_panel_height(license_panel))
    
    
    return root

class DependencyWizard:
    def __init__(self, script_dir):
        self.script_dir = script_dir
        self.requirements_txt = os.path.join(self.script_dir, "requirements.txt")
        self.success = False
        
        self.root = tk.Tk()
        self.root.title("KBC Solver Setup Wizard")
        self.root.attributes("-topmost", True)
        
        # Center the window
        window_width = 520
        window_height = 480
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        pos_x = (screen_width - window_width) // 2
        pos_y = (screen_height - window_height) // 2
        self.root.geometry(f"{window_width}x{window_height}+{pos_x}+{pos_y}")
        self.root.resizable(False, False)
        self.root.configure(bg="#020617")
        
        # Dark title bar for Windows
        if sys.platform == "win32":
            try:
                import ctypes
                self.root.update()
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                value = ctypes.c_int(1)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(value), ctypes.sizeof(value))
            except Exception:
                pass

        # Title Label
        title_lbl = tk.Label(
            self.root,
            text="JIT KBC Solver Setup Wizard",
            fg="#f3f4f6",
            bg="#020617",
            font=("Segoe UI", 14, "bold")
        )
        title_lbl.pack(anchor="w", padx=24, pady=(24, 4))
        
        desc_lbl = tk.Label(
            self.root,
            text="The solver requires some external components to run calculations.\nWe will configure them automatically below.",
            fg="#9ca3af",
            bg="#020617",
            font=("Segoe UI", 9),
            justify="left"
        )
        desc_lbl.pack(anchor="w", padx=24, pady=(0, 18))
        
        # Panel container for checklist
        panel = tk.Frame(
            self.root,
            bg="#070b1c",
            highlightbackground="#111525",
            highlightthickness=1,
            bd=0
        )
        panel.pack(fill="x", padx=24, pady=4)
        
        # Status rows list
        self.rows = {}
        self.add_status_row(panel, "python", "Python 3.13 Environment")
        self.add_status_row(panel, "julia", "Julia Programming Language")
        self.add_status_row(panel, "deps", "Python Spatial Packages (pandas, geopandas, etc.)")
        
        # Log Label
        self.log_lbl = tk.Label(
            self.root,
            text="Ready to begin configuration.",
            fg="#9ca3af",
            bg="#020617",
            font=("Segoe UI", 9, "italic")
        )
        self.log_lbl.pack(anchor="w", padx=24, pady=(16, 4))
        
        # ttk styles for buttons and progressbar
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Wizard.Accent.TButton", background="#0ea5e9", foreground="white", font=("Segoe UI", 9, "bold"), borderwidth=0, relief="flat", bordercolor="#0ea5e9", lightcolor="#0ea5e9", darkcolor="#0ea5e9")
        style.map("Wizard.Accent.TButton", background=[("active", "#0284c7"), ("disabled", "#101322")], foreground=[("disabled", "#5c5f78")])
        style.configure("Wizard.Neutral.TButton", background="#1e293b", foreground="white", font=("Segoe UI", 9, "bold"), borderwidth=0, relief="flat", bordercolor="#1e293b", lightcolor="#1e293b", darkcolor="#1e293b")
        style.map("Wizard.Neutral.TButton", background=[("active", "#334155")])
        
        style.configure(
            "Wizard.Horizontal.TProgressbar",
            troughcolor="#070b1c",
            bordercolor="#111525",
            background="#0ea5e9",
            lightcolor="#0ea5e9",
            darkcolor="#0ea5e9",
            thickness=12
        )
        
        # Progressbar
        self.progress = ttk.Progressbar(self.root, orient="horizontal", mode="determinate", style="Wizard.Horizontal.TProgressbar")
        self.progress.pack(fill="x", padx=24, pady=4)
        self.progress["value"] = 0
        
        # Buttons Frame
        btn_frame = tk.Frame(self.root, bg="#020617")
        btn_frame.pack(fill="x", padx=24, pady=(20, 24), side="bottom")
        
        self.btn_action = ttk.Button(btn_frame, text="Install Dependencies", style="Wizard.Accent.TButton", width=22, command=self.start_install)
        self.btn_action.pack(side="left")
        
        btn_exit = ttk.Button(btn_frame, text="Exit", style="Wizard.Neutral.TButton", width=12, command=self.exit_wizard)
        btn_exit.pack(side="right")
        
        self.update_statuses()
        
    def add_status_row(self, parent, key, label_text):
        row_frame = tk.Frame(parent, bg="#070b1c", padx=14, pady=8)
        row_frame.pack(fill="x")
        
        bullet = tk.Label(row_frame, text="●", fg="#0ea5e9", bg="#070b1c", font=("Segoe UI", 11))
        bullet.pack(side="left", padx=(0, 10))
        
        lbl = tk.Label(row_frame, text=label_text, fg="#f3f4f6", bg="#070b1c", font=("Segoe UI", 9, "bold"))
        lbl.pack(side="left")
        
        val_lbl = tk.Label(row_frame, text="Checking...", fg="#f59e0b", bg="#070b1c", font=("Segoe UI", 9, "bold"))
        val_lbl.pack(side="right")
        
        self.rows[key] = {"bullet": bullet, "label": lbl, "value": val_lbl}
        
    def update_statuses(self):
        # Python Status
        py_found = self.check_python()
        if py_found:
            self.set_row_state("python", "Installed", "#10b981", "✓", "#10b981")
        else:
            self.set_row_state("python", "Missing", "#ef4444", "✗", "#ef4444")
            
        # Julia Status
        julia_found = check_julia_installed()
        if julia_found:
            self.set_row_state("julia", "Installed", "#10b981", "✓", "#10b981")
        else:
            self.set_row_state("julia", "Missing", "#ef4444", "✗", "#ef4444")
            
        # Dependencies Status
        if py_found:
            deps_found = check_python_dependencies(self.requirements_txt)
            if deps_found:
                self.set_row_state("deps", "Installed", "#10b981", "✓", "#10b981")
            else:
                self.set_row_state("deps", "Missing", "#ef4444", "✗", "#ef4444")
        else:
            deps_found = False
            self.set_row_state("deps", "Pending Python", "#9ca3af", "●", "#9ca3af")
            
        # If all ready, change button to Launch
        if py_found and julia_found and deps_found:
            self.btn_action.configure(text="Launch Solver")
            self.btn_action.configure(command=self.launch_app)
            self.success = True
            
    def set_row_state(self, key, text, color, symbol, symbol_color):
        def update():
            self.rows[key]["value"].configure(text=text, fg=color)
            self.rows[key]["bullet"].configure(text=symbol, fg=symbol_color)
        self.root.after(0, update)
        
    def check_python(self):
        py_cmd = get_python_cmd(force_refresh=True)
        try:
            subprocess.check_call(
                [py_cmd, "--version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            return True
        except Exception:
            return False

    def log(self, text, is_error=False):
        color = "#ef4444" if is_error else "#9ca3af"
        def update():
            self.log_lbl.configure(text=text, fg=color)
        self.root.after(0, update)

    def update_progress(self, val):
        def update():
            self.progress["value"] = val
        self.root.after(0, update)

    def start_install(self):
        self.btn_action.state(["disabled"])
        self.log("Starting installation wizard...")
        threading.Thread(target=self.install_thread, daemon=True).start()

    def install_thread(self):
        try:
            # Step 1: Python
            self.update_progress(5)
            py_found = self.check_python()
            if not py_found:
                self.set_row_state("python", "Installing...", "#f59e0b", "⏳", "#f59e0b")
                if sys.platform == "win32":
                    self.log("Installing Python 3.13 via winget (requires Windows administrator approval)...")
                    subprocess.check_call(
                        ["winget", "install", "--id", "Python.Python.3.13", "--silent",
                         "--accept-source-agreements", "--accept-package-agreements",
                         "--override", "/quiet InstallAllUsers=1 PrependPath=1"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                elif sys.platform == "darwin":
                    brew_path = shutil.which("brew") or ("/opt/homebrew/bin/brew" if os.path.exists("/opt/homebrew/bin/brew") else None) or ("/usr/local/bin/brew" if os.path.exists("/usr/local/bin/brew") else None)
                    if brew_path:
                        self.log("Installing Python 3 via Homebrew...")
                        subprocess.check_call([brew_path, "install", "python"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        webbrowser.open("https://www.python.org/downloads/macos/")
                        raise Exception("Python is missing. Please install Python 3 from https://python.org or run 'brew install python', then click Retry Setup.")
                else: # linux
                    raise Exception("Python is missing. Please install python3, python3-pip, and python3-tk via your package manager (e.g. sudo apt install python3 python3-pip python3-tk), then click Retry Setup.")

                py_found = self.check_python()
                if not py_found:
                    raise Exception("Python installation could not be completed or verified.")
                self.set_row_state("python", "Installed", "#10b981", "✓", "#10b981")
            else:
                self.set_row_state("python", "Installed", "#10b981", "✓", "#10b981")
                
            self.update_progress(35)
            
            # Step 2: Julia
            julia_found = check_julia_installed()
            if not julia_found:
                self.set_row_state("julia", "Installing...", "#f59e0b", "⏳", "#f59e0b")
                if sys.platform == "win32":
                    self.log("Installing Julia Lang via winget (requires Windows administrator approval)...")
                    subprocess.check_call(
                        ["winget", "install", "--id", "Julialang.Julia", "--silent", "--accept-source-agreements", "--accept-package-agreements"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                elif sys.platform == "darwin":
                    installed = False
                    brew_path = shutil.which("brew") or ("/opt/homebrew/bin/brew" if os.path.exists("/opt/homebrew/bin/brew") else None) or ("/usr/local/bin/brew" if os.path.exists("/usr/local/bin/brew") else None)
                    if brew_path:
                        self.log("Installing Julia Lang via Homebrew...")
                        try:
                            subprocess.check_call([brew_path, "install", "--cask", "julia"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            installed = True
                        except Exception:
                            try:
                                subprocess.check_call([brew_path, "install", "julia"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                                installed = True
                            except Exception:
                                pass
                    if not installed:
                        try:
                            self.log("Installing Julia Lang via juliaup...")
                            subprocess.check_call(["/bin/sh", "-c", "curl -fsSL https://install.julialang.org | sh -s -- -y"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            installed = True
                        except Exception:
                            pass
                    if not installed and not check_julia_installed():
                        webbrowser.open("https://julialang.org/downloads/")
                        raise Exception("Julia installation could not be completed automatically. Please install Julia from https://julialang.org or via Homebrew ('brew install --cask julia'), then click Retry Setup.")
                else: # linux
                    installed = False
                    try:
                        self.log("Installing Julia Lang via juliaup...")
                        subprocess.check_call(["/bin/sh", "-c", "curl -fsSL https://install.julialang.org | sh -s -- -y"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        installed = True
                    except Exception:
                        try:
                            # Fallback if curl is not installed but wget is available
                            subprocess.check_call(["/bin/sh", "-c", "wget -qO- https://install.julialang.org | sh -s -- -y"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            installed = True
                        except Exception:
                            pass
                    if not installed and not check_julia_installed():
                        webbrowser.open("https://julialang.org/downloads/")
                        raise Exception("Julia installation could not be completed automatically. Please install Julia from https://julialang.org or your package manager (e.g. 'snap install julia --classic' or 'sudo apt install julia'), then click Retry Setup.")

                julia_found = check_julia_installed()
                if not julia_found:
                    raise Exception("Julia installation could not be completed or verified.")
                self.set_row_state("julia", "Installed", "#10b981", "✓", "#10b981")
            else:
                self.set_row_state("julia", "Installed", "#10b981", "✓", "#10b981")
                
            self.update_progress(70)
            
            # Step 3: Python Packages
            self.set_row_state("deps", "Installing...", "#f59e0b", "⏳", "#f59e0b")
            self.log("Installing required Python packages (pandas, geopandas, shapely, pyarrow)...")
            
            py_cmd = get_python_cmd()
            pip_installed = False
            if os.path.exists(self.requirements_txt):
                try:
                    subprocess.check_call(
                        [py_cmd, "-m", "pip", "install", "-r", self.requirements_txt],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    pip_installed = True
                except Exception:
                    try:
                        subprocess.check_call(
                            [py_cmd, "-m", "pip", "install", "--break-system-packages", "-r", self.requirements_txt],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL
                        )
                        pip_installed = True
                    except Exception:
                        pass
            if not pip_installed:
                try:
                    subprocess.check_call(
                        [py_cmd, "-m", "pip", "install", "pandas", "geopandas", "shapely", "pyarrow"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                except Exception:
                    subprocess.check_call(
                        [py_cmd, "-m", "pip", "install", "--break-system-packages", "pandas", "geopandas", "shapely", "pyarrow"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                
            deps_found = check_python_dependencies(self.requirements_txt)
            if not deps_found:
                raise Exception("Python package dependencies could not be verified.")
                
            self.set_row_state("deps", "Installed", "#10b981", "✓", "#10b981")
            self.update_progress(100)
            
            self.log("All dependencies successfully installed!")
            self.success = True
            self.root.after(0, self.finish_setup)
            
        except Exception as e:
            self.log(f"Error: {e}", is_error=True)
            self.root.after(0, self.enable_retry)

    def finish_setup(self):
        self.btn_action.configure(text="Launch Solver", style="Wizard.Accent.TButton")
        self.btn_action.configure(command=self.launch_app)
        self.btn_action.state(["!disabled"])

    def enable_retry(self):
        self.btn_action.configure(text="Retry Setup")
        self.btn_action.state(["!disabled"])

    def launch_app(self):
        self.root.destroy()

    def exit_wizard(self):
        self.root.destroy()
        sys.exit(0)

    def run(self):
        self.root.mainloop()
        return self.success

def main():
    # Hide temporary root window for checking dependencies
    temp_root = tk.Tk()
    temp_root.withdraw()
    
    script_dir = os.path.dirname(os.path.realpath(sys.argv[0]))
    requirements_txt = os.path.join(script_dir, "requirements.txt")
    
    # Run initial checks
    python_found = True
    py_cmd = get_python_cmd()
    try:
        subprocess.check_call(
            [py_cmd, "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        python_found = False
        
    julia_found = check_julia_installed()
    
    if python_found:
        deps_found = check_python_dependencies(requirements_txt)
    else:
        deps_found = False
        
    # If anything is missing, open the DependencyWizard
    if not (python_found and julia_found and deps_found):
        temp_root.destroy() # Destroy temporary root
        wizard = DependencyWizard(script_dir)
        success = wizard.run()
        if not success:
            return # User closed the wizard or it failed
    else:
        temp_root.destroy()

    # Now launch main controller panel
    app = create_gui(script_dir)
    app.mainloop()

if __name__ == "__main__":
    main()
