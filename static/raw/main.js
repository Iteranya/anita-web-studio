// 1. Import Alpine and Plugins (all vendored locally — no CDN)
import Alpine from '/static/vendor/alpine.esm.js';
import sort from '/static/vendor/alpine-sort.esm.js';

// 3. Import Your Logic
import notificationsStore from '/static/js/notifications.js';
import editorManager from './editorManager.js';
// ==========================================
// ACE CONFIGURATION & SERVICE
// ==========================================

// Ace is loaded as a classic script (/static/vendor/ace/ace.js) before this module.
const ACE_BASE = "/static/vendor/ace/";
if (window.ace) {
    ace.config.set('basePath', ACE_BASE);
    ace.config.set('modePath', ACE_BASE);
    ace.config.set('themePath', ACE_BASE);
    ace.config.set('workerPath', ACE_BASE);
}

// Global Helper to init editors cleanly in Alpine components
window.AceService = {
    init: (element, mode, value) => {
        const editor = ace.edit(element);
        editor.setTheme("ace/theme/tomorrow_night_eighties");
        editor.session.setMode(`ace/mode/${mode}`);
        editor.session.setUseWrapMode(true); // soft-wrap long lines
        editor.setShowPrintMargin(false);
        editor.setOptions({
            fontSize: "13px",
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
            useSoftTabs: true,
            tabSize: 2,
            showLineNumbers: true,
        });
        editor.setValue(value || "", -1); // -1 moves cursor to start
        return editor;
    }
};

// ==========================================
// ALPINE SETUP
// ==========================================

Alpine.plugin(sort);

Alpine.store('notifications', notificationsStore);
Alpine.store('ainaState', {
    isSaving: false
});
Alpine.data('editorManager', editorManager);
// Make Alpine global for debugging
window.Alpine = Alpine;

Alpine.start();

console.log("Anita JS: Started");