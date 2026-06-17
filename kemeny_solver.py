#!/usr/bin/env python3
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
"""
kemeny_solver.py — Standalone Python Wrapper
Coordinates Ingestion, Preparation, Solving, and Exporting for the Kemeny Solver.

Supports:
- GeoPackage (.gpkg), GeoJSON (.geojson), GeoParquet (.geoparquet), and CSV (.csv)
- Dynamic coordinate extraction from LineString geometry columns
- Bypassing graph reduction (--no-reduction / Uncompressed Graph Mode)
- A stunning glassmorphic Web GUI (--gui) via gui_server.py
"""

import os
import sys
import math
import argparse
import subprocess
import threading
import time
import tempfile
import shutil

# Import spatial libraries safely (fail gracefully with clean guidance if missing)
try:
    import pandas as pd
    import geopandas as gpd
    from shapely.geometry import LineString, Point
except ImportError:
    print("Error: Required Python libraries are missing!")
    print("Please install them using: pip install pandas geopandas shapely pyarrow")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Hardware and RAM Auto-Configuration
# ---------------------------------------------------------------------------
def get_safe_thread_count(n_segs):
    """
    Computes a safe maximum thread count for Julia based on available system memory
    and the estimated KBC memory footprint. Matches Kementrality.jl estimation logic.
    """
    cores = os.cpu_count() or 1
    total_ram_gb = 8.0  # Fallback default
    free_ram_gb = 4.0   # Fallback default

    if sys.platform == "win32":
        try:
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(stat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            total_ram_gb = stat.ullTotalPhys / (1024 ** 3)
            free_ram_gb = stat.ullAvailPhys / (1024 ** 3)
        except Exception:
            pass
    elif sys.platform == "darwin":
        try:
            total_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip())
            total_ram_gb = total_bytes / (1024 ** 3)
            # vm_stat to get free memory pages
            vm_stat = subprocess.check_output(["vm_stat"]).decode()
            pagesize = 4096
            for line in vm_stat.split('\n'):
                if "page size of" in line:
                    pagesize = int(line.split()[-2])
                if "Pages free:" in line:
                    free_pages = int(line.split()[-1].replace('.', ''))
                    free_ram_gb = (free_pages * pagesize) / (1024 ** 3)
                    break
            else:
                free_ram_gb = total_ram_gb * 0.5
        except Exception:
            pass
    else:  # Linux
        try:
            with open('/proc/meminfo', 'r') as f:
                for line in f:
                    if 'MemTotal:' in line:
                        total_ram_gb = int(line.split()[1]) / (1024 ** 2)
                    elif 'MemAvailable:' in line:
                        free_ram_gb = int(line.split()[1]) / (1024 ** 2)
                        break
        except Exception:
            pass

    # Usable RAM mapping from Kementrality.jl
    usable_ram_gb = max(free_ram_gb, total_ram_gb * 0.25)
    
    # We estimate n_nodes as n_segs as a conservative proxy
    n_nodes = n_segs
    
    # Solve for t_count: est_ram = 0.4 + (n * (1000 + t_count * 400)) / 1024^3 <= usable_ram
    limit_bytes = (usable_ram_gb - 0.4) * (1024 ** 3)
    if limit_bytes <= 0:
        safe_threads = 1
    else:
        # 1000 + t_count * 400 <= limit_bytes / n_nodes
        # t_count * 400 <= (limit_bytes / n_nodes) - 1000
        val = (limit_bytes / n_nodes) - 1000
        if val <= 0:
            safe_threads = 1
        else:
            safe_threads = math.floor(val / 400)

    final_threads = max(1, min(safe_threads, cores))
    return final_threads, total_ram_gb, free_ram_gb, usable_ram_gb

