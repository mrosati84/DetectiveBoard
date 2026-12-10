// Single-item and multi-item drag & drop and position persistence.

import { state, authHeaders } from './state.js';
import { viewport, setActiveTouchDragCanceller } from '../viewport.js';
import { realtime } from '../realtime.js';
import { getItemZIndex, insertCanvasItemInOrder, bringItemsToFront } from './stacking.js';
import { clearYarnSpotlight, renderConnections } from './yarn.js';
import { toggleSelection, toggleNoteSelection, deselectAll } from './selection.js';
import { handleUnauthorized } from './modals.js';

function resolveDragTargets(targetItem, targetKind) {
    const isTargetSelected = targetKind === 'card'
        ? state.selectedCardIds.has(targetItem.id)
        : state.selectedNoteIds.has(targetItem.id);
    const totalSelected = state.selectedCardIds.size + state.selectedNoteIds.size;

    if (isTargetSelected && totalSelected > 1) {
        const targets = [];
        state.cards.forEach(c => {
            if (state.selectedCardIds.has(c.id) && c.el) {
                targets.push({ item: c, kind: 'card', el: c.el, startPosX: c.pos_x, startPosY: c.pos_y });
            }
        });
        state.notes.forEach(n => {
            if (state.selectedNoteIds.has(n.id) && n.el) {
                targets.push({ item: n, kind: 'note', el: n.el, startPosX: n.pos_x, startPosY: n.pos_y });
            }
        });
        if (targets.length > 0) return targets;
    }

    if (!isTargetSelected && totalSelected > 0) {
        deselectAll();
    }
    return [{
        item: targetItem,
        kind: targetKind,
        el: targetItem.el,
        startPosX: targetItem.pos_x,
        startPosY: targetItem.pos_y,
    }];
}

function isDragTargetAlive(target) {
    if (!target || !target.item || !target.el) return false;
    if (target.kind === 'card') {
        return state.cards.some(c => c.id === target.item.id);
    }
    return state.notes.some(n => n.id === target.item.id);
}

function applyDragTargetsDelta(dragTargets, deltaX, deltaY) {
    let movedAnyCard = false;
    const cardPayloads = [];
    const notePayloads = [];

    for (let i = 0; i < dragTargets.length; i++) {
        const t = dragTargets[i];
        if (!isDragTargetAlive(t)) continue;
        t.item.pos_x = t.startPosX + deltaX;
        t.item.pos_y = t.startPosY + deltaY;
        t.el.style.left = t.item.pos_x + 'px';
        t.el.style.top = t.item.pos_y + 'px';
        if (t.kind === 'card') {
            movedAnyCard = true;
            cardPayloads.push({
                id: t.item.id,
                pos_x: t.item.pos_x,
                pos_y: t.item.pos_y,
                z_index: t.item.z_index,
            });
        } else {
            notePayloads.push({
                id: t.item.id,
                pos_x: t.item.pos_x,
                pos_y: t.item.pos_y,
                z_index: t.item.z_index,
            });
        }
    }

    if (movedAnyCard) {
        renderConnections();
    }

    if (state.currentBoardId) {
        if (dragTargets.length === 1) {
            if (cardPayloads.length === 1) {
                const c = cardPayloads[0];
                realtime.emitCardDrag(state.currentBoardId, c.id, c.pos_x, c.pos_y, c.z_index);
            } else if (notePayloads.length === 1) {
                const n = notePayloads[0];
                realtime.emitNoteDrag(state.currentBoardId, n.id, n.pos_x, n.pos_y, n.z_index);
            }
        } else if (cardPayloads.length > 0 || notePayloads.length > 0) {
            realtime.emitItemsDrag(state.currentBoardId, cardPayloads, notePayloads);
        }
    }
}

function restoreDragTargets(dragTargets) {
    if (!dragTargets) return;
    let movedAnyCard = false;
    dragTargets.forEach(t => {
        if (!isDragTargetAlive(t)) return;
        t.item.pos_x = t.startPosX;
        t.item.pos_y = t.startPosY;
        t.el.style.left = t.item.pos_x + 'px';
        t.el.style.top = t.item.pos_y + 'px';
        if (t.kind === 'card') movedAnyCard = true;
    });
    if (movedAnyCard) {
        renderConnections();
    }
}

