// In-memory board clipboard for copying and pasting cards, notes, symbols, and internal connections.
// Persists across board switches in the same tab (not cleared by clearBoard()); cleared on logout.

import { state, authHeaders, getErrorMessage, updateEmptyBoardState } from './state.js';
import { viewport, getSafeViewportInsets, updateFitButtonState } from '../viewport.js';
import { getItemZIndex, compareStackEntries } from './stacking.js';
import { addCard } from './cards.js';
import { addNote } from './notes.js';
import { addSymbol } from './symbols.js';
import { areConnected, renderConnections } from './yarn.js';
import { applySelectionSets } from './selection.js';
import { handleUnauthorized } from './modals.js';
import { showToast } from './toast.js';
import { updateExportButton } from '../export.js';

const PASTE_OFFSET = 24;
const DEFAULT_SIZES = {
    card: { width: 210, height: 120 },
    note: { width: 180, height: 120 },
    symbol: { width: 120, height: 120 },
};

let clipboardSnapshot = null;
let isPasting = false;

export function hasClipboardItems() {
    if (!clipboardSnapshot) return false;
    return (
        clipboardSnapshot.cards.length > 0 ||
        clipboardSnapshot.notes.length > 0 ||
        clipboardSnapshot.symbols.length > 0
    );
}

export function clearClipboard() {
    clipboardSnapshot = null;
}

function getItemBounds(item, kind) {
    const defaults = DEFAULT_SIZES[kind];
    const width = (item.el && item.el.offsetWidth) || item.width || defaults.width;
    const height = (item.el && item.el.offsetHeight) || item.height || defaults.height;
    return {
        minX: item.pos_x,
        minY: item.pos_y,
        maxX: item.pos_x + width,
        maxY: item.pos_y + height,
    };
}

function isBoundsVisibleInViewport(bounds) {
    const board = document.getElementById('board');
    if (!board || !bounds) return true;
    const rect = board.getBoundingClientRect();
    const insets = getSafeViewportInsets();
    const sx1 = viewport.panX + bounds.minX * viewport.zoom;
    const sy1 = viewport.panY + bounds.minY * viewport.zoom;
    const sx2 = viewport.panX + bounds.maxX * viewport.zoom;
    const sy2 = viewport.panY + bounds.maxY * viewport.zoom;
    return (
        sx2 > insets.left &&
        sx1 < rect.width - insets.right &&
        sy2 > insets.top &&
        sy1 < rect.height - insets.bottom
    );
}

function computePasteDelta(targetBoardId) {
    const isSameBoard = targetBoardId === clipboardSnapshot.sourceBoardId;
    const originalVisible = isBoundsVisibleInViewport(clipboardSnapshot.bounds);
    const step = clipboardSnapshot.pasteCount;

    if (isSameBoard && originalVisible) {
        return {
            dx: PASTE_OFFSET * step,
            dy: PASTE_OFFSET * step,
        };
    }

    const board = document.getElementById('board');
    const rect = board
        ? board.getBoundingClientRect()
        : { width: window.innerWidth, height: window.innerHeight };
    const insets = getSafeViewportInsets();
    const availW = Math.max(80, rect.width - insets.left - insets.right);
    const availH = Math.max(80, rect.height - insets.top - insets.bottom);
    const viewCenterWorldX = (insets.left + availW / 2 - viewport.panX) / viewport.zoom;
    const viewCenterWorldY = (insets.top + availH / 2 - viewport.panY) / viewport.zoom;

    const { bounds } = clipboardSnapshot;
    const origCenterX = (bounds.minX + bounds.maxX) / 2;
    const origCenterY = (bounds.minY + bounds.maxY) / 2;
    const cascade = PASTE_OFFSET * (step - 1);

    return {
        dx: viewCenterWorldX - origCenterX + cascade,
        dy: viewCenterWorldY - origCenterY + cascade,
    };
}

export function copySelectedItems() {
    if (!state.currentUser || !state.currentBoardId) return false;

    const selectedCards = state.cards.filter(c => state.selectedCardIds.has(c.id));
    const selectedNotes = state.notes.filter(n => state.selectedNoteIds.has(n.id));
    const selectedSymbols = state.symbols.filter(s => state.selectedSymbolIds.has(s.id));
    const total = selectedCards.length + selectedNotes.length + selectedSymbols.length;
    if (total === 0) return false;

    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    const extendBounds = (item, kind) => {
        const b = getItemBounds(item, kind);
        minX = Math.min(minX, b.minX);
        minY = Math.min(minY, b.minY);
        maxX = Math.max(maxX, b.maxX);
        maxY = Math.max(maxY, b.maxY);
    };

    const cardIdToKey = new Map();
    const cards = selectedCards.map((card, idx) => {
        const clientKey = `card-${idx}`;
        cardIdToKey.set(card.id, clientKey);
        extendBounds(card, 'card');
        return {
            client_key: clientKey,
            title: card.title ?? null,
            description: card.description ?? null,
            pos_x: card.pos_x,
            pos_y: card.pos_y,
            pin_position: card.pin_position || 'center',
            inactive: Boolean(card.inactive),
            color: card.color || null,
            width: card.width ?? null,
            height: card.height ?? null,
            z_index: getItemZIndex(card),
            source_card_id: card.image_path ? card.id : null,
        };
    });

    const notes = selectedNotes.map((note, idx) => {
        extendBounds(note, 'note');
        return {
            client_key: `note-${idx}`,
            content: note.content ?? '',
            pos_x: note.pos_x,
            pos_y: note.pos_y,
            width: note.width ?? null,
            height: note.height ?? null,
            z_index: getItemZIndex(note),
        };
    });

    const symbols = selectedSymbols.map((sym, idx) => {
        extendBounds(sym, 'symbol');
        return {
            client_key: `symbol-${idx}`,
            symbol_type: sym.symbol_type,
            color: sym.color,
            pos_x: sym.pos_x,
            pos_y: sym.pos_y,
            width: sym.width ?? null,
            height: sym.height ?? null,
            rotation: Number.isFinite(Number(sym.rotation)) ? Number(sym.rotation) : 0,
            z_index: getItemZIndex(sym),
        };
    });

    const connections = [];
    state.connections.forEach(conn => {
        const fromKey = cardIdToKey.get(conn.card_id_1);
        const toKey = cardIdToKey.get(conn.card_id_2);
        if (fromKey && toKey) {
            connections.push({ from_key: fromKey, to_key: toKey });
        }
    });

    clipboardSnapshot = {
        sourceBoardId: state.currentBoardId,
        pasteCount: 0,
        lastTargetBoardId: null,
        bounds: {
            minX,
            minY,
            maxX,
            maxY,
            width: Math.max(0, maxX - minX),
            height: Math.max(0, maxY - minY),
        },
        cards,
        notes,
        symbols,
        connections,
    };

    showToast(total === 1 ? 'Copied 1 item' : `Copied ${total} items`, {
        type: 'info',
        durationMs: 2000,
    });
    return true;
}

