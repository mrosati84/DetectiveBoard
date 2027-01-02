// Real-time Socket.IO client manager for DetectiveBoard.
// Accesses the vendored Socket.IO client via window.io.

const DRAG_THROTTLE_MS = 35;
const CURSOR_THROTTLE_MS = 45;

const BOARD_EVENTS = [
    'card:created',
    'card:updated',
    'card:deleted',
    'note:created',
    'note:updated',
    'note:deleted',
    'symbol:created',
    'symbol:updated',
    'symbol:deleted',
    'connection:created',
    'connection:deleted',
    'board:renamed',
    'card:drag',
    'note:drag',
    'symbol:drag',
    'card:resize',
    'note:resize',
    'symbol:resize',
    'symbol:rotate',
    'items:drag',
    'items:positions',
    'items:pasted',
    'presence:update',
    'cursor:move',
    'cursor:remove',
    'notification:new',
    'board:shared',
    'board:revoked',
    'board:deleted',
    'collaborator:left',
];

let socket = null;
let activeBoardId = null;
const handlers = {};

let lastCardDragEmit = 0;
let pendingCardDrag = null;
let cardDragTimer = null;

let lastNoteDragEmit = 0;
let pendingNoteDrag = null;
let noteDragTimer = null;

let lastItemsDragEmit = 0;
let pendingItemsDrag = null;
let itemsDragTimer = null;

let lastCardResizeEmit = 0;
let pendingCardResize = null;
let cardResizeTimer = null;

let lastNoteResizeEmit = 0;
let pendingNoteResize = null;
let noteResizeTimer = null;

let lastSymbolDragEmit = 0;
let pendingSymbolDrag = null;
let symbolDragTimer = null;

let lastSymbolResizeEmit = 0;
let pendingSymbolResize = null;
let symbolResizeTimer = null;

let lastSymbolRotateEmit = 0;
let pendingSymbolRotate = null;
let symbolRotateTimer = null;

let lastCursorEmit = 0;
let pendingCursorMove = null;
let cursorMoveTimer = null;

function dispatch(event, payload) {
    const list = handlers[event];
    if (!list || !list.length) return;
    for (let i = 0; i < list.length; i++) {
        try {
            list[i](payload);
        } catch (err) {
            console.error('[realtime] handler error for', event, err);
        }
    }
}

export function on(event, fn) {
    if (typeof fn !== 'function') return;
    if (!handlers[event]) handlers[event] = [];
    handlers[event].push(fn);
}

export function setHandlers(map) {
    if (!map || typeof map !== 'object') return;
    Object.keys(map).forEach((event) => {
        on(event, map[event]);
    });
}

function clearCursorTimer() {
    if (cursorMoveTimer) {
        clearTimeout(cursorMoveTimer);
        cursorMoveTimer = null;
    }
    pendingCursorMove = null;
}

function clearDragTimers() {
    if (cardDragTimer) {
        clearTimeout(cardDragTimer);
        cardDragTimer = null;
    }
    pendingCardDrag = null;
    if (noteDragTimer) {
        clearTimeout(noteDragTimer);
        noteDragTimer = null;
    }
    pendingNoteDrag = null;
    if (itemsDragTimer) {
        clearTimeout(itemsDragTimer);
        itemsDragTimer = null;
    }
    pendingItemsDrag = null;
    if (cardResizeTimer) {
        clearTimeout(cardResizeTimer);
        cardResizeTimer = null;
    }
    pendingCardResize = null;
    if (noteResizeTimer) {
        clearTimeout(noteResizeTimer);
        noteResizeTimer = null;
    }
    pendingNoteResize = null;
    if (symbolDragTimer) {
        clearTimeout(symbolDragTimer);
        symbolDragTimer = null;
    }
    pendingSymbolDrag = null;
    if (symbolResizeTimer) {
        clearTimeout(symbolResizeTimer);
        symbolResizeTimer = null;
    }
    pendingSymbolResize = null;
    if (symbolRotateTimer) {
        clearTimeout(symbolRotateTimer);
        symbolRotateTimer = null;
    }
    pendingSymbolRotate = null;
    clearCursorTimer();
}

export function connect() {
    if (typeof window.io !== 'function') return;
    if (socket) {
        if (!socket.connected) socket.connect();
        return;
    }
    socket = window.io({
        withCredentials: true,
        transports: ['websocket', 'polling'],
        reconnection: true,
    });

    socket.on('connect', () => {
        if (activeBoardId !== null) {
            socket.emit('board:join', { board_id: activeBoardId });
        }
        dispatch('connect', { socketId: socket.id });
    });

    socket.on('disconnect', (reason) => {
        dispatch('disconnect', { reason });
    });

    BOARD_EVENTS.forEach((eventName) => {
        socket.on(eventName, (payload) => {
            dispatch(eventName, payload);
        });
    });
}

export function disconnect() {
    clearDragTimers();
    if (socket) {
        if (socket.connected && activeBoardId !== null) {
            socket.emit('board:leave', { board_id: activeBoardId });
        }
        socket.disconnect();
        socket = null;
    }
    activeBoardId = null;
}

