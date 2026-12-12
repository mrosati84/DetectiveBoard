// Card rendering, creation modal, and side edit panel.

import {
    state,
    CARD_COLORS,
    getColorEntry,
    setFormError,
    clearCreateCardError,
    clearEditCardError,
    validateImageSize,
    getErrorMessage,
    authHeaders,
    escHtml,
    updateEmptyBoardState,
} from './state.js';
import { computeNewItemPosition, updateFitButtonState } from '../viewport.js';
import { getItemZIndex, insertCanvasItemInOrder } from './stacking.js';
import { makeDraggable } from './drag.js';
import { applyItemDimensions, makeResizable } from './resize.js';
import { renderConnections } from './yarn.js';
import { handleUnauthorized } from './modals.js';
import { showToast } from './toast.js';
import { updateExportButton } from '../export.js';

export function addCard(cardData) {
    const card = { ...cardData, z_index: getItemZIndex(cardData) };
    card.el = createCardElement(card);
    insertCanvasItemInOrder(card.el, card, 'card');
    state.cards.push(card);
    updateEmptyBoardState();
    updateExportButton();
    return card;
}

export function createCardElement(card) {
    const el = document.createElement('div');
    el.className = 'card';
    if (card.inactive) el.classList.add('card-inactive');
    el.style.left = card.pos_x + 'px';
    el.style.top = card.pos_y + 'px';
    el.dataset.id = card.id;

    const colorEntry = getColorEntry(card.color);
    el.style.background = colorEntry.bg;
    if (colorEntry.dark) el.classList.add('card-dark');

    const pinPos = card.pin_position || 'center';
    const colorDotsHtml = CARD_COLORS.map(c => {
        const isActive = (card.color || '') === c.value;
        return `<button type="button" class="card-color-dot${isActive ? ' active' : ''}" data-color="${c.value}" style="--dot-bg:${c.bg};" title="${c.label}" aria-label="Card color: ${c.label}" aria-pressed="${isActive ? 'true' : 'false'}"></button>`;
    }).join('');

    el.innerHTML = `
        <div class="card-pin pin-${pinPos}"></div>
        <div class="card-colors">${colorDotsHtml}</div>
        <div class="card-content">
            <div class="card-title">${escHtml(card.title)}</div>
            ${card.description ? `<div class="card-description">${escHtml(card.description)}</div>` : ''}
            ${card.image_path ? `<img src="${card.image_path}" class="card-image" alt="">` : ''}
        </div>
    `;

    el.addEventListener('dblclick', (e) => {
        if (e.target.closest('.resize-handle')) return;
        e.stopPropagation();
        openEditPanel(card);
    });

    el.querySelectorAll('.card-color-dot').forEach(dot => {
        dot.addEventListener('mousedown', e => e.stopPropagation());
        dot.addEventListener('dblclick', e => e.stopPropagation());
        dot.addEventListener('click', async (e) => {
            e.stopPropagation();
            const newColor = dot.dataset.color;
            if ((card.color || '') === newColor) return;
            const prevColor = card.color;
            card.color = newColor || null;
            applyCardColor(card);
            try {
                const res = await fetch(`/api/cards/${card.id}`, {
                    method: 'PUT',
                    headers: authHeaders({ 'Content-Type': 'application/json' }),
                    body: JSON.stringify({ color: card.color }),
                });
                if (res.status === 401) { handleUnauthorized(); return; }
                if (!res.ok) {
                    card.color = prevColor;
                    applyCardColor(card);
                    showToast(await getErrorMessage(res, 'Failed to update card color.'), { type: 'error' });
                }
            } catch (_) {
                card.color = prevColor;
                applyCardColor(card);
                showToast('Network error while updating card color.', { type: 'error' });
            }
        });
    });

    applyItemDimensions(el, card);
    makeDraggable(el, card);
    makeResizable(el, card, 'card');
    return el;
}

export function applyCardColor(card) {
    const colorEntry = getColorEntry(card.color);
    card.el.style.background = colorEntry.bg;
    card.el.classList.toggle('card-dark', colorEntry.dark);
    card.el.querySelectorAll('.card-color-dot').forEach(dot => {
        const isActive = dot.dataset.color === (card.color || '');
        dot.classList.toggle('active', isActive);
        dot.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });
}

let isCreatingCard = false;
let isSavingEditCard = false;
const uploadObjectUrls = new Map();

