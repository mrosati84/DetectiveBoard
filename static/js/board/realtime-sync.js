// Real-time board sync, toasts, live cursors, and online presence bar.

import { state, updateEmptyBoardState } from './state.js';
import { viewport, updateFitButtonState } from '../viewport.js';
import { realtime } from '../realtime.js';
import {
    getItemZIndex,
    compareStackEntries,
    insertCanvasItemInOrder,
} from './stacking.js';
import { areConnected, renderConnections } from './yarn.js';
import { addCard, updateCardElement, closeEditPanel, syncTitleRequiredIndicator } from './cards.js';
import { addNote } from './notes.js';
import { addSymbol, applySymbolAppearance, normalizeRotation } from './symbols.js';
import { applyItemDimensions } from './resize.js';
import { updateToolbar } from './selection.js';
import {
    getCollaboratorsModalBoardId,
    closeCollaboratorsModal,
    closeShareModal,
    loadCollaborators,
} from './modals.js';
import {
    pushIncomingNotification,
    formatNotificationMessage,
    onNotificationClick,
} from './notifications.js';
import { updateExportButton } from '../export.js';
import { loadBoards, clearBoard } from '../board.js';
import { showToast } from './toast.js';

export { showToast };

// ---- Real-time board sync ----

const recentEvictionToasts = new Map(); // boardId -> timestamp

function wasRecentlyEvicted(boardId) {
    const key = Number(boardId);
    const ts = recentEvictionToasts.get(key);
    if (!ts) return false;
    if (Date.now() - ts < 3000) return true;
    recentEvictionToasts.delete(key);
    return false;
}

function handleBoardAccessLost(boardId, boardName, reason) {
    if (boardId == null) return;
    const targetId = Number(boardId);
    const displayName = boardName || state.currentBoardName || 'this board';

    if (state.currentBoardId === targetId) {
        realtime.leaveBoard(targetId);
        closeEditPanel();
        if (getCollaboratorsModalBoardId() === targetId) {
            closeCollaboratorsModal();
        }
        closeShareModal();
        state.currentBoardId = null;
        clearBoard();
        document.getElementById('no-board-msg').hidden = false;
        document.getElementById('toolbar').hidden = true;

        if (!wasRecentlyEvicted(targetId)) {
            recentEvictionToasts.set(targetId, Date.now());
            const notice = reason === 'deleted'
                ? `Board "${displayName}" was deleted.`
                : `Your access to "${displayName}" was revoked.`;
            showToast(notice, { type: 'warning', durationMs: 6000 });
        }
    }

    loadBoards();
}

export function syncEditPanelWithCard(card) {
    if (state.editingCardId !== card.id) return;
    const panel = document.getElementById('edit-panel');
    if (!panel || !panel.classList.contains('open')) return;

    const titleInput = document.getElementById('edit-card-title');
    if (titleInput && document.activeElement !== titleInput) {
        titleInput.value = card.title || '';
    }
    const descInput = document.getElementById('edit-card-description');
    if (descInput && document.activeElement !== descInput) {
        descInput.value = card.description || '';
    }

    const imgWrap = document.getElementById('edit-current-image-wrap');
    const img = document.getElementById('edit-current-image');
    if (imgWrap && img) {
        if (card.image_path) {
            img.src = card.image_path;
            imgWrap.hidden = false;
        } else {
            imgWrap.hidden = true;
            img.src = '';
        }
    }

    const pinPos = card.pin_position || 'center';
    document.querySelectorAll('#edit-card-form input[name="pin_position"]').forEach(r => {
        r.checked = r.value === pinPos;
    });

    const inactiveInput = document.getElementById('edit-card-inactive');
    if (inactiveInput) inactiveInput.checked = !!card.inactive;

    const cardColor = card.color || '';
    document.querySelectorAll('#edit-color-picker .color-dot').forEach(dot => {
        dot.classList.toggle('color-dot-selected', dot.dataset.color === cardColor);
    });
    const colorInput = document.getElementById('edit-card-color');
    if (colorInput) colorInput.value = cardColor;
    syncTitleRequiredIndicator('edit-card-image');
}

