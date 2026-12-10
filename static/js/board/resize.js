// Four-corner resizing for cards and sticky notes.

import { state, authHeaders } from './state.js';
import { viewport, setActiveTouchDragCanceller } from '../viewport.js';
import { realtime } from '../realtime.js';
import { clearYarnSpotlight, renderConnections } from './yarn.js';
import { handleUnauthorized } from './modals.js';

export const CARD_BOUNDS = { minWidth: 150, maxWidth: 800, minHeight: 40, maxHeight: 800 };
export const NOTE_BOUNDS = { minWidth: 120, maxWidth: 600, minHeight: 100, maxHeight: 600 };

const CORNERS = ['nw', 'ne', 'sw', 'se'];

function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}

function isItemAlive(item, kind) {
    if (!item || !item.el) return false;
    if (kind === 'card') {
        return state.cards.some(c => c.id === item.id);
    }
    return state.notes.some(n => n.id === item.id);
}

export function applyItemDimensions(el, item) {
    if (!el || !item) return;
    if (item.width != null) {
        el.style.width = `${item.width}px`;
    } else {
        el.style.width = '';
    }
    if (item.height != null) {
        el.style.minHeight = `${item.height}px`;
    } else {
        el.style.minHeight = '';
    }
    el.classList.toggle('has-custom-height', item.height != null);
}

async function persistItemResize(item, kind, body) {
    if (!isItemAlive(item, kind)) return;
    const url = kind === 'card' ? `/api/cards/${item.id}` : `/api/notes/${item.id}`;
    const res = await fetch(url, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
    });
    if (res.status === 401) {
        handleUnauthorized();
    }
}

