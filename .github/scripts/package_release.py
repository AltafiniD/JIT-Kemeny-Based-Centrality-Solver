#!/usr/bin/env python3
"""
package_release.py — Packaging script for JIT KBC Solver releases.
Collects the PyInstaller binary, web assets, Julia solver scripts, and dependencies
into a clean, self-contained distribution archive for Windows, macOS, or Linux.
"""

import os
import sys
import shutil
import argparse
import zipfile
import tarfile

FILES_TO_BUNDLE = [
    "index.html",
    "gui_server.py",
    "kemeny_solver.py",
    "Solve_KBC.jl",
    "Project.toml",
    "Manifest.toml",
    "requirements.txt",
    "Julia_Programming_Language.png",
    "README.md",
    "LICENSE",
    "CLA.md",
]

DIRS_TO_BUNDLE = [
    "src",
    "datasets",
]

def clean_copy_tree(src, dst):
    """Recursively copy directory excluding cache and temp files."""
    def ignore_patterns(folder, contents):
        ignored = set()
        for item in contents:
            if item in ("__pycache__", ".git", ".DS_Store", ".pytest_cache"):
                ignored.add(item)
            elif item.endswith((".pyc", ".pyo")):
                ignored.add(item)
        return ignored

    shutil.copytree(src, dst, ignore=ignore_patterns, dirs_exist_ok=True)

def create_zip_archive(source_dir, output_zip, root_folder_name="JIT_KBC_Solver"):
    """Create a zip archive, preserving POSIX permissions for Unix binaries."""
    os.makedirs(os.path.dirname(output_zip), exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(source_dir):
            for file in files:
                file_path = os.path.join(root, file)
                rel_path = os.path.relpath(file_path, source_dir)
                arcname = os.path.join(root_folder_name, rel_path).replace("\\", "/")

                zinfo = zipfile.ZipInfo.from_file(file_path, arcname)
                # Check if file should be marked executable (binary)
                is_exe = file in ("JIT_KBC_Solver", "JIT_KBC_Solver.exe")
                if is_exe:
                    zinfo.external_attr = 0o755 << 16
                else:
                    zinfo.external_attr = 0o644 << 16

                with open(file_path, "rb") as f:
                    zf.writestr(zinfo, f.read())
    print(f"Created ZIP: {output_zip} ({os.path.getsize(output_zip) / (1024*1024):.2f} MB)")

def create_tar_archive(source_dir, output_tar, root_folder_name="JIT_KBC_Solver"):
    """Create a tar.gz archive, preserving POSIX permissions."""
    os.makedirs(os.path.dirname(output_tar), exist_ok=True)
    with tarfile.open(output_tar, "w:gz") as tar:
        tar.add(source_dir, arcname=root_folder_name)
    print(f"Created TAR.GZ: {output_tar} ({os.path.getsize(output_tar) / (1024*1024):.2f} MB)")

def package(target_os, artifact_path, project_root):
    if not os.path.exists(artifact_path):
        raise FileNotFoundError(f"Artifact not found: {artifact_path}")

    dist_dir = os.path.join(project_root, "dist")
    staging_dir = os.path.join(dist_dir, "package_staging", "JIT_KBC_Solver")
    if os.path.exists(staging_dir):
        shutil.rmtree(staging_dir)
    os.makedirs(staging_dir, exist_ok=True)

    # 1. Copy launcher executable
    artifact_name = os.path.basename(artifact_path)
    target_exe = os.path.join(staging_dir, artifact_name)
    shutil.copy2(artifact_path, target_exe)
    if target_os != "windows":
        try:
            os.chmod(target_exe, 0o755)
        except Exception:
            pass
    print(f"Copied executable {artifact_name} into package")

    # 2. Copy individual required files
    for fname in FILES_TO_BUNDLE:
        src = os.path.join(project_root, fname)
        if os.path.exists(src):
            dst = os.path.join(staging_dir, fname)
            shutil.copy2(src, dst)
            print(f"Copied file: {fname}")
        else:
            print(f"Warning: File {fname} not found in project root, skipping")

    # 3. Copy required directories
    for dname in DIRS_TO_BUNDLE:
        src = os.path.join(project_root, dname)
        if os.path.exists(src):
            dst = os.path.join(staging_dir, dname)
            clean_copy_tree(src, dst)
            print(f"Copied directory: {dname}")
        else:
            print(f"Warning: Directory {dname} not found in project root, skipping")

    # 4. Generate OS-specific archives
    if target_os == "windows":
        out_zip = os.path.join(dist_dir, "JIT_KBC_Solver-Windows.zip")
        create_zip_archive(staging_dir, out_zip)
    elif target_os == "macos":
        out_zip = os.path.join(dist_dir, "JIT_KBC_Solver-macOS.zip")
        create_zip_archive(staging_dir, out_zip)
    elif target_os == "linux":
        out_tar = os.path.join(dist_dir, "JIT_KBC_Solver-Linux.tar.gz")
        out_zip = os.path.join(dist_dir, "JIT_KBC_Solver-Linux.zip")
        create_tar_archive(staging_dir, out_tar)
        create_zip_archive(staging_dir, out_zip)
    else:
        raise ValueError(f"Unknown target OS: {target_os}")

    # 5. Clean up staging directory
    shutil.rmtree(os.path.join(dist_dir, "package_staging"))
    print(f"Packaging complete for {target_os}!")

def main():
    parser = argparse.ArgumentParser(description="Package JIT KBC Solver Release Archive")
    parser.add_argument("--os", choices=["windows", "macos", "linux"], required=True, help="Target operating system")
    parser.add_argument("--artifact", required=True, help="Path to built executable")
    parser.add_argument("--root", default=".", help="Root directory of repository")
    args = parser.parse_args()

    project_root = os.path.abspath(args.root)
    artifact_path = os.path.abspath(args.artifact)
    package(args.os, artifact_path, project_root)

if __name__ == "__main__":
    main()