function formatFileSize(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function revokeUploadUrl(inputId) {
    const existing = uploadObjectUrls.get(inputId);
    if (existing) {
        URL.revokeObjectURL(existing);
        uploadObjectUrls.delete(inputId);
    }
}

export function resetUploadDropzone(inputId) {
    revokeUploadUrl(inputId);
    const input = document.getElementById(inputId);
    if (input) input.value = '';
    const dropzone = document.querySelector(`.upload-dropzone[data-upload-dropzone="${inputId}"]`);
    if (!dropzone) return;
    dropzone.classList.remove('is-dragover', 'has-file');
    const area = dropzone.querySelector('.upload-dropzone-area');
    const preview = document.getElementById(`${inputId}-preview`);
    const thumb = document.getElementById(`${inputId}-preview-thumb`);
    const nameEl = document.getElementById(`${inputId}-preview-name`);
    const sizeEl = document.getElementById(`${inputId}-preview-size`);
    if (area) area.hidden = false;
    if (preview) preview.hidden = true;
    if (thumb) thumb.src = '';
    if (nameEl) nameEl.textContent = '';
    if (sizeEl) sizeEl.textContent = '';
}

export function clearUploadInput(inputId) {
    if (!inputId) return;
    resetUploadDropzone(inputId);
    if (inputId === 'card-image') {
        clearCreateCardError();
    } else if (inputId === 'edit-card-image') {
        clearEditCardError();
    }
}

function syncUploadPreview(inputId) {
    const input = document.getElementById(inputId);
    const dropzone = document.querySelector(`.upload-dropzone[data-upload-dropzone="${inputId}"]`);
    if (!input || !dropzone) return;

    const file = input.files && input.files[0];
    if (!file) {
        resetUploadDropzone(inputId);
        return;
    }

    const errorId = inputId === 'card-image' ? 'card-form-error' : 'edit-card-form-error';
    setFormError(errorId, '');
    validateImageSize(inputId, errorId);

    revokeUploadUrl(inputId);
    const objectUrl = URL.createObjectURL(file);
    uploadObjectUrls.set(inputId, objectUrl);

    const area = dropzone.querySelector('.upload-dropzone-area');
    const preview = document.getElementById(`${inputId}-preview`);
    const thumb = document.getElementById(`${inputId}-preview-thumb`);
    const nameEl = document.getElementById(`${inputId}-preview-name`);
    const sizeEl = document.getElementById(`${inputId}-preview-size`);

    if (thumb) thumb.src = objectUrl;
    if (nameEl) nameEl.textContent = file.name;
    if (sizeEl) sizeEl.textContent = formatFileSize(file.size);
    if (area) area.hidden = true;
    if (preview) preview.hidden = false;
    dropzone.classList.add('has-file');
}

export function initUploadDropzones() {
    document.querySelectorAll('.upload-dropzone[data-upload-dropzone]').forEach((dropzone) => {
        const inputId = dropzone.dataset.uploadDropzone;
        const input = document.getElementById(inputId);
        if (!input) return;

        input.addEventListener('change', () => {
            syncUploadPreview(inputId);
        });

        ['dragenter', 'dragover'].forEach((evtName) => {
            dropzone.addEventListener(evtName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropzone.classList.add('is-dragover');
            });
        });

        ['dragleave', 'dragend'].forEach((evtName) => {
            dropzone.addEventListener(evtName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                if (!dropzone.contains(e.relatedTarget)) {
                    dropzone.classList.remove('is-dragover');
                }
            });
        });

        dropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropzone.classList.remove('is-dragover');
            const files = e.dataTransfer && e.dataTransfer.files;
            if (!files || files.length === 0) return;
            try {
                const dt = new DataTransfer();
                dt.items.add(files[0]);
                input.files = dt.files;
            } catch (_) {
                // Fallback if DataTransfer is unavailable.
            }
            syncUploadPreview(inputId);
        });
    });
}

export async function onCreateCard(e) {
    e.preventDefault();
    if (!state.currentBoardId || isCreatingCard) return;

    const form = e.target;
    clearCreateCardError();
    if (!validateImageSize('card-image', 'card-form-error')) return;

    const submitBtn = document.getElementById('card-submit-btn') || form.querySelector('button[type="submit"]');
    const originalLabel = submitBtn ? submitBtn.textContent : 'Create Card';
    isCreatingCard = true;
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.setAttribute('aria-busy', 'true');
        submitBtn.textContent = 'Creating…';
    }

    const fd = new FormData(form);

    let x, y;
    if (state.pendingCreatePos) {
        x = state.pendingCreatePos.x;
        y = state.pendingCreatePos.y;
    } else {
        const pos = computeNewItemPosition(210, 130);
        x = pos.x;
        y = pos.y;
    }
    fd.append('pos_x', x.toFixed(0));
    fd.append('pos_y', y.toFixed(0));

    try {
        const res = await fetch(`/api/boards/${state.currentBoardId}/cards`, {
            method: 'POST',
            headers: authHeaders(),
            body: fd,
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            const errMsg = await getErrorMessage(res, 'Unable to create card.');
            setFormError('card-form-error', errMsg);
            showToast(errMsg, { type: 'error' });
            return;
        }

        const cardData = await res.json();
        closeModal();
        addCard(cardData);
        updateFitButtonState();
    } catch (_) {
        const errMsg = 'Network error while creating card.';
        setFormError('card-form-error', errMsg);
        showToast(errMsg, { type: 'error' });
    } finally {
        isCreatingCard = false;
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.removeAttribute('aria-busy');
            submitBtn.textContent = originalLabel;
        }
    }
}

