// Unified in-app toast notification system routed through #toast-container.

const TOAST_DEFAULT_DURATION_MS = 5000;
const VALID_TOAST_TYPES = new Set(['info', 'success', 'warning', 'error']);

function getToastContainer() {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.className = 'toast-container';
        container.setAttribute('aria-live', 'polite');
        container.setAttribute('aria-atomic', 'false');
        document.body.appendChild(container);
    }
    return container;
}

/**
 * Display a transient toast notification in #toast-container.
 *
 * @param {string} message - Notification text to display.
 * @param {object} [options]
 * @param {'info'|'success'|'warning'|'error'} [options.type='info']
 * @param {number} [options.duration] - Auto-dismiss delay in ms (0 = sticky).
 * @param {number} [options.durationMs] - Alias for options.duration.
 * @param {Function} [options.onClick] - Optional click handler for clickable toasts.
 */
export function showToast(message, options) {
    if (!message) return;
    const opts = options || {};
    const type = VALID_TOAST_TYPES.has(opts.type) ? opts.type : 'info';
    const rawDuration = typeof opts.duration === 'number'
        ? opts.duration
        : (typeof opts.durationMs === 'number' ? opts.durationMs : TOAST_DEFAULT_DURATION_MS);
    const durationMs = rawDuration;
    const container = getToastContainer();

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.dataset.toastType = type;
    toast.setAttribute('role', type === 'error' ? 'alert' : 'status');

    const msgEl = document.createElement('span');
    msgEl.className = 'toast-message';
    msgEl.textContent = message;

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'toast-close';
    closeBtn.setAttribute('aria-label', 'Dismiss notification');
    closeBtn.textContent = '\u00d7';

    toast.appendChild(msgEl);
    toast.appendChild(closeBtn);
    container.appendChild(toast);

    let dismissed = false;
    let dismissTimer = null;

    const dismiss = () => {
        if (dismissed) return;
        dismissed = true;
        if (dismissTimer) {
            clearTimeout(dismissTimer);
            dismissTimer = null;
        }
        toast.classList.remove('toast-visible');
        setTimeout(() => {
            if (toast.parentNode) toast.parentNode.removeChild(toast);
        }, 220);
    };

    closeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        dismiss();
    });

    if (typeof opts.onClick === 'function') {
        toast.classList.add('toast-clickable');
        toast.addEventListener('click', () => {
            dismiss();
            opts.onClick();
        });
    }

    requestAnimationFrame(() => {
        toast.classList.add('toast-visible');
    });

    if (durationMs > 0) {
        dismissTimer = setTimeout(dismiss, durationMs);
    }
}
