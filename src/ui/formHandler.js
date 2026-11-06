// formHandler.js — Intercepts KBC form submission and forwards request payloads
import { state, getApiUrl, authToken } from './state.js';
import { startLogsStream } from './sseStream.js';
import { toggleLog } from './drawerUI.js';

document.addEventListener("DOMContentLoaded", () => {
    const solveForm = document.getElementById("solve-form");
    const inputFilePath = document.getElementById("input_file_path");

    if (solveForm) {
        solveForm.addEventListener("submit", (e) => {
            e.preventDefault();

            const useReduction = document.getElementById("reduced-true").checked;
            const regExponent = parseInt(document.getElementById("reg_factor_slider").value) || -5;
            const regFactor = Math.pow(10, regExponent);
            const normalizeVal = document.getElementById("normalize-true").checked;
            let requestPromise;

            if (state.isPathMode) {
                const pathVal = inputFilePath.value.trim();
                if (!pathVal) {
                    alert("Please provide a valid absolute file path.");
                    return;
                }
                const params = {
                    input_file: pathVal,
                    use_reduction: useReduction,
                    reg: regFactor,
                    normalize: normalizeVal
                };

                requestPromise = fetch(getApiUrl("/run"), {
                    method: "POST",
                    headers: { 
                        "Content-Type": "application/json",
                        "X-KBC-Auth": authToken
                    },
                    body: JSON.stringify(params)
                });
            } else {
                if (state.selectedFiles.length === 0) {
                    alert("Please select or drop at least one spatial file first.");
                    return;
                }

                const allHavePaths = state.selectedFiles.every(f => f.path);
                if (allHavePaths) {
                    const pathVal = state.selectedFiles.map(f => f.path).join(";");
                    const params = {
                        input_file: pathVal,
                        use_reduction: useReduction,
                        reg: regFactor,
                        normalize: normalizeVal
                    };

                    requestPromise = fetch(getApiUrl("/run"), {
                        method: "POST",
                        headers: { 
                            "Content-Type": "application/json",
                            "X-KBC-Auth": authToken
                        },
                        body: JSON.stringify(params)
                    });
                } else {
                    const formData = new FormData();
                    state.selectedFiles.forEach(file => {
                        formData.append("files", file); // Send under "files" array
                    });
                    formData.append("use_reduction", useReduction);
                    formData.append("reg", regFactor);
                    formData.append("normalize", normalizeVal);

                    requestPromise = fetch(getApiUrl("/run"), {
                        method: "POST",
                        headers: {
                            "X-KBC-Auth": authToken
                        },
                        body: formData
                    });
                }
            }

            const submitBtn = document.getElementById("submit-btn");
            if (submitBtn) submitBtn.disabled = true;
            
            const logsContainer = document.getElementById("terminal-logs");
            if (logsContainer) {
                logsContainer.innerHTML = `<div style="color: var(--muted); font-style: italic;">&gt; Initializing background processes...</div>`;
            }

            // Expand terminal immediately on submit
            if (!state.logOpen) toggleLog();

            requestPromise
                .then(res => {
                    if (!res.ok) {
                        return res.json().then(d => { throw new Error(d.error || "Execution failed") });
                    }
                    return res.json();
                })
                .then(data => {
                    startLogsStream();
                })
                .catch(err => {
                    alert("Error starting pipeline: " + err.message);
                    if (submitBtn) submitBtn.disabled = false;
                });
        });
    }
});
