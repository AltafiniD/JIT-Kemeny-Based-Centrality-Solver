// state.js — Single state store for the KBC Solver Web GUI

const urlParams = new URLSearchParams(window.location.search);
export const authToken = window.__KBC_AUTH_TOKEN__ || urlParams.get("token") || "";

export function getApiUrl(path) {
    if (!authToken) return path;
    const sep = path.includes("?") ? "&" : "?";
    return `${path}${sep}token=${encodeURIComponent(authToken)}`;
}

export const state = {
    logOpen: false,
    sseSource: null,
    currentStatus: "idle", // idle, running, done, error
    advancedOpen: false,
    faqOpen: false,
    fileGuideOpen: false,
    selectedFiles: [],
    isPathMode: false
};
