// Hand-drawn board symbols: picker popover, creation, appearance, recoloring, and rotation.

import { state, authHeaders, getErrorMessage, updateEmptyBoardState } from './state.js';
import {
    SYMBOL_COLORS,
    SYMBOL_GROUPS,
    DEFAULT_SYMBOL_COLOR,
    SYMBOL_DEFAULT_SIZE,
    createSymbolSvg,
    createPickerIconSvg,
} from './symbol-catalog.js';
import {
    computeNewItemPosition,
    updateFitButtonState,
    setActiveTouchDragCanceller,
} from '../viewport.js';
import { realtime } from '../realtime.js';
import {
    getItemZIndex,
    insertCanvasItemInOrder,
    bringItemToFront,
} from './stacking.js';
import { makeSymbolDraggable } from './drag.js';
import { makeResizable, applyItemDimensions } from './resize.js';
import { toggleSymbolSelection, updateToolbar } from './selection.js';
import { clearYarnSpotlight } from './yarn.js';
import { handleUnauthorized } from './modals.js';
import { showToast } from './toast.js';
import { updateExportButton } from '../export.js';

export function normalizeRotation(deg) {
    const num = Number(deg);
    if (!Number.isFinite(num)) return 0;
    const mod = ((num % 360) + 360) % 360;
    const rounded = Math.round(mod * 10) / 10;
    return rounded >= 360 ? 0 : rounded;
}

function isSymbolAlive(symbol) {
    return Boolean(symbol && symbol.el && state.symbols.some(s => s.id === symbol.id));
}

function syncPickerColorDots() {
    const container = document.getElementById('symbol-picker-colors');
    if (!container) return;
    const active = (state.activeSymbolColor || DEFAULT_SYMBOL_COLOR).toLowerCase();
    container.querySelectorAll('.symbol-color-dot').forEach((dot) => {
        const isActive = (dot.dataset.color || '').toLowerCase() === active;
        dot.classList.toggle('active', isActive);
        dot.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });
}

// ---- Symbol picker popover ----

export function initSymbolPicker() {
    const colorsEl = document.getElementById('symbol-picker-colors');
    if (colorsEl && colorsEl.children.length === 0) {
        SYMBOL_COLORS.forEach((entry) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'symbol-color-dot';
            btn.dataset.action = 'select-symbol-color';
            btn.dataset.color = entry.hex;
            btn.style.backgroundColor = entry.hex;
            btn.title = entry.name;
            btn.setAttribute('aria-label', entry.name);
            colorsEl.appendChild(btn);
        });
    }
    syncPickerColorDots();

    const gridEl = document.getElementById('symbol-picker-grid');
    if (!gridEl) return;
    gridEl.innerHTML = '';

    SYMBOL_GROUPS.forEach((group) => {
        const section = document.createElement('div');
        section.className = 'symbol-picker-group';

        const heading = document.createElement('div');
        heading.className = 'symbol-picker-group-label';
        heading.textContent = group.label;
        section.appendChild(heading);

        const row = document.createElement('div');
        row.className = 'symbol-picker-row';

        group.symbols.forEach((sym) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'symbol-picker-btn';
            btn.dataset.symbolType = sym.type;
            btn.title = sym.label;
            btn.setAttribute('aria-label', `Add ${sym.label} symbol`);
            btn.appendChild(createPickerIconSvg(sym.type));
            btn.addEventListener('click', () => {
                createSymbolAtViewportCenter(sym.type);
            });
            row.appendChild(btn);
        });

        section.appendChild(row);
        gridEl.appendChild(section);
    });
}

export function isSymbolPopoverOpen() {
    const popover = document.getElementById('symbol-picker-popover');
    return Boolean(popover && popover.classList.contains('open'));
}

export function toggleSymbolPopover(forceState) {
    const popover = document.getElementById('symbol-picker-popover');
    const btn = document.getElementById('add-symbol-btn');
    if (!popover) return;
    const nextOpen = typeof forceState === 'boolean' ? forceState : !popover.classList.contains('open');
    popover.classList.toggle('open', nextOpen);
    popover.setAttribute('aria-hidden', nextOpen ? 'false' : 'true');
    if (btn) {
        btn.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
        btn.classList.toggle('active', nextOpen);
    }
    if (nextOpen) {
        syncPickerColorDots();
    }
}

export function closeSymbolPopover() {
    toggleSymbolPopover(false);
}

export function selectActiveSymbolColor(color) {
    if (!color) return;
    state.activeSymbolColor = color;
    syncPickerColorDots();
}

// ---- Symbol DOM lifecycle ----

