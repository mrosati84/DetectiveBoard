// Shared viewport controller: pan, zoom, mobile pinch-zoom, fit-to-content,
// lost-view detection, and dynamic header/banner layout metrics.

export const MIN_ZOOM = 0.15;
export const MAX_ZOOM = 4;
export const CORK_TILE_SIZE = 500;

export const viewport = {
    panX: 0,
    panY: 0,
    zoom: 1,
};

// Active touch drag cancellation hook registered by drag.js when dragging a card/note.
let activeTouchDragCanceller = null;

export function setActiveTouchDragCanceller(fn) {
    activeTouchDragCanceller = typeof fn === 'function' ? fn : null;
}

function cancelActiveTouchDrag() {
    if (activeTouchDragCanceller) {
        const fn = activeTouchDragCanceller;
        activeTouchDragCanceller = null;
        fn();
    }
}

// ---- Dynamic header / share-banner metrics ----

export function syncHeaderMetrics() {
    const root = document.documentElement;
    const header = document.getElementById('auth-header');
    const banner = document.getElementById('share-url-banner');
    const headerH = header ? Math.ceil(header.getBoundingClientRect().height) : 48;
    const bannerVisible = banner && getComputedStyle(banner).display !== 'none';
    const bannerH = bannerVisible ? Math.ceil(banner.getBoundingClientRect().height) : 0;
    root.style.setProperty('--header-height', `${headerH}px`);
    root.style.setProperty('--share-banner-height', `${bannerH}px`);
    root.style.setProperty('--top-bar-offset', `${headerH + bannerH}px`);
}

function initHeaderMetricsObserver() {
    syncHeaderMetrics();
    if (typeof ResizeObserver !== 'undefined') {
        const ro = new ResizeObserver(() => syncHeaderMetrics());
        const header = document.getElementById('auth-header');
        const banner = document.getElementById('share-url-banner');
        if (header) ro.observe(header);
        if (banner) ro.observe(banner);
    }
    window.addEventListener('resize', syncHeaderMetrics);
}

// ---- Content bounds & Fit-to-content ----

export function computeContentBounds() {
    const canvas = document.getElementById('canvas');
    if (!canvas) return null;

    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    let count = 0;

    const extend = (x1, y1, x2, y2) => {
        if (!Number.isFinite(x1) || !Number.isFinite(y1) || !Number.isFinite(x2) || !Number.isFinite(y2)) return;
        minX = Math.min(minX, x1);
        minY = Math.min(minY, y1);
        maxX = Math.max(maxX, x2);
        maxY = Math.max(maxY, y2);
    };

    canvas.querySelectorAll('.card').forEach(el => {
        const x = parseFloat(el.style.left);
        const y = parseFloat(el.style.top);
        const w = el.offsetWidth || 220;
        const h = el.offsetHeight || 120;
        if (Number.isFinite(x) && Number.isFinite(y)) {
            // Account for push-pin protruding ~12px above top edge of card.
            extend(x, y - 12, x + w, y + h);
            count++;
        }
    });

    canvas.querySelectorAll('.note').forEach(el => {
        const x = parseFloat(el.style.left);
        const y = parseFloat(el.style.top);
        const w = el.offsetWidth || 180;
        const h = el.offsetHeight || 100;
        if (Number.isFinite(x) && Number.isFinite(y)) {
            extend(x, y, x + w, y + h);
            count++;
        }
    });

    canvas.querySelectorAll('.symbol').forEach(el => {
        const x = parseFloat(el.style.left);
        const y = parseFloat(el.style.top);
        const w = el.offsetWidth || 120;
        const h = el.offsetHeight || 120;
        if (Number.isFinite(x) && Number.isFinite(y)) {
            const rotDeg = parseFloat(el.style.getPropertyValue('--symbol-rotation')) || 0;
            const rad = (rotDeg * Math.PI) / 180;
            const cos = Math.abs(Math.cos(rad));
            const sin = Math.abs(Math.sin(rad));
            const cx = x + w / 2;
            const cy = y + h / 2;
            const halfW = (w / 2) * cos + (h / 2) * sin + 4;
            const halfH = (w / 2) * sin + (h / 2) * cos + 4;
            extend(cx - halfW, cy - halfH, cx + halfW, cy + halfH);
            count++;
        }
    });

    if (count === 0) return null;

    // Include sagging yarn curves if rendered.
    document.querySelectorAll('#connections-svg path:not(.yarn-hit)').forEach(path => {
        try {
            const b = path.getBBox();
            if (b.width > 0 || b.height > 0) {
                extend(b.x - 4, b.y - 4, b.x + b.width + 4, b.y + b.height + 4);
            }
        } catch {
            // Ignore detached or unrendered SVG paths.
        }
    });

    return { minX, minY, maxX, maxY };
}

