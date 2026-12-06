// Real-time Socket.IO client manager for DetectiveBoard.
// Exposes window.DetectiveRealtime for board.js (plain JS, no build step).
(function () {
    'use strict';

    const DRAG_THROTTLE_MS = 35;
    const CURSOR_THROTTLE_MS = 45;

    const BOARD_EVENTS = [
        'card:created',
        'card:updated',
        'card:deleted',
        'note:created',
        'note:updated',
        'note:deleted',
        'connection:created',
        'connection:deleted',
        'board:renamed',
        'card:drag',
        'note:drag',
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
    let currentToken = null;
    let activeBoardId = null;
    const handlers = {};

    let lastCardDragEmit = 0;
    let pendingCardDrag = null;
    let cardDragTimer = null;

    let lastNoteDragEmit = 0;
    let pendingNoteDrag = null;
    let noteDragTimer = null;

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

    function on(event, fn) {
        if (typeof fn !== 'function') return;
        if (!handlers[event]) handlers[event] = [];
        handlers[event].push(fn);
    }

    function setHandlers(map) {
        if (!map || typeof map !== 'object') return;
        Object.keys(map).forEach(function (event) {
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
        clearCursorTimer();
    }

    function connect(token) {
        if (!token || typeof window.io !== 'function') return;
        if (socket && currentToken === token) {
            if (!socket.connected) socket.connect();
            return;
        }
        if (socket) {
            disconnect();
        }
        currentToken = token;
        socket = window.io({
            auth: { token: token },
            transports: ['websocket', 'polling'],
            reconnection: true,
        });

        socket.on('connect', function () {
            if (activeBoardId !== null) {
                socket.emit('board:join', { board_id: activeBoardId });
            }
            dispatch('connect', { socketId: socket.id });
        });

        socket.on('disconnect', function (reason) {
            dispatch('disconnect', { reason: reason });
        });

        BOARD_EVENTS.forEach(function (eventName) {
            socket.on(eventName, function (payload) {
                dispatch(eventName, payload);
            });
        });
    }

    function disconnect() {
        clearDragTimers();
        if (socket) {
            if (socket.connected && activeBoardId !== null) {
                socket.emit('board:leave', { board_id: activeBoardId });
            }
            socket.disconnect();
            socket = null;
        }
        currentToken = null;
        activeBoardId = null;
    }

    function joinBoard(boardId) {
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

    function leaveBoard(boardId) {
        clearCursorTimer();
        const target = typeof boardId === 'number' ? boardId : activeBoardId;
        if (target !== null && socket && socket.connected) {
            socket.emit('board:leave', { board_id: target });
        }
        if (activeBoardId === target) {
            activeBoardId = null;
        }
    }

    function getSocketId() {
        return socket && socket.connected && socket.id ? socket.id : null;
    }

    function emitCardDrag(boardId, cardId, posX, posY, zIndex) {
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
                cardDragTimer = setTimeout(function () {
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

    function emitNoteDrag(boardId, noteId, posX, posY, zIndex) {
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
                noteDragTimer = setTimeout(function () {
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

    function emitCursorMove(boardId, x, y) {
        if (!socket || !socket.connected || boardId == null) return;
        if (typeof x !== 'number' || typeof y !== 'number' || !Number.isFinite(x) || !Number.isFinite(y)) {
            return;
        }
        const payload = {
            board_id: boardId,
            x: x,
            y: y,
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
                cursorMoveTimer = setTimeout(function () {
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

    window.DetectiveRealtime = {
        connect: connect,
        disconnect: disconnect,
        joinBoard: joinBoard,
        leaveBoard: leaveBoard,
        getSocketId: getSocketId,
        emitCardDrag: emitCardDrag,
        emitNoteDrag: emitNoteDrag,
        emitCursorMove: emitCursorMove,
        on: on,
        setHandlers: setHandlers,
    };
})();
