// fileHandler.js — Manages file dragging, dropzone triggers, and queue rendering
import { state, getApiUrl, authToken } from './state.js';

export function handleFilesSelection(files) {
    if (files.length === 0) return;
    const incomingAreNative = !!files[0].path;
    const existingAreNative = state.selectedFiles.length > 0 && !!state.selectedFiles[0].path;
    
    // Clear queue if mixing native local paths and browser File objects to avoid conflicts
    if (state.selectedFiles.length > 0 && incomingAreNative !== existingAreNative) {
        state.selectedFiles = [];
    }

    // Append files to selection list, preventing duplicate file names
    files.forEach(file => {
        if (!state.selectedFiles.some(f => f.name === file.name)) {
            state.selectedFiles.push(file);
        }
    });
    renderFileList();
}

export function renderFileList() {
    const container = document.getElementById("file_list_container");
    const fileStatus = document.getElementById("file_status");
    const dropzone = document.getElementById("dropzone");
    
    if (!container || !fileStatus || !dropzone) return;
    container.innerHTML = "";

    if (state.selectedFiles.length === 0) {
        fileStatus.style.display = "none";
        dropzone.style.display = "flex";
        return;
    }

    state.selectedFiles.forEach((file, index) => {
        let sizeStr = "";
        if (file.size < 1024 * 1024) {
            sizeStr = (file.size / 1024).toFixed(1) + " KB";
        } else {
            sizeStr = (file.size / (1024 * 1024)).toFixed(1) + " MB";
        }

        const card = document.createElement("div");
        card.className = "file-status-card";
        card.style.marginTop = "0px";
        card.innerHTML = `
            <div class="file-info">
                <svg class="file-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"
                    stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width: 18px; height: 18px;">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                    <polyline points="14 2 14 8 20 8"></polyline>
                    <line x1="16" y1="13" x2="8" y2="13"></line>
                    <line x1="16" y1="17" x2="8" y2="17"></line>
                </svg>
                <div class="file-details">
                    <span class="file-name" style="font-size: 0.8rem;">${file.name}</span>
                    <span class="file-size" style="font-size: 0.68rem; margin-top: 1px;">${sizeStr}</span>
                </div>
            </div>
            <button type="button" class="btn-remove-file" data-index="${index}">
                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"
                    stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
                    style="width: 14px; height: 14px;">
                    <line x1="18" y1="6" x2="6" y2="18"></line>
                    <line x1="6" y1="6" x2="18" y2="18"></line>
                </svg>
            </button>
        `;
        container.appendChild(card);
    });

    dropzone.style.display = "none";
    fileStatus.style.display = "flex";
}

export function removeFileFromQueue(e, index) {
    if (e) e.stopPropagation();
    state.selectedFiles.splice(index, 1);
    const filePicker = document.getElementById("file_picker");
    if (filePicker) filePicker.value = ""; // Clear picker value
    renderFileList();
}

document.addEventListener("DOMContentLoaded", () => {
    const dropzone = document.getElementById("dropzone");
    const filePicker = document.getElementById("file_picker");
    const togglePathMode = document.getElementById("toggle_path_mode");
    const pathInputGroup = document.getElementById("path_input_group");
    const fileStatus = document.getElementById("file_status");
    const fileListContainer = document.getElementById("file_list_container");

    if (fileListContainer) {
        fileListContainer.addEventListener("click", (e) => {
            const removeBtn = e.target.closest(".btn-remove-file");
            if (removeBtn) {
                e.stopPropagation();
                const index = parseInt(removeBtn.getAttribute("data-index"), 10);
                removeFileFromQueue(e, index);
            }
        });
    }

    if (dropzone && filePicker) {
        let isDialogOpen = false;

        // Click on dropzone to browse — uses native Python filedialog landing in datasets/
        dropzone.addEventListener("click", (e) => {
            e.stopPropagation();
            if (isDialogOpen) return;
            isDialogOpen = true;

            fetch(getApiUrl("/select_files"), {
                headers: { "X-KBC-Auth": authToken }
            })
                .then(res => res.json())
                .then(data => {
                    isDialogOpen = false;
                    if (data && data.success) {
                        if (data.files && data.files.length > 0) {
                            handleFilesSelection(data.files);
                        }
                        // user cancelled — success but empty files, do nothing
                    } else {
                        console.warn("Backend filedialog unavailable, using browser default:", data ? data.error : "Unknown error");
                        filePicker.click();
                    }
                })
                .catch(err => {
                    isDialogOpen = false;
                    console.error("Local file dialog request failed, falling back to browser dialog:", err);
                    filePicker.click();
                });
        });

        // File selected via picker
        filePicker.addEventListener("change", (e) => {
            if (e.target.files.length > 0) {
                handleFilesSelection(Array.from(e.target.files));
            }
        });

        // Drag & Drop events
        ["dragenter", "dragover"].forEach(eventName => {
            dropzone.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropzone.classList.add("dragover");
            }, false);
        });

        ["dragleave", "drop"].forEach(eventName => {
            dropzone.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropzone.classList.remove("dragover");
            }, false);
        });

        dropzone.addEventListener("drop", (e) => {
            const dt = e.dataTransfer;
            const files = dt.files;
            if (files.length > 0) {
                handleFilesSelection(Array.from(files));
            }
        });
    }

    // Toggle path mode
    if (togglePathMode) {
        togglePathMode.addEventListener("click", (e) => {
            e.preventDefault();
            state.isPathMode = !state.isPathMode;
            if (state.isPathMode) {
                dropzone.style.display = "none";
                fileStatus.style.display = "none";
                pathInputGroup.style.display = "block";
                togglePathMode.textContent = "Or drag & drop/browse spatial files";
            } else {
                pathInputGroup.style.display = "none";
                togglePathMode.textContent = "Or specify absolute local file path";
                if (state.selectedFiles.length > 0) {
                    fileStatus.style.display = "flex";
                } else {
                    dropzone.style.display = "flex";
                }
            }
        });
    }
});