export function getSafeViewportInsets() {
    const isNarrow = window.innerWidth <= 600;
    const padX = isNarrow ? 16 : 36;
    const padTop = isNarrow ? 52 : 56; // leave room for floating Boards / Fit buttons
    const padBottom = isNarrow ? 20 : 28;

    const header = document.getElementById('auth-header');
    const banner = document.getElementById('share-url-banner');
    let topEdge = header ? header.getBoundingClientRect().bottom : 48;
    if (banner && getComputedStyle(banner).display !== 'none') {
        topEdge = Math.max(topEdge, banner.getBoundingClientRect().bottom);
    }

    const toolbar = document.getElementById('toolbar');
    let bottomEdge = 0;
    if (toolbar && getComputedStyle(toolbar).display !== 'none') {
        const tbRect = toolbar.getBoundingClientRect();
        if (tbRect.height > 0) {
            bottomEdge = Math.max(0, window.innerHeight - tbRect.top);
        }
    }

    return {
        top: topEdge + padTop,
        bottom: bottomEdge + padBottom,
        left: padX,
        right: padX,
    };
}

export function computeFitTransform() {
    const board = document.getElementById('board');
    const rect = board ? board.getBoundingClientRect() : { width: window.innerWidth, height: window.innerHeight };
    const bounds = computeContentBounds();
    if (!bounds) {
        return { panX: 0, panY: 0, zoom: 1, hasContent: false };
    }

    const insets = getSafeViewportInsets();
    const availW = Math.max(120, rect.width - insets.left - insets.right);
    const availH = Math.max(120, rect.height - insets.top - insets.bottom);
    const contentW = Math.max(1, bounds.maxX - bounds.minX);
    const contentH = Math.max(1, bounds.maxY - bounds.minY);

    // Cap fit zoom at 1 so small boards stay at natural 1:1 scale instead of over-zooming.
    const rawZoom = Math.min(1, availW / contentW, availH / contentH);
    const fitZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, rawZoom));

    const contentCenterX = (bounds.minX + bounds.maxX) / 2;
    const contentCenterY = (bounds.minY + bounds.maxY) / 2;
    const viewCenterX = insets.left + availW / 2;
    const viewCenterY = insets.top + availH / 2;

    return {
        panX: viewCenterX - contentCenterX * fitZoom,
        panY: viewCenterY - contentCenterY * fitZoom,
        zoom: fitZoom,
        hasContent: true,
    };
}

export function isAnyContentVisible() {
    const board = document.getElementById('board');
    const canvas = document.getElementById('canvas');
    if (!board || !canvas) return true;

    const items = canvas.querySelectorAll('.card, .note, .symbol');
    if (items.length === 0) return true;

    const rect = board.getBoundingClientRect();
    const header = document.getElementById('auth-header');
    const topLimit = header ? header.getBoundingClientRect().bottom : 0;
    const margin = 12;

    for (const el of items) {
        const x = parseFloat(el.style.left);
        const y = parseFloat(el.style.top);
        const w = el.offsetWidth || 160;
        const h = el.offsetHeight || 90;
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;

        const sx1 = viewport.panX + x * viewport.zoom;
        const sy1 = viewport.panY + y * viewport.zoom;
        const sx2 = viewport.panX + (x + w) * viewport.zoom;
        const sy2 = viewport.panY + (y + h) * viewport.zoom;

        if (sx2 > margin && sx1 < rect.width - margin && sy2 > topLimit + margin && sy1 < rect.height - margin) {
            return true;
        }
    }
    return false;
}

