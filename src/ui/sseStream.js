// sseStream.js — Receives Server-Sent Events (SSE) updates and renders progress metrics
import { state, getApiUrl, authToken } from './state.js';
import { toggleLog } from './drawerUI.js';

export function startLogsStream() {
    if (state.sseSource) state.sseSource.close();

    state.sseSource = new EventSource(getApiUrl("/stream_logs"));
    const logsContainer = document.getElementById("terminal-logs");
    const barFill = document.getElementById("bar-fill");
    const icoIcon = document.getElementById("ico-icon");
    const statusLabel = document.getElementById("status-label");
    const pctVal = document.getElementById("pct-val");
    const subLabelVal = document.getElementById("sublabel-val");
    const ctrlBtn = document.getElementById("ctrl-btn");

    state.currentStatus = "running";
    if (statusLabel) statusLabel.textContent = "RUNNING";
    if (icoIcon) icoIcon.classList.add("running");
    if (barFill) barFill.className = "progress-bar-fill running";
    if (ctrlBtn) {
        ctrlBtn.textContent = "Cancel";
        ctrlBtn.disabled = false;
        ctrlBtn.className = "controls-btn";
        ctrlBtn.onclick = resetDrawer;
    }

    let currentPhase = "";

    state.sseSource.onopen = function () {
        if (logsContainer) logsContainer.innerHTML = "";
        currentPhase = "";
    };

    state.sseSource.onmessage = function (e) {
        const data = JSON.parse(e.data);

        // Update Progress Drawer metadata
        if (pctVal) pctVal.textContent = data.progress.toFixed(1) + "%";
        if (barFill) barFill.style.width = data.progress + "%";
        if (statusLabel) statusLabel.textContent = data.progressLabel.toUpperCase();
        if (subLabelVal) subLabelVal.textContent = data.progressSubLabel;

        const labelColorMap = {
            "idle": "var(--muted)",
            "running": "var(--accent)",
            "ingestion": "var(--accent)",
            "preparation": "var(--accent)",
            "kbc solve": "var(--accent)",
            "export": "var(--accent)",
            "done": "var(--done)",
            "error": "var(--error)"
        };

        const col = labelColorMap[data.progressLabel.toLowerCase()] || "var(--accent)";
        if (pctVal) pctVal.style.color = col;

        // If log line is present, render it
        if (data.type === "log" && data.line && logsContainer) {
            const l = data.line;

            // Render Phase headers
            if (l.isNewPhase) {
                const phaseDiv = document.createElement("div");
                phaseDiv.className = "log-phase-header";
                phaseDiv.textContent = l.phase;
                logsContainer.appendChild(phaseDiv);
                currentPhase = l.phase;
            }

            const lineDiv = document.createElement("div");
            lineDiv.className = "log-line";

            if (l.isTick) {
                lineDiv.innerHTML = `
                    <span class="log-ts">${l.ts}</span>
                    <span class="log-text tick">${l.text}</span>
                `;
            } else {
                let textColor = 'inherit';
                if (l.level === 'ERROR') {
                    textColor = 'var(--error)';
                } else if (l.level === 'WARN' || l.level === 'WARNING') {
                    textColor = 'var(--warn)';
                }
                lineDiv.innerHTML = `
                    <span class="log-ts">${l.ts}</span>
                    <span class="log-level ${l.level}">${l.level}</span>
                    <span class="log-text" style="color: ${textColor}">${l.text}</span>
                `;
            }

            logsContainer.appendChild(lineDiv);
            logsContainer.scrollTop = logsContainer.scrollHeight;
        }

        // Handle finalization states
        if (data.status === "done") {
            state.currentStatus = "done";
            state.sseSource.close();
            if (icoIcon) icoIcon.classList.remove("running");
            if (barFill) barFill.className = "progress-bar-fill done";
            const submitBtn = document.getElementById("submit-btn");
            if (submitBtn) submitBtn.disabled = false;

            if (ctrlBtn) {
                ctrlBtn.textContent = "CLOSE";
                ctrlBtn.className = "controls-btn done";
                ctrlBtn.onclick = resetDrawer;
            }
        } else if (data.status === "error") {
            state.currentStatus = "error";
            state.sseSource.close();
            if (icoIcon) icoIcon.classList.remove("running");
            if (barFill) barFill.className = "progress-bar-fill error";
            const submitBtn = document.getElementById("submit-btn");
            if (submitBtn) submitBtn.disabled = false;

            if (ctrlBtn) {
                ctrlBtn.textContent = "CLOSE";
                ctrlBtn.className = "controls-btn";
                ctrlBtn.onclick = resetDrawer;
            }
        }
    };

    state.sseSource.onerror = function () {
        if (state.currentStatus !== "running") {
            state.sseSource.close();
        }
    };
}

export function resetDrawer() {
    fetch(getApiUrl("/reset"), { 
        method: "POST",
        headers: { "X-KBC-Auth": authToken }
    })
        .then(res => res.json())
        .then(data => {
            const logsContainer = document.getElementById("terminal-logs");
            const barFill = document.getElementById("bar-fill");
            const icoIcon = document.getElementById("ico-icon");
            const statusLabel = document.getElementById("status-label");
            const pctVal = document.getElementById("pct-val");
            const subLabelVal = document.getElementById("sublabel-val");
            const ctrlBtn = document.getElementById("ctrl-btn");
            const filePicker = document.getElementById("file_picker");

            state.selectedFiles = [];
            if (filePicker) filePicker.value = "";
            
            // Dynamically import to avoid circular dependency
            import('./fileHandler.js').then(m => m.renderFileList());

            state.currentStatus = "idle";
            if (statusLabel) statusLabel.textContent = "IDLE";
            if (icoIcon) icoIcon.classList.remove("running");
            if (barFill) {
                barFill.style.width = "0%";
                barFill.className = "progress-bar-fill";
            }
            if (pctVal) {
                pctVal.textContent = "0.0%";
                pctVal.style.color = "var(--muted)";
            }
            if (subLabelVal) subLabelVal.textContent = "Waiting for run...";
            if (logsContainer) {
                logsContainer.innerHTML = `<div style="color: var(--muted); font-style: italic; opacity: 0.5;">&gt; Waiting for engine initialization...</div>`;
            }

            if (ctrlBtn) {
                ctrlBtn.textContent = "Cancel";
                ctrlBtn.disabled = true;
                ctrlBtn.className = "controls-btn";
                ctrlBtn.onclick = null;
            }

            if (state.logOpen) toggleLog();
        });
}

document.addEventListener("DOMContentLoaded", () => {
    const ctrlBtn = document.getElementById("ctrl-btn");
    if (ctrlBtn) {
        ctrlBtn.addEventListener("click", resetDrawer);
    }
});
