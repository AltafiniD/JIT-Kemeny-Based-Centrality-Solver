# JIT | Julia Engine Kemeny-Based Centrality (KBC) Solver

This high-performance, self-contained **Julia** engine solver makes **Kemeny-Based Centrality (KBC)** calculation accessible on standard hardware, without the need for MATLAB licenses for using the measure. The solver runs entirely on your machine; no information leaves your device.

The KBC measures the critical importance of individual network components to quantify the system's overall redundancy hierarchies. Designed for urban street systems (dual-graphs) but applicable to any kind of network (primal-graphs), KBC simulates "what-if" scenarios by iteratively removing each component (edges/nodes) to measure how well the network compensates for the loss. 

By quantifying this impact, KBC highlights **structural bottlenecks** (such as global/local bridges and other low-redundancy links) that would significantly disrupt connectivity and system integrity if severed.

### Mathematical Foundations
KBC relies on the **Kemeny constant $K(P)$**, a global descriptor of network connectivity and routing efficiency. In a random walk (Markov chain), $K(P)$ represents the average **first-passage time**—the expected number of steps required to travel from any starting node to a randomly chosen destination. 
*   **Independent Starting Point**: The Kemeny constant is mathematically identical regardless of the starting point, rendering KBC a globally consistent connectivity index.
*   **Network Redundancy Interpretation**: A lower $K(P)$ indicates a highly connected (redundant) network where re-routing is efficient as alternatives generate a small penalty in terms of increased travel distance/time. A higher $K(P)$ points to low redundancy where losing a connection forces walks to become significantly longer as there are few available alternatives to take, and cycles generate very high penalty in terms of increased travel distance/time.

---

## Features

- **Multi-Format Ingestion**: Natively handles QGIS GeoPackages (`.gpkg`), GeoJSON (`.geojson`), GeoParquet (`.geoparquet` / `.parquet`), and `.csv` files.
- **Dynamic Geometry Extraction**: Automatically extracts coordinates `x1, y1` and `x2, y2` from LineString spatial features from gpkg, geojson, and geoparquet files (no explicit coordinate columns required), to ensure compatibility with the most common open-source road graphs (i.e. OSM-based files).
- **Coordinate System Independence**: Works with both geographic (WGS84 degrees) and projected coordinate systems (UTM/meters), automatically preserving the original Spatial Reference System (SRS/CRS) on export.
- **Batch Processing**: Support for solving KBC for multiple graphs in a single run. Tasks will line up in the engine's task scheduler, running one after the other in the background. 
- **Uncompressed Graph Mode (`--no-reduction`)**: Includes a bypass option to solve centrality directly on the uncontracted primal network, providing mathematical parity with reference MATLAB code.
- **Compressed Graph Mode**: Implements degree-2 vertex contraction algorithm, converting segmented edges into single logical connections and merging vertices/edges where no t-intersections exist. It improves KBC accuracy by assigning a single value for a group of 2-degree elements, removing eventual digitising errors in the street segmentation process.
- **Log1p and Min-Max Normalisation**: Includes log1p and min-max normalisation options for KBC values, improving the readability of results.
- **Aesthetic Local Web GUI (`--gui`)**: A responsive browser-based interface with a progress bar and real-time terminal log streaming.

---

## Recommended Specifications

The solver's core mathematical challenge is to calculate large sparse matrices, it needs to run the **sparse Cholesky factorisation** on an `n×n` Laplacian matrix (where `n` = number of unique nodes), followed by one linear backsolve per network edge, executed in parallel across CPU threads. Memory and time requirements scale with the size of the network. For your typical road-network (200k edges) the solver takes about an hour to solve KBC on a consumer-grade laptop (16GB RAM, 8-core CPU).

| Network Size | Edges (approx.) | Min RAM | Recommended RAM | CPU |
|---|---|---|---|---|
| **Micro / Test** | < 200 | 4 GB | 4 GB | Any modern CPU |
| **Small** | 200 – 5,000 | 4 GB | 8 GB | 4+ cores |
| **Medium** | 5,000 – 50,000 | 8 GB | 16 GB | 8+ cores |
| **Large** | 50,000 – 200,000 | 8 GB | 16 GB | 8+ cores |
| **Very Large** | 200,000 – 500,000 | 16 GB | 16 GB | 16+ cores |
| **Extremely Large** | > 500,000 | 32 GB | 64 GB+ | 32+ cores |

> **Degree-2 Reduction** (Graph Reduction mode) dramatically reduces the effective node and edge count on segmented networks (e.g., Angular Segment maps), often by 60–90%. This is strongly recommended for large datasets and is the most effective way to run the solver on hardware with less RAM.

**General Guidance:**
- **CPU cores matter most** — each edge/node backsolve runs on a separate thread via Julia's `Threads.@threads`. More cores = near-linear speedup.
- **RAM-Safety & Thread Auto-Configuration** — The solver dynamically queries available system memory and estimates the KBC calculation footprint. It automatically scales down active threads at launch to prevent Out-Of-Memory (OOM) crashes, and outputs a highlighted warning log if the footprint exceeds usable RAM.
- **Startup Precompilation** — All Julia packages and the `KemenySolver` core codebase are precompiled automatically during the launcher's initial boot/setup. This eliminates package loading delays during solves, ensuring fast execution from the very first session.