export function updateFitButtonState() {
    const btn = document.getElementById('reset-pan-btn');
    if (!btn) return;

    const fit = computeFitTransform();
    const labelEl = btn.querySelector('.btn-label');

    if (!fit.hasContent) {
        const isAtDefault = Math.abs(viewport.panX) < 2 && Math.abs(viewport.panY) < 2 && Math.abs(viewport.zoom - 1) < 0.01;
        btn.style.display = isAtDefault ? 'none' : 'inline-flex';
        btn.classList.remove('is-lost');
        if (labelEl) labelEl.textContent = 'Fit';
        btn.title = 'Fit board to view';
        return;
    }

    const lost = !isAnyContentVisible();
    const isAtFit =
        Math.abs(viewport.panX - fit.panX) < 4 &&
        Math.abs(viewport.panY - fit.panY) < 4 &&
        Math.abs(viewport.zoom - fit.zoom) < 0.015;

    btn.style.display = (lost || !isAtFit) ? 'inline-flex' : 'none';
    btn.classList.toggle('is-lost', lost);
    if (labelEl) {
        labelEl.textContent = lost ? 'Back to board' : 'Fit';
    }
    btn.title = lost ? 'Return to board content' : 'Fit board to view';
}

let fitAnimTimer = null;

export function updateTransform() {
    const canvas = document.getElementById('canvas');
    if (canvas) {
        canvas.style.transform = `translate(${viewport.panX}px, ${viewport.panY}px) scale(${viewport.zoom})`;
    }
    const board = document.getElementById('board');
    if (board) {
        const tileSize = CORK_TILE_SIZE * viewport.zoom;
        board.style.backgroundSize = `${tileSize}px ${tileSize}px`;
        board.style.backgroundPosition = `${viewport.panX}px ${viewport.panY}px`;
    }
    const cursorsLayer = document.getElementById('cursors-layer');
    if (cursorsLayer) {
        cursorsLayer.style.setProperty('--canvas-zoom', String(viewport.zoom));
    }
    updateFitButtonState();
}

export function fitToContent(options) {
    const animate = Boolean(options && options.animate);
    const canvas = document.getElementById('canvas');
    const board = document.getElementById('board');
    const prefersReducedMotion =
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (canvas && animate && !prefersReducedMotion) {
        clearTimeout(fitAnimTimer);
        canvas.classList.add('canvas-animating');
        if (board) board.classList.add('board-animating');
        fitAnimTimer = setTimeout(() => {
            canvas.classList.remove('canvas-animating');
            if (board) board.classList.remove('board-animating');
        }, 210);
    }

    const fit = computeFitTransform();
    viewport.panX = fit.panX;
    viewport.panY = fit.panY;
    viewport.zoom = fit.zoom;
    updateTransform();
}

// Backwards-compatible alias for programmatic callers (instant, no transition delay).
export function resetPan() {
    fitToContent({ animate: false });
}

