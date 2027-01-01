// editorManager.js — Alpine component for the raw (Ace) editor.
// Kinds: html (with preview), css, js. Draft lives in custom.raw_builder.html;
// Deploy writes the page body and clears the draft.

async function editorFetch(method, url, body) {
    const opts = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
    if (body !== undefined) {
        opts.headers['Content-Type'] = 'application/json';
        opts.body = JSON.stringify(body);
    }
    const doFetch = window.csrfFetch || fetch;
    const response = await doFetch(url, opts);
    if (!response.ok) {
        let detail = 'HTTP ' + response.status;
        try {
            const payload = await response.json();
            if (payload && payload.detail) {
                detail = typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail);
            }
        } catch (e) { /* non-JSON error body */ }
        throw new Error(detail);
    }
    if (response.status === 204) return null;
    return response.json();
}

export default (slug, initialData = {}) => ({
    slug: slug,
    isProcessing: false,
    statusText: 'Ready',
    editor: null,
    pageType: 'html',   // 'html' | 'css' | 'js'
    pageTitle: '',
    publicUrl: '',
    dirty: false,
    _saving: false,

    // Layout State
    leftWidth: 50, // 50/50 split by default
    showPreview: true,
    dragType: null, // 'horizontal' only

    // Starter template for brand-new HTML pages
    defaults: {
        content: `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Page Title</title>
    <!-- Example: self-hosted Tailwind (zero network) -->
    <script src="/static/vendor/tailwind/tailwind.js"></script>
    <style>
        body { background-color: #f3f4f6; }
    </style>
</head>
<body class="p-10">
    <h1 class="text-3xl font-bold text-blue-600">Raw HTML Editor</h1>
    <p class="mt-2 text-gray-600">Edit everything in one file.</p>
</body>
</html>`
    },
    ...initialData,

    // ==========================================
    // UI / LAYOUT
    // ==========================================

    togglePreview() {
        this.showPreview = !this.showPreview;
        if (this.showPreview && this.leftWidth > 90) {
            this.leftWidth = 50;
        }
        if (this.showPreview) this.updatePreview();
    },

    startDrag(e) {
        this.dragType = 'horizontal';
        document.body.style.cursor = 'col-resize';
        e.preventDefault();
    },

    stopDrag() {
        this.dragType = null;
        document.body.style.cursor = 'default';
    },

    handleDrag(e) {
        if (this.dragType !== 'horizontal') return;
        const container = this.$refs.workspaceContainer;
        if (!container) return;
        const rect = container.getBoundingClientRect();
        let newWidth = ((e.clientX - rect.left) / rect.width) * 100;
        if (newWidth < 10) newWidth = 10;
        if (newWidth > 90) newWidth = 90;
        this.leftWidth = newWidth;
        if (this.editor) this.editor.resize();
    },

    // ==========================================
    // INITIALIZATION
    // ==========================================

    async init() {
        let page = null;
        try {
            page = await editorFetch('GET', '/api/pages/' + encodeURIComponent(this.slug));
        } catch (error) {
            console.error('Page load failed:', error);
            this.$store.notifications.error('Failed to load page', error.message || String(error));
        }

        this.pageType = page?.type || 'html';
        this.pageTitle = page?.title || this.slug;
        this.publicUrl = (this.pageType === 'css' ? '/css/' : this.pageType === 'js' ? '/js/' : '/') + this.slug;

        const aceMode = { html: 'html', css: 'css', js: 'javascript' }[this.pageType] || 'html';
        if (this.pageType !== 'html') this.showPreview = false;

        // Content precedence: draft -> deployed body -> starter template.
        // Never show the starter template on top of an already-deployed page.
        const draft = page?.custom?.raw_builder?.html;
        const hasDraft = typeof draft === 'string' && draft.length > 0;
        const hasBody = typeof page?.html === 'string' && page.html.length > 0;
        let initial = hasDraft ? draft : (hasBody ? page.html : this.defaults.content);
        if (!hasDraft && !hasBody) {
            if (this.pageType === 'css') initial = '/* CSS */\n';
            if (this.pageType === 'js') initial = '// JavaScript\n';
        }

        this.editor = window.AceService.init(this.$refs.mainEditor, aceMode, initial);
        this.editor.session.on('change', () => this.onChange());

        new ResizeObserver(() => { this.editor.resize(); }).observe(this.$refs.workspaceContainer);

        // Warn before leaving with unsaved edits.
        window.addEventListener('beforeunload', (e) => {
            if (!this.dirty) return;
            e.preventDefault();
            e.returnValue = '';
        });

        // Ctrl/Cmd+S saves the draft; Ctrl/Cmd+Enter re-renders the preview.
        window.addEventListener('keydown', (e) => {
            if (!(e.ctrlKey || e.metaKey)) return;
            const key = String(e.key).toLowerCase();
            if (key === 's') {
                e.preventDefault();
                this.syncAndRender();
            } else if (key === 'enter') {
                e.preventDefault();
                this.renderPreview();
            }
        });

        // Render the preview once on load; after that it only refreshes on demand.
        this.updatePreview();
    },

    onChange() {
        this.dirty = true;
        this.statusText = 'Unsaved changes';
    },

    // Manual preview refresh (toolbar button / Ctrl+Enter) — no auto-render while typing.
    renderPreview() {
        if (this.pageType !== 'html') return;
        this.updatePreview();
    },

    // ==========================================
    // SAVE DRAFT (custom.raw_builder.html — not public)
    // ==========================================

    async syncAndRender() {
        if (this.isProcessing) return;
        this.isProcessing = true;
        this.statusText = 'Saving...';
        const content = this.editor.getValue();

        try {
            const current = await editorFetch('GET', '/api/pages/' + encodeURIComponent(this.slug));
            const rawBuilder = current.custom?.raw_builder || {};

            await editorFetch('PUT', '/api/pages/' + encodeURIComponent(this.slug) + '/source', {
                custom: {
                    raw_builder: {
                        ...rawBuilder,
                        html: content
                    }
                }
            });

            this.dirty = false;
            this.statusText = 'Saved';
        } catch (e) {
            console.error('Save failed:', e);
            this.statusText = 'Save Failed';
            this.$store.notifications.error('Save failed', e.message || String(e));
        } finally {
            this.isProcessing = false;
        }
    },

    updatePreview() {
        if (this.pageType !== 'html') return;
        if (!this.$refs.previewFrame) return;
        this.$refs.previewFrame.srcdoc = this.editor.getValue();
    },

    // ==========================================
    // DEPLOY (writes the page body — public)
    // ==========================================

    async deployHtml() {
        if (this.isProcessing) return;
        if (this.dirty && !confirm('Deploy will publish the current editor content. Continue?')) return;

        this.isProcessing = true;
        this.statusText = 'Deploying...';

        try {
            const content = this.editor.getValue();
            const current = await editorFetch('GET', '/api/pages/' + encodeURIComponent(this.slug));
            const custom = { ...(current.custom || {}) };
            delete custom.raw_builder; // the deployed body is the source of truth now

            await editorFetch('PUT', '/api/pages/' + encodeURIComponent(this.slug) + '/source', { html: content });
            await editorFetch('PUT', '/api/pages/' + encodeURIComponent(this.slug) + '/source', { custom });

            this.dirty = false;
            this.statusText = 'Deployed';
            this.$store.notifications.success('Deployed', 'Published to ' + this.publicUrl);
        } catch (error) {
            console.error('Deploy failed:', error);
            this.statusText = 'Error';
            this.$store.notifications.error('Deploy failed', error.message || String(error));
        } finally {
            this.isProcessing = false;
        }
    }
});