function clearDraggingClass(dragTargets, fallbackEl) {
    if (dragTargets && dragTargets.length > 0) {
        dragTargets.forEach(t => {
            if (t.el) t.el.classList.remove('dragging');
        });
    } else if (fallbackEl) {
        fallbackEl.classList.remove('dragging');
    }
}

function persistDragTargets(dragTargets, zIndexChanged) {
    if (!dragTargets || dragTargets.length === 0) return;
    const alive = dragTargets.filter(isDragTargetAlive);
    if (alive.length === 0) return;
    if (alive.length === 1) {
        const only = alive[0];
        if (only.kind === 'card') {
            saveCardPosition(only.item, zIndexChanged);
        } else {
            saveNotePosition(only.item, zIndexChanged);
        }
    } else {
        saveBatchPositions(alive, zIndexChanged);
    }
}

export function attachItemDragHandlers(el, item, kind, options = {}) {
    const ignoreTextarea = Boolean(options.ignoreTextarea);
    const onSelect = kind === 'card'
        ? (additive) => toggleSelection(item.id, additive)
        : (additive) => toggleNoteSelection(item.id, additive);

    el.addEventListener('mousedown', (downEvent) => {
        if (downEvent.button !== 0) return;
        if (downEvent.target.closest('.resize-handle')) return;
        if (ignoreTextarea && downEvent.target.tagName === 'TEXTAREA') return;
        downEvent.preventDefault();
        downEvent.stopPropagation();

        const startX = downEvent.clientX;
        const startY = downEvent.clientY;
        let isDragging = false;
        let zIndexChanged = false;
        let dragTargets = null;

        function onMouseMove(e) {
            const dx = e.clientX - startX;
            const dy = e.clientY - startY;
            if (!isDragging && (Math.abs(dx) > 3 || Math.abs(dy) > 3)) {
                isDragging = true;
                state.isDraggingItem = true;
                clearYarnSpotlight();
                dragTargets = resolveDragTargets(item, kind);
                zIndexChanged = bringItemsToFront(dragTargets);
                dragTargets.forEach(t => t.el.classList.add('dragging'));
            }
            if (isDragging && dragTargets) {
                applyDragTargetsDelta(dragTargets, dx / viewport.zoom, dy / viewport.zoom);
            }
        }

        function onMouseUp(upEvent) {
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
            clearDraggingClass(dragTargets, el);
            state.isDraggingItem = false;

            if (!isDragging) {
                onSelect(upEvent.shiftKey);
            } else {
                persistDragTargets(dragTargets, zIndexChanged);
            }
        }

        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
    });

    el.addEventListener('touchstart', (downEvent) => {
        if (downEvent.touches.length !== 1) return;
        if (downEvent.target.closest('.resize-handle')) return;
        if (ignoreTextarea && downEvent.target.tagName === 'TEXTAREA') return;
        downEvent.stopPropagation();
        downEvent.preventDefault();

        const touch = downEvent.touches[0];
        const startX = touch.clientX;
        const startY = touch.clientY;
        let isDragging = false;
        let zIndexChanged = false;
        let dragTargets = null;

        function onTouchMove(e) {
            if (e.touches.length !== 1) {
                cancelTouchDrag();
                return;
            }
            e.preventDefault();
            const t = e.touches[0];
            const dx = t.clientX - startX;
            const dy = t.clientY - startY;
            if (!isDragging && (Math.abs(dx) > 5 || Math.abs(dy) > 5)) {
                isDragging = true;
                state.isDraggingItem = true;
                clearYarnSpotlight();
                dragTargets = resolveDragTargets(item, kind);
                zIndexChanged = bringItemsToFront(dragTargets);
                dragTargets.forEach(target => target.el.classList.add('dragging'));
            }
            if (isDragging && dragTargets) {
                applyDragTargetsDelta(dragTargets, dx / viewport.zoom, dy / viewport.zoom);
            }
        }

        function cleanupTouchDrag() {
            setActiveTouchDragCanceller(null);
            document.removeEventListener('touchmove', onTouchMove);
            document.removeEventListener('touchend', onTouchEnd);
            document.removeEventListener('touchcancel', onTouchCancel);
            clearDraggingClass(dragTargets, el);
            state.isDraggingItem = false;
        }

        function cancelTouchDrag() {
            const wasDragging = isDragging;
            cleanupTouchDrag();
            if (wasDragging) {
                restoreDragTargets(dragTargets);
            }
        }

        function onTouchEnd() {
            cleanupTouchDrag();
            if (!isDragging) {
                onSelect(false);
            } else {
                persistDragTargets(dragTargets, zIndexChanged);
            }
        }

        function onTouchCancel() {
            cleanupTouchDrag();
            if (isDragging) {
                persistDragTargets(dragTargets, zIndexChanged);
            }
        }

        setActiveTouchDragCanceller(cancelTouchDrag);
        document.addEventListener('touchmove', onTouchMove, { passive: false });
        document.addEventListener('touchend', onTouchEnd);
        document.addEventListener('touchcancel', onTouchCancel);
    }, { passive: false });
}