export function openModal() {
    if (!state.currentBoardId) return;
    clearCreateCardError();
    resetUploadDropzone('card-image');
    document.getElementById('modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('card-title').focus(), 50);
}

export function closeModal() {
    document.getElementById('modal-overlay').classList.remove('open');
    document.getElementById('card-form').reset();
    resetUploadDropzone('card-image');
    clearCreateCardError();
    document.querySelectorAll('#modal-color-picker .color-dot').forEach(d => d.classList.remove('color-dot-selected'));
    document.querySelector('#modal-color-picker .color-dot[data-color=""]').classList.add('color-dot-selected');
    document.getElementById('modal-card-color').value = '';
    state.pendingCreatePos = null;
}

export function openEditPanel(card) {
    state.editingCardId = card.id;
    clearEditCardError();
    document.getElementById('edit-card-title').value = card.title || '';
    document.getElementById('edit-card-description').value = card.description || '';
    resetUploadDropzone('edit-card-image');

    const imgWrap = document.getElementById('edit-current-image-wrap');
    const img = document.getElementById('edit-current-image');
    if (card.image_path) {
        img.src = card.image_path;
        imgWrap.hidden = false;
    } else {
        imgWrap.hidden = true;
        img.src = '';
    }

    const pinPos = card.pin_position || 'center';
    document.querySelectorAll('#edit-card-form input[name="pin_position"]').forEach(r => {
        r.checked = r.value === pinPos;
    });

    document.getElementById('edit-card-inactive').checked = !!card.inactive;

    const cardColor = card.color || '';
    document.querySelectorAll('#edit-color-picker .color-dot').forEach(dot => {
        dot.classList.toggle('color-dot-selected', dot.dataset.color === cardColor);
    });
    document.getElementById('edit-card-color').value = cardColor;

    document.getElementById('edit-panel').classList.add('open');
    setTimeout(() => document.getElementById('edit-card-title').focus(), 50);
}

export function closeEditPanel() {
    document.getElementById('edit-panel').classList.remove('open');
    state.editingCardId = null;
    document.getElementById('edit-card-form').reset();
    resetUploadDropzone('edit-card-image');
    clearEditCardError();
    document.getElementById('edit-current-image-wrap').hidden = true;
}

export async function onSaveEditCard(e) {
    e.preventDefault();
    if (!state.editingCardId || isSavingEditCard) return;

    clearEditCardError();
    if (!validateImageSize('edit-card-image', 'edit-card-form-error')) return;

    const form = e.target;
    const submitBtn = document.getElementById('edit-card-submit-btn') || form.querySelector('button[type="submit"]');
    const originalLabel = submitBtn ? submitBtn.textContent : 'Save';
    isSavingEditCard = true;
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.setAttribute('aria-busy', 'true');
        submitBtn.textContent = 'Saving…';
    }

    const fd = new FormData(form);
    try {
        const res = await fetch(`/api/cards/${state.editingCardId}`, {
            method: 'PUT',
            headers: authHeaders(),
            body: fd,
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            const errMsg = await getErrorMessage(res, 'Unable to save card changes.');
            setFormError('edit-card-form-error', errMsg);
            showToast(errMsg, { type: 'error' });
            return;
        }

        const updated = await res.json();
        const card = state.cards.find(c => c.id === state.editingCardId);
        if (card) {
            card.title = updated.title;
            card.description = updated.description;
            card.image_path = updated.image_path;
            card.pin_position = updated.pin_position;
            card.inactive = updated.inactive;
            card.color = updated.color || null;
            updateCardElement(card);
            renderConnections();
        }
        closeEditPanel();
    } catch (_) {
        const errMsg = 'Network error while saving card changes.';
        setFormError('edit-card-form-error', errMsg);
        showToast(errMsg, { type: 'error' });
    } finally {
        isSavingEditCard = false;
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.removeAttribute('aria-busy');
            submitBtn.textContent = originalLabel;
        }
    }
}

export function updateCardElement(card) {
    const pinEl = card.el.querySelector('.card-pin');
    pinEl.className = `card-pin pin-${card.pin_position || 'center'}`;

    card.el.classList.toggle('card-inactive', !!card.inactive);

    applyCardColor(card);
    if (!card.el.classList.contains('resizing')) {
        applyItemDimensions(card.el, card);
    }

    const content = card.el.querySelector('.card-content');
    content.innerHTML = `
        <div class="card-title">${escHtml(card.title)}</div>
        ${card.description ? `<div class="card-description">${escHtml(card.description)}</div>` : ''}
        ${card.image_path ? `<img src="${card.image_path}" class="card-image" alt="">` : ''}
    `;
}
