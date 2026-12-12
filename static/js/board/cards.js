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

export async function onCreateCard(e) {
    e.preventDefault();
    if (!state.currentBoardId) return;

    const form = e.target;
    clearCreateCardError();
    if (!validateImageSize('card-image', 'card-form-error')) return;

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
    }
}

export function openModal() {
    if (!state.currentBoardId) return;
    clearCreateCardError();
    document.getElementById('modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('card-title').focus(), 50);
}

export function closeModal() {
    document.getElementById('modal-overlay').classList.remove('open');
    document.getElementById('card-form').reset();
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
    document.getElementById('edit-card-image').value = '';

    const imgWrap = document.getElementById('edit-current-image-wrap');
    const img = document.getElementById('edit-current-image');
    if (card.image_path) {
        img.src = card.image_path;
        imgWrap.style.display = '';
    } else {
        imgWrap.style.display = 'none';
        img.src = '';
    }

    const pinPos = card.pin_position || 'center';
    document.querySelectorAll('input[name="pin_position"]').forEach(r => {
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
    clearEditCardError();
    document.getElementById('edit-current-image-wrap').style.display = 'none';
}

export async function onSaveEditCard(e) {
    e.preventDefault();
    if (!state.editingCardId) return;

    clearEditCardError();
    if (!validateImageSize('edit-card-image', 'edit-card-form-error')) return;

    const fd = new FormData(e.target);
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
