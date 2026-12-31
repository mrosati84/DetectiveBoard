// Selection state, contextual selection bar, toolbar updates, and item deletion.

import { state, authHeaders, getErrorMessage, updateEmptyBoardState } from './state.js';
import { areConnected, renderConnections } from './yarn.js';
import { openEditPanel, closeEditPanel } from './cards.js';
import { handleUnauthorized } from './modals.js';
import { showConfirm } from './confirm.js';
import { showToast } from './toast.js';
import { updateExportButton } from '../export.js';

function clearAllSelectedClasses() {
    state.selectedCardIds.forEach(id => {
        const c = state.cards.find(x => x.id === id);
        if (c && c.el) c.el.classList.remove('selected');
    });
    state.selectedNoteIds.forEach(id => {
        const n = state.notes.find(x => x.id === id);
        if (n && n.el) n.el.classList.remove('selected');
    });
    state.selectedSymbolIds.forEach(id => {
        const s = state.symbols.find(x => x.id === id);
        if (s && s.el) s.el.classList.remove('selected');
    });
    state.selectedCardIds.clear();
    state.selectedNoteIds.clear();
    state.selectedSymbolIds.clear();
}

export function toggleSelection(cardId, additive) {
    const card = state.cards.find(c => c.id === cardId);
    if (!card) return;

    if (!additive) {
        const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size + state.selectedSymbolIds.size;
        const wasOnlySelected = state.selectedCardIds.has(cardId) && totalSelected === 1;
        clearAllSelectedClasses();
        if (!wasOnlySelected) {
            state.selectedCardIds.add(cardId);
            card.el.classList.add('selected');
        }
    } else {
        if (state.selectedCardIds.has(cardId)) {
            state.selectedCardIds.delete(cardId);
            card.el.classList.remove('selected');
        } else {
            state.selectedCardIds.add(cardId);
            card.el.classList.add('selected');
        }
    }

    updateToolbar();
}

export function toggleNoteSelection(noteId, additive) {
    const note = state.notes.find(n => n.id === noteId);
    if (!note) return;

    if (!additive) {
        const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size + state.selectedSymbolIds.size;
        const wasOnlySelected = state.selectedNoteIds.has(noteId) && totalSelected === 1;
        clearAllSelectedClasses();
        if (!wasOnlySelected) {
            state.selectedNoteIds.add(noteId);
            note.el.classList.add('selected');
        }
    } else {
        if (state.selectedNoteIds.has(noteId)) {
            state.selectedNoteIds.delete(noteId);
            note.el.classList.remove('selected');
        } else {
            state.selectedNoteIds.add(noteId);
            note.el.classList.add('selected');
        }
    }

    updateToolbar();
}

export function toggleSymbolSelection(symbolId, additive) {
    const symbol = state.symbols.find(s => s.id === symbolId);
    if (!symbol) return;

    if (!additive) {
        const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size + state.selectedSymbolIds.size;
        const wasOnlySelected = state.selectedSymbolIds.has(symbolId) && totalSelected === 1;
        clearAllSelectedClasses();
        if (!wasOnlySelected) {
            state.selectedSymbolIds.add(symbolId);
            symbol.el.classList.add('selected');
        }
    } else {
        if (state.selectedSymbolIds.has(symbolId)) {
            state.selectedSymbolIds.delete(symbolId);
            symbol.el.classList.remove('selected');
        } else {
            state.selectedSymbolIds.add(symbolId);
            symbol.el.classList.add('selected');
        }
    }

    updateToolbar();
}

export function hideSelectionBar() {
    const selectionBar = document.getElementById('selection-bar');
    if (selectionBar) {
        selectionBar.classList.remove('visible');
        selectionBar.setAttribute('aria-hidden', 'true');
    }
}

