// Shared board state, constants, and common helpers.

import { getSocketId } from '../realtime.js';

// ---- Card colors ----
export const CARD_COLORS = [
    { value: '',        bg: '#fffef0', dark: false, label: 'Bianco' },
    { value: '#f5e6c8', bg: '#f5e6c8', dark: false, label: 'Manila' },
    { value: '#f5d0c8', bg: '#f5d0c8', dark: false, label: 'Rosa'   },
    { value: '#d5e8d0', bg: '#d5e8d0', dark: false, label: 'Verde'  },
    { value: '#2a1e14', bg: '#2a1e14', dark: true,  label: 'Scuro'  },
];

export function getColorEntry(color) {
    return CARD_COLORS.find(c => c.value === (color || '')) || CARD_COLORS[0];
}

export const MAX_IMAGE_BYTES = 1024 * 1024;
export const MAX_IMAGE_ERROR = 'File too large. Maximum image size is 1 MB.';

export function setFormError(elementId, message) {
    document.getElementById(elementId).textContent = message || '';
}

export function clearCreateCardError() {
    setFormError('card-form-error', '');
}

export function clearEditCardError() {
    setFormError('edit-card-form-error', '');
}

export function validateImageSize(inputId, errorId) {
    const file = document.getElementById(inputId).files[0];
    if (!file || file.size <= MAX_IMAGE_BYTES) return true;
    setFormError(errorId, MAX_IMAGE_ERROR);
    return false;
}

export async function getErrorMessage(res, fallbackMessage) {
    try {
        const data = await res.json();
        if (data && typeof data.error === 'string' && data.error) {
            return data.error;
        }
    } catch (_) {
        // Ignore invalid JSON error responses.
    }
    return fallbackMessage;
}

export function authHeaders(extra) {
    const h = Object.assign({}, extra);
    const sid = getSocketId();
    if (sid) h['X-Socket-ID'] = sid;
    return h;
}

// ---- Shared mutable board & auth state ----
export const state = {
    currentUser: null,          // { id, username }
    currentBoardId: null,
    currentBoardName: '',
    currentBoardShareToken: null, // null = not shared
    currentBoardIsOwner: false,
    cards: [],                  // [{id, title, description, image_path, pos_x, pos_y, el}]
    notes: [],                  // [{id, content, pos_x, pos_y, el}]
    symbols: [],                // [{id, symbol_type, color, pos_x, pos_y, width, height, rotation, z_index, el}]
    connections: [],            // [{id, card_id_1, card_id_2}]
    selectedCardIds: new Set(),
    selectedNoteIds: new Set(),
    selectedSymbolIds: new Set(),
    activeSymbolColor: '#d9412e',
    editingCardId: null,
    pendingCreatePos: null,
    pendingNoteCreatePos: null,
    isPanning: false,
    isDraggingItem: false,
    isResizingItem: false,
    isRotatingItem: false,
};

// ---- Utilities ----

export function escHtml(str) {
    const div = document.createElement('div');
    div.appendChild(document.createTextNode(str || ''));
    return div.innerHTML;
}