export function applySymbolAppearance(symbol) {
    if (!symbol || !symbol.el) return;
    const el = symbol.el;
    const color = symbol.color || DEFAULT_SYMBOL_COLOR;
    const rotation = normalizeRotation(symbol.rotation);
    symbol.rotation = rotation;
    symbol.color = color;

    el.style.color = color;
    el.style.setProperty('--symbol-rotation', `${rotation}deg`);
    applyItemDimensions(el, symbol, 'symbol');

    if (el.dataset.symbolType !== symbol.symbol_type) {
        el.dataset.symbolType = symbol.symbol_type;
        const oldSvg = el.querySelector('.symbol-svg');
        const newSvg = createSymbolSvg(symbol.symbol_type, { interactive: true });
        if (oldSvg) {
            oldSvg.replaceWith(newSvg);
        } else {
            el.insertBefore(newSvg, el.firstChild);
        }
    }
}

export function addSymbol(symbolData) {
    const el = document.createElement('div');
    el.className = 'symbol';
    el.dataset.id = String(symbolData.id);
    el.dataset.symbolType = symbolData.symbol_type;
    el.dataset.stackKind = 'symbol';

    const symbol = {
        ...symbolData,
        color: symbolData.color || DEFAULT_SYMBOL_COLOR,
        width: symbolData.width != null ? symbolData.width : SYMBOL_DEFAULT_SIZE,
        height: symbolData.height != null ? symbolData.height : SYMBOL_DEFAULT_SIZE,
        rotation: normalizeRotation(symbolData.rotation),
        el,
    };

    el.style.left = `${symbol.pos_x}px`;
    el.style.top = `${symbol.pos_y}px`;
    el.style.color = symbol.color;
    el.style.setProperty('--symbol-rotation', `${symbol.rotation}deg`);
    applyItemDimensions(el, symbol, 'symbol');

    el.appendChild(createSymbolSvg(symbol.symbol_type, { interactive: true }));

    makeSymbolDraggable(el, symbol);
    makeResizable(el, symbol, 'symbol');
    makeRotatable(el, symbol);

    insertCanvasItemInOrder(el, symbol, 'symbol');
    state.symbols.push(symbol);
    updateEmptyBoardState();
    updateExportButton();
    return symbol;
}

// ---- Rotation handle ----

export function makeRotatable(el, symbol) {
    const handle = document.createElement('div');
    handle.className = 'rotate-handle';
    handle.title = 'Rotate (hold Shift to snap 15°)';
    handle.setAttribute('aria-label', 'Rotate symbol');

    handle.addEventListener('click', (e) => {
        e.stopPropagation();
    });

    handle.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        e.preventDefault();
        if (!isSymbolAlive(symbol)) return;
        symbol.rotation = 0;
        el.style.setProperty('--symbol-rotation', '0deg');
        if (state.currentBoardId) {
            realtime.emitSymbolRotate(state.currentBoardId, symbol.id, 0);
        }
        saveSymbolRotation(symbol, false);
    });

    function computeAngle(clientX, clientY, cx, cy, shiftKey) {
        let deg = (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI + 90;
        if (shiftKey) {
            deg = Math.round(deg / 15) * 15;
        }
        return normalizeRotation(deg);
    }

    handle.addEventListener('mousedown', (downEvent) => {
        if (downEvent.button !== 0) return;
        downEvent.stopPropagation();
        downEvent.preventDefault();

        const rect = el.getBoundingClientRect();
        const cx = rect.left + rect.width / 2;
        const cy = rect.top + rect.height / 2;
        let moved = false;
        let zIndexChanged = false;

        state.isRotatingItem = true;
        el.classList.add('rotating');
        clearYarnSpotlight();
        zIndexChanged = bringItemToFront(symbol, 'symbol');

        function onMouseMove(e) {
            if (!isSymbolAlive(symbol)) return;
            const nextRot = computeAngle(e.clientX, e.clientY, cx, cy, e.shiftKey);
            if (!moved && nextRot === symbol.rotation) return;
            moved = true;
            symbol.rotation = nextRot;
            el.style.setProperty('--symbol-rotation', `${nextRot}deg`);
            if (state.currentBoardId) {
                realtime.emitSymbolRotate(state.currentBoardId, symbol.id, nextRot);
            }
        }

        function onMouseUp() {
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
            el.classList.remove('rotating');
            state.isRotatingItem = false;

            if (moved && isSymbolAlive(symbol)) {
                saveSymbolRotation(symbol, zIndexChanged);
            }
        }

        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
    });

    handle.addEventListener('touchstart', (downEvent) => {
        if (downEvent.touches.length !== 1) return;
        downEvent.stopPropagation();
        downEvent.preventDefault();

        const rect = el.getBoundingClientRect();
        const cx = rect.left + rect.width / 2;
        const cy = rect.top + rect.height / 2;
        const startRotation = symbol.rotation;
        let moved = false;
        let zIndexChanged = false;

        state.isRotatingItem = true;
        el.classList.add('rotating');
        clearYarnSpotlight();
        zIndexChanged = bringItemToFront(symbol, 'symbol');

        function cleanupTouchRotate() {
            setActiveTouchDragCanceller(null);
            document.removeEventListener('touchmove', onTouchMove);
            document.removeEventListener('touchend', onTouchEnd);
            document.removeEventListener('touchcancel', onTouchCancel);
            el.classList.remove('rotating');
            state.isRotatingItem = false;
        }

        function cancelTouchRotate() {
            cleanupTouchRotate();
            if (!isSymbolAlive(symbol)) return;
            symbol.rotation = startRotation;
            el.style.setProperty('--symbol-rotation', `${startRotation}deg`);
        }

        function onTouchMove(e) {
            if (e.touches.length !== 1) {
                cancelTouchRotate();
                return;
            }
            e.preventDefault();
            if (!isSymbolAlive(symbol)) return;
            const t = e.touches[0];
            const nextRot = computeAngle(t.clientX, t.clientY, cx, cy, false);
            if (!moved && nextRot === symbol.rotation) return;
            moved = true;
            symbol.rotation = nextRot;
            el.style.setProperty('--symbol-rotation', `${nextRot}deg`);
            if (state.currentBoardId) {
                realtime.emitSymbolRotate(state.currentBoardId, symbol.id, nextRot);
            }
        }

        function onTouchEnd() {
            cleanupTouchRotate();
            if (moved && isSymbolAlive(symbol)) {
                saveSymbolRotation(symbol, zIndexChanged);
            }
        }

        function onTouchCancel() {
            cancelTouchRotate();
        }

        setActiveTouchDragCanceller(cancelTouchRotate);
        document.addEventListener('touchmove', onTouchMove, { passive: false });
        document.addEventListener('touchend', onTouchEnd);
        document.addEventListener('touchcancel', onTouchCancel);
    }, { passive: false });

    el.appendChild(handle);
}

