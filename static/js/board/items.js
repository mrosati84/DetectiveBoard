// Unified stacking order, cards, notes, drag & drop, selection, toolbar, and edit panel.

// ---- Stacking order (unified z_index via DOM order inside #canvas) ----

function getItemZIndex(item) {
    const z = Number(item && item.z_index);
    return Number.isFinite(z) ? z : 0;
}

function compareStackEntries(zA, kindA, idA, zB, kindB, idB) {
    if (zA !== zB) return zA - zB;
    const rankA = kindA === 'note' ? 0 : 1;
    const rankB = kindB === 'note' ? 0 : 1;
    if (rankA !== rankB) return rankA - rankB;
    return (Number(idA) || 0) - (Number(idB) || 0);
}

function insertCanvasItemInOrder(el, item, kind) {
    const canvas = document.getElementById('canvas');
    if (!canvas || !el) return;
    const itemZ = getItemZIndex(item);
    el.dataset.zIndex = String(itemZ);
    el.dataset.stackKind = kind;

    const svg = document.getElementById('connections-svg');
    const cursorsLayer = document.getElementById('cursors-layer');
    let anchor = (svg && svg.parentNode === canvas)
        ? svg
        : ((cursorsLayer && cursorsLayer.parentNode === canvas) ? cursorsLayer : null);

    for (let child = canvas.firstElementChild; child; child = child.nextElementSibling) {
        if (child === el) continue;
        if (!child.classList.contains('card') && !child.classList.contains('note')) continue;
        const childZ = Number(child.dataset.zIndex) || 0;
        const childKind = child.dataset.stackKind || (child.classList.contains('note') ? 'note' : 'card');
        const childId = Number(child.dataset.id) || 0;
        if (compareStackEntries(childZ, childKind, childId, itemZ, kind, item.id) > 0) {
            anchor = child;
            break;
        }
    }

    if (anchor) {
        if (el.nextElementSibling !== anchor) {
            canvas.insertBefore(el, anchor);
        }
    } else if (canvas.lastElementChild !== el) {
        canvas.appendChild(el);
    }
}

function getBoardStackSummary() {
    let maxZ = 0;
    let topCount = 0;
    const inspect = (entry) => {
        const z = getItemZIndex(entry);
        if (z > maxZ) {
            maxZ = z;
            topCount = 1;
        } else if (z === maxZ) {
            topCount += 1;
        }
    };
    cards.forEach(inspect);
    notes.forEach(inspect);
    return { maxZ, topCount };
}

function bringItemToFront(item, kind) {
    if (!item || !item.el) return false;
    const currentZ = getItemZIndex(item);
    const { maxZ, topCount } = getBoardStackSummary();
    if (currentZ === maxZ && topCount === 1) {
        insertCanvasItemInOrder(item.el, item, kind);
        return false;
    }
    item.z_index = maxZ + 1;
    insertCanvasItemInOrder(item.el, item, kind);
    return true;
}