function applyRemoteBatchPositions(payload) {
    if (!payload || payload.board_id !== state.currentBoardId) return;
    let movedAnyCard = false;
    const toReorder = [];

    if (Array.isArray(payload.cards)) {
        payload.cards.forEach(entry => {
            if (!entry || entry.id == null) return;
            const card = state.cards.find(c => c.id === entry.id);
            if (!card || !card.el || card.el.classList.contains('dragging') || card.el.classList.contains('resizing')) return;
            if (typeof entry.pos_x === 'number' && typeof entry.pos_y === 'number') {
                card.pos_x = entry.pos_x;
                card.pos_y = entry.pos_y;
                card.el.style.left = card.pos_x + 'px';
                card.el.style.top = card.pos_y + 'px';
                movedAnyCard = true;
            }
            if (typeof entry.z_index === 'number') {
                card.z_index = entry.z_index;
                toReorder.push({ el: card.el, item: card, kind: 'card' });
            }
        });
    }

    if (Array.isArray(payload.notes)) {
        payload.notes.forEach(entry => {
            if (!entry || entry.id == null) return;
            const note = state.notes.find(n => n.id === entry.id);
            if (!note || !note.el || note.el.classList.contains('dragging') || note.el.classList.contains('resizing')) return;
            if (typeof entry.pos_x === 'number' && typeof entry.pos_y === 'number') {
                note.pos_x = entry.pos_x;
                note.pos_y = entry.pos_y;
                note.el.style.left = note.pos_x + 'px';
                note.el.style.top = note.pos_y + 'px';
            }
            if (typeof entry.z_index === 'number') {
                note.z_index = entry.z_index;
                toReorder.push({ el: note.el, item: note, kind: 'note' });
            }
        });
    }

    if (Array.isArray(payload.symbols)) {
        payload.symbols.forEach(entry => {
            if (!entry || entry.id == null) return;
            const sym = state.symbols.find(s => s.id === entry.id);
            if (!sym || !sym.el || sym.el.classList.contains('dragging') || sym.el.classList.contains('resizing') || sym.el.classList.contains('rotating')) return;
            if (typeof entry.pos_x === 'number' && typeof entry.pos_y === 'number') {
                sym.pos_x = entry.pos_x;
                sym.pos_y = entry.pos_y;
                sym.el.style.left = sym.pos_x + 'px';
                sym.el.style.top = sym.pos_y + 'px';
            }
            if (typeof entry.z_index === 'number') {
                sym.z_index = entry.z_index;
                toReorder.push({ el: sym.el, item: sym, kind: 'symbol' });
            }
        });
    }

    if (toReorder.length > 0) {
        toReorder.sort((a, b) => compareStackEntries(
            getItemZIndex(a.item), a.kind, a.item.id,
            getItemZIndex(b.item), b.kind, b.item.id
        ));
        toReorder.forEach(entry => {
            insertCanvasItemInOrder(entry.el, entry.item, entry.kind);
        });
    }

    if (movedAnyCard) {
        renderConnections();
    }
}

