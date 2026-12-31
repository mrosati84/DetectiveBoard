// Mouse-drag area (marquee / rubber-band) selection for cards, notes, and symbols.

import { state } from './state.js';
import { viewport, updateTransform } from '../viewport.js';
import { clearYarnSpotlight } from './yarn.js';
import { applySelectionSets, hideSelectionBar, updateToolbar } from './selection.js';

const DRAG_THRESHOLD_PX = 4;
const AUTO_PAN_MARGIN = 44;
const AUTO_PAN_MAX_SPEED = 850; // screen px/sec

let session = null;
let rafId = null;
let lastFrameTs = 0;
let suppressNextBoardClick = false;
let suppressClickTimer = null;

function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}

function isEmptyBoardTarget(target) {
    const board = document.getElementById('board');
    const canvas = document.getElementById('canvas');
    const svg = document.getElementById('connections-svg');
    return (
        target === board ||
        target === canvas ||
        target === svg ||
        (target instanceof Element && target.classList.contains('yarn-hit'))
    );
}

function markSuppressNextBoardClick() {
    suppressNextBoardClick = true;
    if (suppressClickTimer !== null) {
        clearTimeout(suppressClickTimer);
    }
    suppressClickTimer = setTimeout(() => {
        suppressNextBoardClick = false;
        suppressClickTimer = null;
    }, 0);
}

export function consumeMarqueeClickSuppression() {
    if (!suppressNextBoardClick) return false;
    suppressNextBoardClick = false;
    if (suppressClickTimer !== null) {
        clearTimeout(suppressClickTimer);
        suppressClickTimer = null;
    }
    return true;
}

function rectsIntersect(ax1, ay1, ax2, ay2, box) {
    return ax1 <= box.maxX && ax2 >= box.minX && ay1 <= box.maxY && ay2 >= box.minY;
}

function symbolIntersectsBox(sym, box) {
    const x = sym.pos_x;
    const y = sym.pos_y;
    const w = (sym.el && sym.el.offsetWidth) || sym.width || 120;
    const h = (sym.el && sym.el.offsetHeight) || sym.height || 120;
    const rotDeg = Number(sym.rotation) || 0;

    if (Math.abs(rotDeg % 360) < 1e-6) {
        return rectsIntersect(x, y, x + w, y + h, box);
    }

    const cx = x + w / 2;
    const cy = y + h / 2;
    const hw = w / 2;
    const hh = h / 2;
    const rad = (rotDeg * Math.PI) / 180;
    const cos = Math.cos(rad);
    const sin = Math.sin(rad);

    // Axes 1 & 2: world X/Y via rotated AABB
    const halfW = hw * Math.abs(cos) + hh * Math.abs(sin);
    const halfH = hw * Math.abs(sin) + hh * Math.abs(cos);
    if (
        cx + halfW < box.minX ||
        cx - halfW > box.maxX ||
        cy + halfH < box.minY ||
        cy - halfH > box.maxY
    ) {
        return false;
    }

    // Axes 3 & 4: symbol local axes (transform box corners by -rad around symbol center)
    const corners = [
        [box.minX - cx, box.minY - cy],
        [box.maxX - cx, box.minY - cy],
        [box.maxX - cx, box.maxY - cy],
        [box.minX - cx, box.maxY - cy],
    ];
    let minLx = Infinity;
    let maxLx = -Infinity;
    let minLy = Infinity;
    let maxLy = -Infinity;
    for (let i = 0; i < corners.length; i++) {
        const dx = corners[i][0];
        const dy = corners[i][1];
        const lx = dx * cos + dy * sin;
        const ly = -dx * sin + dy * cos;
        if (lx < minLx) minLx = lx;
        if (lx > maxLx) maxLx = lx;
        if (ly < minLy) minLy = ly;
        if (ly > maxLy) maxLy = ly;
    }

    return maxLx >= -hw && minLx <= hw && maxLy >= -hh && minLy <= hh;
}

function getTopLimit(boardRect) {
    let topLimit = boardRect.top;
    const header = document.getElementById('auth-header');
    if (header) {
        topLimit = Math.max(topLimit, header.getBoundingClientRect().bottom);
    }
    const banner = document.getElementById('share-url-banner');
    if (banner && getComputedStyle(banner).display !== 'none') {
        topLimit = Math.max(topLimit, banner.getBoundingClientRect().bottom);
    }
    return topLimit;
}

