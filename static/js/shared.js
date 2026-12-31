// ---- Shared board (read-only) ----

import {
    syncHeaderMetrics,
    fitToContent,
    initViewportInteractions,
} from './viewport.js';
import {
    DEFAULT_SYMBOL_COLOR,
    SYMBOL_DEFAULT_SIZE,
    createSymbolSvg,
} from './board/symbol-catalog.js';

let cards = [];

export function getCards() {
    return cards;
}

// ---- Yarn spotlight & interaction state ----
const YARN_HOVER_DELAY_MS = 100;
let spotlightTimer = null;
let hoveredYarnGroup = null;
let isPanning = false;

function isSpotlightSuppressed() {
    const board = document.getElementById('board');
    return isPanning || (board && board.classList.contains('panning'));
}

function clearYarnSpotlight() {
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

function activateYarnSpotlight(group, cardId1, cardId2, cardsList = cards) {
    if (isSpotlightSuppressed()) return;
    clearYarnSpotlight();
    hoveredYarnGroup = group;
    group.classList.add('yarn-hovered');
    [cardId1, cardId2].forEach(id => {
        const card = cardsList.find(c => c.id === id);
        if (card && card.el) card.el.classList.add('spotlight-connected');
    });
    const board = document.getElementById('board');
    if (board) board.classList.add('yarn-spotlight');
}

// ---- Auth header (passive, no board editing) ----

async function checkAuth() {
    try {
        const res = await fetch('/api/auth/me');
        if (res.ok) {
            const user = await res.json();
            document.getElementById('auth-username').textContent = user.username;
            document.getElementById('auth-logged-out').style.display = 'none';
            document.getElementById('auth-logged-in').style.display = 'flex';
        }
    } catch (_) {}
}

function openLoginModal() {
    document.getElementById('login-modal-overlay').classList.add('open');
    document.getElementById('login-form').reset();
    document.getElementById('login-error').textContent = '';
    setTimeout(() => document.getElementById('login-username').focus(), 50);
}

function closeLoginModal() {
    document.getElementById('login-modal-overlay').classList.remove('open');
}

function openRegisterModal() {
    document.getElementById('register-modal-overlay').classList.add('open');
    document.getElementById('register-form').reset();
    document.getElementById('register-error').textContent = '';
    setTimeout(() => document.getElementById('register-username').focus(), 50);
}

function closeRegisterModal() {
    document.getElementById('register-modal-overlay').classList.remove('open');
}

async function handleLogin(e) {
    e.preventDefault();
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;
    const errorEl = document.getElementById('login-error');
    errorEl.textContent = '';
    const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
    });
    const data = await res.json();
    if (res.ok) {
        closeLoginModal();
        document.getElementById('auth-username').textContent = data.user.username;
        document.getElementById('auth-logged-out').style.display = 'none';
        document.getElementById('auth-logged-in').style.display = 'flex';
    } else {
        errorEl.textContent = data.error || 'Login failed';
    }
}

async function handleRegister(e) {
    e.preventDefault();
    const username = document.getElementById('register-username').value.trim();
    const password = document.getElementById('register-password').value;
    const errorEl = document.getElementById('register-error');
    errorEl.textContent = '';
    const res = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
    });
    const data = await res.json();
    if (res.ok) {
        closeRegisterModal();
        document.getElementById('auth-username').textContent = data.user.username;
        document.getElementById('auth-logged-out').style.display = 'none';
        document.getElementById('auth-logged-in').style.display = 'flex';
    } else {
        errorEl.textContent = data.error || 'Registration failed';
    }
}

// ---- Board loading ----

async function initBoard() {
    const boardEl = document.getElementById('board');
    const boardUrl = (boardEl && boardEl.dataset.boardUrl)
        || `/api/share/${encodeURIComponent((boardEl && boardEl.dataset.shareToken) || '')}`;
    const res = await fetch(boardUrl);
    if (!res.ok) {
        window.location.href = '/';
        return;
    }
    const data = await res.json();
    cards = data.cards;
    renderBoardItems(data.cards || [], data.notes || [], data.symbols || []);
    renderConnections(data.connections, data.cards);
    syncHeaderMetrics();
    fitToContent({ animate: false });
}