export function initRealtimeSync() {
    realtime.setHandlers({
        'card:created': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.card) return;
            if (state.cards.some(c => c.id === payload.card.id)) return;
            addCard(payload.card);
        },
        'card:updated': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.card) return;
            const updated = payload.card;
            const card = state.cards.find(c => c.id === updated.id);
            if (!card) {
                addCard(updated);
                renderConnections();
                return;
            }
            card.title = updated.title;
            card.description = updated.description;
            card.image_path = updated.image_path;
            card.pin_position = updated.pin_position;
            card.inactive = updated.inactive;
            card.color = updated.color || null;
            if (typeof updated.z_index === 'number') {
                card.z_index = updated.z_index;
            }
            const isBusy = card.el.classList.contains('dragging') || card.el.classList.contains('resizing');
            if (!isBusy) {
                card.pos_x = updated.pos_x;
                card.pos_y = updated.pos_y;
                if ('width' in updated) card.width = updated.width ?? null;
                if ('height' in updated) card.height = updated.height ?? null;
                card.el.style.left = card.pos_x + 'px';
                card.el.style.top = card.pos_y + 'px';
                applyItemDimensions(card.el, card, 'card');
                if (typeof updated.z_index === 'number') {
                    insertCanvasItemInOrder(card.el, card, 'card');
                }
            }
            updateCardElement(card);
            renderConnections();
            syncEditPanelWithCard(card);
        },
        'card:deleted': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const id = payload.card_id;
            const card = state.cards.find(c => c.id === id);
            if (card && card.el) card.el.remove();
            state.cards = state.cards.filter(c => c.id !== id);
            state.connections = state.connections.filter(c => c.card_id_1 !== id && c.card_id_2 !== id);
            state.selectedCardIds.delete(id);
            renderConnections();
            updateEmptyBoardState();
            updateToolbar();
            updateExportButton();
            if (state.editingCardId === id) {
                closeEditPanel();
                showToast('The card you were editing was deleted.', { type: 'warning', duration: 4000 });
            }
        },
        'note:created': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.note) return;
            if (state.notes.some(n => n.id === payload.note.id)) return;
            addNote(payload.note);
        },
        'note:updated': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.note) return;
            const updated = payload.note;
            const note = state.notes.find(n => n.id === updated.id);
            if (!note) {
                addNote(updated);
                return;
            }
            note.content = updated.content;
            if (typeof updated.z_index === 'number') {
                note.z_index = updated.z_index;
            }
            const isBusy = note.el.classList.contains('dragging') || note.el.classList.contains('resizing');
            if (!isBusy) {
                note.pos_x = updated.pos_x;
                note.pos_y = updated.pos_y;
                if ('width' in updated) note.width = updated.width ?? null;
                if ('height' in updated) note.height = updated.height ?? null;
                note.el.style.left = note.pos_x + 'px';
                note.el.style.top = note.pos_y + 'px';
                applyItemDimensions(note.el, note);
                if (typeof updated.z_index === 'number') {
                    insertCanvasItemInOrder(note.el, note, 'note');
                }
            }
            const textEl = note.el.querySelector('.note-text');
            if (textEl) {
                textEl.textContent = note.content;
            }
        },
        'note:deleted': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const id = payload.note_id;
            const note = state.notes.find(n => n.id === id);
            if (note && note.el) note.el.remove();
            state.notes = state.notes.filter(n => n.id !== id);
            state.selectedNoteIds.delete(id);
            updateEmptyBoardState();
            updateToolbar();
            updateExportButton();
        },
        'symbol:created': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.symbol) return;
            if (state.symbols.some(s => s.id === payload.symbol.id)) return;
            addSymbol(payload.symbol);
        },
        'symbol:updated': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.symbol) return;
            const updated = payload.symbol;
            const sym = state.symbols.find(s => s.id === updated.id);
            if (!sym) {
                addSymbol(updated);
                return;
            }
            if (updated.symbol_type) sym.symbol_type = updated.symbol_type;
            if (updated.color) sym.color = updated.color;
            if (typeof updated.z_index === 'number') {
                sym.z_index = updated.z_index;
            }
            const isBusy = sym.el.classList.contains('dragging') ||
                sym.el.classList.contains('resizing') ||
                sym.el.classList.contains('rotating');
            if (!isBusy) {
                if (typeof updated.pos_x === 'number') sym.pos_x = updated.pos_x;
                if (typeof updated.pos_y === 'number') sym.pos_y = updated.pos_y;
                if ('width' in updated) sym.width = updated.width ?? null;
                if ('height' in updated) sym.height = updated.height ?? null;
                if (typeof updated.rotation === 'number') sym.rotation = normalizeRotation(updated.rotation);
                sym.el.style.left = sym.pos_x + 'px';
                sym.el.style.top = sym.pos_y + 'px';
                if (typeof updated.z_index === 'number') {
                    insertCanvasItemInOrder(sym.el, sym, 'symbol');
                }
            }
            applySymbolAppearance(sym);
            if (state.selectedSymbolIds.has(sym.id)) {
                updateToolbar();
            }
        },
        'symbol:deleted': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const id = payload.symbol_id;
            const sym = state.symbols.find(s => s.id === id);
            if (sym && sym.el) sym.el.remove();
            state.symbols = state.symbols.filter(s => s.id !== id);
            state.selectedSymbolIds.delete(id);
            updateEmptyBoardState();
            updateToolbar();
            updateExportButton();
        },
        'connection:created': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || !payload.connection) return;
            const conn = payload.connection;
            if (state.connections.some(c => c.id === conn.id) || areConnected(conn.card_id_1, conn.card_id_2)) {
                return;
            }
            state.connections.push(conn);
            renderConnections();
            updateToolbar();
        },
        'connection:deleted': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const connId = payload.connection_id;
            const id1 = payload.card_id_1;
            const id2 = payload.card_id_2;
            state.connections = state.connections.filter(c => {
                if (connId != null && c.id === connId) return false;
                if (id1 != null && id2 != null) {
                    if ((c.card_id_1 === id1 && c.card_id_2 === id2) ||
                        (c.card_id_1 === id2 && c.card_id_2 === id1)) {
                        return false;
                    }
                }
                return true;
            });
            renderConnections();
            updateToolbar();
        },
        'board:renamed': (payload) => {
            if (!payload || payload.board_id == null || typeof payload.name !== 'string') return;
            if (payload.board_id === state.currentBoardId) {
                state.currentBoardName = payload.name;
            }
            const item = document.querySelector(`.board-item[data-board-id="${payload.board_id}"] .board-item-name`);
            if (item) {
                item.textContent = payload.name;
            }
        },
        'card:drag': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const card = state.cards.find(c => c.id === payload.card_id);
            if (!card || !card.el || card.el.classList.contains('dragging') || card.el.classList.contains('resizing')) return;
            card.pos_x = payload.pos_x;
            card.pos_y = payload.pos_y;
            card.el.style.left = card.pos_x + 'px';
            card.el.style.top = card.pos_y + 'px';
            if (typeof payload.z_index === 'number') {
                card.z_index = payload.z_index;
                insertCanvasItemInOrder(card.el, card, 'card');
            }
            renderConnections();
        },
        'note:drag': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const note = state.notes.find(n => n.id === payload.note_id);
            if (!note || !note.el || note.el.classList.contains('dragging') || note.el.classList.contains('resizing')) return;
            note.pos_x = payload.pos_x;
            note.pos_y = payload.pos_y;
            note.el.style.left = note.pos_x + 'px';
            note.el.style.top = note.pos_y + 'px';
            if (typeof payload.z_index === 'number') {
                note.z_index = payload.z_index;
                insertCanvasItemInOrder(note.el, note, 'note');
            }
        },
        'card:resize': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const card = state.cards.find(c => c.id === payload.card_id);
            if (!card || !card.el || card.el.classList.contains('resizing')) return;
            if (typeof payload.pos_x === 'number' && typeof payload.pos_y === 'number') {
                card.pos_x = payload.pos_x;
                card.pos_y = payload.pos_y;
                card.el.style.left = card.pos_x + 'px';
                card.el.style.top = card.pos_y + 'px';
            }
            if ('width' in payload) card.width = payload.width ?? null;
            if ('height' in payload) card.height = payload.height ?? null;
            applyItemDimensions(card.el, card, 'card');
            renderConnections();
        },
        'note:resize': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const note = state.notes.find(n => n.id === payload.note_id);
            if (!note || !note.el || note.el.classList.contains('resizing')) return;
            if (typeof payload.pos_x === 'number' && typeof payload.pos_y === 'number') {
                note.pos_x = payload.pos_x;
                note.pos_y = payload.pos_y;
                note.el.style.left = note.pos_x + 'px';
                note.el.style.top = note.pos_y + 'px';
            }
            if ('width' in payload) note.width = payload.width ?? null;
            if ('height' in payload) note.height = payload.height ?? null;
            applyItemDimensions(note.el, note);
        },
        'symbol:drag': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const sym = state.symbols.find(s => s.id === payload.symbol_id);
            if (!sym || !sym.el || sym.el.classList.contains('dragging') || sym.el.classList.contains('resizing')) return;
            sym.pos_x = payload.pos_x;
            sym.pos_y = payload.pos_y;
            sym.el.style.left = sym.pos_x + 'px';
            sym.el.style.top = sym.pos_y + 'px';
            if (typeof payload.z_index === 'number') {
                sym.z_index = payload.z_index;
                insertCanvasItemInOrder(sym.el, sym, 'symbol');
            }
        },
        'symbol:resize': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const sym = state.symbols.find(s => s.id === payload.symbol_id);
            if (!sym || !sym.el || sym.el.classList.contains('resizing')) return;
            if (typeof payload.pos_x === 'number' && typeof payload.pos_y === 'number') {
                sym.pos_x = payload.pos_x;
                sym.pos_y = payload.pos_y;
                sym.el.style.left = sym.pos_x + 'px';
                sym.el.style.top = sym.pos_y + 'px';
            }
            if ('width' in payload) sym.width = payload.width ?? null;
            if ('height' in payload) sym.height = payload.height ?? null;
            applyItemDimensions(sym.el, sym, 'symbol');
        },
        'symbol:rotate': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const sym = state.symbols.find(s => s.id === payload.symbol_id);
            if (!sym || !sym.el || sym.el.classList.contains('rotating')) return;
            if (typeof payload.rotation === 'number') {
                sym.rotation = normalizeRotation(payload.rotation);
                sym.el.style.setProperty('--symbol-rotation', `${sym.rotation}deg`);
            }
        },
        'items:drag': (payload) => {
            applyRemoteBatchPositions(payload);
        },
        'items:positions': (payload) => {
            applyRemoteBatchPositions(payload);
        },
        'items:pasted': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            const incoming = [];
            if (Array.isArray(payload.cards)) {
                payload.cards.forEach(card => {
                    if (card && card.id != null && !state.cards.some(c => c.id === card.id)) {
                        incoming.push({ kind: 'card', item: card });
                    }
                });
            }
            if (Array.isArray(payload.notes)) {
                payload.notes.forEach(note => {
                    if (note && note.id != null && !state.notes.some(n => n.id === note.id)) {
                        incoming.push({ kind: 'note', item: note });
                    }
                });
            }
            if (Array.isArray(payload.symbols)) {
                payload.symbols.forEach(symbol => {
                    if (symbol && symbol.id != null && !state.symbols.some(s => s.id === symbol.id)) {
                        incoming.push({ kind: 'symbol', item: symbol });
                    }
                });
            }
            incoming.sort((a, b) => compareStackEntries(
                getItemZIndex(a.item), a.kind, a.item.id,
                getItemZIndex(b.item), b.kind, b.item.id
            ));
            incoming.forEach(entry => {
                if (entry.kind === 'card') {
                    addCard(entry.item);
                } else if (entry.kind === 'note') {
                    addNote(entry.item);
                } else {
                    addSymbol(entry.item);
                }
            });
            if (Array.isArray(payload.connections)) {
                payload.connections.forEach(conn => {
                    if (!conn || conn.card_id_1 == null || conn.card_id_2 == null) return;
                    if (
                        state.connections.some(c => c.id === conn.id) ||
                        areConnected(conn.card_id_1, conn.card_id_2)
                    ) {
                        return;
                    }
                    state.connections.push(conn);
                });
            }
            renderConnections();
            updateEmptyBoardState();
            updateToolbar();
            updateExportButton();
            updateFitButtonState();
        },
        'presence:update': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId) return;
            renderPresenceBar(Array.isArray(payload.users) ? payload.users : []);
        },
        'cursor:move': (payload) => {
            renderRemoteCursor(payload);
        },
        'cursor:remove': (payload) => {
            if (!payload || payload.board_id !== state.currentBoardId || payload.user_id == null) return;
            removeRemoteCursor(payload.user_id);
        },
        'notification:new': (payload) => {
            if (!payload || !payload.notification) return;
            const notif = payload.notification;
            pushIncomingNotification(notif, payload.unread_count);

            const skipDuplicateRevokeToast = (
                notif.type === 'access_revoked' &&
                notif.board_id != null &&
                wasRecentlyEvicted(notif.board_id)
            );
            if (!skipDuplicateRevokeToast) {
                const toastOpts = {};
                if (notif.type === 'access_revoked') {
                    toastOpts.type = 'warning';
                }
                if (notif.type === 'board_shared' && notif.board_id) {
                    toastOpts.onClick = () => onNotificationClick(notif);
                }
                showToast(formatNotificationMessage(notif), toastOpts);
            }
        },
        'board:shared': () => {
            loadBoards();
        },
        'board:revoked': (payload) => {
            if (!payload || payload.board_id == null) return;
            handleBoardAccessLost(payload.board_id, payload.board_name, 'revoked');
        },
        'board:deleted': (payload) => {
            if (!payload || payload.board_id == null) return;
            handleBoardAccessLost(payload.board_id, payload.board_name, 'deleted');
        },
        'collaborator:left': (payload) => {
            loadBoards();
            if (payload && payload.board_id != null && getCollaboratorsModalBoardId() === payload.board_id) {
                const overlay = document.getElementById('collaborators-modal-overlay');
                if (overlay && overlay.classList.contains('open')) {
                    loadCollaborators();
                }
            }
        },
        'disconnect': () => {
            clearRemoteCursors();
            clearPresenceBar();
        },
    });
}