function bringItemsToFront(entries) {
    if (!entries || entries.length === 0) return false;
    if (entries.length === 1) {
        return bringItemToFront(entries[0].item, entries[0].kind);
    }

    const groupCardIds = new Set();
    const groupNoteIds = new Set();
    entries.forEach(entry => {
        if (entry.kind === 'card') groupCardIds.add(entry.item.id);
        else groupNoteIds.add(entry.item.id);
    });

    const sorted = entries.slice().sort((a, b) => compareStackEntries(
        getItemZIndex(a.item), a.kind, a.item.id,
        getItemZIndex(b.item), b.kind, b.item.id
    ));

    let maxNonGroupZ = -Infinity;
    let nonGroupCount = 0;
    cards.forEach(c => {
        if (!groupCardIds.has(c.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(c);
            if (z > maxNonGroupZ) maxNonGroupZ = z;
        }
    });
    notes.forEach(n => {
        if (!groupNoteIds.has(n.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(n);
            if (z > maxNonGroupZ) maxNonGroupZ = z;
        }
    });

    const minGroupZ = getItemZIndex(sorted[0].item);
    if (nonGroupCount === 0 || minGroupZ > maxNonGroupZ) {
        sorted.forEach(entry => {
            if (entry.item && entry.item.el) {
                insertCanvasItemInOrder(entry.item.el, entry.item, entry.kind);
            }
        });
        return false;
    }

    const { maxZ } = getBoardStackSummary();
    let nextZ = maxZ;
    sorted.forEach(entry => {
        nextZ += 1;
        entry.item.z_index = nextZ;
        if (entry.item && entry.item.el) {
            insertCanvasItemInOrder(entry.item.el, entry.item, entry.kind);
        }
    });
    return true;
}

// ---- Card creation ----

function addCard(cardData) {
    const card = { ...cardData, z_index: getItemZIndex(cardData) };
    card.el = createCardElement(card);
    insertCanvasItemInOrder(card.el, card, 'card');
    cards.push(card);
    refreshExportButton();
    return card;
}

function createCardElement(card) {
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
        const extraStyle = c.value === '' ? 'box-shadow:inset 0 0 0 1px #c0a888;' : '';
        return `<span class="card-color-dot${isActive ? ' active' : ''}" data-color="${c.value}" style="background:${c.bg};${extraStyle}" title="${c.label}"></span>`;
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
        e.stopPropagation();
        openEditPanel(card);
    });

    el.querySelectorAll('.card-color-dot').forEach(dot => {
        dot.addEventListener('mousedown', e => e.stopPropagation());
        dot.addEventListener('click', async (e) => {
            e.stopPropagation();
            const newColor = dot.dataset.color;
            if ((card.color || '') === newColor) return;
            card.color = newColor || null;
            applyCardColor(card);
            await fetch(`/api/cards/${card.id}`, {
                method: 'PUT',
                headers: authHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({ color: card.color }),
            });
        });
    });

    makeDraggable(el, card);
    return el;
}

function applyCardColor(card) {
    const colorEntry = getColorEntry(card.color);
    card.el.style.background = colorEntry.bg;
    card.el.classList.toggle('card-dark', colorEntry.dark);
    card.el.querySelectorAll('.card-color-dot').forEach(dot => {
        dot.classList.toggle('active', dot.dataset.color === (card.color || ''));
    });
}