// ---- Rendering ----

function escHtml(str) {
    const div = document.createElement('div');
    div.appendChild(document.createTextNode(str || ''));
    return div.innerHTML;
}

const CARD_COLORS_SHARED = [
    { value: '',        bg: '#fffef0', dark: false },
    { value: '#f5e6c8', bg: '#f5e6c8', dark: false },
    { value: '#f5d0c8', bg: '#f5d0c8', dark: false },
    { value: '#d5e8d0', bg: '#d5e8d0', dark: false },
    { value: '#2a1e14', bg: '#2a1e14', dark: true  },
];

function createSharedCardElement(card) {
    const el = document.createElement('div');
    const isImageOnly = Boolean(
        card.image_path &&
        !(card.title && card.title.trim()) &&
        !(card.description && card.description.trim())
    );
    el.className = 'card card-readonly';
    if (card.inactive) el.classList.add('card-inactive');
    if (isImageOnly) el.classList.add('card-image-only');
    el.style.left = card.pos_x + 'px';
    el.style.top = card.pos_y + 'px';
    if (card.width != null) el.style.width = `${card.width}px`;
    if (card.height != null) {
        if (isImageOnly) {
            el.style.height = `${card.height}px`;
        } else {
            el.style.minHeight = `${card.height}px`;
        }
        el.classList.add('has-custom-height');
    }
    el.dataset.id = card.id;
    el.dataset.zIndex = String(Number(card.z_index) || 0);
    const pinPos = card.pin_position || 'center';
    const colorEntry = CARD_COLORS_SHARED.find(c => c.value === (card.color || '')) || CARD_COLORS_SHARED[0];
    el.style.background = colorEntry.bg;
    if (colorEntry.dark) el.classList.add('card-dark');
    const titleHtml = card.title && card.title.trim()
        ? `<div class="card-title">${escHtml(card.title)}</div>`
        : '';
    el.innerHTML = `
        <div class="card-pin pin-${pinPos}"></div>
        <div class="card-content">
            ${titleHtml}
            ${card.description ? `<div class="card-description">${escHtml(card.description)}</div>` : ''}
            ${card.image_path ? `<img src="${card.image_path}" class="card-image" alt="" draggable="false">` : ''}
        </div>
    `;
    card.el = el;
    return el;
}

function createSharedNoteElement(note) {
    const el = document.createElement('div');
    el.className = 'note note-readonly';
    el.style.left = note.pos_x + 'px';
    el.style.top = note.pos_y + 'px';
    if (note.width != null) el.style.width = `${note.width}px`;
    if (note.height != null) {
        el.style.minHeight = `${note.height}px`;
        el.classList.add('has-custom-height');
    }
    el.dataset.id = note.id;
    el.dataset.zIndex = String(Number(note.z_index) || 0);
    const textEl = document.createElement('div');
    textEl.className = 'note-text';
    textEl.textContent = note.content;
    el.appendChild(textEl);
    return el;
}

function createSharedSymbolElement(symbol) {
    const el = document.createElement('div');
    el.className = 'symbol symbol-readonly';
    el.style.left = symbol.pos_x + 'px';
    el.style.top = symbol.pos_y + 'px';
    const w = symbol.width != null ? symbol.width : SYMBOL_DEFAULT_SIZE;
    const h = symbol.height != null ? symbol.height : SYMBOL_DEFAULT_SIZE;
    el.style.width = `${w}px`;
    el.style.height = `${h}px`;
    el.style.color = symbol.color || DEFAULT_SYMBOL_COLOR;
    const rot = Number.isFinite(Number(symbol.rotation)) ? Number(symbol.rotation) : 0;
    el.style.setProperty('--symbol-rotation', `${rot}deg`);
    el.dataset.id = String(symbol.id);
    el.dataset.symbolType = symbol.symbol_type;
    el.dataset.stackKind = 'symbol';
    el.dataset.zIndex = String(Number(symbol.z_index) || 0);
    el.appendChild(createSymbolSvg(symbol.symbol_type, { interactive: false }));
    return el;
}