// ---- Live cursors & online presence ----

const REMOTE_CURSOR_IDLE_MS = 5000;
const REMOTE_CURSOR_FADE_MS = 220;
const remoteCursors = new Map(); // userId (number) -> { el, fadeTimer, removeTimer }

function isCurrentUserEntry(entry) {
    if (!state.currentUser || !entry) return false;
    if (state.currentUser.id != null && entry.user_id != null) {
        return Number(entry.user_id) === Number(state.currentUser.id);
    }
    if (state.currentUser.username && entry.username) {
        return entry.username === state.currentUser.username;
    }
    return false;
}

function getCursorsLayer() {
    let layer = document.getElementById('cursors-layer');
    if (!layer) {
        const canvas = document.getElementById('canvas');
        if (!canvas) return null;
        layer = document.createElement('div');
        layer.id = 'cursors-layer';
        layer.className = 'cursors-layer';
        layer.setAttribute('aria-hidden', 'true');
        canvas.appendChild(layer);
    }
    layer.style.setProperty('--canvas-zoom', String(viewport.zoom));
    return layer;
}

function createRemoteCursorElement(userId, username, color) {
    const cursorEl = document.createElement('div');
    cursorEl.className = 'remote-cursor';
    cursorEl.dataset.userId = String(userId);

    const inner = document.createElement('div');
    inner.className = 'remote-cursor-inner';

    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('class', 'remote-cursor-pointer');
    svg.setAttribute('width', '18');
    svg.setAttribute('height', '22');
    svg.setAttribute('viewBox', '0 0 18 22');
    svg.setAttribute('fill', 'none');

    const path = document.createElementNS(svgNS, 'path');
    path.setAttribute('d', 'M1.5 1.5L16.5 11.2L9.4 12.6L6.2 19.5L1.5 1.5Z');
    path.setAttribute('fill', color || '#9a6324');
    path.setAttribute('stroke', '#ffffff');
    path.setAttribute('stroke-width', '1.5');
    path.setAttribute('stroke-linejoin', 'round');
    svg.appendChild(path);

    const label = document.createElement('span');
    label.className = 'remote-cursor-label';
    label.style.backgroundColor = color || '#9a6324';
    label.textContent = username || 'Collaborator';

    inner.appendChild(svg);
    inner.appendChild(label);
    cursorEl.appendChild(inner);
    return cursorEl;
}