// ---- API mutations ----

export async function createSymbolAtViewportCenter(symbolType) {
    if (!state.currentBoardId || !symbolType) return;
    const pos = computeNewItemPosition(SYMBOL_DEFAULT_SIZE, SYMBOL_DEFAULT_SIZE);
    try {
        const res = await fetch(`/api/boards/${state.currentBoardId}/symbols`, {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({
                symbol_type: symbolType,
                color: state.activeSymbolColor || DEFAULT_SYMBOL_COLOR,
                pos_x: pos.x,
                pos_y: pos.y,
                width: SYMBOL_DEFAULT_SIZE,
                height: SYMBOL_DEFAULT_SIZE,
                rotation: 0,
            }),
        });
        if (res.status === 401) {
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to create symbol.'), { type: 'error' });
            return;
        }
        const symData = await res.json();
        const sym = addSymbol(symData);
        toggleSymbolSelection(sym.id, false);
        closeSymbolPopover();
        updateFitButtonState();
    } catch (_) {
        showToast('Network error while creating symbol.', { type: 'error' });
    }
}

export async function recolorSelectedSymbols(color) {
    if (!color) return;
    state.activeSymbolColor = color;
    syncPickerColorDots();

    const ids = [...state.selectedSymbolIds];
    if (ids.length === 0) return;

    const toPersist = [];
    ids.forEach((id) => {
        const sym = state.symbols.find(s => s.id === id);
        if (!sym) return;
        sym.color = color;
        if (sym.el) sym.el.style.color = color;
        toPersist.push(sym);
    });

    updateToolbar();

    for (const sym of toPersist) {
        await saveSymbolColor(sym, color);
    }
}

export async function saveSymbolRotation(symbol, includeZIndex = false) {
    const body = { rotation: normalizeRotation(symbol.rotation) };
    if (includeZIndex) {
        body.z_index = getItemZIndex(symbol);
    }
    try {
        const res = await fetch(`/api/symbols/${symbol.id}`, {
            method: 'PUT',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(body),
        });
        if (res.status === 401) {
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to save symbol rotation.'), { type: 'error' });
            return;
        }
        const updated = await res.json();
        if (typeof updated.z_index === 'number') {
            symbol.z_index = updated.z_index;
            if (symbol.el) symbol.el.dataset.zIndex = String(updated.z_index);
        }
    } catch (_) {
        showToast('Network error while saving symbol rotation.', { type: 'error' });
    }
}

export async function saveSymbolColor(symbol, color) {
    try {
        const res = await fetch(`/api/symbols/${symbol.id}`, {
            method: 'PUT',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ color }),
        });
        if (res.status === 401) {
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to update symbol color.'), { type: 'error' });
        }
    } catch (_) {
        showToast('Network error while updating symbol color.', { type: 'error' });
    }
}

export async function deleteSymbol(symbolId) {
    try {
        const res = await fetch(`/api/symbols/${symbolId}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) {
            handleUnauthorized();
            return false;
        }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to delete symbol.'), { type: 'error' });
            return false;
        }
        const sym = state.symbols.find(s => s.id === symbolId);
        if (sym && sym.el) sym.el.remove();
        state.symbols = state.symbols.filter(s => s.id !== symbolId);
        state.selectedSymbolIds.delete(symbolId);
        updateEmptyBoardState();
        updateToolbar();
        updateExportButton();
        return true;
    } catch (_) {
        showToast('Network error while deleting symbol.', { type: 'error' });
        return false;
    }
}