function sharedKindRank(kind) {
    if (kind === 'note') return 0;
    if (kind === 'card') return 1;
    return 2;
}

function renderBoardItems(cardsData, notesData, symbolsData = []) {
    const canvas = document.getElementById('canvas');
    const svg = document.getElementById('connections-svg');
    const items = [
        ...cardsData.map(card => ({ kind: 'card', item: card })),
        ...notesData.map(note => ({ kind: 'note', item: note })),
        ...symbolsData.map(symbol => ({ kind: 'symbol', item: symbol })),
    ];
    items.sort((a, b) => {
        const zA = Number(a.item.z_index) || 0;
        const zB = Number(b.item.z_index) || 0;
        if (zA !== zB) return zA - zB;
        const rankA = sharedKindRank(a.kind);
        const rankB = sharedKindRank(b.kind);
        if (rankA !== rankB) return rankA - rankB;
        return (Number(a.item.id) || 0) - (Number(b.item.id) || 0);
    });
    items.forEach(entry => {
        const el = entry.kind === 'card'
            ? createSharedCardElement(entry.item)
            : (entry.kind === 'note'
                ? createSharedNoteElement(entry.item)
                : createSharedSymbolElement(entry.item));
        if (svg && svg.parentNode === canvas) {
            canvas.insertBefore(el, svg);
        } else {
            canvas.appendChild(el);
        }
    });
}

export function renderConnections(connections, cardsData = cards) {
    clearYarnSpotlight();
    const svg = document.getElementById('connections-svg');
    svg.innerHTML = '';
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

    connections.forEach(conn => {
        const card1 = cardsData.find(c => c.id === conn.card_id_1);
        const card2 = cardsData.find(c => c.id === conn.card_id_2);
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
                    activateYarnSpotlight(group, conn.card_id_1, conn.card_id_2, cardsData);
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

// ---- Action delegation ----

const SHARED_ACTIONS = {
    'open-register-modal': () => openRegisterModal(),
    'open-login-modal': () => openLoginModal(),
    'close-login-modal': () => closeLoginModal(),
    'close-register-modal': () => closeRegisterModal(),
    'switch-to-register': (e) => { e.preventDefault(); closeLoginModal(); openRegisterModal(); },
    'switch-to-login': (e) => { e.preventDefault(); closeRegisterModal(); openLoginModal(); },
    'my-boards': () => { window.location.href = '/board'; },
    'fit-to-content': () => fitToContent({ animate: true }),
};

// ---- Init ----

document.addEventListener('DOMContentLoaded', () => {
    checkAuth();
    initBoard();

    document.addEventListener('click', (e) => {
        const trigger = e.target.closest('[data-action]');
        if (trigger) {
            const handler = SHARED_ACTIONS[trigger.dataset.action];
            if (handler) handler(e);
        }
    });

    document.getElementById('login-form').addEventListener('submit', handleLogin);
    document.getElementById('register-form').addEventListener('submit', handleRegister);

    document.getElementById('login-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('login-modal-overlay')) closeLoginModal();
    });
    document.getElementById('register-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('register-modal-overlay')) closeRegisterModal();
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeLoginModal();
            closeRegisterModal();
        }
    });

    // Viewport pan / wheel zoom / mobile touch pan & pinch-zoom (viewport.js)
    initViewportInteractions({
        allowSingleFingerOnItems: true,
        onPanStateChange: (panning) => { isPanning = panning; },
        onInteractionStart: clearYarnSpotlight,
    });
});