function renderRemoteCursor(payload) {
    if (!payload || payload.board_id !== state.currentBoardId) return;
    if (payload.user_id == null || isCurrentUserEntry(payload)) return;
    const x = Number(payload.x);
    const y = Number(payload.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;

    const layer = getCursorsLayer();
    if (!layer) return;

    const userId = Number(payload.user_id);
    const color = typeof payload.color === 'string' && payload.color ? payload.color : '#9a6324';
    const username = typeof payload.username === 'string' ? payload.username : 'Collaborator';

    let entry = remoteCursors.get(userId);
    if (!entry) {
        const el = createRemoteCursorElement(userId, username, color);
        el.style.transform = `translate(${x}px, ${y}px)`;
        layer.appendChild(el);
        entry = { el, fadeTimer: null, removeTimer: null };
        remoteCursors.set(userId, entry);
    } else {
        if (entry.fadeTimer) clearTimeout(entry.fadeTimer);
        if (entry.removeTimer) clearTimeout(entry.removeTimer);
        entry.el.classList.remove('remote-cursor-fading');
        entry.el.style.transform = `translate(${x}px, ${y}px)`;
        const label = entry.el.querySelector('.remote-cursor-label');
        if (label) {
            if (label.textContent !== username) label.textContent = username;
            label.style.backgroundColor = color;
        }
        const path = entry.el.querySelector('.remote-cursor-pointer path');
        if (path) path.setAttribute('fill', color);
    }

    entry.fadeTimer = setTimeout(() => {
        entry.el.classList.add('remote-cursor-fading');
        entry.removeTimer = setTimeout(() => {
            removeRemoteCursor(userId);
        }, REMOTE_CURSOR_FADE_MS);
    }, REMOTE_CURSOR_IDLE_MS);
}

function removeRemoteCursor(userId) {
    const key = Number(userId);
    const entry = remoteCursors.get(key);
    if (!entry) return;
    if (entry.fadeTimer) clearTimeout(entry.fadeTimer);
    if (entry.removeTimer) clearTimeout(entry.removeTimer);
    if (entry.el && entry.el.parentNode) {
        entry.el.parentNode.removeChild(entry.el);
    }
    remoteCursors.delete(key);
}

export function clearRemoteCursors() {
    remoteCursors.forEach((entry) => {
        if (entry.fadeTimer) clearTimeout(entry.fadeTimer);
        if (entry.removeTimer) clearTimeout(entry.removeTimer);
        if (entry.el && entry.el.parentNode) {
            entry.el.parentNode.removeChild(entry.el);
        }
    });
    remoteCursors.clear();
    const layer = document.getElementById('cursors-layer');
    if (layer) layer.innerHTML = '';
}

function getPresenceInitials(username) {
    const clean = String(username || '').trim();
    if (!clean) return '?';
    const parts = clean.split(/[\s._-]+/).filter(Boolean);
    if (parts.length >= 2) {
        return (parts[0][0] + parts[1][0]).toUpperCase();
    }
    return clean.slice(0, 2).toUpperCase();
}

function renderPresenceBar(users) {
    const bar = document.getElementById('presence-bar');
    if (!bar) return;

    const activeIds = new Set();
    const others = [];
    users.forEach((u) => {
        if (!u || u.user_id == null) return;
        activeIds.add(Number(u.user_id));
        if (!isCurrentUserEntry(u)) {
            others.push(u);
        }
    });

    // Clean up any stale remote cursors for users who are no longer online.
    Array.from(remoteCursors.keys()).forEach((uid) => {
        if (!activeIds.has(uid)) {
            removeRemoteCursor(uid);
        }
    });

    bar.innerHTML = '';
    if (others.length === 0) {
        bar.hidden = true;
        return;
    }

    others.forEach((u) => {
        const pill = document.createElement('span');
        pill.className = 'presence-avatar';
        pill.style.backgroundColor = u.color || '#9a6324';
        pill.title = u.username ? `${u.username} (online)` : 'Online collaborator';
        pill.setAttribute('aria-label', pill.title);
        pill.dataset.userId = String(u.user_id);
        pill.textContent = getPresenceInitials(u.username);
        bar.appendChild(pill);
    });
    bar.hidden = false;
}

export function clearPresenceBar() {
    const bar = document.getElementById('presence-bar');
    if (!bar) return;
    bar.innerHTML = '';
    bar.hidden = true;
}