// Compute a deterministic, centered, non-overlapping world position for a newly
// created card or note inside the current safe viewport area.
export function computeNewItemPosition(itemWidth, itemHeight) {
    const board = document.getElementById('board');
    const canvas = document.getElementById('canvas');
    const rect = board ? board.getBoundingClientRect() : { width: window.innerWidth, height: window.innerHeight };
    const insets = getSafeViewportInsets();

    const availW = Math.max(80, rect.width - insets.left - insets.right);
    const availH = Math.max(80, rect.height - insets.top - insets.bottom);

    const centerWorldX = (insets.left + availW / 2 - viewport.panX) / viewport.zoom;
    const centerWorldY = (insets.top + availH / 2 - viewport.panY) / viewport.zoom;

    const minWorldX = (insets.left - viewport.panX) / viewport.zoom;
    const maxWorldX = (rect.width - insets.right - viewport.panX) / viewport.zoom - itemWidth;
    const minWorldY = (insets.top - viewport.panY) / viewport.zoom;
    const maxWorldY = (rect.height - insets.bottom - viewport.panY) / viewport.zoom - itemHeight;

    const clampOrCenter = (val, minV, maxV) => (minV <= maxV ? Math.min(maxV, Math.max(minV, val)) : val);

    const baseX = clampOrCenter(centerWorldX - itemWidth / 2, minWorldX, maxWorldX);
    const baseY = clampOrCenter(centerWorldY - itemHeight / 2, minWorldY, maxWorldY);

    const existing = [];
    if (canvas) {
        canvas.querySelectorAll('.card, .note, .symbol').forEach(el => {
            const ex = parseFloat(el.style.left);
            const ey = parseFloat(el.style.top);
            if (Number.isFinite(ex) && Number.isFinite(ey)) {
                existing.push({ x: ex, y: ey });
            }
        });
    }

    const step = 28;
    const threshold = 22;
    const isOccupied = (cx, cy) => existing.some(p => Math.hypot(p.x - cx, p.y - cy) < threshold);

    for (let i = 0; i < 16; i++) {
        let cx = baseX + i * step;
        let cy = baseY + i * step;
        if (minWorldX < maxWorldX && cx > maxWorldX) {
            cx = minWorldX + ((cx - minWorldX) % Math.max(step, maxWorldX - minWorldX));
        }
        if (minWorldY < maxWorldY && cy > maxWorldY) {
            cy = minWorldY + ((cy - minWorldY) % Math.max(step, maxWorldY - minWorldY));
        }
        if (!isOccupied(cx, cy)) {
            return { x: Math.round(cx), y: Math.round(cy) };
        }
    }

    return { x: Math.round(baseX), y: Math.round(baseY) };
}

// ---- Pan / Wheel / Touch Pinch-Zoom Wiring ----

