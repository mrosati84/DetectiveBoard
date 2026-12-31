// Yarn spotlight, connection API, and SVG red-yarn rendering.

import { state, authHeaders, getErrorMessage } from './state.js';
import { updateToolbar } from './selection.js';
import { handleUnauthorized } from './modals.js';
import { showToast } from './toast.js';

// ---- Yarn spotlight & interaction state ----
const YARN_HOVER_DELAY_MS = 100;
let spotlightTimer = null;
let hoveredYarnGroup = null;

export function isSpotlightSuppressed() {
    const board = document.getElementById('board');
    return state.isDraggingItem || state.isResizingItem || state.isRotatingItem || state.isSelectingArea || state.isPanning || (board && board.classList.contains('panning'));
}

export function clearYarnSpotlight() {
    clearTimeout(spotlightTimer);
    spotlightTimer = null;
    hoveredYarnGroup = null;
    const board = document.getElementById('board');
    if (board) board.classList.remove('yarn-spotlight');
    document.querySelectorAll('#connections-svg .yarn-hovered').forEach(el => {
        el.classList.remove('yarn-hovered');
    });
    document.querySelectorAll('#board .spotlight-connected').forEach(el => {
        el.classList.remove('spotlight-connected');
    });
}

function activateYarnSpotlight(group, cardId1, cardId2) {
    if (isSpotlightSuppressed()) return;
    clearYarnSpotlight();
    hoveredYarnGroup = group;
    group.classList.add('yarn-hovered');
    [cardId1, cardId2].forEach(id => {
        const card = state.cards.find(c => c.id === id);
        if (card && card.el) card.el.classList.add('spotlight-connected');
    });
    const board = document.getElementById('board');
    if (board) board.classList.add('yarn-spotlight');
}

// ---- Connections ----

export function areConnected(id1, id2) {
    return state.connections.some(c =>
        (c.card_id_1 === id1 && c.card_id_2 === id2) ||
        (c.card_id_1 === id2 && c.card_id_2 === id1)
    );
}

export async function connectCards() {
    const [id1, id2] = [...state.selectedCardIds];
    try {
        const res = await fetch('/api/connections', {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ card_id_1: id1, card_id_2: id2 }),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to connect cards.'), { type: 'error' });
            return;
        }
        const conn = await res.json();
        state.connections.push(conn);
        renderConnections();
        updateToolbar();
    } catch (_) {
        showToast('Network error while connecting cards.', { type: 'error' });
    }
}

export async function disconnectCards() {
    const [id1, id2] = [...state.selectedCardIds];
    try {
        const res = await fetch('/api/connections', {
            method: 'DELETE',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ card_id_1: id1, card_id_2: id2 }),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to disconnect cards.'), { type: 'error' });
            return;
        }
        state.connections = state.connections.filter(c =>
            !((c.card_id_1 === id1 && c.card_id_2 === id2) ||
              (c.card_id_1 === id2 && c.card_id_2 === id1))
        );
        renderConnections();
        updateToolbar();
    } catch (_) {
        showToast('Network error while disconnecting cards.', { type: 'error' });
    }
}

// ---- SVG yarn rendering ----

export function renderConnections() {
    clearYarnSpotlight();
    const svg = document.getElementById('connections-svg');
    svg.innerHTML = '';
    // Re-append SVG to canvas so it's always the last child (painted on top of all cards).
    document.getElementById('canvas').appendChild(svg);

    const CARD_WIDTH = 210;
    const PIN_Y_OFFSET = 4;

    function pinCenterX(card) {
        const cardWidth = (card.el && card.el.offsetWidth) || card.width || CARD_WIDTH;
        const pos = card.pin_position || 'center';
        if (pos === 'left') return card.pos_x + 32;
        if (pos === 'right') return card.pos_x + cardWidth - 32;
        return card.pos_x + cardWidth / 2;
    }

    state.connections.forEach(conn => {
        const card1 = state.cards.find(c => c.id === conn.card_id_1);
        const card2 = state.cards.find(c => c.id === conn.card_id_2);
        if (!card1 || !card2) return;

        const x1 = pinCenterX(card1);
        const y1 = card1.pos_y + PIN_Y_OFFSET;
        const x2 = pinCenterX(card2);
        const y2 = card2.pos_y + PIN_Y_OFFSET;

        const dist = Math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2);
        const sag = Math.max(40, dist * 0.22);

        const cp1x = x1 + (x2 - x1) * 0.25;
        const cp1y = y1 + sag;
        const cp2x = x1 + (x2 - x1) * 0.75;
        const cp2y = y2 + sag;
        const d = `M ${x1} ${y1} C ${cp1x} ${cp1y} ${cp2x} ${cp2y} ${x2} ${y2}`;

        const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        group.setAttribute('class', 'yarn-group');

        const shadow = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        shadow.setAttribute('class', 'yarn-shadow');
        shadow.setAttribute('d', d);
        shadow.setAttribute('stroke', 'rgba(0,0,0,0.25)');
        shadow.setAttribute('stroke-width', '4');
        shadow.setAttribute('fill', 'none');
        shadow.setAttribute('stroke-linecap', 'round');
        group.appendChild(shadow);

        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('class', 'yarn-line');
        path.setAttribute('d', d);
        path.setAttribute('stroke', '#cc1a00');
        path.setAttribute('stroke-width', '2.5');
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke-linecap', 'round');
        path.setAttribute('opacity', '0.88');
        group.appendChild(path);

        const hitPath = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        hitPath.setAttribute('class', 'yarn-hit');
        hitPath.setAttribute('d', d);
        hitPath.setAttribute('stroke', 'transparent');
        hitPath.setAttribute('stroke-width', '11');
        hitPath.setAttribute('fill', 'none');
        hitPath.setAttribute('stroke-linecap', 'round');
        hitPath.setAttribute('pointer-events', 'stroke');

        hitPath.addEventListener('mouseenter', () => {
            if (isSpotlightSuppressed()) return;
            hoveredYarnGroup = group;
            clearTimeout(spotlightTimer);
            spotlightTimer = setTimeout(() => {
                if (hoveredYarnGroup === group) {
                    activateYarnSpotlight(group, conn.card_id_1, conn.card_id_2);
                }
            }, YARN_HOVER_DELAY_MS);
        });

        hitPath.addEventListener('mouseleave', () => {
            if (hoveredYarnGroup === group || group.classList.contains('yarn-hovered')) {
                clearYarnSpotlight();
            }
        });

        group.appendChild(hitPath);
        svg.appendChild(group);
    });
}
