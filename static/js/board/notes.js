// Sticky note rendering, inline editing, and note creation modal.

import { state, authHeaders, getErrorMessage, updateEmptyBoardState } from './state.js';
import { computeNewItemPosition, updateFitButtonState } from '../viewport.js';
import { getItemZIndex, insertCanvasItemInOrder } from './stacking.js';
import { makeNoteDraggable } from './drag.js';
import { applyItemDimensions, makeResizable } from './resize.js';
import { handleUnauthorized } from './modals.js';
import { showToast } from './toast.js';
import { updateExportButton } from '../export.js';

export function addNote(noteData) {
    const note = { ...noteData, z_index: getItemZIndex(noteData) };
    note.el = createNoteElement(note);
    insertCanvasItemInOrder(note.el, note, 'note');
    state.notes.push(note);
    updateEmptyBoardState();
    updateExportButton();
    return note;
}

export function createNoteElement(note) {
    const el = document.createElement('div');
    el.className = 'note';
    el.style.left = note.pos_x + 'px';
    el.style.top = note.pos_y + 'px';
    el.dataset.id = note.id;

    const textEl = document.createElement('div');
    textEl.className = 'note-text';
    textEl.textContent = note.content;
    el.appendChild(textEl);

    el.addEventListener('dblclick', (e) => {
        if (e.target.closest('.resize-handle')) return;
        e.stopPropagation();
        startNoteEdit(note, el);
    });

    applyItemDimensions(el, note);
    makeNoteDraggable(el, note);
    makeResizable(el, note, 'note');
    return el;
}

function startNoteEdit(note, el) {
    const textEl = el.querySelector('.note-text');
    if (!textEl) return;

    const originalContent = note.content;

    const textarea = document.createElement('textarea');
    textarea.className = 'note-edit-area';
    textarea.value = note.content;
    el.replaceChild(textarea, textEl);
    textarea.focus();
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);

    let saved = false;

    function save() {
        if (saved) return;
        saved = true;
        const newContent = textarea.value;
        const newTextEl = document.createElement('div');
        newTextEl.className = 'note-text';
        newTextEl.textContent = newContent;
        if (textarea.parentNode === el) {
            el.replaceChild(newTextEl, textarea);
        }
        if (newContent !== originalContent) {
            note.content = newContent;
            saveNoteContent(note);
        }
    }

    function cancel() {
        if (saved) return;
        saved = true;
        const newTextEl = document.createElement('div');
        newTextEl.className = 'note-text';
        newTextEl.textContent = originalContent;
        if (textarea.parentNode === el) {
            el.replaceChild(newTextEl, textarea);
        }
    }

    textarea.addEventListener('blur', save);
    textarea.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            e.preventDefault();
            textarea.removeEventListener('blur', save);
            cancel();
        }
    });
}

async function saveNoteContent(note) {
    try {
        const res = await fetch(`/api/notes/${note.id}`, {
            method: 'PUT',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ content: note.content }),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to save note.'), { type: 'error' });
        }
    } catch (_) {
        showToast('Network error while saving note.', { type: 'error' });
    }
}

export function openNoteModal() {
    if (!state.currentBoardId) return;
    document.getElementById('note-modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('note-content').focus(), 50);
}

export function closeNoteModal() {
    document.getElementById('note-modal-overlay').classList.remove('open');
    document.getElementById('note-form').reset();
    state.pendingNoteCreatePos = null;
}

let isCreatingNote = false;

export async function onCreateNote(e) {
    e.preventDefault();
    if (!state.currentBoardId || isCreatingNote) return;

    const form = e.target;
    const submitBtn = document.getElementById('note-submit-btn') || form.querySelector('button[type="submit"]');
    const originalLabel = submitBtn ? submitBtn.textContent : 'Create Note';
    isCreatingNote = true;
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.setAttribute('aria-busy', 'true');
        submitBtn.textContent = 'Creating…';
    }

    const content = document.getElementById('note-content').value;

    let x, y;
    if (state.pendingNoteCreatePos) {
        x = state.pendingNoteCreatePos.x;
        y = state.pendingNoteCreatePos.y;
    } else {
        const pos = computeNewItemPosition(160, 130);
        x = pos.x;
        y = pos.y;
    }

    try {
        const res = await fetch(`/api/boards/${state.currentBoardId}/notes`, {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ content, pos_x: Math.round(x), pos_y: Math.round(y) }),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to create note.'), { type: 'error' });
            return;
        }
        const noteData = await res.json();
        closeNoteModal();
        addNote(noteData);
        updateFitButtonState();
    } catch (_) {
        showToast('Network error while creating note.', { type: 'error' });
    } finally {
        isCreatingNote = false;
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.removeAttribute('aria-busy');
            submitBtn.textContent = originalLabel;
        }
    }
}