export function applySelectionSets(cardIds, noteIds, symbolIds, options = {}) {
    const { updateBar = true } = options;

    const validCardIds = new Set();
    const validNoteIds = new Set();
    const validSymbolIds = new Set();

    state.cards.forEach(c => {
        const shouldSelect = cardIds.has(c.id);
        if (shouldSelect) validCardIds.add(c.id);
        if (c.el) c.el.classList.toggle('selected', shouldSelect);
    });
    state.notes.forEach(n => {
        const shouldSelect = noteIds.has(n.id);
        if (shouldSelect) validNoteIds.add(n.id);
        if (n.el) n.el.classList.toggle('selected', shouldSelect);
    });
    state.symbols.forEach(s => {
        const shouldSelect = symbolIds.has(s.id);
        if (shouldSelect) validSymbolIds.add(s.id);
        if (s.el) s.el.classList.toggle('selected', shouldSelect);
    });

    state.selectedCardIds.clear();
    validCardIds.forEach(id => state.selectedCardIds.add(id));
    state.selectedNoteIds.clear();
    validNoteIds.forEach(id => state.selectedNoteIds.add(id));
    state.selectedSymbolIds.clear();
    validSymbolIds.forEach(id => state.selectedSymbolIds.add(id));

    if (updateBar) {
        updateToolbar();
    }
}

export function deselectAll() {
    clearAllSelectedClasses();
    updateToolbar();
}

export function updateToolbar() {
    const selectionBar = document.getElementById('selection-bar');
    const selectionCount = document.getElementById('selection-count');
    const connectBtn = document.getElementById('connect-btn');
    const disconnectBtn = document.getElementById('disconnect-btn');
    const deleteBtn = document.getElementById('delete-selected-btn');
    const editBtn = document.getElementById('edit-selected-btn');
    const symbolColorsEl = document.getElementById('selection-symbol-colors');

    const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size + state.selectedSymbolIds.size;
    const hasSelection = Boolean(state.currentBoardId) && totalSelected > 0;

    if (selectionBar) {
        selectionBar.classList.toggle('visible', hasSelection);
        selectionBar.setAttribute('aria-hidden', hasSelection ? 'false' : 'true');
    }
    if (selectionCount) {
        selectionCount.textContent = `${totalSelected} selected`;
    }

    if (symbolColorsEl) {
        const showSymbolColors = hasSelection && state.selectedSymbolIds.size > 0;
        symbolColorsEl.hidden = !showSymbolColors;
        if (showSymbolColors) {
            const selectedColors = new Set();
            state.selectedSymbolIds.forEach(id => {
                const sym = state.symbols.find(s => s.id === id);
                if (sym && sym.color) selectedColors.add(sym.color.toLowerCase());
            });
            const sharedColor = selectedColors.size === 1 ? [...selectedColors][0] : null;
            symbolColorsEl.querySelectorAll('.symbol-color-dot').forEach(dot => {
                const dotColor = (dot.dataset.color || '').toLowerCase();
                dot.classList.toggle('active', Boolean(sharedColor) && dotColor === sharedColor);
            });
        }
    }

    if (deleteBtn) {
        deleteBtn.hidden = !hasSelection;
    }

    if (editBtn) {
        editBtn.hidden = !(
            hasSelection &&
            state.selectedCardIds.size === 1 &&
            state.selectedNoteIds.size === 0 &&
            state.selectedSymbolIds.size === 0
        );
    }

    if (connectBtn && disconnectBtn) {
        if (
            hasSelection &&
            state.selectedCardIds.size === 2 &&
            state.selectedNoteIds.size === 0 &&
            state.selectedSymbolIds.size === 0
        ) {
            const [id1, id2] = [...state.selectedCardIds];
            if (areConnected(id1, id2)) {
                connectBtn.hidden = true;
                disconnectBtn.hidden = false;
            } else {
                connectBtn.hidden = false;
                disconnectBtn.hidden = true;
            }
        } else {
            connectBtn.hidden = true;
            disconnectBtn.hidden = true;
        }
    }

    updateExportButton();
}

