# JIT — Standalone Kemeny-based Centrality (KBC) Solver

A completely self-contained, high-performance **Kemeny-based Centrality (KBC)** solver based on JIT's production Julia Engine. It supports robust spatial ingestion, adaptive length calculations, and degree-2 vertex contraction, packaged with a gorgeous local Web GUI interface.

This solver operates entirely independently and does not communicate with or require the rest of the JIT Core project.

---

## Features

- **Multi-Format Ingestion**: Natively handles QGIS GeoPackages (`.gpkg`), GeoJSON (`.geojson`), GeoParquet (`.geoparquet`), and `.csv` files.
- **Dynamic Geometry Extraction**: Automatically extracts coordinates `x1, y1` and `x2, y2` from LineString spatial features (no explicit coordinate columns required in input files).
- **Coordinate System Independence**: Works with both geographic (WGS84 degrees) and projected coordinate systems (UTM/meters), automatically preserving the original Spatial Reference System (SRS/CRS) on export.
- **Uncompressed Graph Mode (`--no-reduction`)**: Includes a bypass option to solve centrality directly on the uncontracted primal network, providing perfect mathematical parity with the original MATLAB solver.
- **Compressed Graph Mode**: Uses JIT's exact degree-2 vertex contraction algorithm for lightning-fast solves on large networks.
- **Aesthetic Local Web GUI (`--gui`)**: A zero-dependency browser-based interface utilizing Outfit fonts, dynamic SVG 3D-icosahedron rendering, a progress bar, and real-time terminal log streaming.

---

## Setup Instructions

### 1. Install Python Dependencies
Ensure you have the required spatial packages installed in your Python environment:
```bash
pip install pandas geopandas shapely pyarrow
```

### 2. Instantiate Julia Packages
Activate the environment and fetch the minimal required pure-Julia packages (no heavy binary GDAL dependencies needed):
```bash
julia --project="Standalone Kemeny Solver" -e "using Pkg; Pkg.instantiate()"
```

---

## How to Run

### Mode A: Double-Clickable Windows Launcher (Easiest)
Simply double-click the **`JIT_KBC_Solver.exe`** file in the solver directory. It will:
- Check for Python and Julia on your system and guide you through installation/setup if missing.
- Automatically verify/install missing Python spatial libraries using `requirements.txt`.
- Launch the interactive Web GUI server in the background.
- Open the dashboard in your default browser.

### Mode B: Interactive Local Web GUI (Command Line)
Launch the server and open the browser interface manually:
```bash
python kemeny_solver.py --gui
```
From the GUI, you can:
1. Ingest any spatial file (`.gpkg`, `.geojson`, `.geoparquet`, `.csv`).
2. Toggle between **Compressed** (Reduced) and **Uncompressed** (Unreduced) Graph Modes.
3. Stream real-time stdout logs and visual progress bars matching JIT's gold standard.

### Mode C: Python CLI Ingestion Wrapper
Perfect for automated scripting and preserving CRS:
```bash
# Basic run with degree-2 reduction
python kemeny_solver.py --input path/to/network.gpkg --output path/to/results.gpkg

# Run uncompressed graph mode (Original MATLAB parity)
python kemeny_solver.py --input path/to/network.geojson --output path/to/results.geojson --no-reduction

```

### Mode D: Pure-Julia Console / CLI Fallback
If you wish to remain entirely in the Julia REPL without Python:
```bash
# Run solver
julia --project="Standalone Kemeny Solver" "Standalone Kemeny Solver/Solve_KBC.jl" path/to/network.geojson path/to/results.geojson [--no-reduction]
```

---

## Verification & Parity Testing

You can validate the solver directly against the original MATLAB `kemeny-based-centrality-master` implementation using the provided `braess.csv` and `casetta.csv` test databases:

```bash
# 1. Test unreduced Kemeny on Braess Paradox network
python kemeny_solver.py --input "../Test Databases/kemeny-based-centrality-master/kementrality-main (Update_DB)/braess.csv" --output braess_out.csv --no-reduction

# 2. Test unreduced Kemeny on Casetta (House) network
python kemeny_solver.py --input "../Test Databases/kemeny-based-centrality-master/kementrality-main (Update_DB)/casetta.csv" --output casetta_out.csv --no-reduction
```
Verify that the output `.csv` files contain the correct `KBC` and `KBC_log` metrics matching the MATLAB reference scores.
