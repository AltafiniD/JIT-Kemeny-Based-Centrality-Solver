#!/usr/bin/env python3
"""
gui_server.py — Local Web GUI Server for the Standalone Kemeny Solver.
Handles HTTP endpoints, SSE log streaming, and calls the core pipeline function.
"""

import os
import sys

# Enable Windows DPI awareness to eliminate native file dialog blurriness on high-DPI displays
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2) # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import json
import email
import time
import secrets
import threading
import webbrowser
from urllib.parse import urlparse, unquote, parse_qs
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

# Cryptographically random session token to isolate the local visualizer and block unauthorized requests
SESSION_TOKEN = os.environ.get("KBC_SESSION_TOKEN") or secrets.token_hex(32)

class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

def get_server_base_dir():
    """Return the directory that contains the solver's data files (datasets/, outputs/, etc.).
    Works correctly whether run as a plain .py script or a frozen PyInstaller executable."""
    # When frozen by PyInstaller, sys.argv[0] is the .exe path; __file__ points to _MEIPASS temp dir
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.realpath(sys.argv[0]))
    return os.path.dirname(os.path.realpath(__file__))


# Import spatial libraries safely for type-checks if needed
try:
    import pandas as pd
    import geopandas as gpd
except ImportError:
    pass

# Global variables for background GUI task coordination
gui_state = {
    "status": "idle",       # idle, running, done, error
    "progress": 0.0,
    "progressLabel": "Idle",
    "progressSubLabel": "Waiting for run...",
    "logLines": [],         # List of dicts
    "active_thread": None,
    "should_cancel": False,
    "last_run_output_path": "",
    "files_queue": [],      # List of file paths to process in batch
    "current_file_idx": 0,  # Index of active file in files_queue
    "files_status": {}      # filename -> status ("queued", "processing", "done", "failed")
}

# Thread safety lock for gui_state
state_lock = threading.Lock()
pipeline_runner_fn = None  # Populated at runtime

def add_gui_log(text, level="INFO", phase=None, is_new_phase=False, is_tick=False):
    timestamp = time.strftime("%H:%M:%S")
    with state_lock:
        line = {
            "ts": timestamp,
            "level": level,
            "text": text,
            "isNewPhase": is_new_phase,
            "phase": phase or gui_state["progressLabel"],
            "isTick": is_tick
        }
        gui_state["logLines"].append(line)

def update_gui_progress(pct, label=None, sub_label=None):
    with state_lock:
        if gui_state["files_queue"]:
            total_files = len(gui_state["files_queue"])
            curr_idx = gui_state["current_file_idx"]
            # Map single file pct (0-100) to batch slot
            overall_pct = (curr_idx + (float(pct) / 100.0)) / total_files * 100.0
            gui_state["progress"] = min(100.0, max(0.0, overall_pct))
        else:
            gui_state["progress"] = float(pct)
            
        if label:
            gui_state["progressLabel"] = label
        if sub_label:
            # Prefix the sublabel with the filename if in batch mode
            if gui_state["files_queue"]:
                filename = os.path.basename(gui_state["files_queue"][gui_state["current_file_idx"]])
                gui_state["progressSubLabel"] = f"[{filename}] {sub_label}"
            else:
                gui_state["progressSubLabel"] = sub_label

class KemenyGUIHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass # Suppress standard HTTP logger noise in the console

    def send_security_headers(self):
        port = self.server.server_address[1]
        self.send_header("Access-Control-Allow-Origin", f"http://127.0.0.1:{port}")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-KBC-Auth")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://fonts.gstatic.com; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; frame-ancestors 'none';")

    def do_OPTIONS(self):
        port = self.server.server_address[1]
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", f"http://127.0.0.1:{port}")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-KBC-Auth")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def validate_request(self):
        port = self.server.server_address[1]

        # 1. Host header validation (prevent DNS rebinding attacks)
        host = self.headers.get("Host", "")
        allowed_hosts = [f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"]
        if host and host not in allowed_hosts:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"error": "Bad Request: Invalid Host header"}).encode("utf-8"))
            return False

        # 2. Origin header validation if present (prevent cross-site requests)
        origin = self.headers.get("Origin", "")
        if origin:
            allowed_origins = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
            if origin not in allowed_origins:
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_security_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Forbidden: Cross-origin access blocked"}).encode("utf-8"))
                return False

        # 3. Cryptographic Token validation (prevent unauthorized requests)
        parsed = urlparse(self.path)
        req_token = self.headers.get("X-KBC-Auth", "")
        if not req_token:
            query_params = parse_qs(parsed.query)
            req_token = query_params.get("token", [""])[0]

        if not req_token or not secrets.compare_digest(req_token, SESSION_TOKEN):
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"error": "Unauthorized: Invalid or missing session token"}).encode("utf-8"))
            return False

        return True
        
    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        
        # 1. Server-Sent Events (SSE) Live log stream
        if path == "/stream_logs":
            if not self.validate_request():
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_security_headers()
            self.end_headers()
            
            last_idx = 0
            last_progress = -1.0
            last_sub_label = ""
            last_label = ""
            last_heartbeat_time = time.time()
            
            while True:
                time.sleep(0.1)
                with state_lock:
                    lines = list(gui_state["logLines"])
                    current_status = gui_state["status"]
                    current_progress = gui_state["progress"]
                    label = gui_state["progressLabel"]
                    sub_label = gui_state["progressSubLabel"]
                    out_path = gui_state["last_run_output_path"]
                
                sent_something = False
                # Check if we should send a progress/status update
                state_changed = (
                    current_progress != last_progress or
                    sub_label != last_sub_label or
                    label != last_label
                )
                
                # Check for new logs to flush
                if len(lines) > last_idx:
                    for i in range(last_idx, len(lines)):
                        data = {
                            "type": "log",
                            "line": lines[i],
                            "status": current_status,
                            "progress": current_progress,
                            "progressLabel": label,
                            "progressSubLabel": sub_label,
                            "output_path": out_path
                        }
                        try:
                            self.wfile.write(f"data: {json.dumps(data)}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except Exception as e:
                            print(f"[DEBUG] SSE write failed: {e}", file=sys.stderr)
                            break
                    last_idx = len(lines)
                    last_progress = current_progress
                    last_sub_label = sub_label
                    last_label = label
                    sent_something = True
                elif state_changed:
                    # Send an update event even if no new log line
                    data = {
                        "type": "status",
                        "status": current_status,
                        "progress": current_progress,
                        "progressLabel": label,
                        "progressSubLabel": sub_label,
                        "output_path": out_path
                    }
                    try:
                        self.wfile.write(f"data: {json.dumps(data)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    except Exception as e:
                        print(f"[DEBUG] SSE status write failed: {e}", file=sys.stderr)
                        break
                    last_progress = current_progress
                    last_sub_label = sub_label
                    last_label = label
                    sent_something = True
                
                # Exit the stream connection if the run is completed or errored
                if current_status in ("done", "error"):
                    break
                
                # Heartbeat keep-alive every 15 seconds to prevent browser/router timeout
                now = time.time()
                if sent_something:
                    last_heartbeat_time = now
                elif now - last_heartbeat_time >= 15.0:
                    try:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                    except Exception as e:
                        print(f"[DEBUG] SSE heartbeat failed: {e}", file=sys.stderr)
                        return
                    last_heartbeat_time = now
                    
        # 2. Serve Premium Embedded Web App from separate index.html
        elif path in ("/", "/index.html"):
            host = self.headers.get("Host", "")
            port = self.server.server_address[1]
            allowed_hosts = [f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"]
            if host and host not in allowed_hosts:
                self.send_response(400)
                self.end_headers()
                return

            html_path = os.path.join(get_server_base_dir(), "index.html")
            try:
                with open(html_path, "r", encoding="utf-8") as f:
                    html_text = f.read()

                # Inject session token into HTML head so local visualizer can authenticate
                token_script = f'<script>window.__KBC_AUTH_TOKEN__ = "{SESSION_TOKEN}";</script>\n</head>'
                if "</head>" in html_text:
                    html_text = html_text.replace("</head>", token_script, 1)

                content = html_text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.send_security_headers()
                self.end_headers()
                self.wfile.write(content)
            except Exception as e:
                print(f"[ERROR] Failed to serve index.html: {e}", file=sys.stderr)
                err_msg = f"<html><body><h1>Error reading index.html</h1><p>{e}</p></body></html>"
                err_content = err_msg.encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(err_content)))
                self.send_security_headers()
                self.end_headers()
                self.wfile.write(err_content)
                
        # 2b. Serve JavaScript modules and CSS stylesheets from /src/ directory securely
        elif path.startswith("/src/") and (path.endswith(".js") or path.endswith(".css")):
            base_dir = get_server_base_dir()
            real_base = os.path.realpath(base_dir)
            clean_path = path.lstrip("/")
            file_path = os.path.join(base_dir, clean_path)
            
            # Fallback to search inside src/ui/ directly if path is flat (e.g. /src/state.js)
            if not os.path.exists(file_path):
                requested_file = os.path.basename(path)
                file_path = os.path.join(base_dir, "src", "ui", requested_file)
            
            real_file = os.path.realpath(file_path)
            # Enforce path containment inside workspace (prevents path traversal)
            if not real_file.startswith(real_base):
                self.send_response(403)
                self.send_security_headers()
                self.end_headers()
                return

            if os.path.exists(real_file):
                try:
                    with open(real_file, "r", encoding="utf-8") as f:
                        content = f.read().encode("utf-8")
                    self.send_response(200)
                    mime = "application/javascript; charset=utf-8" if path.endswith(".js") else "text/css; charset=utf-8"
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(content)))
                    self.send_security_headers()
                    self.end_headers()
                    self.wfile.write(content)
                except Exception as e:
                    print(f"[ERROR] Failed to serve static file {real_file}: {e}", file=sys.stderr)
                    self.send_response(500)
                    self.send_security_headers()
                    self.end_headers()
            else:
                self.send_response(404)
                self.send_security_headers()
                self.end_headers()
                
        # 3. Serve the Julia logo SVG asset dynamically from the solver root
        elif path == "/Julia Programming Language.svg":
            svg_path = os.path.join(get_server_base_dir(), "Julia Programming Language.svg")
            if os.path.exists(svg_path):
                try:
                    with open(svg_path, "r", encoding="utf-8") as f:
                        content = f.read().encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                    self.send_header("Content-Length", str(len(content)))
                    self.send_security_headers()
                    self.end_headers()
                    self.wfile.write(content)
                except Exception as e:
                    print(f"[ERROR] Failed to serve SVG logo: {e}", file=sys.stderr)
                    self.send_response(500)
                    self.send_security_headers()
                    self.end_headers()
            else:
                self.send_response(404)
                self.send_security_headers()
                self.end_headers()
 
        # 4. Serve the Julia logo PNG as a fallback asset
        elif path == "/Julia Programming Language.png":
            png_path = os.path.join(get_server_base_dir(), "Julia Programming Language.png")
            if os.path.exists(png_path):
                try:
                    with open(png_path, "rb") as f:
                        content = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(content)))
                    self.send_security_headers()
                    self.end_headers()
                    self.wfile.write(content)
                except Exception as e:
                    print(f"[ERROR] Failed to serve PNG logo: {e}", file=sys.stderr)
                    self.send_response(500)
                    self.send_security_headers()
                    self.end_headers()
            else:
                self.send_response(404)
                self.send_security_headers()
                self.end_headers()
            
        # 5. Open outputs folder in file explorer (Protected action)
        elif path == "/open_outputs":
            if not self.validate_request():
                return

            outputs_dir = os.path.join(get_server_base_dir(), "outputs")
            os.makedirs(outputs_dir, exist_ok=True)
            status = "success"
            error = None
            try:
                if sys.platform == "win32":
                    os.startfile(outputs_dir)
                elif sys.platform == "darwin":
                    import subprocess
                    subprocess.Popen(["open", outputs_dir])
                else: # linux or other Unix
                    import subprocess
                    subprocess.Popen(["xdg-open", outputs_dir])
            except Exception as e:
                status = "failed"
                error = str(e)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": status, "error": error}).encode("utf-8"))

        # 5b. Open datasets folder in file explorer (Protected action)
        elif path == "/open_datasets":
            if not self.validate_request():
                return

            datasets_dir = os.path.join(get_server_base_dir(), "datasets")
            os.makedirs(datasets_dir, exist_ok=True)
            status = "success"
            error = None
            try:
                if sys.platform == "win32":
                    os.startfile(datasets_dir)
                elif sys.platform == "darwin":
                    import subprocess
                    subprocess.Popen(["open", datasets_dir])
                else: # linux or other Unix
                    import subprocess
                    subprocess.Popen(["xdg-open", datasets_dir])
            except Exception as e:
                status = "failed"
                error = str(e)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": status, "error": error}).encode("utf-8"))

        # 6. Open native Tkinter file picker landing in the datasets/ folder (Protected action)
        elif path == "/select_files":
            if not self.validate_request():
                return

            files_data = []
            success = True
            error = None
            try:
                import tkinter as tk
                from tkinter import filedialog

                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)

                datasets_dir = os.path.join(get_server_base_dir(), "datasets")
                os.makedirs(datasets_dir, exist_ok=True)

                # Normalize path and use forward slashes for Tkinter compatibility
                init_dir = os.path.normpath(datasets_dir).replace('\\', '/')

                file_paths = filedialog.askopenfilenames(
                    initialdir=init_dir,
                    title="Select Spatial Network Files",
                    filetypes=[("Spatial Files", "*.gpkg *.geojson *.geoparquet *.parquet *.csv"), ("All Files", "*.*")]
                )
                root.destroy()

                for p in file_paths:
                    if os.path.exists(p):
                        files_data.append({
                            "name": os.path.basename(p),
                            "path": os.path.abspath(p),
                            "size": os.path.getsize(p)
                        })
            except Exception as e:
                print(f"[WARN] Local filedialog failed: {e}", file=sys.stderr)
                success = False
                error = str(e)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"files": files_data, "success": success, "error": error}).encode("utf-8"))

        elif path == "/shutdown":
            if not self.validate_request():
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "shutdown"}).encode("utf-8"))
            self.wfile.flush()
            
            def perform_shutdown():
                time.sleep(0.3)
                print("KBC Solver GUI > Received shutdown request. Exiting.")
                os._exit(0)
            threading.Thread(target=perform_shutdown).start()

        else:
            self.send_response(404)
            self.send_security_headers()
            self.end_headers()
 
    def do_POST(self):
        if not self.validate_request():
            return

        parsed = urlparse(self.path)
        if parsed.path == "/run":
            content_type = self.headers.get("Content-Type", "")
            input_files = []
            use_reduction = True
            normalize = True
            ALLOWED_EXTENSIONS = {".csv", ".gpkg", ".geojson", ".geoparquet", ".parquet"}
            
            if "multipart/form-data" in content_type:
                content_length = int(self.headers["Content-Length"])
                body_bytes = self.rfile.read(content_length)
                
                boundary_parts = content_type.split("boundary=")
                if len(boundary_parts) < 2:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.send_security_headers()
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Invalid multipart boundary"}).encode("utf-8"))
                    return
                
                boundary = boundary_parts[1].encode("utf-8")
                parts = body_bytes.split(b"--" + boundary)
                
                params = {}
                uploaded_files = []
                
                for part in parts:
                    part = part.strip(b"\r\n")
                    if not part or part == b"--":
                        continue
                    
                    header_sep = b"\r\n\r\n"
                    idx = part.find(header_sep)
                    if idx == -1:
                        continue
                    
                    headers_bytes = part[:idx]
                    content_bytes = part[idx + len(header_sep):]
                    
                    headers_text = headers_bytes.decode("utf-8", errors="ignore")
                    
                    import re
                    name_match = re.search(r'name="([^"]+)"', headers_text)
                    filename_match = re.search(r'filename="([^"]+)"', headers_text)
                    
                    name = name_match.group(1) if name_match else None
                    filename = filename_match.group(1) if filename_match else None
                    
                    if filename:
                        # Prevent Path Traversal (H1) and clean the name
                        filename = os.path.basename(filename.replace("\\", "/"))
                        _, ext = os.path.splitext(filename.lower())
                        # Validate file extension (M1)
                        if ext not in ALLOWED_EXTENSIONS:
                            self.send_response(400)
                            self.send_header("Content-Type", "application/json")
                            self.send_security_headers()
                            self.end_headers()
                            self.wfile.write(json.dumps({"error": f"File type '{ext}' not allowed. Supported formats: GPKG, GeoJSON, Parquet, CSV."}).encode("utf-8"))
                            return
                        uploaded_files.append((filename, content_bytes))
                    elif name:
                        val = content_bytes.decode("utf-8", errors="ignore").strip()
                        params[name] = val
                
                use_reduction = params.get("use_reduction", "true") == "true"
                normalize = params.get("normalize", "true") == "true"
                try:
                    reg = float(params.get("reg", 1e-5))
                except (ValueError, TypeError):
                    reg = 1e-5
                input_file_path = params.get("input_file_path", "").strip()
                
                datasets_dir = os.path.join(get_server_base_dir(), "datasets")
                os.makedirs(datasets_dir, exist_ok=True)
                
                if uploaded_files:
                    for filename, file_content in uploaded_files:
                        target_input_path = os.path.join(datasets_dir, filename)
                        with open(target_input_path, "wb") as f:
                            f.write(file_content)
                        input_files.append(target_input_path)
                elif input_file_path:
                    # Support multiple files separated by semicolon/comma in path mode
                    paths = [p.strip() for p in input_file_path.replace(",", ";").split(";") if p.strip()]
                    base_dir = get_server_base_dir()
                    real_base = os.path.realpath(base_dir)
                    for p in paths:
                        if os.path.exists(p) and os.path.isfile(p):
                            real_p = os.path.realpath(p)
                            _, ext = os.path.splitext(real_p.lower())
                            if ext in ALLOWED_EXTENSIONS:
                                input_files.append(real_p)
                            else:
                                print(f"[WARN] File blocked (unsupported extension): {p}", file=sys.stderr)
                else:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.send_security_headers()
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "No files uploaded and no paths specified."}).encode("utf-8"))
                    return
            else:
                # Handle JSON request
                content_length = int(self.headers["Content-Length"])
                body = self.rfile.read(content_length).decode("utf-8")
                params = json.loads(body)
                
                input_file_path = params.get("input_file", "").strip()
                use_reduction = params.get("use_reduction", True)
                normalize = params.get("normalize", True)
                try:
                    reg = float(params.get("reg", 1e-5))
                except (ValueError, TypeError):
                    reg = 1e-5
                
                if input_file_path:
                    paths = [p.strip() for p in input_file_path.replace(",", ";").split(";") if p.strip()]
                    base_dir = get_server_base_dir()
                    real_base = os.path.realpath(base_dir)
                    for p in paths:
                        if os.path.exists(p) and os.path.isfile(p):
                            real_p = os.path.realpath(p)
                            _, ext = os.path.splitext(real_p.lower())
                            if ext in ALLOWED_EXTENSIONS:
                                input_files.append(real_p)
                            else:
                                print(f"[WARN] File blocked (unsupported extension): {p}", file=sys.stderr)
 
            # Validate at least one file was found
            if not input_files:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_security_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": "No valid existing files with supported formats (.gpkg, .geojson, .parquet, .csv) found to process."}).encode("utf-8"))
                return
  
            outputs_dir = os.path.join(get_server_base_dir(), "outputs")
            os.makedirs(outputs_dir, exist_ok=True)
            total_files = len(input_files)
            
            # Setup background thread to launch sequential batch execution
            with state_lock:
                gui_state["status"] = "running"
                gui_state["progress"] = 0.0
                gui_state["progressLabel"] = "Ingestion"
                gui_state["progressSubLabel"] = "Initializing batch queue..."
                gui_state["logLines"] = []
                gui_state["should_cancel"] = False
                gui_state["files_queue"] = input_files
                gui_state["current_file_idx"] = 0
                gui_state["files_status"] = {os.path.basename(f): "queued" for f in input_files}
                gui_state["last_run_output_path"] = os.path.join(outputs_dir, os.path.basename(input_files[0]))
                
            def bg_runner():
                global pipeline_runner_fn
                if pipeline_runner_fn is None:
                    add_gui_log("Pipeline execution function not registered!", level="ERROR")
                    return
                
                total_files = len(input_files)
                add_gui_log(f"Starting batch process of {total_files} file(s)...", is_new_phase=True, phase="Ingestion")
                
                failed_count = 0
                completed_count = 0
                
                for idx, input_file in enumerate(input_files):
                    filename = os.path.basename(input_file)
                    
                    with state_lock:
                        if gui_state["should_cancel"]:
                            add_gui_log("Batch execution cancelled by user.", is_new_phase=True, phase="IDLE")
                            break
                        gui_state["current_file_idx"] = idx
                        gui_state["files_status"][filename] = "processing"
                        gui_state["progressLabel"] = "Ingestion"
                        gui_state["progressSubLabel"] = f"[{filename}] Starting..."
                    
                    add_gui_log(f"--- Processing file {idx + 1} of {total_files}: {filename} ---", is_new_phase=True, phase="Ingestion")
                    output_file = os.path.join(outputs_dir, filename)
                    
                    with state_lock:
                        gui_state["last_run_output_path"] = output_file
                    
                    def log_cb(text, level, phase, is_new, is_tick=False):
                        add_gui_log(text, level, phase, is_new, is_tick)
                    
                    try:
                        pipeline_runner_fn(
                            input_file, output_file,
                            use_reduction=use_reduction,
                            reg=reg,
                            normalize=normalize,
                            log_callback=log_cb
                        )
                        with state_lock:
                            gui_state["files_status"][filename] = "done"
                        completed_count += 1
                        add_gui_log(f"Successfully processed {filename}.", is_new_phase=True, phase="Ingestion")
                    except Exception as e:
                        import traceback
                        tb = traceback.format_exc()
                        add_gui_log(f"Failed to process {filename}. Error: {e}", level="ERROR", is_new_phase=True, phase="Ingestion")
                        add_gui_log(tb, level="ERROR", is_tick=True)
                        
                        with state_lock:
                            gui_state["files_status"][filename] = "failed"
                        failed_count += 1
                        continue
                
                with state_lock:
                    if gui_state["should_cancel"]:
                        gui_state["status"] = "idle"
                        gui_state["progress"] = 0.0
                        gui_state["progressLabel"] = "Idle"
                        gui_state["progressSubLabel"] = "Run cancelled."
                    else:
                        gui_state["progress"] = 100.0
                        if failed_count == total_files:
                            gui_state["status"] = "error"
                            gui_state["progressLabel"] = "ERROR"
                            gui_state["progressSubLabel"] = f"All {total_files} file(s) failed."
                        elif failed_count > 0:
                            gui_state["status"] = "done"
                            gui_state["progressLabel"] = "DONE"
                            gui_state["progressSubLabel"] = f"Completed with errors ({completed_count} Succeeded, {failed_count} Failed)"
                        else:
                            gui_state["status"] = "done"
                            gui_state["progressLabel"] = "DONE"
                            gui_state["progressSubLabel"] = f"All {total_files} file(s) processed successfully!"
                
                summary_msg = f"Batch finished: {completed_count} Succeeded, {failed_count} Failed."
                add_gui_log(summary_msg, is_new_phase=True, phase="DONE")
  
            thread = threading.Thread(target=bg_runner)
            thread.start()
            
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "launched", "total_files": total_files}).encode("utf-8"))
  
        elif parsed.path == "/reset":
            with state_lock:
                gui_state["should_cancel"] = True
                gui_state["status"] = "idle"
                gui_state["progress"] = 0.0
                gui_state["progressLabel"] = "Idle"
                gui_state["progressSubLabel"] = "Waiting for run..."
                gui_state["logLines"] = []
                gui_state["files_queue"] = []
                gui_state["current_file_idx"] = 0
                gui_state["files_status"] = {}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "reset"}).encode("utf-8"))
            
        elif parsed.path == "/shutdown":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_security_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "shutdown"}).encode("utf-8"))
            self.wfile.flush()
            
            def perform_shutdown():
                time.sleep(0.3)
                print("KBC Solver GUI > Received shutdown request. Exiting.")
                os._exit(0)
            threading.Thread(target=perform_shutdown).start()
            
        else:
            self.send_response(404)
            self.send_security_headers()
            self.end_headers()
 