export function editSelectedCard() {
    if (state.selectedCardIds.size !== 1 || state.selectedNoteIds.size !== 0 || state.selectedSymbolIds.size !== 0) return;
    const [id] = [...state.selectedCardIds];
    const card = state.cards.find(c => c.id === id);
    if (card) openEditPanel(card);
}

export async function deleteSelected() {
    const cardCount = state.selectedCardIds.size;
    const noteCount = state.selectedNoteIds.size;
    const symbolCount = state.selectedSymbolIds.size;
    const total = cardCount + noteCount + symbolCount;
    if (total === 0) return;
    let title = 'Delete Items';
    let msg;
    if (total === 1) {
        if (cardCount === 1) {
            title = 'Delete Card';
            msg = 'Delete this card?';
        } else if (noteCount === 1) {
            title = 'Delete Note';
            msg = 'Delete this note?';
        } else {
            title = 'Delete Symbol';
            msg = 'Delete this symbol?';
        }
    } else {
        msg = `Delete these ${total} items?`;
    }
    const confirmed = await showConfirm({
        title,
        message: msg,
        confirmLabel: 'Delete',
        cancelLabel: 'Cancel',
        danger: true,
    });
    if (!confirmed) return;

    let firstError = null;

    const cardIdsToDelete = [...state.selectedCardIds];
    for (const id of cardIdsToDelete) {
        try {
            const res = await fetch(`/api/cards/${id}`, {
                method: 'DELETE',
                headers: authHeaders(),
            });
            if (res.status === 401) { handleUnauthorized(); return; }
            if (res.ok) {
                const card = state.cards.find(c => c.id === id);
                if (card) card.el.remove();
                state.cards = state.cards.filter(c => c.id !== id);
                state.connections = state.connections.filter(c => c.card_id_1 !== id && c.card_id_2 !== id);
                state.selectedCardIds.delete(id);
            } else if (!firstError) {
                firstError = await getErrorMessage(res, 'Failed to delete card.');
            }
        } catch (_) {
            if (!firstError) firstError = 'Network error while deleting card.';
        }
    }

    const noteIdsToDelete = [...state.selectedNoteIds];
    for (const id of noteIdsToDelete) {
        try {
            const res = await fetch(`/api/notes/${id}`, {
                method: 'DELETE',
                headers: authHeaders(),
            });
            if (res.status === 401) { handleUnauthorized(); return; }
            if (res.ok) {
                const note = state.notes.find(n => n.id === id);
                if (note) note.el.remove();
                state.notes = state.notes.filter(n => n.id !== id);
                state.selectedNoteIds.delete(id);
            } else if (!firstError) {
                firstError = await getErrorMessage(res, 'Failed to delete note.');
            }
        } catch (_) {
            if (!firstError) firstError = 'Network error while deleting note.';
        }
    }

    const symbolIdsToDelete = [...state.selectedSymbolIds];
    for (const id of symbolIdsToDelete) {
        try {
            const res = await fetch(`/api/symbols/${id}`, {
                method: 'DELETE',
                headers: authHeaders(),
            });
            if (res.status === 401) { handleUnauthorized(); return; }
            if (res.ok) {
                const sym = state.symbols.find(s => s.id === id);
                if (sym && sym.el) sym.el.remove();
                state.symbols = state.symbols.filter(s => s.id !== id);
                state.selectedSymbolIds.delete(id);
            } else if (!firstError) {
                firstError = await getErrorMessage(res, 'Failed to delete symbol.');
            }
        } catch (_) {
            if (!firstError) firstError = 'Network error while deleting symbol.';
        }
    }

    if (firstError) {
        showToast(firstError, { type: 'error' });
    }

    renderConnections();
    updateEmptyBoardState();
    updateToolbar();
    closeEditPanel();
}

export async function deleteEditingCard() {
    if (!state.editingCardId) return;
    state.selectedCardIds.clear();
    state.selectedCardIds.add(state.editingCardId);
    state.selectedNoteIds.clear();
    state.selectedSymbolIds.clear();
    await deleteSelected();
}