# ---------------------------------------------------------------------------
# Core Spatial Ingestion and Preparation Pipeline
# ---------------------------------------------------------------------------
def run_kbc_pipeline(input_path, output_path, use_reduction=True, reg=1e-8, normalize=False, log_callback=None):
    temp_dir = tempfile.mkdtemp()
    temp_in = os.path.join(temp_dir, "temp_in.csv")
    temp_out = os.path.join(temp_dir, "temp_out.csv")
    
    def log(msg, level="INFO", phase=None, is_new_phase=False, is_tick=False):
        if log_callback:
            log_callback(msg, level, phase, is_new_phase, is_tick)
        else:
            clean_msg = msg.replace('▶', '>')
            try:
                print(f"[{level}] {clean_msg}")
            except UnicodeEncodeError:
                enc = sys.stdout.encoding or 'utf-8'
                safe_msg = clean_msg.encode(enc, errors='replace').decode(enc)
                print(f"[{level}] {safe_msg}")

    def push_progress(pct, label=None, sub_label=None):
        """Update the GUI progress bar safely. No-op in CLI mode."""
        if log_callback:
            try:
                from gui_server import update_gui_progress
                update_gui_progress(pct, label=label, sub_label=sub_label)
            except Exception:
                pass

    try:
        log("Loading spatial dataset...", phase="Ingestion", is_new_phase=True)
        push_progress(8.0, label="Ingestion", sub_label="Reading file...")

        # 1. Ingestion Phase
        ext = os.path.splitext(input_path.lower())[1]
        
        if ext == ".csv":
            df_spatial = pd.read_csv(input_path)
            is_spatial = False
        elif ext in (".geoparquet", ".parquet"):
            try:
                df_spatial = gpd.read_parquet(input_path)
                is_spatial = True
            except ValueError as e:
                if "Missing geo metadata" in str(e):
                    # Fallback to pandas for standard Parquet files
                    df_spatial = pd.read_parquet(input_path)
                    if "geometry" in df_spatial.columns:
                        try:
                            import shapely.wkb
                            geoms = df_spatial["geometry"].apply(lambda val: shapely.wkb.loads(val) if isinstance(val, bytes) else val)
                            df_spatial = gpd.GeoDataFrame(df_spatial, geometry=geoms)
                            is_spatial = True
                        except Exception:
                            is_spatial = False
                    else:
                        is_spatial = False
                else:
                    raise e
        else:
            df_spatial = gpd.read_file(input_path)
            is_spatial = True

        log(f"Dataset loaded. {len(df_spatial):,} features.", phase="Ingestion")
        push_progress(15.0, label="Ingestion", sub_label=f"{len(df_spatial):,} features loaded")

        # Ensure unique segment ID
        if "seg_id" not in df_spatial.columns:
            df_spatial["seg_id"] = range(1, len(df_spatial) + 1)
        else:
            # Enforce 1-based integers
            df_spatial["seg_id"] = df_spatial["seg_id"].astype(int)

        # 2. Preparation (Dynamic Coordinate & Length Extraction)
        log("Extracting coordinates from LineString geometry...", phase="Preparation", is_new_phase=True)
        push_progress(18.0, label="Preparation", sub_label="Extracting coordinates...")
        
        # Build coordinates
        x1_list, y1_list, z1_list = [], [], []
        x2_list, y2_list, z2_list = [], [], []
        
        if is_spatial:
            for idx, geom in enumerate(df_spatial.geometry):
                if geom is None:
                    raise ValueError(f"Feature at index {idx} has null geometry!")
                    
                if not isinstance(geom, LineString):
                    # MultiLineStrings are handled by taking the outer coordinates
                    if geom.geom_type == 'MultiLineString':
                        geom = list(geom.geoms)[0]
                    else:
                        raise ValueError(f"Geometry type {geom.geom_type} is not supported. Must be LineString.")
                
                coords = list(geom.coords)
                p1 = coords[0]
                p2 = coords[-1]
                
                x1_list.append(p1[0])
                y1_list.append(p1[1])
                z1_list.append(p1[2] if len(p1) >= 3 else 0.0)
                
                x2_list.append(p2[0])
                y2_list.append(p2[1])
                z2_list.append(p2[2] if len(p2) >= 3 else 0.0)
            
            df_spatial["x1"] = x1_list
            df_spatial["y1"] = y1_list
            df_spatial["z1"] = z1_list
            df_spatial["x2"] = x2_list
            df_spatial["y2"] = y2_list
            df_spatial["z2"] = z2_list
        else:
            # Check CSV columns
            for col in ["x1", "y1", "x2", "y2"]:
                if col not in df_spatial.columns:
                    raise KeyError(f"CSV is missing explicit column '{col}' for coordinates!")
            if "z1" not in df_spatial.columns:
                df_spatial["z1"] = 0.0
            if "z2" not in df_spatial.columns:
                df_spatial["z2"] = 0.0

        # Preserve / Calculate metric lengths (Euclidean vs Haversine)
        if "length" not in df_spatial.columns:
            log("No explicit 'length' column found. Calculating lengths adaptively...", phase="Preparation")
            lengths = []
            
            # Simple check: geographic (degrees) vs projected (meters)
            avg_x = df_spatial["x1"].mean()
            avg_y = df_spatial["y1"].mean()
            # If coordinates are very small and float in standard WGS84 range, check
            is_geographic = (-180 <= avg_x <= 180) and (-90 <= avg_y <= 90) and (df_spatial["x1"].max() - df_spatial["x1"].min() < 1.0)
            
            # Allow existing shape length properties from GIS
            gis_len_col = next((c for c in df_spatial.columns if c.lower() in ("shape_length", "shape_len", "length_m")), None)
            
            for i in range(len(df_spatial)):
                if gis_len_col:
                    lengths.append(float(df_spatial[gis_len_col].iloc[i]))
                    continue
                
                x1, y1, z1 = df_spatial["x1"].iloc[i], df_spatial["y1"].iloc[i], df_spatial["z1"].iloc[i]
                x2, y2, z2 = df_spatial["x2"].iloc[i], df_spatial["y2"].iloc[i], df_spatial["z2"].iloc[i]
                
                if is_geographic:
                    # Haversine distance in meters
                    dlat = math.radians(y2 - y1)
                    dlon = math.radians(x2 - x1)
                    a = math.sin(dlat/2)**2 + math.cos(math.radians(y1)) * math.cos(math.radians(y2)) * math.sin(dlon/2)**2
                    lengths.append(6371000.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1-a))))
                else:
                    # Euclidean distance
                    lengths.append(math.sqrt((x2-x1)**2 + (y2-y1)**2 + (z2-z1)**2))
            df_spatial["length"] = lengths
            log("Lengths calculated successfully.", phase="Preparation")
        else:
            log("Preserving existing segment 'length' column.", phase="Preparation")

        # Parse uv column into two node ID strings when present (dual-graph inputs).
        # These are exact primal junction IDs — much more reliable than coordinate hashing.
        has_uv = "uv" in df_spatial.columns
        if has_uv:
            log("uv column detected — using exact junction IDs (bypasses coordinate hashing).", phase="Preparation")
            uv_parts = df_spatial["uv"].astype(str).str.split("_", n=1)
            df_spatial["node_u_str"] = uv_parts.str[0]
            df_spatial["node_v_str"] = uv_parts.str[1]

        # Write temp CSV — include node_u_str/node_v_str when uv is available
        base_cols = ["seg_id", "x1", "y1", "z1", "x2", "y2", "z2", "length"]
        uv_cols   = ["node_u_str", "node_v_str"] if has_uv else []
        df_temp = df_spatial[base_cols + uv_cols]
        df_temp.to_csv(temp_in, index=False)
        push_progress(25.0, label="Preparation", sub_label="Handoff to Julia solver...")

        # Calculate safe thread count dynamically to avoid OOM
        safe_threads, total_ram, free_ram, usable_ram = get_safe_thread_count(len(df_spatial))

        # 3. KBC Solver Executing Stage (Julia subprocess)
        log("Booting Julia KBC solver...", phase="KBC Solve", is_new_phase=True)
        log(f"Resources > System: {os.cpu_count() or 1} Cores, {total_ram:.1f} GB Total, {free_ram:.1f} GB Free ({usable_ram:.1f} GB usable)", phase="KBC Solve")
        log(f"Resources > Config: {safe_threads}/{os.cpu_count() or 1} threads active (RAM auto-configured)", phase="KBC Solve")
        
        if safe_threads < (os.cpu_count() or 1):
            log(f"[WARN] Resources > RAM limits parallelism: {safe_threads}/{os.cpu_count() or 1} cores active. Close other applications to unlock more threads.", phase="KBC Solve")

        julia_dir = os.path.dirname(os.path.realpath(__file__))
        julia_script = os.path.join(julia_dir, "Solve_KBC.jl")
        
        julia_cmd = os.environ.get("JULIA_EXECUTABLE_PATH", "julia")
        cmd = [
            julia_cmd,
            "--project=" + julia_dir,
            "-t", str(safe_threads),
            "--color=no",     # Suppress ANSI escape codes from corrupting the pipe
            julia_script,
            temp_in, temp_out
        ]
        if use_reduction:
            cmd.append("--reduction")
        else:
            cmd.append("--no-reduction")
        cmd.extend(["--reg", str(reg)])

        push_progress(28.0, label="KBC Solve", sub_label="Booting Julia engine...")
        log("Julia engine starting (JIT compilation may take 30-60s — this is normal)...",
            phase="KBC Solve", is_new_phase=False)

        # Execute Julia subprocess, capturing stdout+stderr in a single merged pipe.
        # All Julia log output is now via println(stdout,...)+flush, so this captures everything.
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,   # Merge stderr into stdout stream
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=julia_dir
        )

        import re
        _got_first_line   = False   # True once Julia writes its first stdout line
        _reduction_done   = False

        # ---- Heartbeat thread: emit periodic "still loading" ticks during JIT silence ----
        # Julia's JIT / package precompilation can take 30-60 seconds with zero stdout output.
        # This thread keeps the progress drawer alive with reassuring messages.
        _heartbeat_stop = threading.Event()
        _heartbeat_ticks = [0]  # mutable container so the closure can mutate it

        def _heartbeat_worker():
            dots = [".", "..", "...", "...."]
            while not _heartbeat_stop.is_set():
                if not _got_first_line:
                    tick_idx = _heartbeat_ticks[0] % len(dots)
                    _heartbeat_ticks[0] += 1
                    # Update progress bar sublabel with dots to show activity, avoiding log pollution
                    push_progress(28.0 + min(_heartbeat_ticks[0] * 0.3, 5.0),
                                  label="KBC Solve",
                                  sub_label=f"JIT compiling packages{dots[tick_idx]}")
                _heartbeat_stop.wait(timeout=4.0)  # Emit every 4 seconds

        if log_callback:
            _hb_thread = threading.Thread(target=_heartbeat_worker, daemon=True)
            _hb_thread.start()
        else:
            _hb_thread = None

        try:
            while True:
                line = process.stdout.readline()
                if not line:
                    break

                clean_line = line.strip()
                if not clean_line:
                    continue

                # Signal heartbeat thread that real output has started
                if not _got_first_line:
                    _got_first_line = True
                    _heartbeat_stop.set()  # Kill heartbeat — real output is flowing

                is_error = any(kw in clean_line for kw in (
                    "Error", "SystemError", "Exception", "ERROR"
                ))
                is_warning = any(kw in clean_line for kw in (
                    "Warning", "WARNING", "[WARN]"
                ))

                # ---- Classify every Julia log line for phase/progress updates ----
                # Julia now emits lines in the format: "TAG ▶ message"
                is_julia_info = any(tag in clean_line for tag in (
                    "Kementrality ▶", "NetworkReduction ▶", "Preparation ▶",
                    "Export ▶", "GraphBuilder ▶", "KBC Solver ▶", "Ingestion ▶",
                    "Solve ▶"
                ))

                # Advance progress bar based on recognised milestones
                if "KBC Solver ▶ Starting analysis" in clean_line:
                    push_progress(29.0, label="KBC Solve", sub_label="Julia engine ready.")
                elif "Ingestion ▶" in clean_line and "Loading CSV" in clean_line:
                    push_progress(30.0, label="KBC Solve", sub_label="Loading dataset...")
                elif "Ingestion ▶" in clean_line and ("Dataset loaded" in clean_line or "features" in clean_line):
                    push_progress(32.0, label="KBC Solve", sub_label="Dataset loaded.")
                elif "Preparation ▶ Computing lengths" in clean_line:
                    push_progress(33.0, label="KBC Solve", sub_label="Computing segment lengths...")
                elif "Preparation ▶ Building primal graph" in clean_line:
                    push_progress(35.0, label="KBC Solve", sub_label="Building primal graph...")
                elif "uv-based primal" in clean_line or "falling back to coordinate" in clean_line:
                    push_progress(37.0, label="KBC Solve", sub_label="Mapping junction nodes...")
                elif "Primal graph built" in clean_line:
                    push_progress(38.0, label="KBC Solve", sub_label="Graph topology ready.")
                elif "Running with degree-2" in clean_line:
                    push_progress(39.0, label="KBC Solve", sub_label="Degree-2 reduction...")
                elif "Running without reduction" in clean_line:
                    push_progress(39.0, label="KBC Solve", sub_label="Uncompressed graph mode.")
                elif "NetworkReduction ▶" in clean_line and not _reduction_done:
                    push_progress(40.0, label="KBC Solve", sub_label="Graph reduced.")
                    _reduction_done = True
                elif "Solving on entire graph" in clean_line:
                    push_progress(41.0, label="KBC Solve", sub_label="Preparing Cholesky solver...")
                elif "Running Cholesky factorisation" in clean_line:
                    push_progress(42.0, label="KBC Solve", sub_label="Cholesky factorisation...")
                    _cholesky_started = True
                elif "Cholesky factorised" in clean_line:
                    push_progress(44.0, label="KBC Solve", sub_label="Cholesky factorised. Solving...")
                elif "Solver" in clean_line and "% complete" in clean_line:
                    pct_match = re.search(r"(\d+)%", clean_line)
                    if pct_match:
                        pct = float(pct_match.group(1))
                        # Map solver 0-100% into GUI 44-90%
                        push_progress(44.0 + pct * 0.46, label="KBC Solve",
                                      sub_label=f"Solver {int(pct)}% complete")
                elif "Solver complete" in clean_line:
                    push_progress(91.0, label="KBC Solve", sub_label="Solver finished.")
                elif "Export ▶" in clean_line and "Writing" in clean_line:
                    push_progress(93.0, label="Export", sub_label="Writing results...")
                elif "Export ▶" in clean_line and "Wrote" in clean_line:
                    push_progress(96.0, label="Export", sub_label="Results written.")
                elif "KBC Solver ▶ Analysis complete" in clean_line:
                    push_progress(99.0, label="Export", sub_label="Analysis complete!")

                # Log routing: important tagged lines as INFO, warnings as WARN, noisy ticks as tick-style
                if is_error:
                    log(clean_line, level="ERROR", phase="KBC Solve")
                elif is_warning:
                    log(clean_line, level="WARN", phase="KBC Solve")
                elif is_julia_info:
                    log(clean_line, phase="KBC Solve")
                else:
                    log(clean_line, level="INFO", phase="KBC Solve", is_tick=True)

        finally:
            # Always stop the heartbeat thread when Julia subprocess finishes
            _heartbeat_stop.set()

        process.wait()
        
        if process.returncode != 0:
            raise RuntimeError(f"Julia solver failed with exit code {process.returncode}!")
        
        log("Julia calculation completed. Loading results...", phase="Export", is_new_phase=True)

        # 4. Exporting phase
        df_results = pd.read_csv(temp_out)
        
        # Left-join metrics back
        df_spatial = df_spatial.drop(columns=["KBC", "KBC_log", "KBC_minmax", "KBC_log_minmax"], errors="ignore")
        df_out = df_spatial.merge(df_results[["seg_id", "KBC", "KBC_log"]], on="seg_id", how="left")
        
        if normalize:
            log("Applying min-max normalization to KBC variants...", phase="Export")
            for col in ["KBC", "KBC_log"]:
                min_val = df_out[col].min()
                max_val = df_out[col].max()
                norm_col = f"{col}_minmax"
                if pd.notna(min_val) and pd.notna(max_val) and max_val > min_val:
                    df_out[norm_col] = (df_out[col] - min_val) / (max_val - min_val)
                else:
                    df_out[norm_col] = 0.0
        
        # Export Spatial Files keeping CRS
        out_ext = os.path.splitext(output_path.lower())[1]
        log(f"Serializing output to: {output_path}", phase="Export")
        
        if out_ext == ".csv":
            df_out.to_csv(output_path, index=False)
        elif out_ext in (".geoparquet", ".parquet"):
            # Force columns to drop non-standard structures for parquet writing
            if "geometry" in df_out.columns:
                gdf_out = gpd.GeoDataFrame(df_out, geometry="geometry", crs=df_spatial.crs)
                gdf_out.to_parquet(output_path)
            else:
                df_out.to_parquet(output_path)
        else:
            if "geometry" in df_out.columns:
                gdf_out = gpd.GeoDataFrame(df_out, geometry="geometry", crs=df_spatial.crs)
                # GPKG and geojson require driver selection
                driver = "GPKG" if out_ext == ".gpkg" else "GeoJSON"
                gdf_out.to_file(output_path, driver=driver)
            else:
                df_out.to_csv(output_path, index=False)

        log("Pipeline execution finished successfully!", phase="Export")
        
    finally:
        # Cleanup
        try:
            shutil.rmtree(temp_dir)
        except Exception:
            pass

