// Selection state, contextual selection bar, toolbar updates, and item deletion.

import { state, authHeaders } from './state.js';
import { areConnected, renderConnections } from './yarn.js';
import { openEditPanel, closeEditPanel } from './cards.js';
import { handleUnauthorized } from './modals.js';
import { updateExportButton } from '../export.js';

export function toggleSelection(cardId, additive) {
    const card = state.cards.find(c => c.id === cardId);
    if (!card) return;

    if (!additive) {
        const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size;
        const wasOnlySelected = state.selectedCardIds.has(cardId) && totalSelected === 1;
        state.selectedCardIds.forEach(id => {
            const c = state.cards.find(x => x.id === id);
            if (c) c.el.classList.remove('selected');
        });
        state.selectedNoteIds.forEach(id => {
            const n = state.notes.find(x => x.id === id);
            if (n) n.el.classList.remove('selected');
        });
        state.selectedNoteIds.clear();
        state.selectedCardIds.clear();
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
        const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size;
        const wasOnlySelected = state.selectedNoteIds.has(noteId) && totalSelected === 1;
        state.selectedCardIds.forEach(id => {
            const c = state.cards.find(x => x.id === id);
            if (c) c.el.classList.remove('selected');
        });
        state.selectedCardIds.clear();
        state.selectedNoteIds.forEach(id => {
            const n = state.notes.find(x => x.id === id);
            if (n) n.el.classList.remove('selected');
        });
        state.selectedNoteIds.clear();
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

export function deselectAll() {
    state.selectedCardIds.forEach(id => {
        const c = state.cards.find(x => x.id === id);
        if (c) c.el.classList.remove('selected');
    });
    state.selectedCardIds.clear();
    state.selectedNoteIds.forEach(id => {
        const n = state.notes.find(x => x.id === id);
        if (n) n.el.classList.remove('selected');
    });
    state.selectedNoteIds.clear();
    updateToolbar();
}

export function updateToolbar() {
    const selectionBar = document.getElementById('selection-bar');
    const selectionCount = document.getElementById('selection-count');
    const connectBtn = document.getElementById('connect-btn');
    const disconnectBtn = document.getElementById('disconnect-btn');
    const deleteBtn = document.getElementById('delete-selected-btn');
    const editBtn = document.getElementById('edit-selected-btn');

    const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size;
    const hasSelection = Boolean(state.currentBoardId) && totalSelected > 0;

    if (selectionBar) {
        selectionBar.classList.toggle('visible', hasSelection);
        selectionBar.setAttribute('aria-hidden', hasSelection ? 'false' : 'true');
    }
    if (selectionCount) {
        selectionCount.textContent = `${totalSelected} selected`;
    }

    if (deleteBtn) {
        deleteBtn.style.display = hasSelection ? 'inline-flex' : 'none';
    }

    if (editBtn) {
        editBtn.style.display = (hasSelection && state.selectedCardIds.size === 1 && state.selectedNoteIds.size === 0)
            ? 'inline-flex'
            : 'none';
    }

    if (connectBtn && disconnectBtn) {
        if (hasSelection && state.selectedCardIds.size === 2 && state.selectedNoteIds.size === 0) {
            const [id1, id2] = [...state.selectedCardIds];
            if (areConnected(id1, id2)) {
                connectBtn.style.display = 'none';
                disconnectBtn.style.display = 'inline-flex';
            } else {
                connectBtn.style.display = 'inline-flex';
                disconnectBtn.style.display = 'none';
            }
        } else {
            connectBtn.style.display = 'none';
            disconnectBtn.style.display = 'none';
        }
    }

    updateExportButton();
}

export function editSelectedCard() {
    if (state.selectedCardIds.size !== 1 || state.selectedNoteIds.size !== 0) return;
    const [id] = [...state.selectedCardIds];
    const card = state.cards.find(c => c.id === id);
    if (card) openEditPanel(card);
}

export async function deleteSelected() {
    const cardCount = state.selectedCardIds.size;
    const noteCount = state.selectedNoteIds.size;
    const total = cardCount + noteCount;
    let msg;
    if (total === 1) {
        msg = cardCount === 1 ? 'Delete this card?' : 'Delete this note?';
    } else {
        msg = `Delete these ${total} items?`;
    }
    if (!confirm(msg)) return;

    const cardIdsToDelete = [...state.selectedCardIds];
    for (const id of cardIdsToDelete) {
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
        }
    }

    const noteIdsToDelete = [...state.selectedNoteIds];
    for (const id of noteIdsToDelete) {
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
        }
    }

    renderConnections();
    updateToolbar();
    closeEditPanel();
}

export async function deleteEditingCard() {
    if (!state.editingCardId) return;
    state.selectedCardIds.clear();
    state.selectedCardIds.add(state.editingCardId);
    state.selectedNoteIds.clear();
    await deleteSelected();
}
