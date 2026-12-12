// Accessible in-app confirmation modal replacing native browser confirm dialogs.

let activeConfirm = null;

export function isConfirmOpen() {
    return activeConfirm !== null;
}

export function cancelConfirm() {
    if (activeConfirm) {
        activeConfirm.finish(false);
    }
}

/**
 * Show the styled, accessible in-app confirmation dialog.
 *
 * @param {object} [options]
 * @param {string} [options.title='Confirm Action']
 * @param {string} [options.message='']
 * @param {string} [options.confirmLabel='Confirm']
 * @param {string} [options.cancelLabel='Cancel']
 * @param {boolean} [options.danger=true]
 * @returns {Promise<boolean>}
 */
export function showConfirm({
    title = 'Confirm Action',
    message = '',
    confirmLabel = 'Confirm',
    cancelLabel = 'Cancel',
    danger = true,
} = {}) {
    if (activeConfirm) {
        activeConfirm.finish(false);
    }

    const overlay = document.getElementById('confirm-modal-overlay');
    const titleEl = document.getElementById('confirm-modal-title');
    const messageEl = document.getElementById('confirm-modal-message');
    const confirmBtn = document.getElementById('confirm-modal-confirm-btn');
    const cancelBtn = document.getElementById('confirm-modal-cancel-btn');
    const closeBtn = document.getElementById('confirm-modal-close');

    if (!overlay || !titleEl || !messageEl || !confirmBtn || !cancelBtn || !closeBtn) {
        return Promise.resolve(false);
    }

    const previousFocus = document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;

    titleEl.textContent = title;
    messageEl.textContent = message;
    confirmBtn.textContent = confirmLabel;
    cancelBtn.textContent = cancelLabel;
    confirmBtn.className = danger ? 'btn-danger' : 'btn-primary';

    return new Promise((resolve) => {
        let settled = false;

        const finish = (result) => {
            if (settled) return;
            settled = true;
            activeConfirm = null;
            overlay.classList.remove('open');
            confirmBtn.removeEventListener('click', onConfirm);
            cancelBtn.removeEventListener('click', onCancel);
            closeBtn.removeEventListener('click', onCancel);
            overlay.removeEventListener('click', onBackdropClick);
            document.removeEventListener('keydown', onKeyDown, true);
            if (previousFocus && previousFocus.isConnected) {
                previousFocus.focus();
            }
            resolve(result);
        };

        const onConfirm = () => finish(true);
        const onCancel = () => finish(false);
        const onBackdropClick = (e) => {
            if (e.target === overlay) finish(false);
        };
        const onKeyDown = (e) => {
            if (e.key === 'Escape') {
                e.preventDefault();
                e.stopPropagation();
                finish(false);
                return;
            }
            if (e.key === 'Tab') {
                const focusables = [closeBtn, cancelBtn, confirmBtn];
                const currentIdx = focusables.indexOf(document.activeElement);
                if (e.shiftKey) {
                    if (currentIdx <= 0) {
                        e.preventDefault();
                        focusables[focusables.length - 1].focus();
                    }
                } else if (currentIdx === -1 || currentIdx === focusables.length - 1) {
                    e.preventDefault();
                    focusables[0].focus();
                }
            }
        };

        activeConfirm = { finish };

        confirmBtn.addEventListener('click', onConfirm);
        cancelBtn.addEventListener('click', onCancel);
        closeBtn.addEventListener('click', onCancel);
        overlay.addEventListener('click', onBackdropClick);
        document.addEventListener('keydown', onKeyDown, true);

        overlay.classList.add('open');
        const initialFocus = danger ? cancelBtn : confirmBtn;
        requestAnimationFrame(() => {
            if (!settled) initialFocus.focus();
        });
    });
}