# ---------------------------------------------------------------------------
# CLI Entry Point & GUI Web Server Boot
# ---------------------------------------------------------------------------
def run_cli_mode(args):
    print(f"KBC Solver > CLI Mode active. reduction={args.reduction}")
    
    # Validation checks
    if not os.path.exists(args.input):
        print(f"Error: Input file '{args.input}' not found!")
        sys.exit(1)
        
    if not args.output:
        base, ext = os.path.splitext(args.input)
        args.output = f"{base}_Kemeny_Calculated{ext}"

    start_time = time.time()
    try:
        run_kbc_pipeline(
            args.input, args.output, 
            use_reduction=args.reduction,
            reg=args.reg,
            normalize=args.normalize
        )
        print(f"KBC Solver > DONE! Execution time: {time.time() - start_time:.2f}s")
    except Exception as e:
        print(f"Error executing pipeline: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

def run_gui_mode(port=8000):
    from gui_server import run_gui_server
    run_gui_server(port, run_kbc_pipeline)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Standalone Kemeny-based Centrality (KBC) Solver Wrapper")
    parser.add_argument("--input", "-i", type=str, help="Path to input GIS file (.gpkg, .geojson, .geoparquet, .csv)")
    parser.add_argument("--output", "-o", type=str, help="Path to output GIS results file")
    parser.add_argument("--reduction", dest="reduction", action="store_true", help="Enable degree-2 vertex reduction (Compressed Graph Mode)")
    parser.add_argument("--no-reduction", dest="reduction", action="store_false", help="Bypass degree-2 vertex reduction (Uncompressed Graph Mode)")
    parser.add_argument("--reg", type=float, default=1e-8, help="Regularization factor (default 1e-8)")
    parser.add_argument("--normalize", dest="normalize", action="store_true", help="Enable Min-Max normalization for KBC variants (outputs KBC_minmax, KBC_log_minmax)")
    parser.add_argument("--gui", "-g", action="store_true", help="Launch interactive premium local Web GUI")
    parser.add_argument("--port", "-p", type=int, default=8000, help="Web server port (default 8000)")
    
    parser.set_defaults(reduction=False, normalize=False)
    args = parser.parse_args()
    
    # Default to GUI mode if no arguments are provided, or if --gui is explicit
    if args.gui or (not args.input and not args.gui):
        run_gui_mode(args.port)
    else:
        run_cli_mode(args)