export function initViewportInteractions(options) {
    const opts = options || {};
    const allowSingleFingerOnItems = Boolean(opts.allowSingleFingerOnItems);
    const onPanStateChange = typeof opts.onPanStateChange === 'function' ? opts.onPanStateChange : () => {};
    const onInteractionStart = typeof opts.onInteractionStart === 'function' ? opts.onInteractionStart : () => {};

    const board = document.getElementById('board');
    if (!board) return;

    initHeaderMetricsObserver();

    // Middle mouse button pan
    board.addEventListener('mousedown', (e) => {
        if (e.button !== 1) return;
        e.preventDefault();
        const startX = e.clientX;
        const startY = e.clientY;
        const startPanX = viewport.panX;
        const startPanY = viewport.panY;
        onPanStateChange(true);
        onInteractionStart();
        board.classList.add('panning');

        function onMouseMove(ev) {
            viewport.panX = startPanX + (ev.clientX - startX);
            viewport.panY = startPanY + (ev.clientY - startY);
            updateTransform();
        }
        function onMouseUp() {
            onPanStateChange(false);
            board.classList.remove('panning');
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
        }
        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
    });

    // Prevent Linux primary-selection paste on MMB release outside editable fields.
    board.addEventListener('auxclick', (e) => {
        if (e.button !== 1) return;
        const isEditable = e.target instanceof Element &&
            Boolean(e.target.closest('input, textarea, select, [contenteditable]'));
        if (!isEditable) {
            e.preventDefault();
        }
    });

    // Scroll wheel: pan (two-finger swipe) or zoom (ctrl+scroll / trackpad pinch)
    board.addEventListener('wheel', (e) => {
        e.preventDefault();
        onInteractionStart();
        if (e.ctrlKey) {
            const rect = board.getBoundingClientRect();
            const mouseX = e.clientX - rect.left;
            const mouseY = e.clientY - rect.top;

            const factor = e.deltaY < 0 ? 1.1 : 0.9;
            const newZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, viewport.zoom * factor));

            viewport.panX = mouseX - (mouseX - viewport.panX) * (newZoom / viewport.zoom);
            viewport.panY = mouseY - (mouseY - viewport.panY) * (newZoom / viewport.zoom);
            viewport.zoom = newZoom;
        } else {
            viewport.panX -= e.deltaX;
            viewport.panY -= e.deltaY;
        }
        updateTransform();
    }, { passive: false });

    // Touch pan / pinch-zoom (capture phase so 2-finger pinch works even over cards/notes)
    let touchState = null;

    function startPinchFromTouches(t1, t2) {
        cancelActiveTouchDrag();
        onPanStateChange(true);
        onInteractionStart();
        touchState = {
            type: 'pinch',
            startDist: Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY),
            startMidX: (t1.clientX + t2.clientX) / 2,
            startMidY: (t1.clientY + t2.clientY) / 2,
            startPanX: viewport.panX,
            startPanY: viewport.panY,
            startZoom: viewport.zoom,
        };
    }

    board.addEventListener('touchstart', (e) => {
        if (e.touches.length === 2) {
            e.preventDefault();
            e.stopPropagation();
            startPinchFromTouches(e.touches[0], e.touches[1]);
            return;
        }

        if (e.touches.length === 1) {
            if (
                !allowSingleFingerOnItems &&
                (e.target.closest('.card') || e.target.closest('.note') || e.target.closest('.symbol'))
            ) {
                return;
            }
            e.preventDefault();
            onPanStateChange(true);
            onInteractionStart();
            touchState = {
                type: 'pan',
                startX: e.touches[0].clientX,
                startY: e.touches[0].clientY,
                startPanX: viewport.panX,
                startPanY: viewport.panY,
            };
        }
    }, { passive: false, capture: true });

    board.addEventListener('touchmove', (e) => {
        if (!touchState) return;

        if (e.touches.length === 2 && touchState.type === 'pinch') {
            e.preventDefault();
            e.stopPropagation();
            const t1 = e.touches[0];
            const t2 = e.touches[1];
            const newDist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
            const newMidX = (t1.clientX + t2.clientX) / 2;
            const newMidY = (t1.clientY + t2.clientY) / 2;

            if (touchState.startDist <= 0.001) {
                startPinchFromTouches(t1, t2);
                return;
            }

            const rect = board.getBoundingClientRect();
            const newZoom = Math.min(
                MAX_ZOOM,
                Math.max(MIN_ZOOM, touchState.startZoom * (newDist / touchState.startDist))
            );
            const ratio = newZoom / touchState.startZoom;
            const startBoardMidX = touchState.startMidX - rect.left;
            const startBoardMidY = touchState.startMidY - rect.top;
            const newBoardMidX = newMidX - rect.left;
            const newBoardMidY = newMidY - rect.top;

            viewport.panX = newBoardMidX - (startBoardMidX - touchState.startPanX) * ratio;
            viewport.panY = newBoardMidY - (startBoardMidY - touchState.startPanY) * ratio;
            viewport.zoom = newZoom;
            updateTransform();
        } else if (e.touches.length === 1 && touchState.type === 'pan') {
            e.preventDefault();
            viewport.panX = touchState.startPanX + (e.touches[0].clientX - touchState.startX);
            viewport.panY = touchState.startPanY + (e.touches[0].clientY - touchState.startY);
            updateTransform();
        }
    }, { passive: false, capture: true });

    board.addEventListener('touchend', (e) => {
        if (!touchState) return;
        e.preventDefault();
        if (e.touches.length === 0) {
            touchState = null;
            onPanStateChange(false);
        } else if (e.touches.length === 1) {
            // Lifted one finger during pinch — smoothly transition to single-finger pan
            touchState = {
                type: 'pan',
                startX: e.touches[0].clientX,
                startY: e.touches[0].clientY,
                startPanX: viewport.panX,
                startPanY: viewport.panY,
            };
        } else if (e.touches.length === 2) {
            startPinchFromTouches(e.touches[0], e.touches[1]);
        }
    }, { passive: false, capture: true });

    board.addEventListener('touchcancel', () => {
        if (!touchState) return;
        touchState = null;
        onPanStateChange(false);
    }, { capture: true });

    window.addEventListener('resize', () => {
        updateFitButtonState();
    });
}