export function joinBoard(boardId) {
    if (typeof boardId !== 'number' || !Number.isFinite(boardId)) return;
    const previous = activeBoardId;
    if (previous !== boardId) {
        clearCursorTimer();
    }
    activeBoardId = boardId;
    if (socket && socket.connected) {
        if (previous !== null && previous !== boardId) {
            socket.emit('board:leave', { board_id: previous });
        }
        socket.emit('board:join', { board_id: boardId });
    }
}

export function leaveBoard(boardId) {
    clearCursorTimer();
    const target = typeof boardId === 'number' ? boardId : activeBoardId;
    if (target !== null && socket && socket.connected) {
        socket.emit('board:leave', { board_id: target });
    }
    if (activeBoardId === target) {
        activeBoardId = null;
    }
}

export function getSocketId() {
    return socket && socket.connected && socket.id ? socket.id : null;
}

export function emitCardDrag(boardId, cardId, posX, posY, zIndex) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        card_id: cardId,
        pos_x: posX,
        pos_y: posY,
    };
    if (typeof zIndex === 'number' && Number.isFinite(zIndex)) {
        payload.z_index = zIndex;
    }
    const now = Date.now();
    const elapsed = now - lastCardDragEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastCardDragEmit = now;
        pendingCardDrag = null;
        if (cardDragTimer) {
            clearTimeout(cardDragTimer);
            cardDragTimer = null;
        }
        socket.emit('card:drag', payload);
    } else {
        pendingCardDrag = payload;
        if (!cardDragTimer) {
            cardDragTimer = setTimeout(() => {
                cardDragTimer = null;
                if (pendingCardDrag && socket && socket.connected) {
                    lastCardDragEmit = Date.now();
                    socket.emit('card:drag', pendingCardDrag);
                    pendingCardDrag = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitNoteDrag(boardId, noteId, posX, posY, zIndex) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        note_id: noteId,
        pos_x: posX,
        pos_y: posY,
    };
    if (typeof zIndex === 'number' && Number.isFinite(zIndex)) {
        payload.z_index = zIndex;
    }
    const now = Date.now();
    const elapsed = now - lastNoteDragEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastNoteDragEmit = now;
        pendingNoteDrag = null;
        if (noteDragTimer) {
            clearTimeout(noteDragTimer);
            noteDragTimer = null;
        }
        socket.emit('note:drag', payload);
    } else {
        pendingNoteDrag = payload;
        if (!noteDragTimer) {
            noteDragTimer = setTimeout(() => {
                noteDragTimer = null;
                if (pendingNoteDrag && socket && socket.connected) {
                    lastNoteDragEmit = Date.now();
                    socket.emit('note:drag', pendingNoteDrag);
                    pendingNoteDrag = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitItemsDrag(boardId, cardsList, notesList, symbolsList) {
    if (!socket || !socket.connected || boardId == null) return;
    const cardsPayload = Array.isArray(cardsList) ? cardsList : [];
    const notesPayload = Array.isArray(notesList) ? notesList : [];
    const symbolsPayload = Array.isArray(symbolsList) ? symbolsList : [];
    if (cardsPayload.length === 0 && notesPayload.length === 0 && symbolsPayload.length === 0) return;
    const payload = {
        board_id: boardId,
        cards: cardsPayload,
        notes: notesPayload,
        symbols: symbolsPayload,
    };
    const now = Date.now();
    const elapsed = now - lastItemsDragEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastItemsDragEmit = now;
        pendingItemsDrag = null;
        if (itemsDragTimer) {
            clearTimeout(itemsDragTimer);
            itemsDragTimer = null;
        }
        socket.emit('items:drag', payload);
    } else {
        pendingItemsDrag = payload;
        if (!itemsDragTimer) {
            itemsDragTimer = setTimeout(() => {
                itemsDragTimer = null;
                if (pendingItemsDrag && socket && socket.connected) {
                    lastItemsDragEmit = Date.now();
                    socket.emit('items:drag', pendingItemsDrag);
                    pendingItemsDrag = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitCursorMove(boardId, x, y) {
    if (!socket || !socket.connected || boardId == null) return;
    if (typeof x !== 'number' || typeof y !== 'number' || !Number.isFinite(x) || !Number.isFinite(y)) {
        return;
    }
    const payload = {
        board_id: boardId,
        x,
        y,
    };
    const now = Date.now();
    const elapsed = now - lastCursorEmit;
    if (elapsed >= CURSOR_THROTTLE_MS) {
        lastCursorEmit = now;
        pendingCursorMove = null;
        if (cursorMoveTimer) {
            clearTimeout(cursorMoveTimer);
            cursorMoveTimer = null;
        }
        socket.emit('cursor:move', payload);
    } else {
        pendingCursorMove = payload;
        if (!cursorMoveTimer) {
            cursorMoveTimer = setTimeout(() => {
                cursorMoveTimer = null;
                if (pendingCursorMove && socket && socket.connected && pendingCursorMove.board_id === activeBoardId) {
                    lastCursorEmit = Date.now();
                    socket.emit('cursor:move', pendingCursorMove);
                    pendingCursorMove = null;
                }
            }, CURSOR_THROTTLE_MS - elapsed);
        }
    }
}

export function emitCardResize(boardId, cardId, posX, posY, width, height) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        card_id: cardId,
        pos_x: posX,
        pos_y: posY,
        width,
        height,
    };
    const now = Date.now();
    const elapsed = now - lastCardResizeEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastCardResizeEmit = now;
        pendingCardResize = null;
        if (cardResizeTimer) {
            clearTimeout(cardResizeTimer);
            cardResizeTimer = null;
        }
        socket.emit('card:resize', payload);
    } else {
        pendingCardResize = payload;
        if (!cardResizeTimer) {
            cardResizeTimer = setTimeout(() => {
                cardResizeTimer = null;
                if (pendingCardResize && socket && socket.connected) {
                    lastCardResizeEmit = Date.now();
                    socket.emit('card:resize', pendingCardResize);
                    pendingCardResize = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitNoteResize(boardId, noteId, posX, posY, width, height) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        note_id: noteId,
        pos_x: posX,
        pos_y: posY,
        width,
        height,
    };
    const now = Date.now();
    const elapsed = now - lastNoteResizeEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastNoteResizeEmit = now;
        pendingNoteResize = null;
        if (noteResizeTimer) {
            clearTimeout(noteResizeTimer);
            noteResizeTimer = null;
        }
        socket.emit('note:resize', payload);
    } else {
        pendingNoteResize = payload;
        if (!noteResizeTimer) {
            noteResizeTimer = setTimeout(() => {
                noteResizeTimer = null;
                if (pendingNoteResize && socket && socket.connected) {
                    lastNoteResizeEmit = Date.now();
                    socket.emit('note:resize', pendingNoteResize);
                    pendingNoteResize = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitSymbolDrag(boardId, symbolId, posX, posY, zIndex) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        symbol_id: symbolId,
        pos_x: posX,
        pos_y: posY,
    };
    if (typeof zIndex === 'number' && Number.isFinite(zIndex)) {
        payload.z_index = zIndex;
    }
    const now = Date.now();
    const elapsed = now - lastSymbolDragEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastSymbolDragEmit = now;
        pendingSymbolDrag = null;
        if (symbolDragTimer) {
            clearTimeout(symbolDragTimer);
            symbolDragTimer = null;
        }
        socket.emit('symbol:drag', payload);
    } else {
        pendingSymbolDrag = payload;
        if (!symbolDragTimer) {
            symbolDragTimer = setTimeout(() => {
                symbolDragTimer = null;
                if (pendingSymbolDrag && socket && socket.connected) {
                    lastSymbolDragEmit = Date.now();
                    socket.emit('symbol:drag', pendingSymbolDrag);
                    pendingSymbolDrag = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitSymbolResize(boardId, symbolId, posX, posY, width, height) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        symbol_id: symbolId,
        pos_x: posX,
        pos_y: posY,
        width,
        height,
    };
    const now = Date.now();
    const elapsed = now - lastSymbolResizeEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastSymbolResizeEmit = now;
        pendingSymbolResize = null;
        if (symbolResizeTimer) {
            clearTimeout(symbolResizeTimer);
            symbolResizeTimer = null;
        }
        socket.emit('symbol:resize', payload);
    } else {
        pendingSymbolResize = payload;
        if (!symbolResizeTimer) {
            symbolResizeTimer = setTimeout(() => {
                symbolResizeTimer = null;
                if (pendingSymbolResize && socket && socket.connected) {
                    lastSymbolResizeEmit = Date.now();
                    socket.emit('symbol:resize', pendingSymbolResize);
                    pendingSymbolResize = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export function emitSymbolRotate(boardId, symbolId, rotation) {
    if (!socket || !socket.connected || boardId == null) return;
    const payload = {
        board_id: boardId,
        symbol_id: symbolId,
        rotation,
    };
    const now = Date.now();
    const elapsed = now - lastSymbolRotateEmit;
    if (elapsed >= DRAG_THROTTLE_MS) {
        lastSymbolRotateEmit = now;
        pendingSymbolRotate = null;
        if (symbolRotateTimer) {
            clearTimeout(symbolRotateTimer);
            symbolRotateTimer = null;
        }
        socket.emit('symbol:rotate', payload);
    } else {
        pendingSymbolRotate = payload;
        if (!symbolRotateTimer) {
            symbolRotateTimer = setTimeout(() => {
                symbolRotateTimer = null;
                if (pendingSymbolRotate && socket && socket.connected) {
                    lastSymbolRotateEmit = Date.now();
                    socket.emit('symbol:rotate', pendingSymbolRotate);
                    pendingSymbolRotate = null;
                }
            }, DRAG_THROTTLE_MS - elapsed);
        }
    }
}

export const realtime = {
    connect,
    disconnect,
    joinBoard,
    leaveBoard,
    getSocketId,
    emitCardDrag,
    emitNoteDrag,
    emitSymbolDrag,
    emitCardResize,
    emitNoteResize,
    emitSymbolResize,
    emitSymbolRotate,
    emitItemsDrag,
    emitCursorMove,
    on,
    setHandlers,
};