async function onCreateCard(e) {
    e.preventDefault();
    if (!currentBoardId) return;

    const form = e.target;
    clearCreateCardError();
    if (!validateImageSize('card-image', 'card-form-error')) return;

    const fd = new FormData(form);

    let x, y;
    if (pendingCreatePos) {
        x = pendingCreatePos.x;
        y = pendingCreatePos.y;
    } else {
        const pos = computeNewItemPosition(210, 130);
        x = pos.x;
        y = pos.y;
    }
    fd.append('pos_x', x.toFixed(0));
    fd.append('pos_y', y.toFixed(0));

    const res = await fetch(`/api/boards/${currentBoardId}/cards`, {
        method: 'POST',
        headers: authHeaders(),
        body: fd,
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (!res.ok) {
        setFormError('card-form-error', await getErrorMessage(res, 'Unable to create card.'));
        return;
    }

    const cardData = await res.json();
    closeModal();
    addCard(cardData);
    updateFitButtonState();
}

// ---- Drag & drop ----

function resolveDragTargets(targetItem, targetKind) {
    const isTargetSelected = targetKind === 'card'
        ? selectedCardIds.has(targetItem.id)
        : selectedNoteIds.has(targetItem.id);
    const totalSelected = selectedCardIds.size + selectedNoteIds.size;

    if (isTargetSelected && totalSelected > 1) {
        const targets = [];
        cards.forEach(c => {
            if (selectedCardIds.has(c.id) && c.el) {
                targets.push({ item: c, kind: 'card', el: c.el, startPosX: c.pos_x, startPosY: c.pos_y });
            }
        });
        notes.forEach(n => {
            if (selectedNoteIds.has(n.id) && n.el) {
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
        return cards.some(c => c.id === target.item.id);
    }
    return notes.some(n => n.id === target.item.id);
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

    if (window.DetectiveRealtime && currentBoardId) {
        if (dragTargets.length === 1) {
            if (cardPayloads.length === 1) {
                const c = cardPayloads[0];
                window.DetectiveRealtime.emitCardDrag(currentBoardId, c.id, c.pos_x, c.pos_y, c.z_index);
            } else if (notePayloads.length === 1) {
                const n = notePayloads[0];
                window.DetectiveRealtime.emitNoteDrag(currentBoardId, n.id, n.pos_x, n.pos_y, n.z_index);
            }
        } else if (cardPayloads.length > 0 || notePayloads.length > 0) {
            window.DetectiveRealtime.emitItemsDrag(currentBoardId, cardPayloads, notePayloads);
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

function attachItemDragHandlers(el, item, kind, options = {}) {
    const ignoreTextarea = Boolean(options.ignoreTextarea);
    const onSelect = kind === 'card'
        ? (additive) => toggleSelection(item.id, additive)
        : (additive) => toggleNoteSelection(item.id, additive);

    el.addEventListener('mousedown', (downEvent) => {
        if (downEvent.button !== 0) return;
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
                isDraggingItem = true;
                clearYarnSpotlight();
                dragTargets = resolveDragTargets(item, kind);
                zIndexChanged = bringItemsToFront(dragTargets);
                dragTargets.forEach(t => t.el.classList.add('dragging'));
            }
            if (isDragging && dragTargets) {
                applyDragTargetsDelta(dragTargets, dx / zoom, dy / zoom);
            }
        }

        function onMouseUp(upEvent) {
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
            clearDraggingClass(dragTargets, el);
            isDraggingItem = false;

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
                isDraggingItem = true;
                clearYarnSpotlight();
                dragTargets = resolveDragTargets(item, kind);
                zIndexChanged = bringItemsToFront(dragTargets);
                dragTargets.forEach(target => target.el.classList.add('dragging'));
            }
            if (isDragging && dragTargets) {
                applyDragTargetsDelta(dragTargets, dx / zoom, dy / zoom);
            }
        }

        function cleanupTouchDrag() {
            setActiveTouchDragCanceller(null);
            document.removeEventListener('touchmove', onTouchMove);
            document.removeEventListener('touchend', onTouchEnd);
            document.removeEventListener('touchcancel', onTouchCancel);
            clearDraggingClass(dragTargets, el);
            isDraggingItem = false;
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

function makeDraggable(el, card) {
    attachItemDragHandlers(el, card, 'card');
}

// ---- Selection ----

function toggleSelection(cardId, additive) {
    const card = cards.find(c => c.id === cardId);
    if (!card) return;

    if (!additive) {
        const totalSelected = selectedCardIds.size + selectedNoteIds.size;
        const wasOnlySelected = selectedCardIds.has(cardId) && totalSelected === 1;
        selectedCardIds.forEach(id => {
            const c = cards.find(x => x.id === id);
            if (c) c.el.classList.remove('selected');
        });
        selectedNoteIds.forEach(id => {
            const n = notes.find(x => x.id === id);
            if (n) n.el.classList.remove('selected');
        });
        selectedNoteIds.clear();
        selectedCardIds.clear();
        if (!wasOnlySelected) {
            selectedCardIds.add(cardId);
            card.el.classList.add('selected');
        }
    } else {
        if (selectedCardIds.has(cardId)) {
            selectedCardIds.delete(cardId);
            card.el.classList.remove('selected');
        } else {
            selectedCardIds.add(cardId);
            card.el.classList.add('selected');
        }
    }

    updateToolbar();
}

function toggleNoteSelection(noteId, additive) {
    const note = notes.find(n => n.id === noteId);
    if (!note) return;

    if (!additive) {
        const totalSelected = selectedCardIds.size + selectedNoteIds.size;
        const wasOnlySelected = selectedNoteIds.has(noteId) && totalSelected === 1;
        selectedCardIds.forEach(id => {
            const c = cards.find(x => x.id === id);
            if (c) c.el.classList.remove('selected');
        });
        selectedCardIds.clear();
        selectedNoteIds.forEach(id => {
            const n = notes.find(x => x.id === id);
            if (n) n.el.classList.remove('selected');
        });
        selectedNoteIds.clear();
        if (!wasOnlySelected) {
            selectedNoteIds.add(noteId);
            note.el.classList.add('selected');
        }
    } else {
        if (selectedNoteIds.has(noteId)) {
            selectedNoteIds.delete(noteId);
            note.el.classList.remove('selected');
        } else {
            selectedNoteIds.add(noteId);
            note.el.classList.add('selected');
        }
    }

    updateToolbar();
}

function deselectAll() {
    selectedCardIds.forEach(id => {
        const c = cards.find(x => x.id === id);
        if (c) c.el.classList.remove('selected');
    });
    selectedCardIds.clear();
    selectedNoteIds.forEach(id => {
        const n = notes.find(x => x.id === id);
        if (n) n.el.classList.remove('selected');
    });
    selectedNoteIds.clear();
    updateToolbar();
}

// ---- Toolbar & Contextual Selection Bar ----

function updateToolbar() {
    const selectionBar = document.getElementById('selection-bar');
    const selectionCount = document.getElementById('selection-count');
    const connectBtn = document.getElementById('connect-btn');
    const disconnectBtn = document.getElementById('disconnect-btn');
    const deleteBtn = document.getElementById('delete-selected-btn');
    const editBtn = document.getElementById('edit-selected-btn');

    const totalSelected = selectedCardIds.size + selectedNoteIds.size;
    const hasSelection = Boolean(currentBoardId) && totalSelected > 0;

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
        editBtn.style.display = (hasSelection && selectedCardIds.size === 1 && selectedNoteIds.size === 0)
            ? 'inline-flex'
            : 'none';
    }

    if (connectBtn && disconnectBtn) {
        if (hasSelection && selectedCardIds.size === 2 && selectedNoteIds.size === 0) {
            const [id1, id2] = [...selectedCardIds];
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

    refreshExportButton();
}

// Export lives in export.js (owner view only); guard so board.js works without it.
function refreshExportButton() {
    if (typeof updateExportButton === 'function') updateExportButton();
}

function editSelectedCard() {
    if (selectedCardIds.size !== 1 || selectedNoteIds.size !== 0) return;
    const [id] = [...selectedCardIds];
    const card = cards.find(c => c.id === id);
    if (card) openEditPanel(card);
}

// ---- Delete selected items ----

async function deleteSelected() {
    const cardCount = selectedCardIds.size;
    const noteCount = selectedNoteIds.size;
    const total = cardCount + noteCount;
    let msg;
    if (total === 1) {
        msg = cardCount === 1 ? 'Delete this card?' : 'Delete this note?';
    } else {
        msg = `Delete these ${total} items?`;
    }
    if (!confirm(msg)) return;

    const cardIdsToDelete = [...selectedCardIds];
    for (const id of cardIdsToDelete) {
        const res = await fetch(`/api/cards/${id}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (res.ok) {
            const card = cards.find(c => c.id === id);
            if (card) card.el.remove();
            cards = cards.filter(c => c.id !== id);
            connections = connections.filter(c => c.card_id_1 !== id && c.card_id_2 !== id);
            selectedCardIds.delete(id);
        }
    }

    const noteIdsToDelete = [...selectedNoteIds];
    for (const id of noteIdsToDelete) {
        const res = await fetch(`/api/notes/${id}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (res.ok) {
            const note = notes.find(n => n.id === id);
            if (note) note.el.remove();
            notes = notes.filter(n => n.id !== id);
            selectedNoteIds.delete(id);
        }
    }

    renderConnections();
    updateToolbar();
    closeEditPanel();
}

async function deleteEditingCard() {
    if (!editingCardId) return;
    selectedCardIds.clear();
    selectedCardIds.add(editingCardId);
    selectedNoteIds.clear();
    await deleteSelected();
}

// ---- Notes ----

function addNote(noteData) {
    const note = { ...noteData, z_index: getItemZIndex(noteData) };
    note.el = createNoteElement(note);
    insertCanvasItemInOrder(note.el, note, 'note');
    notes.push(note);
    refreshExportButton();
    return note;
}

function createNoteElement(note) {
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
        e.stopPropagation();
        startNoteEdit(note, el);
    });

    makeNoteDraggable(el, note);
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
    const res = await fetch(`/api/notes/${note.id}`, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ content: note.content }),
    });
    if (res.status === 401) handleUnauthorized();
}

async function saveNotePosition(note, includeZIndex = false) {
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

function makeNoteDraggable(el, note) {
    attachItemDragHandlers(el, note, 'note', { ignoreTextarea: true });
}

// ---- Note Modal ----

function openNoteModal() {
    if (!currentBoardId) return;
    document.getElementById('note-modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('note-content').focus(), 50);
}

function closeNoteModal() {
    document.getElementById('note-modal-overlay').classList.remove('open');
    document.getElementById('note-form').reset();
    pendingNoteCreatePos = null;
}

async function onCreateNote(e) {
    e.preventDefault();
    if (!currentBoardId) return;

    const content = document.getElementById('note-content').value;

    let x, y;
    if (pendingNoteCreatePos) {
        x = pendingNoteCreatePos.x;
        y = pendingNoteCreatePos.y;
    } else {
        const pos = computeNewItemPosition(160, 130);
        x = pos.x;
        y = pos.y;
    }

    const res = await fetch(`/api/boards/${currentBoardId}/notes`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ content, pos_x: Math.round(x), pos_y: Math.round(y) }),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        const noteData = await res.json();
        closeNoteModal();
        addNote(noteData);
        updateFitButtonState();
    }
}

// ---- Save card position ----

async function saveCardPosition(card, includeZIndex = false) {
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

async function saveBatchPositions(dragTargets, includeZIndex = false) {
    if (!currentBoardId || !dragTargets || dragTargets.length === 0) return;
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

    const res = await fetch(`/api/boards/${currentBoardId}/positions`, {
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
                const card = cards.find(c => c.id === updated.id);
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
                const note = notes.find(n => n.id === updated.id);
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

// ---- Modal ----

function openModal() {
    if (!currentBoardId) return;
    clearCreateCardError();
    document.getElementById('modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('card-title').focus(), 50);
}

function closeModal() {
    document.getElementById('modal-overlay').classList.remove('open');
    document.getElementById('card-form').reset();
    clearCreateCardError();
    document.querySelectorAll('#modal-color-picker .color-dot').forEach(d => d.classList.remove('color-dot-selected'));
    document.querySelector('#modal-color-picker .color-dot[data-color=""]').classList.add('color-dot-selected');
    document.getElementById('modal-card-color').value = '';
    pendingCreatePos = null;
}

// ---- Edit Panel ----

function openEditPanel(card) {
    editingCardId = card.id;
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

function closeEditPanel() {
    document.getElementById('edit-panel').classList.remove('open');
    editingCardId = null;
    document.getElementById('edit-card-form').reset();
    clearEditCardError();
    document.getElementById('edit-current-image-wrap').style.display = 'none';
}

async function onSaveEditCard(e) {
    e.preventDefault();
    if (!editingCardId) return;

    clearEditCardError();
    if (!validateImageSize('edit-card-image', 'edit-card-form-error')) return;

    const fd = new FormData(e.target);
    const res = await fetch(`/api/cards/${editingCardId}`, {
        method: 'PUT',
        headers: authHeaders(),
        body: fd,
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (!res.ok) {
        setFormError('edit-card-form-error', await getErrorMessage(res, 'Unable to save card changes.'));
        return;
    }

    const updated = await res.json();
    const card = cards.find(c => c.id === editingCardId);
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
}

function updateCardElement(card) {
    const pinEl = card.el.querySelector('.card-pin');
    pinEl.className = `card-pin pin-${card.pin_position || 'center'}`;

    card.el.classList.toggle('card-inactive', !!card.inactive);

    applyCardColor(card);

    const content = card.el.querySelector('.card-content');
    content.innerHTML = `
        <div class="card-title">${escHtml(card.title)}</div>
        ${card.description ? `<div class="card-description">${escHtml(card.description)}</div>` : ''}
        ${card.image_path ? `<img src="${card.image_path}" class="card-image" alt="">` : ''}
    `;
}