- **Supported OS**: Windows 10/11 (64-bit), macOS (Intel/Apple Silicon), and Linux (Debian, Ubuntu, RedHat, etc.).

---

## Setup Instructions

The launcher (`JIT_KBC_Solver`) checks, configures, and runs dependencies automatically across all platforms:

| Component | Windows Behavior | macOS Behavior | Linux Behavior |
|-----------|------------------|----------------|----------------|
| **Python 3.10+** | Auto-installs via `winget` if missing. | Prompts user to download from python.org or run `brew install python`. | Instructs user to install Python and Tkinter via `apt/dnf` (e.g. `sudo apt install python3 python3-pip python3-tk`). |
| **Julia** | Auto-installs via `winget` if missing. | Prompts user to download from julialang.org or run `brew install julia`. | Instructs user to install Julia via the official `juliaup` script. |
| **Python Packages** | Installed silently via `pip` on first run. | Installed silently via `pip` on first run. | Installed silently via `pip` on first run. |
| **Julia Environment** | Instantiated automatically (`Pkg.instantiate()`) on server startup. | Instantiated automatically (`Pkg.instantiate()`) on server startup. | Instantiated automatically (`Pkg.instantiate()`) on server startup. |

---

## How to Run

### Mode A: Bundled Launcher (Easiest)

Windows (Recommended)

Download `JIT_KBC_Solver-Windows.zip` from the Assets list below.
Extract the zip archive.
Double-click `JIT_KBC_Solver.exe` inside the extracted folder to run. The Setup Wizard will automatically install Python 3.13, Julia, and the required dependencies/libraries if they are missing on your system. Click "Launch Solver" to start the engine and open the local web dashboard.

macOS

Download `JIT_KBC_Solver-macOS.zip` from the Assets list below.
Extract the zip archive.
Bypass Gatekeeper (First-time run only): Open Finder, locate `JIT_KBC_Solver` inside the extracted folder, right-click (or Control-click) it, and select Open. Click Open again on the pop-up warning dialog. If you double-clicked the file and saw a warning block, go to your Mac's System Settings > Privacy & Security, scroll down to the Security section, and click "Open Anyway".

Linux

Download `JIT_KBC_Solver-Linux.tar.gz` (or `JIT_KBC_Solver-Linux.zip`) from the Assets list below.
Extract the archive, make the launcher executable if needed (`chmod +x JIT_KBC_Solver`), and run it.

### Mode B: Interactive Local Web GUI (Command Line)
Launch the server and open the browser interface manually:
```bash
python kemeny_solver.py --gui
```
From the GUI, you can:
1. Ingest any spatial file (`.gpkg`, `.geojson`, `.parquet`, `.csv`).
2. Toggle between **Compressed** (Reduced) and **Uncompressed** (Unreduced) Graph Modes.
3. Stream real-time stdout logs and visual progress bars matching JIT's gold standard.

---

## Showcase / Getting Started

To verify the installation and see the solver in action, run a showcase calculation on the provided `four_barbell_dual_graph.parquet` dataset (a small test network with 107 segments):

1. Load standard Parquet files and dynamically convert Well-Known Binary (WKB) columns into spatial geometries.
2. Map junction topology to construct the primal graph.
3. Execute the regularized sparse Cholesky backsolve in under 15 seconds.
4. Output the Kemeny-Based Centrality (`KBC` and `KBC_log` columns) joined directly back to the original network attributes.
5. Open the results in any GIS software (or directly in your browser using [GeoLibre](https://web.geolibre.app/)) and graduate it on 10 equal count (quantile) classes to see the results.

---

## License & Copyright Clarification (Derivative Works)

This project is licensed under the **GNU Affero General Public License v3 (AGPL-3.0)**. 

### Important Legal Notice on Porting and Translations
Under international copyright law, **translating, porting, or rewriting this codebase** as it is (including its specific solver algorithms or graph reduction methods) into other programming languages (such as C++, Python, or Rust) constitutes the creation of a **derivative work**. 

Therefore:
1. Any port or translation of this codebase must remain fully open-source and be distributed under the **same AGPL-3.0 license terms**.
2. You must preserve the original author attributions (**Copyright (C) Diego Altafini, 2026**).
3. Distributing or running translated versions of these algorithms in closed-source, proprietary, or commercial applications without a separate commercial license is a violation of copyright law.

For commercial licensing queries or alternative licensing options, please contact the copyright owner directly.

---

## AI Transparency Disclosure

Code development was partially assisted by generative AI (Google Antigravity IDE) for script drafting, algorithmic implementation, and refactoring, in line with the transparency principles of the EU AI Act (Regulation EU 2024/1689). The author independently reviewed, mathematically verified, and executed all final code, retaining full responsibility for the implementation and results.
