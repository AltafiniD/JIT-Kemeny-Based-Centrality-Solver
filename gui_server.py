#!/usr/bin/env python3
"""
gui_server.py — Local Web GUI Server for the Standalone Kemeny Solver.
Handles HTTP endpoints, SSE log streaming, and calls the core pipeline function.
"""

import os
import sys
import json
import email
import time
import threading
import webbrowser
from urllib.parse import urlparse, unquote
from http.server import HTTPServer, BaseHTTPRequestHandler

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
    "logLines": [],         # List of dicts: {"ts": "...", "level": "...", "text": "...", "isNewPhase": bool, "isTick": bool}
    "active_thread": None,
    "should_cancel": False,
    "last_run_output_path": ""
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
        gui_state["progress"] = float(pct)
        if label:
            gui_state["progressLabel"] = label
        if sub_label:
            gui_state["progressSubLabel"] = sub_label

class KemenyGUIHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass # Suppress standard HTTP logger noise in the console
        
    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        
        # 1. Server-Sent Events (SSE) Live log stream
        if path == "/stream_logs":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            
            last_idx = 0
            while True:
                time.sleep(0.1)
                with state_lock:
                    lines = list(gui_state["logLines"])
                    current_status = gui_state["status"]
                    current_progress = gui_state["progress"]
                    label = gui_state["progressLabel"]
                    sub_label = gui_state["progressSubLabel"]
                    out_path = gui_state["last_run_output_path"]
                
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
                        self.wfile.write(f"data: {json.dumps(data)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    last_idx = len(lines)
                
                # Periodically write progress heartbeat when running
                if current_status in ("done", "error"):
                    data = {
                        "type": "status",
                        "status": current_status,
                        "progress": current_progress,
                        "progressLabel": label,
                        "progressSubLabel": sub_label,
                        "output_path": out_path
                    }
                    self.wfile.write(f"data: {json.dumps(data)}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    break
                    
        # 2. Serve Premium Embedded Web App from separate index.html
        elif path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            html_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "index.html")
            try:
                with open(html_path, "r", encoding="utf-8") as f:
                    self.wfile.write(f.read().encode("utf-8"))
            except Exception as e:
                err_msg = f"<html><body><h1>Error reading index.html</h1><p>{e}</p></body></html>"
                self.wfile.write(err_msg.encode("utf-8"))
                
        # 3. Serve the Julia logo SVG asset dynamically from the solver root
        elif path == "/Julia Programming Language.svg":
            svg_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "Julia Programming Language.svg")
            if os.path.exists(svg_path):
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                self.end_headers()
                try:
                    with open(svg_path, "r", encoding="utf-8") as f:
                        self.wfile.write(f.read().encode("utf-8"))
                except Exception:
                    pass
            else:
                self.send_response(404)
                self.end_headers()

        # 4. Serve the Julia logo PNG as a fallback asset
        elif path == "/Julia Programming Language.png":
            png_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "Julia Programming Language.png")
            if os.path.exists(png_path):
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                try:
                    with open(png_path, "rb") as f:
                        self.wfile.write(f.read())
                except Exception:
                    pass
            else:
                self.send_response(404)
                self.end_headers()
            
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        
        if parsed.path == "/run":
            content_type = self.headers.get("Content-Type", "")
            input_file = ""
            use_reduction = False
            
            if "multipart/form-data" in content_type:
                content_length = int(self.headers["Content-Length"])
                body_bytes = self.rfile.read(content_length)
                
                # Extract boundary from Content-Type
                boundary_parts = content_type.split("boundary=")
                if len(boundary_parts) < 2:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Invalid multipart boundary"}).encode("utf-8"))
                    return
                
                boundary = boundary_parts[1].encode("utf-8")
                
                # Split body by boundary to parse parts
                parts = body_bytes.split(b"--" + boundary)
                
                params = {}
                file_name = None
                file_content = None
                
                for part in parts:
                    # Strip leading and trailing newlines
                    part = part.strip(b"\r\n")
                    if not part or part == b"--":
                        continue
                    
                    # Locate headers and content separator
                    header_sep = b"\r\n\r\n"
                    idx = part.find(header_sep)
                    if idx == -1:
                        continue
                    
                    headers_bytes = part[:idx]
                    content_bytes = part[idx + len(header_sep):]
                    
                    # Extract name and filename fields from part headers
                    headers_text = headers_bytes.decode("utf-8", errors="ignore")
                    
                    import re
                    name_match = re.search(r'name="([^"]+)"', headers_text)
                    filename_match = re.search(r'filename="([^"]+)"', headers_text)
                    
                    name = name_match.group(1) if name_match else None
                    filename = filename_match.group(1) if filename_match else None
                    
                    if filename:
                        file_name = filename
                        file_content = content_bytes
                    elif name:
                        val = content_bytes.decode("utf-8", errors="ignore").strip()
                        params[name] = val
                
                use_reduction = params.get("use_reduction") == "true"
                try:
                    reg = float(params.get("reg", 1e-8))
                except (ValueError, TypeError):
                    reg = 1e-8
                input_file_path = params.get("input_file_path", "").strip()
                
                if file_name and file_content:
                    # Save the uploaded file to local uploads/ directory
                    uploads_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "uploads")
                    os.makedirs(uploads_dir, exist_ok=True)
                    target_input_path = os.path.join(uploads_dir, file_name)
                    with open(target_input_path, "wb") as f:
                        f.write(file_content)
                    input_file = target_input_path
                elif input_file_path:
                    input_file = input_file_path
                else:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "No file uploaded and no path specified."}).encode("utf-8"))
                    return
            else:
                # Handle standard JSON request
                content_length = int(self.headers["Content-Length"])
                body = self.rfile.read(content_length).decode("utf-8")
                params = json.loads(body)
                
                input_file = params.get("input_file", "").strip()
                use_reduction = params.get("use_reduction", True)
                try:
                    reg = float(params.get("reg", 1e-8))
                except (ValueError, TypeError):
                    reg = 1e-8

            # Input validations
            if not input_file or not os.path.exists(input_file):
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": f"Input file not found: '{input_file}'"}).encode("utf-8"))
                return

            # Always write output to the integrated folder
            outputs_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "outputs")
            os.makedirs(outputs_dir, exist_ok=True)
            output_file = os.path.join(outputs_dir, os.path.basename(input_file))

            # Setup background thread to launch execution
            with state_lock:
                gui_state["status"] = "running"
                gui_state["progress"] = 5.0
                gui_state["progressLabel"] = "Ingestion"
                gui_state["progressSubLabel"] = "Starting execution..."
                gui_state["logLines"] = []
                gui_state["should_cancel"] = False
                gui_state["last_run_output_path"] = output_file
            
            # Run KBC pipeline without export_dual_path parameter
                
            def bg_runner():
                try:
                    def log_cb(text, level, phase, is_new, is_tick=False):
                        add_gui_log(text, level, phase, is_new, is_tick)
                        
                    global pipeline_runner_fn
                    if pipeline_runner_fn is None:
                        raise RuntimeError("Pipeline execution function not registered in GUI server!")
                        
                    pipeline_runner_fn(
                        input_file, output_file, 
                        use_reduction=use_reduction, 
                        reg=reg,
                        log_callback=log_cb
                    )
                    with state_lock:
                        gui_state["status"] = "done"
                        gui_state["progress"] = 100.0
                        gui_state["progressLabel"] = "DONE"
                        gui_state["progressSubLabel"] = "Centrality export successful!"
                    add_gui_log("Pipeline run complete! Results written successfully.", is_new_phase=True, phase="DONE")
                except Exception as e:
                    import traceback
                    tb = traceback.format_exc()
                    with state_lock:
                        gui_state["status"] = "error"
                        gui_state["progress"] = 100.0
                        gui_state["progressLabel"] = "ERROR"
                        gui_state["progressSubLabel"] = str(e)
                    add_gui_log(f"Pipeline crashed! Error: {e}", level="ERROR", is_new_phase=True, phase="ERROR")
                    add_gui_log(tb, level="ERROR", is_tick=True)

            thread = threading.Thread(target=bg_runner)
            thread.start()
            
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "launched", "output_file": output_file}).encode("utf-8"))

        elif parsed.path == "/reset":
            with state_lock:
                gui_state["status"] = "idle"
                gui_state["progress"] = 0.0
                gui_state["progressLabel"] = "Idle"
                gui_state["progressSubLabel"] = "Waiting for run..."
                gui_state["logLines"] = []
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "reset"}).encode("utf-8"))
            
        else:
            self.send_response(404)
            self.end_headers()

def run_gui_server(port, pipeline_fn):
    global pipeline_runner_fn
    pipeline_runner_fn = pipeline_fn
    
    server = None
    bind_port = port
    max_attempts = 100
    
    for attempt in range(max_attempts):
        try:
            server = HTTPServer(("127.0.0.1", bind_port), KemenyGUIHandler)
            print(f"KBC Solver GUI > Booting local web server on port {bind_port}...")
            break
        except OSError as e:
            if attempt < max_attempts - 1:
                print(f"KBC Solver GUI > Port {bind_port} is in use. Trying next port...")
                bind_port += 1
            else:
                raise e
    
    # Automatically open local browser page
    url = f"http://127.0.0.1:{bind_port}"
    print(f"KBC Solver GUI > Opening browser page at: {url}")
    
    def open_browser():
        time.sleep(0.5)
        if sys.platform == "win32":
            import subprocess
            # Use Windows shell start command which is highly reliable
            subprocess.Popen(f"start {url}", shell=True)
        else:
            webbrowser.open(url)
        
    threading.Thread(target=open_browser).start()
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nKBC Solver GUI > Server stopped. Goodbye!")
        sys.exit(0)
