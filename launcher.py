import os
import sys
import time
import subprocess
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox

# Global variables for process management
server_process = None
server_port = 8000
running = True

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

def check_julia_installed():
    try:
        subprocess.check_call(
            ["julia", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def install_julia_via_winget():
    try:
        # Prompt user first
        confirm = messagebox.askyesno(
            "Julia Installer",
            "Julia was not found on your system's PATH.\n\n"
            "Julia is required to execute the Kemeny Solver calculations.\n"
            "Would you like the launcher to install it automatically via winget?"
        )
        if not confirm:
            return False

        messagebox.showinfo(
            "Installing Julia",
            "Julia installation has started in the background.\n\n"
            "Please allow 1-2 minutes for it to complete. A UAC authorization prompt may appear."
        )

        # Run winget installer
        subprocess.check_call(
            ["winget", "install", "--id", "Julialang.Julia", "--silent", "--accept-source-agreements", "--accept-package-agreements"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return True
    except Exception as e:
        messagebox.showerror(
            "Julia Installation Failed",
            f"Failed to install Julia automatically:\n{e}\n\n"
            "Please install Julia manually from https://julialang.org/downloads/"
        )
        return False

def check_python_dependencies(requirements_path):
    try:
        subprocess.check_call(
            ["python", "-c", "import geopandas, pandas, shapely, pyarrow"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def install_dependencies(requirements_path):
    try:
        subprocess.check_call(
            ["python", "-m", "pip", "install", "-r", requirements_path],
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
    root.geometry("520x360")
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
    card_bg = "#0d1020"  # Extremely dark semi-transparent card look
    border_color = "#1f293d"
    accent = "#0ea5e9"   # Sky blue accent
    text_color = "#f3f4f6"
    muted = "#9ca3af"
    done_color = "#10b981"
    
    root.configure(bg=bg_color)
    
    # Styles config
    style.configure("TFrame", background=bg_color)
    
    style.configure("Title.TLabel", background=bg_color, foreground=text_color, font=("Segoe UI", 16, "bold"))
    style.configure("Sub.TLabel", background=bg_color, foreground=accent, font=("Segoe UI", 9, "bold"))
    style.configure("StatusLabel.TLabel", background=card_bg, foreground=muted, font=("Segoe UI", 9, "bold"))
    style.configure("StatusVal.TLabel", background=card_bg, foreground="#f59e0b", font=("Segoe UI", 11, "bold"))
    style.configure("Info.TLabel", background=card_bg, foreground=text_color, font=("Segoe UI", 9))
    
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

    # Layout elements
    header_frame = ttk.Frame(root, padding=18)
    header_frame.pack(fill="x")
    
    # Left container for title/subtitle
    left_header = ttk.Frame(header_frame)
    left_header.pack(side="left", fill="both", expand=True)
    
    title_label = ttk.Label(left_header, text="JIT KBC SOLVER", style="Title.TLabel")
    title_label.pack(anchor="w")
    
    sub_label = ttk.Label(left_header, text="Julia Engine | Kemeny-based Centrality Solver", style="Sub.TLabel")
    sub_label.pack(anchor="w", pady=2)
    
    # Clickable Julia logo on the right.
    logo_path = resource_path("Julia_Programming_Language.png")
    if not os.path.exists(logo_path):
        logo_path = resource_path("Julia Programming Language.png")
    try:
        logo_photo = tk.PhotoImage(file=logo_path)
        if logo_photo.width() >= 300:
            logo_photo = logo_photo.subsample(3, 3)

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
        logo_canvas = tk.Canvas(header_frame, width=80, height=52, bg=bg_color, highlightthickness=0, cursor="hand2")
        logo_canvas.pack(side="right", padx=8, pady=4)

        # Fallback vector dots if the PNG asset is unavailable.
        r = 7  # radius
        logo_canvas.create_oval(40-r, 14-r, 40+r, 14+r, fill="#389826", outline="")
        logo_canvas.create_oval(25-r, 27-r, 25+r, 27+r, fill="#4063D8", outline="")
        logo_canvas.create_oval(55-r, 27-r, 55+r, 27+r, fill="#9558B2", outline="")
        logo_canvas.create_oval(40-r, 40-r, 40+r, 40+r, fill="#CB3C33", outline="")
        logo_canvas.bind("<Button-1>", lambda e: webbrowser.open("https://julialang.org/"))
    
    # Card panel
    card = tk.Frame(root, bg=card_bg, highlightbackground=border_color, highlightcolor=border_color, highlightthickness=1, bd=0)
    card.pack(fill="both", expand=True, padx=18, pady=10)
    
    card_inner = tk.Frame(card, bg=card_bg, bd=0)
    card_inner.pack(fill="both", expand=True, padx=20, pady=20)
    
    status_lbl = ttk.Label(card_inner, text="SERVER STATUS:", style="StatusLabel.TLabel")
    status_lbl.pack(anchor="w")
    
    status_val = ttk.Label(card_inner, text="Ready to launch solver", style="StatusVal.TLabel")
    status_val.pack(anchor="w", pady=4)
    
    info_text = (
        "• Ingests Spatial formats (.gpkg, .geojson, .geoparquet, .csv)\n"
        "• Performs dynamic coordinate & length calculations\n"
        "• High-performance degree-2 vertex contraction (Julia Engine)\n"
        "• Premium interactive web dashboard interface"
    )
    info_lbl = ttk.Label(card_inner, text=info_text, justify="left", style="Info.TLabel")
    info_lbl.pack(anchor="w", pady=15)
    
    # Flat controls container
    controls_frame = tk.Frame(card_inner, bg=card_bg, bd=0)
    controls_frame.pack(fill="x", side="bottom")
    
    btn_launch = ttk.Button(controls_frame, text="Start Server", style="Accent.TButton")
    btn_launch.pack(side="left", padx=5, expand=True, fill="x")
    
    btn_browser = ttk.Button(controls_frame, text="Open Dashboard", style="Accent.TButton", state="disabled")
    btn_browser.pack(side="left", padx=5, expand=True, fill="x")
    
    btn_stop = ttk.Button(controls_frame, text="Exit", style="Danger.TButton")
    btn_stop.pack(side="right", padx=5, expand=True, fill="x")
    
    # State management functions
    def set_state_idle():
        global server_process
        server_process = None
        status_val.configure(text="Ready to launch solver", foreground="#f59e0b")
        btn_launch.configure(text="Start Server", state="normal")
        btn_browser.state(["disabled"])
        btn_stop.configure(text="Exit")

    def set_state_starting(phase_text="Starting local server..."):
        status_val.configure(text=phase_text, foreground="#f59e0b")
        btn_launch.configure(text="Starting...", state="disabled")
        btn_browser.state(["disabled"])
        btn_stop.configure(text="Cancel")

    def set_state_running(port):
        status_val.configure(text=f"Running on http://127.0.0.1:{port}", foreground=done_color)
        btn_launch.configure(text="Server Running", state="disabled")
        btn_browser.state(["!disabled"])
        btn_stop.configure(text="Stop Server")
        
    def open_browser():
        webbrowser.open(f"http://127.0.0.1:{server_port}")
        
    btn_browser.configure(command=open_browser)
    
    def start_server_action():
        global server_process, running
        set_state_starting("Configuring dependencies...")
        
        solver_py = os.path.join(script_dir, "kemeny_solver.py")
        creation_flags = 0x08000000 if sys.platform == "win32" else 0
        
        def run_setup_and_start():
            # 1. Automatically instantiate Julia project package environment if missing
            root.after(0, lambda: status_val.configure(text="Instantiating Julia modules..."))
            try:
                subprocess.check_call(
                    ["julia", "--project=" + script_dir, "-e", "using Pkg; Pkg.instantiate()"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creation_flags
                )
            except Exception:
                pass
                
            # 2. Boot the actual Python Server
            root.after(0, lambda: status_val.configure(text="Starting local server..."))
            try:
                server_process = subprocess.Popen(
                    ["python", "-u", solver_py, "--gui"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    creationflags=creation_flags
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
    
    def stop_or_exit():
        global running
        if server_process:
            try:
                server_process.terminate()
            except Exception:
                pass
            set_state_idle()
        else:
            running = False
            root.destroy()
            
    btn_stop.configure(command=stop_or_exit)
    
    # Handle window close (X button) cleanly
    def on_close():
        global running
        running = False
        if server_process:
            try:
                server_process.terminate()
            except Exception:
                pass
        root.destroy()
        
    root.protocol("WM_DELETE_WINDOW", on_close)
    return root

def main():
    # Hide temporary root window for checking dependencies
    temp_root = tk.Tk()
    temp_root.withdraw()
    
    # Check if python is on PATH
    try:
        subprocess.check_call(
            ["python", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except FileNotFoundError:
        messagebox.showerror(
            "Python Not Found",
            "Error: Python is not found on your system's PATH!\n\n"
            "Please install Python 3.10+ and make sure 'Add Python to PATH' is checked during installation."
        )
        return

    script_dir = os.path.dirname(os.path.realpath(sys.argv[0]))
    solver_py = os.path.join(script_dir, "kemeny_solver.py")
    requirements_txt = os.path.join(script_dir, "requirements.txt")

    if not os.path.exists(solver_py):
        messagebox.showerror(
            "Launcher Error",
            f"Could not find 'kemeny_solver.py' in the directory:\n{script_dir}"
        )
        return

    # Check and install Julia
    if not check_julia_installed():
        success = install_julia_via_winget()
        if success:
            messagebox.showinfo(
                "Restart Required",
                "Julia installation was successfully initiated in the background.\n\n"
                "Please close and restart this launcher so it can inherit the updated Windows system PATH."
            )
            return
        else:
            messagebox.showwarning(
                "Julia Missing",
                "Julia is required to execute the calculations. The launcher will now exit."
            )
            return

    # Check and install Python dependencies
    if not check_python_dependencies(requirements_txt):
        if os.path.exists(requirements_txt):
            install_dependencies(requirements_txt)
        else:
            try:
                subprocess.check_call(
                    ["python", "-m", "pip", "install", "pandas", "geopandas", "shapely", "pyarrow"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
            except Exception:
                pass
        
        if not check_python_dependencies(requirements_txt):
            messagebox.showerror(
                "Dependency Error",
                "Some required Python packages (geopandas, pandas, shapely, pyarrow) are missing and could not be installed automatically.\n\n"
                "Please run: pip install pandas geopandas shapely pyarrow"
            )
            return

    # Destroy the temporary dependency window
    temp_root.destroy()
    
    # Launch main controller panel
    app = create_gui(script_dir)
    app.mainloop()

if __name__ == "__main__":
    main()