def is_process_running(pid):
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return False
            exit_code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
            ctypes.windll.kernel32.CloseHandle(handle)
            return exit_code.value == STILL_ACTIVE
        except Exception:
            return False
    else:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

def clear_orphaned_server(port):
    try:
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{port}/shutdown?token={SESSION_TOKEN}", method="POST")
        req.add_header("X-KBC-Auth", SESSION_TOKEN)
        with urllib.request.urlopen(req, timeout=0.2) as response:
            response.read()
        time.sleep(0.4) # Wait for port release
    except Exception:
        pass

def run_gui_server(port, pipeline_fn):
    global pipeline_runner_fn
    pipeline_runner_fn = pipeline_fn
    
    # Check if a launcher PID environment variable exists to monitor launcher death
    launcher_pid_str = os.environ.get("JIT_LAUNCHER_PID")
    if launcher_pid_str:
        try:
            launcher_pid = int(launcher_pid_str)
            def monitor_launcher():
                while True:
                    time.sleep(2.0)
                    if not is_process_running(launcher_pid):
                        print("KBC Solver GUI > Launcher parent process is dead. Exiting server.")
                        os._exit(0)
            threading.Thread(target=monitor_launcher, daemon=True).start()
        except Exception:
            pass

    # Clear any orphaned server running on the target port
    clear_orphaned_server(port)

    server = None
    bind_port = port
    max_attempts = 100
    
    for attempt in range(max_attempts):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", bind_port), KemenyGUIHandler)
            print(f"KBC Solver GUI > Booting local web server on port {bind_port}...")
            break
        except OSError as e:
            if attempt < max_attempts - 1:
                print(f"KBC Solver GUI > Port {bind_port} is in use. Trying next port...")
                bind_port += 1
            else:
                raise e
    
    # Automatically open local browser page with session token
    url = f"http://127.0.0.1:{bind_port}/?token={SESSION_TOKEN}"
    print(f"KBC Solver GUI > Opening browser page at: {url}")
    
    def open_browser():
        time.sleep(0.5)
        if sys.platform == "win32":
            import subprocess
            # Use safe Windows cmd invocation list to avoid shell=True command injection (H3)
            subprocess.Popen(["cmd", "/c", "start", "", url])
        else:
            webbrowser.open(url)
        
    threading.Thread(target=open_browser).start()
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nKBC Solver GUI > Server stopped. Goodbye!")
        sys.exit(0)
