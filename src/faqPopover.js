// faqPopover.js — Manages FAQ and File Guide popovers state and click/keypress event listeners
import { state } from './state.js';

export function updatePopoversState() {
    const faqPopover = document.getElementById("faq-popover");
    const fileGuidePopover = document.getElementById("file-guide-popover");
    
    if (faqPopover) {
        faqPopover.classList.toggle("open", state.faqOpen);
    }
    if (fileGuidePopover) {
        fileGuidePopover.classList.toggle("open", state.fileGuideOpen);
    }
    
    const container = document.querySelector(".container");
    if (container) {
        container.classList.toggle("shift-left", state.faqOpen || state.fileGuideOpen);
    }
}

export function toggleFaq(e) {
    if (e) e.stopPropagation();
    state.faqOpen = !state.faqOpen;
    state.fileGuideOpen = false;
    updatePopoversState();
}

export function toggleFileGuide(e) {
    if (e) e.stopPropagation();
    state.fileGuideOpen = !state.fileGuideOpen;
    state.faqOpen = false;
    updatePopoversState();
}

document.addEventListener("DOMContentLoaded", () => {
    // Dynamically bind triggers
    const faqBtn = document.getElementById("faq-btn");
    if (faqBtn) {
        faqBtn.addEventListener("click", toggleFaq);
    }
    
    const fileGuideBtn = document.getElementById("file-guide-btn");
    if (fileGuideBtn) {
        fileGuideBtn.addEventListener("click", toggleFileGuide);
    }

    // Close on click outside popovers or Escape key
    document.addEventListener("click", (e) => {
        let changed = false;
        
        if (state.faqOpen && !document.getElementById("faq-popover").contains(e.target)
            && !e.target.closest("#faq-btn")) {
            state.faqOpen = false;
            changed = true;
        }
        
        if (state.fileGuideOpen && !document.getElementById("file-guide-popover").contains(e.target)
            && !e.target.closest("#file-guide-btn")) {
            state.fileGuideOpen = false;
            changed = true;
        }
        
        if (changed) {
            updatePopoversState();
        }
    });

    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && (state.faqOpen || state.fileGuideOpen)) {
            state.faqOpen = false;
            state.fileGuideOpen = false;
            updatePopoversState();
        }
    });
});