export function makeResizable(el, item, kind) {
    const bounds = kind === 'card' ? CARD_BOUNDS : NOTE_BOUNDS;

    CORNERS.forEach((corner) => {
        const handle = document.createElement('div');
        handle.className = `resize-handle resize-${corner}`;
        handle.dataset.corner = corner;

        const hasE = corner.includes('e');
        const hasW = corner.includes('w');
        const hasS = corner.includes('s');
        const hasN = corner.includes('n');

        handle.addEventListener('click', (e) => {
            e.stopPropagation();
        });

        handle.addEventListener('dblclick', (e) => {
            e.stopPropagation();
            e.preventDefault();
            item.width = null;
            item.height = null;
            applyItemDimensions(el, item);
            if (kind === 'card') {
                renderConnections();
            }
            persistItemResize(item, kind, { width: null, height: null });
        });

        function applyResizeDelta(startPosX, startPosY, startWidth, startHeight, dx, dy) {
            const rawWidth = hasE ? startWidth + dx : hasW ? startWidth - dx : startWidth;
            const rawHeight = hasS ? startHeight + dy : hasN ? startHeight - dy : startHeight;
            const newWidth = Math.round(clamp(rawWidth, bounds.minWidth, bounds.maxWidth));
            const newHeight = Math.round(clamp(rawHeight, bounds.minHeight, bounds.maxHeight));

            item.width = newWidth;
            item.height = newHeight;
            applyItemDimensions(el, item);

            // Anchor the opposite corner using the actual rendered box so content
            // that prevents shrinking past its natural height never causes sliding.
            const actualWidth = el.offsetWidth;
            const actualHeight = el.offsetHeight;
            const newPosX = hasW ? Math.round((startPosX + (startWidth - actualWidth)) * 10) / 10 : startPosX;
            const newPosY = hasN ? Math.round((startPosY + (startHeight - actualHeight)) * 10) / 10 : startPosY;

            item.pos_x = newPosX;
            item.pos_y = newPosY;

            el.style.left = `${item.pos_x}px`;
            el.style.top = `${item.pos_y}px`;

            if (kind === 'card') {
                renderConnections();
            }

            if (state.currentBoardId) {
                if (kind === 'card') {
                    realtime.emitCardResize(
                        state.currentBoardId,
                        item.id,
                        item.pos_x,
                        item.pos_y,
                        item.width,
                        item.height,
                    );
                } else {
                    realtime.emitNoteResize(
                        state.currentBoardId,
                        item.id,
                        item.pos_x,
                        item.pos_y,
                        item.width,
                        item.height,
                    );
                }
            }
        }

        handle.addEventListener('mousedown', (downEvent) => {
            if (downEvent.button !== 0) return;
            downEvent.stopPropagation();
            downEvent.preventDefault();

            const startClientX = downEvent.clientX;
            const startClientY = downEvent.clientY;
            const startPosX = item.pos_x;
            const startPosY = item.pos_y;
            const startWidth = el.offsetWidth;
            const startHeight = el.offsetHeight;
            let moved = false;

            state.isResizingItem = true;
            el.classList.add('resizing');
            clearYarnSpotlight();

            function onMouseMove(e) {
                if (!isItemAlive(item, kind)) return;
                const dx = (e.clientX - startClientX) / viewport.zoom;
                const dy = (e.clientY - startClientY) / viewport.zoom;
                if (!moved && dx === 0 && dy === 0) return;
                moved = true;
                applyResizeDelta(startPosX, startPosY, startWidth, startHeight, dx, dy);
            }

            function onMouseUp() {
                document.removeEventListener('mousemove', onMouseMove);
                document.removeEventListener('mouseup', onMouseUp);
                el.classList.remove('resizing');
                state.isResizingItem = false;

                if (moved && isItemAlive(item, kind)) {
                    persistItemResize(item, kind, {
                        pos_x: item.pos_x,
                        pos_y: item.pos_y,
                        width: item.width,
                        height: item.height,
                    });
                }
            }

            document.addEventListener('mousemove', onMouseMove);
            document.addEventListener('mouseup', onMouseUp);
        });

        handle.addEventListener('touchstart', (downEvent) => {
            if (downEvent.touches.length !== 1) return;
            downEvent.stopPropagation();
            downEvent.preventDefault();

            const touch = downEvent.touches[0];
            const startClientX = touch.clientX;
            const startClientY = touch.clientY;
            const startPosX = item.pos_x;
            const startPosY = item.pos_y;
            const startWidth = el.offsetWidth;
            const startHeight = el.offsetHeight;
            const origWidth = item.width != null ? item.width : null;
            const origHeight = item.height != null ? item.height : null;
            let moved = false;

            state.isResizingItem = true;
            el.classList.add('resizing');
            clearYarnSpotlight();

            function cleanupTouchResize() {
                setActiveTouchDragCanceller(null);
                document.removeEventListener('touchmove', onTouchMove);
                document.removeEventListener('touchend', onTouchEnd);
                document.removeEventListener('touchcancel', onTouchCancel);
                el.classList.remove('resizing');
                state.isResizingItem = false;
            }

            function cancelTouchResize() {
                cleanupTouchResize();
                if (!isItemAlive(item, kind)) return;
                item.pos_x = startPosX;
                item.pos_y = startPosY;
                item.width = origWidth;
                item.height = origHeight;
                el.style.left = `${item.pos_x}px`;
                el.style.top = `${item.pos_y}px`;
                applyItemDimensions(el, item);
                if (kind === 'card') {
                    renderConnections();
                }
            }

            function onTouchMove(e) {
                if (e.touches.length !== 1) {
                    cancelTouchResize();
                    return;
                }
                e.preventDefault();
                if (!isItemAlive(item, kind)) return;
                const t = e.touches[0];
                const dx = (t.clientX - startClientX) / viewport.zoom;
                const dy = (t.clientY - startClientY) / viewport.zoom;
                if (!moved && dx === 0 && dy === 0) return;
                moved = true;
                applyResizeDelta(startPosX, startPosY, startWidth, startHeight, dx, dy);
            }

            function onTouchEnd() {
                cleanupTouchResize();
                if (moved && isItemAlive(item, kind)) {
                    persistItemResize(item, kind, {
                        pos_x: item.pos_x,
                        pos_y: item.pos_y,
                        width: item.width,
                        height: item.height,
                    });
                }
            }

            function onTouchCancel() {
                cancelTouchResize();
            }

            setActiveTouchDragCanceller(cancelTouchResize);
            document.addEventListener('touchmove', onTouchMove, { passive: false });
            document.addEventListener('touchend', onTouchEnd);
            document.addEventListener('touchcancel', onTouchCancel);
        }, { passive: false });

        el.appendChild(handle);
    });
}