export async function pasteFromClipboard() {
    if (!state.currentUser || !state.currentBoardId || !hasClipboardItems() || isPasting) {
        return false;
    }

    const targetBoardId = state.currentBoardId;
    const prevPasteCount = clipboardSnapshot.pasteCount;
    const prevTargetBoardId = clipboardSnapshot.lastTargetBoardId;
    if (clipboardSnapshot.lastTargetBoardId !== targetBoardId) {
        clipboardSnapshot.pasteCount = 0;
    }
    clipboardSnapshot.pasteCount += 1;

    const { dx, dy } = computePasteDelta(targetBoardId);
    const payload = {
        cards: clipboardSnapshot.cards.map(card => ({
            ...card,
            pos_x: Math.round((card.pos_x + dx) * 100) / 100,
            pos_y: Math.round((card.pos_y + dy) * 100) / 100,
        })),
        notes: clipboardSnapshot.notes.map(note => ({
            ...note,
            pos_x: Math.round((note.pos_x + dx) * 100) / 100,
            pos_y: Math.round((note.pos_y + dy) * 100) / 100,
        })),
        symbols: clipboardSnapshot.symbols.map(sym => ({
            ...sym,
            pos_x: Math.round((sym.pos_x + dx) * 100) / 100,
            pos_y: Math.round((sym.pos_y + dy) * 100) / 100,
        })),
        connections: clipboardSnapshot.connections.map(conn => ({ ...conn })),
    };

    isPasting = true;
    try {
        const res = await fetch(`/api/boards/${targetBoardId}/paste`, {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(payload),
        });
        if (res.status === 401) {
            clipboardSnapshot.pasteCount = prevPasteCount;
            clipboardSnapshot.lastTargetBoardId = prevTargetBoardId;
            handleUnauthorized();
            return false;
        }
        if (!res.ok) {
            clipboardSnapshot.pasteCount = prevPasteCount;
            clipboardSnapshot.lastTargetBoardId = prevTargetBoardId;
            showToast(await getErrorMessage(res, 'Failed to paste items.'), { type: 'error' });
            return false;
        }

        const data = await res.json();
        clipboardSnapshot.lastTargetBoardId = targetBoardId;

        if (state.currentBoardId !== targetBoardId) {
            return true;
        }

        const newCardIds = new Set();
        const newNoteIds = new Set();
        const newSymbolIds = new Set();
        const createdEntries = [];

        if (Array.isArray(data.cards)) {
            data.cards.forEach(card => {
                if (!card || card.id == null) return;
                newCardIds.add(card.id);
                if (!state.cards.some(c => c.id === card.id)) {
                    createdEntries.push({ kind: 'card', item: card });
                }
            });
        }
        if (Array.isArray(data.notes)) {
            data.notes.forEach(note => {
                if (!note || note.id == null) return;
                newNoteIds.add(note.id);
                if (!state.notes.some(n => n.id === note.id)) {
                    createdEntries.push({ kind: 'note', item: note });
                }
            });
        }
        if (Array.isArray(data.symbols)) {
            data.symbols.forEach(sym => {
                if (!sym || sym.id == null) return;
                newSymbolIds.add(sym.id);
                if (!state.symbols.some(s => s.id === sym.id)) {
                    createdEntries.push({ kind: 'symbol', item: sym });
                }
            });
        }

        createdEntries.sort((a, b) => compareStackEntries(
            getItemZIndex(a.item), a.kind, a.item.id,
            getItemZIndex(b.item), b.kind, b.item.id
        ));
        createdEntries.forEach(entry => {
            if (entry.kind === 'card') {
                addCard(entry.item);
            } else if (entry.kind === 'note') {
                addNote(entry.item);
            } else {
                addSymbol(entry.item);
            }
        });

        if (Array.isArray(data.connections)) {
            data.connections.forEach(conn => {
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
        updateExportButton();
        updateFitButtonState();
        applySelectionSets(newCardIds, newNoteIds, newSymbolIds);
        return true;
    } catch (_) {
        if (clipboardSnapshot) {
            clipboardSnapshot.pasteCount = prevPasteCount;
            clipboardSnapshot.lastTargetBoardId = prevTargetBoardId;
        }
        showToast('Network error while pasting items.', { type: 'error' });
        return false;
    } finally {
        isPasting = false;
    }
}