function computeAutoPanVelocity(clientX, clientY, boardRect) {
    const topLimit = getTopLimit(boardRect);
    let vx = 0;
    let vy = 0;

    if (clientX < boardRect.left + AUTO_PAN_MARGIN) {
        const ratio = clamp((boardRect.left + AUTO_PAN_MARGIN - clientX) / AUTO_PAN_MARGIN, 0, 1);
        vx = AUTO_PAN_MAX_SPEED * ratio;
    } else if (clientX > boardRect.right - AUTO_PAN_MARGIN) {
        const ratio = clamp((clientX - (boardRect.right - AUTO_PAN_MARGIN)) / AUTO_PAN_MARGIN, 0, 1);
        vx = -AUTO_PAN_MAX_SPEED * ratio;
    }

    if (clientY < topLimit + AUTO_PAN_MARGIN) {
        const ratio = clamp((topLimit + AUTO_PAN_MARGIN - clientY) / AUTO_PAN_MARGIN, 0, 1);
        vy = AUTO_PAN_MAX_SPEED * ratio;
    } else if (clientY > boardRect.bottom - AUTO_PAN_MARGIN) {
        const ratio = clamp((clientY - (boardRect.bottom - AUTO_PAN_MARGIN)) / AUTO_PAN_MARGIN, 0, 1);
        vy = -AUTO_PAN_MAX_SPEED * ratio;
    }

    return { vx, vy };
}

function stopAutoPan() {
    if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
    }
    lastFrameTs = 0;
}

function stepAutoPan(now) {
    if (!session || !session.active) {
        stopAutoPan();
        return;
    }
    const board = document.getElementById('board');
    if (!board) {
        stopAutoPan();
        return;
    }

    const boardRect = board.getBoundingClientRect();
    const { vx, vy } = computeAutoPanVelocity(session.lastClientX, session.lastClientY, boardRect);
    if (vx === 0 && vy === 0) {
        stopAutoPan();
        return;
    }

    const dt = lastFrameTs > 0 ? Math.min(0.05, (now - lastFrameTs) / 1000) : 0.016;
    lastFrameTs = now;

    viewport.panX += vx * dt;
    viewport.panY += vy * dt;
    updateTransform();
    updateMarquee();

    rafId = requestAnimationFrame(stepAutoPan);
}

function syncAutoPanLoop() {
    if (!session || !session.active) {
        stopAutoPan();
        return;
    }
    const board = document.getElementById('board');
    if (!board) {
        stopAutoPan();
        return;
    }
    const { vx, vy } = computeAutoPanVelocity(
        session.lastClientX,
        session.lastClientY,
        board.getBoundingClientRect(),
    );
    if (vx !== 0 || vy !== 0) {
        if (rafId === null) {
            lastFrameTs = performance.now();
            rafId = requestAnimationFrame(stepAutoPan);
        }
    } else {
        stopAutoPan();
    }
}

function updateMarquee() {
    if (!session || !session.active) return;
    const board = document.getElementById('board');
    const marqueeEl = document.getElementById('selection-marquee');
    if (!board || !marqueeEl) return;

    const boardRect = board.getBoundingClientRect();
    const currentWorldX = (session.lastClientX - boardRect.left - viewport.panX) / viewport.zoom;
    const currentWorldY = (session.lastClientY - boardRect.top - viewport.panY) / viewport.zoom;

    const box = {
        minX: Math.min(session.startWorldX, currentWorldX),
        maxX: Math.max(session.startWorldX, currentWorldX),
        minY: Math.min(session.startWorldY, currentWorldY),
        maxY: Math.max(session.startWorldY, currentWorldY),
    };

    const sx1 = viewport.panX + session.startWorldX * viewport.zoom;
    const sy1 = viewport.panY + session.startWorldY * viewport.zoom;
    const sx2 = viewport.panX + currentWorldX * viewport.zoom;
    const sy2 = viewport.panY + currentWorldY * viewport.zoom;

    marqueeEl.style.left = `${Math.min(sx1, sx2)}px`;
    marqueeEl.style.top = `${Math.min(sy1, sy2)}px`;
    marqueeEl.style.width = `${Math.abs(sx2 - sx1)}px`;
    marqueeEl.style.height = `${Math.abs(sy2 - sy1)}px`;

    const nextCards = session.additive ? new Set(session.initialSelection.cards) : new Set();
    const nextNotes = session.additive ? new Set(session.initialSelection.notes) : new Set();
    const nextSymbols = session.additive ? new Set(session.initialSelection.symbols) : new Set();

    state.cards.forEach(card => {
        const w = (card.el && card.el.offsetWidth) || card.width || 210;
        const h = (card.el && card.el.offsetHeight) || card.height || 120;
        if (rectsIntersect(card.pos_x, card.pos_y, card.pos_x + w, card.pos_y + h, box)) {
            nextCards.add(card.id);
        }
    });

    state.notes.forEach(note => {
        const w = (note.el && note.el.offsetWidth) || note.width || 160;
        const h = (note.el && note.el.offsetHeight) || note.height || 130;
        if (rectsIntersect(note.pos_x, note.pos_y, note.pos_x + w, note.pos_y + h, box)) {
            nextNotes.add(note.id);
        }
    });

    state.symbols.forEach(sym => {
        if (symbolIntersectsBox(sym, box)) {
            nextSymbols.add(sym.id);
        }
    });

    applySelectionSets(nextCards, nextNotes, nextSymbols, { updateBar: false });
}

