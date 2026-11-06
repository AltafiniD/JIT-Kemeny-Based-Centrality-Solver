// drawerUI.js — Handles progress log drawer, advanced configuration card, and output folder triggers
import { state, getApiUrl, authToken } from './state.js';

export function toggleLog() {
    state.logOpen = !state.logOpen;
    const term = document.getElementById("terminal-drawer");
    const chevron = document.getElementById("chevron");
    const targetChevron = chevron || document.getElementById("drawer-chevron");

    if (state.logOpen) {
        term.classList.add("open");
        if (targetChevron) targetChevron.classList.add("open");
    } else {
        term.classList.remove("open");
        if (targetChevron) targetChevron.classList.remove("open");
    }
}

export function toggleAdvancedOptions() {
    state.advancedOpen = !state.advancedOpen;
    const content = document.getElementById("advanced-content");
    const chevron = document.getElementById("advanced-chevron");
    const card = document.getElementById("advanced-card");
    if (state.advancedOpen) {
        content.classList.add("open");
        chevron.classList.add("open");
        card.style.background = "rgba(255, 255, 255, 0.03)";
    } else {
        content.classList.remove("open");
        chevron.classList.remove("open");
        card.style.background = "rgba(255, 255, 255, 0.015)";
    }
}

export function toggleFullscreen() {
    if (!document.fullscreenElement) {
        document.documentElement.requestFullscreen().catch(err => {
            console.error(`Error attempting to enable fullscreen: ${err.message}`);
        });
    } else {
        document.exitFullscreen();
    }
}

export function openOutputsFolder() {
    const btn = document.getElementById("open-outputs-btn");
    if (!btn) return;
    btn.disabled = true;
    fetch(getApiUrl("/open_outputs"), {
        headers: { "X-KBC-Auth": authToken }
    })
        .then(res => {
            if (!res.ok) {
                throw new Error(`HTTP error ${res.status}`);
            }
            return res.json();
        })
        .then(data => {
            btn.disabled = false;
            if (data.status !== "success") {
                alert("Error opening outputs folder: " + data.error);
            }
        })
        .catch(err => {
            btn.disabled = false;
            alert("Failed to connect to server: " + err.message);
        });
}

export function openDatasetsFolder(btnElement) {
    const btn = btnElement || document.getElementById("open-datasets-btn");
    if (btn) btn.disabled = true;
    fetch(getApiUrl("/open_datasets"), {
        headers: { "X-KBC-Auth": authToken }
    })
        .then(res => {
            if (!res.ok) {
                throw new Error(`HTTP error ${res.status}`);
            }
            return res.json();
        })
        .then(data => {
            if (btn) btn.disabled = false;
            if (data.status !== "success") {
                alert("Error opening datasets folder: " + data.error);
            }
        })
        .catch(err => {
            if (btn) btn.disabled = false;
            alert("Failed to connect to server: " + err.message);
        });
}

document.addEventListener("DOMContentLoaded", () => {
    // Dynamically bind interactive controls
    const logoContainer = document.getElementById("logo-container");
    if (logoContainer) {
        logoContainer.addEventListener("click", toggleFullscreen);
    }

    const openOutputsBtn = document.getElementById("open-outputs-btn");
    if (openOutputsBtn) {
        openOutputsBtn.addEventListener("click", openOutputsFolder);
    }

    const openDatasetsLink = document.getElementById("open-datasets-link");
    if (openDatasetsLink) {
        openDatasetsLink.addEventListener("click", (e) => {
            e.preventDefault();
            openDatasetsFolder(openDatasetsLink);
        });
    }

    const advancedHeader = document.getElementById("advanced-header");
    if (advancedHeader) {
        advancedHeader.addEventListener("click", toggleAdvancedOptions);
    }

    const progressRow = document.getElementById("progress-row");
    if (progressRow) {
        progressRow.addEventListener("click", toggleLog);
    }

    // Sync regularization factor slider with value display text
    const regSlider = document.getElementById("reg_factor_slider");
    const regDisplay = document.getElementById("reg_factor_display");
    if (regSlider && regDisplay) {
        regSlider.addEventListener("input", function () {
            regDisplay.textContent = `1e${this.value}`;
        });
    }
});