export function makeDraggable(el, card) {
    attachItemDragHandlers(el, card, 'card');
}

export function makeNoteDraggable(el, note) {
    attachItemDragHandlers(el, note, 'note', { ignoreTextarea: true });
}

export async function saveCardPosition(card, includeZIndex = false) {
    const body = { pos_x: card.pos_x, pos_y: card.pos_y };
    if (includeZIndex) {
        body.z_index = getItemZIndex(card);
    }
    const res = await fetch(`/api/cards/${card.id}`, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
    });
    if (res.status === 401) {
        handleUnauthorized();
        return;
    }
    if (res.ok) {
        const updated = await res.json();
        if (typeof updated.z_index === 'number') {
            card.z_index = updated.z_index;
            if (card.el) card.el.dataset.zIndex = String(updated.z_index);
        }
    }
}

export async function saveNotePosition(note, includeZIndex = false) {
    const body = { pos_x: note.pos_x, pos_y: note.pos_y };
    if (includeZIndex) {
        body.z_index = getItemZIndex(note);
    }
    const res = await fetch(`/api/notes/${note.id}`, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
    });
    if (res.status === 401) {
        handleUnauthorized();
        return;
    }
    if (res.ok) {
        const updated = await res.json();
        if (typeof updated.z_index === 'number') {
            note.z_index = updated.z_index;
            if (note.el) note.el.dataset.zIndex = String(updated.z_index);
        }
    }
}

export async function saveBatchPositions(dragTargets, includeZIndex = false) {
    if (!state.currentBoardId || !dragTargets || dragTargets.length === 0) return;
    const cardUpdates = [];
    const noteUpdates = [];

    dragTargets.forEach(t => {
        if (!isDragTargetAlive(t)) return;
        const entry = { id: t.item.id, pos_x: t.item.pos_x, pos_y: t.item.pos_y };
        if (includeZIndex) {
            entry.z_index = getItemZIndex(t.item);
        }
        if (t.kind === 'card') cardUpdates.push(entry);
        else noteUpdates.push(entry);
    });

    if (cardUpdates.length === 0 && noteUpdates.length === 0) return;

    const res = await fetch(`/api/boards/${state.currentBoardId}/positions`, {
        method: 'PATCH',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ cards: cardUpdates, notes: noteUpdates }),
    });
    if (res.status === 401) {
        handleUnauthorized();
        return;
    }
    if (res.ok) {
        const result = await res.json();
        if (Array.isArray(result.cards)) {
            result.cards.forEach(updated => {
                const card = state.cards.find(c => c.id === updated.id);
                if (card && typeof updated.z_index === 'number') {
                    const changed = card.z_index !== updated.z_index;
                    card.z_index = updated.z_index;
                    if (card.el) {
                        card.el.dataset.zIndex = String(updated.z_index);
                        if (changed) insertCanvasItemInOrder(card.el, card, 'card');
                    }
                }
            });
        }
        if (Array.isArray(result.notes)) {
            result.notes.forEach(updated => {
                const note = state.notes.find(n => n.id === updated.id);
                if (note && typeof updated.z_index === 'number') {
                    const changed = note.z_index !== updated.z_index;
                    note.z_index = updated.z_index;
                    if (note.el) {
                        note.el.dataset.zIndex = String(updated.z_index);
                        if (changed) insertCanvasItemInOrder(note.el, note, 'note');
                    }
                }
            });
        }
    }
}
