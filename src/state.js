// state.js — Single state store for the KBC Solver Web GUI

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