function resetMarqueeUi() {
    const board = document.getElementById('board');
    if (board) board.classList.remove('selecting-area');
    const marqueeEl = document.getElementById('selection-marquee');
    if (marqueeEl) {
        marqueeEl.classList.remove('active');
        marqueeEl.style.width = '0px';
        marqueeEl.style.height = '0px';
    }
    state.isSelectingArea = false;
}

function detachListeners() {
    document.removeEventListener('mousemove', onMouseMove);
    document.removeEventListener('mouseup', onMouseUp);
    window.removeEventListener('blur', onWindowBlur);
}

function onMouseMove(e) {
    if (!session) return;
    session.lastClientX = e.clientX;
    session.lastClientY = e.clientY;

    if (!session.active) {
        const dist = Math.hypot(
            e.clientX - session.startClientX,
            e.clientY - session.startClientY,
        );
        if (dist <= DRAG_THRESHOLD_PX) return;

        session.active = true;
        state.isSelectingArea = true;
        const board = document.getElementById('board');
        const marqueeEl = document.getElementById('selection-marquee');
        if (board) board.classList.add('selecting-area');
        if (marqueeEl) marqueeEl.classList.add('active');
        clearYarnSpotlight();
        const sel = window.getSelection();
        if (sel) sel.removeAllRanges();
        hideSelectionBar();
    }

    updateMarquee();
    syncAutoPanLoop();
}

function finishSession() {
    if (!session) return;
    const wasActive = session.active;
    detachListeners();
    stopAutoPan();
    session = null;
    resetMarqueeUi();

    if (wasActive) {
        markSuppressNextBoardClick();
        updateToolbar();
    }
}

function onMouseUp() {
    finishSession();
}

function onWindowBlur() {
    finishSession();
}

export function cancelMarqueeSelection(options = {}) {
    const { restoreSelection = true } = options;
    if (!session) return false;

    const current = session;
    detachListeners();
    stopAutoPan();
    session = null;
    resetMarqueeUi();

    if (!current.active) {
        return false;
    }

    markSuppressNextBoardClick();
    if (restoreSelection) {
        applySelectionSets(
            current.initialSelection.cards,
            current.initialSelection.notes,
            current.initialSelection.symbols,
            { updateBar: true },
        );
    }
    return true;
}

export function initMarqueeSelection() {
    const board = document.getElementById('board');
    if (!board) return;

    board.addEventListener('mousedown', (downEvent) => {
        if (downEvent.button !== 0) return;
        if (!state.currentBoardId) return;
        if (
            state.isPanning ||
            state.isDraggingItem ||
            state.isResizingItem ||
            state.isRotatingItem
        ) {
            return;
        }
        if (!isEmptyBoardTarget(downEvent.target)) return;

        // Clean up any stale session without suppressing clicks.
        if (session) {
            finishSession();
        }

        // Do NOT call preventDefault() so an active sticky-note textarea still blurs and saves.
        const boardRect = board.getBoundingClientRect();
        session = {
            startClientX: downEvent.clientX,
            startClientY: downEvent.clientY,
            lastClientX: downEvent.clientX,
            lastClientY: downEvent.clientY,
            additive: Boolean(downEvent.shiftKey),
            startWorldX: (downEvent.clientX - boardRect.left - viewport.panX) / viewport.zoom,
            startWorldY: (downEvent.clientY - boardRect.top - viewport.panY) / viewport.zoom,
            initialSelection: {
                cards: new Set(state.selectedCardIds),
                notes: new Set(state.selectedNoteIds),
                symbols: new Set(state.selectedSymbolIds),
            },
            active: false,
        };

        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
        window.addEventListener('blur', onWindowBlur);
    });
}
