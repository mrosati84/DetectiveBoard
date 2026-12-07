// ---- Card colors ----
const CARD_COLORS = [
    { value: '',        bg: '#fffef0', dark: false, label: 'Bianco' },
    { value: '#f5e6c8', bg: '#f5e6c8', dark: false, label: 'Manila' },
    { value: '#f5d0c8', bg: '#f5d0c8', dark: false, label: 'Rosa'   },
    { value: '#d5e8d0', bg: '#d5e8d0', dark: false, label: 'Verde'  },
    { value: '#2a1e14', bg: '#2a1e14', dark: true,  label: 'Scuro'  },
];

function getColorEntry(color) {
    return CARD_COLORS.find(c => c.value === (color || '')) || CARD_COLORS[0];
}

const MAX_IMAGE_BYTES = 1024 * 1024;
const MAX_IMAGE_ERROR = 'File too large. Maximum image size is 1 MB.';

function setFormError(elementId, message) {
    document.getElementById(elementId).textContent = message || '';
}

function clearCreateCardError() {
    setFormError('card-form-error', '');
}

function clearEditCardError() {
    setFormError('edit-card-form-error', '');
}

function validateImageSize(inputId, errorId) {
    const file = document.getElementById(inputId).files[0];
    if (!file || file.size <= MAX_IMAGE_BYTES) return true;
    setFormError(errorId, MAX_IMAGE_ERROR);
    return false;
}

async function getErrorMessage(res, fallbackMessage) {
    try {
        const data = await res.json();
        if (data && typeof data.error === 'string' && data.error) {
            return data.error;
        }
    } catch (_) {
        // Ignore invalid JSON error responses.
    }
    return fallbackMessage;
}

// ---- Auth state ----
const TOKEN_KEY = 'db_token';
let currentUser = null; // { id, username }

function getToken() { return localStorage.getItem(TOKEN_KEY); }
function setToken(t) { localStorage.setItem(TOKEN_KEY, t); }
function clearToken() { localStorage.removeItem(TOKEN_KEY); }

function authHeaders(extra) {
    const h = Object.assign({}, extra);
    const token = getToken();
    if (token) h['Authorization'] = 'Bearer ' + token;
    if (window.DetectiveRealtime) {
        const sid = window.DetectiveRealtime.getSocketId();
        if (sid) h['X-Socket-ID'] = sid;
    }
    return h;
}

async function checkAuth() {
    const token = getToken();
    if (!token) { onLoggedOut(); return; }
    const res = await fetch('/api/auth/me', { headers: authHeaders() });
    if (res.ok) {
        currentUser = await res.json();
        onLoggedIn();
    } else {
        clearToken();
        onLoggedOut();
    }
}

function onLoggedIn() {
    document.getElementById('auth-username').textContent = currentUser.username;
    document.getElementById('auth-logged-out').style.display = 'none';
    document.getElementById('auth-logged-in').style.display = 'flex';
    document.getElementById('menu-toggle').style.display = '';
    document.getElementById('no-board-text').textContent = 'Open the menu to load or create a board';
    document.getElementById('auth-logo').setAttribute('href', '/board');
    updateHeaderBoardActions();
    if (window.DetectiveRealtime) {
        window.DetectiveRealtime.connect(getToken());
    }
    loadBoards();
    loadNotifications();
}

function onLoggedOut() {
    if (window.DetectiveRealtime) {
        window.DetectiveRealtime.disconnect();
    }
    currentUser = null;
    document.getElementById('auth-logged-out').style.display = 'flex';
    document.getElementById('auth-logged-in').style.display = 'none';
    document.getElementById('menu-toggle').style.display = 'none';
    closeMenu();
    closeBoardActionsOverflow();
    clearNotifications();
    clearPresenceBar();
    clearRemoteCursors();
    currentBoardId = null;
    clearBoard();
    updateHeaderBoardActions();
    document.getElementById('no-board-msg').style.display = '';
    document.getElementById('toolbar').style.display = 'none';
    document.getElementById('no-board-text').textContent = 'Log in to use DetectiveBoard';
    document.getElementById('auth-logo').setAttribute('href', '/');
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
        setToken(data.token);
        currentUser = { username: data.username };
        closeLoginModal();
        onLoggedIn();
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
        setToken(data.token);
        currentUser = { username: data.username };
        closeRegisterModal();
        onLoggedIn();
    } else {
        errorEl.textContent = data.error || 'Registration failed';
    }
}

function logout() {
    if (window.DetectiveRealtime) {
        window.DetectiveRealtime.disconnect();
    }
    clearNotifications();
    clearPresenceBar();
    clearRemoteCursors();
    clearToken();
    window.location.href = '/';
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

// Handle 401 globally: clear token and show login
function handleUnauthorized() {
    clearToken();
    currentUser = null;
    onLoggedOut();
    openLoginModal();
}

// ---- Board state ----
let currentBoardId = null;
let currentBoardName = '';
let currentBoardShareToken = null; // null = not shared
let cards = [];        // [{id, title, description, image_path, pos_x, pos_y, el}]
let notes = [];        // [{id, content, pos_x, pos_y, el}]
let connections = [];  // [{id, card_id_1, card_id_2}]
let selectedCardIds = new Set();
let selectedNoteIds = new Set();
let editingCardId = null;
let pendingCreatePos = null;
let pendingNoteCreatePos = null;

// ---- Pan / Zoom state (managed in viewport.js: panX, panY, zoom, MIN_ZOOM, MAX_ZOOM) ----

// ---- Yarn spotlight & interaction state ----
const YARN_HOVER_DELAY_MS = 100;
let spotlightTimer = null;
let hoveredYarnGroup = null;
let isPanning = false;
let isDraggingItem = false;

function isSpotlightSuppressed() {
    const board = document.getElementById('board');
    return isDraggingItem || isPanning || (board && board.classList.contains('panning'));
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

function activateYarnSpotlight(group, cardId1, cardId2) {
    if (isSpotlightSuppressed()) return;
    clearYarnSpotlight();
    hoveredYarnGroup = group;
    group.classList.add('yarn-hovered');
    [cardId1, cardId2].forEach(id => {
        const card = cards.find(c => c.id === id);
        if (card && card.el) card.el.classList.add('spotlight-connected');
    });
    const board = document.getElementById('board');
    if (board) board.classList.add('yarn-spotlight');
}

// ---- Init ----

document.addEventListener('DOMContentLoaded', () => {
    initRealtimeSync();
    checkAuth();

    document.getElementById('login-form').addEventListener('submit', handleLogin);
    document.getElementById('register-form').addEventListener('submit', handleRegister);
    document.getElementById('new-board-form').addEventListener('submit', onCreateBoard);
    document.getElementById('card-form').addEventListener('submit', onCreateCard);
    document.getElementById('note-form').addEventListener('submit', onCreateNote);
    document.getElementById('edit-card-form').addEventListener('submit', onSaveEditCard);
    document.getElementById('feedback-form').addEventListener('submit', onSubmitFeedback);
    document.getElementById('collaborators-add-form').addEventListener('submit', onSubmitCollaborators);
    initCollaboratorsChipInput();

    document.querySelectorAll('#modal-color-picker .color-dot').forEach(dot => {
        dot.addEventListener('click', () => {
            document.querySelectorAll('#modal-color-picker .color-dot').forEach(d => d.classList.remove('color-dot-selected'));
            dot.classList.add('color-dot-selected');
            document.getElementById('modal-card-color').value = dot.dataset.color;
        });
    });

    document.querySelectorAll('#edit-color-picker .color-dot').forEach(dot => {
        dot.addEventListener('click', () => {
            document.querySelectorAll('#edit-color-picker .color-dot').forEach(d => d.classList.remove('color-dot-selected'));
            dot.classList.add('color-dot-selected');
            document.getElementById('edit-card-color').value = dot.dataset.color;
        });
    });

    document.getElementById('modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('modal-overlay')) closeModal();
    });
    document.getElementById('note-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('note-modal-overlay')) closeNoteModal();
    });
    document.getElementById('login-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('login-modal-overlay')) closeLoginModal();
    });
    document.getElementById('register-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('register-modal-overlay')) closeRegisterModal();
    });
    document.getElementById('help-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('help-modal-overlay')) closeHelpModal();
    });
    document.getElementById('share-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('share-modal-overlay')) closeShareModal();
    });
    document.getElementById('feedback-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('feedback-modal-overlay')) closeFeedbackModal();
    });
    document.getElementById('collaborators-modal-overlay').addEventListener('click', (e) => {
        if (e.target === document.getElementById('collaborators-modal-overlay')) closeCollaboratorsModal();
    });

    document.getElementById('board').addEventListener('click', () => {
        closeMenu();
    });
    document.getElementById('board').addEventListener('click', (e) => {
        const board = document.getElementById('board');
        const canvas = document.getElementById('canvas');
        const svg = document.getElementById('connections-svg');
        if (e.target === board || e.target === canvas || e.target === svg || e.target.classList.contains('yarn-hit')) {
            deselectAll();
        }
    });

    document.getElementById('board').addEventListener('dblclick', (e) => {
        if (!currentBoardId) return;
        const board = document.getElementById('board');
        const canvas = document.getElementById('canvas');
        const svg = document.getElementById('connections-svg');
        if (e.target !== board && e.target !== canvas && e.target !== svg && !e.target.classList.contains('yarn-hit')) return;
        const rect = board.getBoundingClientRect();
        const worldX = (e.clientX - rect.left - panX) / zoom;
        const worldY = (e.clientY - rect.top - panY) / zoom;
        if (e.shiftKey) {
            pendingNoteCreatePos = {
                x: worldX - 80,
                y: worldY - 65,
            };
            openNoteModal();
        } else {
            pendingCreatePos = {
                x: worldX - 105,
                y: worldY - 16,
            };
            openModal();
        }
    });

    document.getElementById('board').addEventListener('pointermove', (e) => {
        if (!currentBoardId || !window.DetectiveRealtime) return;
        const board = document.getElementById('board');
        const rect = board.getBoundingClientRect();
        const x = (e.clientX - rect.left - panX) / zoom;
        const y = (e.clientY - rect.top - panY) / zoom;
        window.DetectiveRealtime.emitCursorMove(currentBoardId, x, y);
    });

    // Viewport pan / wheel zoom / mobile touch pan & pinch-zoom (viewport.js)
    initViewportInteractions({
        allowSingleFingerOnItems: false,
        onPanStateChange: (panning) => { isPanning = panning; },
        onInteractionStart: clearYarnSpotlight,
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Delete' || e.key === 'Del') {
            if (selectedCardIds.size > 0 || selectedNoteIds.size > 0) {
                deleteSelected();
            }
        }
        if (e.key === 'Escape') {
            closeMenu();
            closeModal();
            closeNoteModal();
            closeEditPanel();
            closeLoginModal();
            closeRegisterModal();
            closeHelpModal();
            closeShareModal();
            closeCollaboratorsModal();
            closeFeedbackModal();
            closeNotificationsDropdown();
            closeBoardActionsOverflow();
        }
    });

    document.addEventListener('click', (e) => {
        if (notificationsDropdownOpen) {
            const wrapper = document.getElementById('notifications-wrapper');
            if (wrapper && !wrapper.contains(e.target)) {
                closeNotificationsDropdown();
            }
        }
        if (boardActionsOverflowOpen) {
            const actionsWrap = document.getElementById('header-board-actions');
            if (actionsWrap && !actionsWrap.contains(e.target)) {
                closeBoardActionsOverflow();
            }
        }
    });
});

// ---- Pan / Zoom (updateTransform, fitToContent, resetPan defined in viewport.js) ----

// ---- Menu ----

function toggleMenu() {
    document.getElementById('menu').classList.toggle('open');
}

function closeMenu() {
    document.getElementById('menu').classList.remove('open');
}

async function loadBoards() {
    const res = await fetch('/api/boards', { headers: authHeaders() });
    if (res.status === 401) { handleUnauthorized(); return []; }
    if (!res.ok) return [];
    const data = await res.json();
    renderBoardsList(data);
    return data;
}

function renderBoardsList(boardsData) {
    const list = document.getElementById('boards-list');
    list.innerHTML = '';
    if (boardsData.length === 0) {
        list.innerHTML = '<p class="boards-empty-msg">No boards yet.</p>';
        return;
    }

    const ownedBoards = boardsData.filter(b => b.is_owner !== false);
    const sharedBoards = boardsData.filter(b => b.is_owner === false);

    // My Boards section
    const ownedSection = document.createElement('div');
    ownedSection.className = 'boards-section';
    ownedSection.dataset.section = 'owned';
    ownedSection.innerHTML = '<div class="boards-section-title">My Boards</div>';

    if (ownedBoards.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'boards-empty-msg';
        empty.textContent = 'No owned boards yet.';
        ownedSection.appendChild(empty);
    } else {
        ownedBoards.forEach(b => {
            const item = document.createElement('div');
            item.className = 'board-item' + (b.id === currentBoardId ? ' active' : '');
            item.dataset.boardId = b.id;
            const collabCount = Number(b.collaborators_count || 0);
            const collabBadgeHtml = collabCount > 0
                ? `<button type="button" class="board-collab-badge" title="Shared with ${collabCount} collaborator${collabCount === 1 ? '' : 's'} — click to manage">&#128101; ${collabCount}</button>`
                : '';
            item.innerHTML = `
                <span class="board-item-name">${escHtml(b.name)}</span>
                ${collabBadgeHtml}
                <button type="button" class="board-rename-btn" title="Rename board">✎</button>
                <button type="button" class="board-delete-btn" title="Delete board">&times;</button>
            `;
            item.querySelector('.board-item-name').addEventListener('click', () => {
                document.getElementById('menu').classList.remove('open');
                loadBoard(b.id);
            });
            const badgeBtn = item.querySelector('.board-collab-badge');
            if (badgeBtn) {
                badgeBtn.addEventListener('click', (e) => {
                    e.stopPropagation();
                    openCollaboratorsModal(b.id);
                });
            }
            item.querySelector('.board-rename-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                startRenameBoard(item, b);
            });
            item.querySelector('.board-delete-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                deleteBoard(b.id, b.name);
            });
            ownedSection.appendChild(item);
        });
    }
    list.appendChild(ownedSection);

    // Shared with me section
    if (sharedBoards.length > 0) {
        const sharedSection = document.createElement('div');
        sharedSection.className = 'boards-section';
        sharedSection.dataset.section = 'shared';
        sharedSection.innerHTML = '<div class="boards-section-title">Shared with me</div>';

        sharedBoards.forEach(b => {
            const item = document.createElement('div');
            item.className = 'board-item board-item-shared' + (b.id === currentBoardId ? ' active' : '');
            item.dataset.boardId = b.id;
            const ownerLabel = b.owner_username ? `by @${escHtml(b.owner_username)}` : '';
            item.innerHTML = `
                <div class="board-item-info">
                    <span class="board-item-name">${escHtml(b.name)}</span>
                    ${ownerLabel ? `<span class="board-item-owner">${ownerLabel}</span>` : ''}
                </div>
                <button type="button" class="board-leave-btn" title="Leave shared board">Leave</button>
            `;
            item.querySelector('.board-item-info').addEventListener('click', () => {
                document.getElementById('menu').classList.remove('open');
                loadBoard(b.id);
            });
            item.querySelector('.board-leave-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                leaveBoard(b.id, b.name);
            });
            sharedSection.appendChild(item);
        });
        list.appendChild(sharedSection);
    }
}

async function onCreateBoard(e) {
    e.preventDefault();
    const input = document.getElementById('new-board-name');
    const name = input.value.trim();
    if (!name) return;
    const res = await fetch('/api/boards', {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ name }),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        const board = await res.json();
        input.value = '';
        await loadBoards();
        loadBoard(board.id);
    }
}

function startRenameBoard(item, b) {
    const nameSpan = item.querySelector('.board-item-name');
    const collabBadge = item.querySelector('.board-collab-badge');
    const renameBtn = item.querySelector('.board-rename-btn');
    const deleteBtn = item.querySelector('.board-delete-btn');

    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'board-rename-input';
    input.value = b.name;

    nameSpan.replaceWith(input);
    if (collabBadge) collabBadge.style.display = 'none';
    renameBtn.style.display = 'none';
    deleteBtn.style.display = 'none';
    input.focus();
    input.select();

    let done = false;

    const commit = async () => {
        if (done) return;
        done = true;
        const newName = input.value.trim();
        if (newName && newName !== b.name) {
            const res = await fetch(`/api/boards/${b.id}`, {
                method: 'PATCH',
                headers: authHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({ name: newName }),
            });
            if (res.status === 401) { handleUnauthorized(); return; }
            if (res.ok && b.id === currentBoardId) currentBoardName = newName;
        }
        loadBoards();
    };

    const cancel = () => {
        if (done) return;
        done = true;
        loadBoards();
    };

    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); commit(); }
        if (e.key === 'Escape') { e.preventDefault(); cancel(); }
    });
    input.addEventListener('blur', commit);
}

async function deleteBoard(boardId, boardName) {
    if (!confirm(`Delete board "${boardName}"?\nAll cards and connections will be lost.`)) return;
    const res = await fetch(`/api/boards/${boardId}`, {
        method: 'DELETE',
        headers: authHeaders(),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        if (currentBoardId === boardId) {
            if (window.DetectiveRealtime) {
                window.DetectiveRealtime.leaveBoard(boardId);
            }
            currentBoardId = null;
            clearBoard();
            document.getElementById('no-board-msg').style.display = '';
            document.getElementById('toolbar').style.display = 'none';
        }
        loadBoards();
    }
}

async function leaveBoard(boardId, boardName) {
    if (!confirm(`Leave shared board "${boardName}"?\nYou will lose access until the owner invites you again.`)) return;
    const res = await fetch(`/api/boards/${boardId}/leave`, {
        method: 'POST',
        headers: authHeaders(),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        const remaining = await loadBoards();
        if (currentBoardId === boardId) {
            if (remaining && remaining.length > 0) {
                await loadBoard(remaining[0].id);
            } else {
                if (window.DetectiveRealtime) {
                    window.DetectiveRealtime.leaveBoard(boardId);
                }
                currentBoardId = null;
                clearBoard();
                document.getElementById('no-board-msg').style.display = '';
                document.getElementById('toolbar').style.display = 'none';
            }
        }
    }
}

// ---- Board loading ----

async function loadBoard(boardId) {
    const res = await fetch(`/api/boards/${boardId}`, { headers: authHeaders() });
    if (res.status === 401) { handleUnauthorized(); return false; }
    if (!res.ok) return false;
    const data = await res.json();

    currentBoardId = boardId;
    clearBoard();
    currentBoardName = data.board.name || '';
    currentBoardIsOwner = data.board.is_owner !== false;
    currentBoardShareToken = currentBoardIsOwner ? (data.board.share_token || null) : null;

    connections = data.connections;
    const stackedItems = [
        ...(data.cards || []).map(card => ({ kind: 'card', item: card })),
        ...(data.notes || []).map(note => ({ kind: 'note', item: note })),
    ];
    stackedItems.sort((a, b) => compareStackEntries(
        getItemZIndex(a.item), a.kind, a.item.id,
        getItemZIndex(b.item), b.kind, b.item.id,
    ));
    stackedItems.forEach(entry => {
        if (entry.kind === 'card') {
            addCard(entry.item);
        } else {
            addNote(entry.item);
        }
    });
    renderConnections();

    document.getElementById('no-board-msg').style.display = 'none';
    document.getElementById('toolbar').style.display = '';
    updateHeaderBoardActions();
    updateShareButton();
    updateCollaborateButton();
    syncHeaderMetrics();
    fitToContent({ animate: false });

    if (window.DetectiveRealtime) {
        window.DetectiveRealtime.joinBoard(boardId);
    }

    loadBoards();
    return true;
}

function clearBoard() {
    clearYarnSpotlight();
    clearRemoteCursors();
    clearPresenceBar();
    document.querySelectorAll('.card').forEach(el => el.remove());
    document.querySelectorAll('.note').forEach(el => el.remove());
    document.getElementById('connections-svg').innerHTML = '';
    selectedCardIds.clear();
    selectedNoteIds.clear();
    cards = [];
    notes = [];
    connections = [];
    currentBoardShareToken = null;
    currentBoardIsOwner = false;
    currentBoardName = '';
    updateToolbar();
    closeBoardActionsOverflow();
    document.getElementById('share-btn').style.display = 'none';
    document.getElementById('collaborate-btn').style.display = 'none';
    updateHeaderBoardActions();
    updateShareBanner();
    panX = 0;
    panY = 0;
    zoom = 1;
    updateTransform();
}

// ---- Stacking order (unified z_index via DOM order inside #canvas) ----

function getItemZIndex(item) {
    const z = Number(item && item.z_index);
    return Number.isFinite(z) ? z : 0;
}

function compareStackEntries(zA, kindA, idA, zB, kindB, idB) {
    if (zA !== zB) return zA - zB;
    const rankA = kindA === 'note' ? 0 : 1;
    const rankB = kindB === 'note' ? 0 : 1;
    if (rankA !== rankB) return rankA - rankB;
    return (Number(idA) || 0) - (Number(idB) || 0);
}

function insertCanvasItemInOrder(el, item, kind) {
    const canvas = document.getElementById('canvas');
    if (!canvas || !el) return;
    const itemZ = getItemZIndex(item);
    el.dataset.zIndex = String(itemZ);
    el.dataset.stackKind = kind;

    const svg = document.getElementById('connections-svg');
    const cursorsLayer = document.getElementById('cursors-layer');
    let anchor = (svg && svg.parentNode === canvas)
        ? svg
        : ((cursorsLayer && cursorsLayer.parentNode === canvas) ? cursorsLayer : null);

    for (let child = canvas.firstElementChild; child; child = child.nextElementSibling) {
        if (child === el) continue;
        if (!child.classList.contains('card') && !child.classList.contains('note')) continue;
        const childZ = Number(child.dataset.zIndex) || 0;
        const childKind = child.dataset.stackKind || (child.classList.contains('note') ? 'note' : 'card');
        const childId = Number(child.dataset.id) || 0;
        if (compareStackEntries(childZ, childKind, childId, itemZ, kind, item.id) > 0) {
            anchor = child;
            break;
        }
    }

    if (anchor) {
        if (el.nextElementSibling !== anchor) {
            canvas.insertBefore(el, anchor);
        }
    } else if (canvas.lastElementChild !== el) {
        canvas.appendChild(el);
    }
}

function getBoardStackSummary() {
    let maxZ = 0;
    let topCount = 0;
    const inspect = (entry) => {
        const z = getItemZIndex(entry);
        if (z > maxZ) {
            maxZ = z;
            topCount = 1;
        } else if (z === maxZ) {
            topCount += 1;
        }
    };
    cards.forEach(inspect);
    notes.forEach(inspect);
    return { maxZ, topCount };
}

function bringItemToFront(item, kind) {
    if (!item || !item.el) return false;
    const currentZ = getItemZIndex(item);
    const { maxZ, topCount } = getBoardStackSummary();
    if (currentZ === maxZ && topCount === 1) {
        insertCanvasItemInOrder(item.el, item, kind);
        return false;
    }
    item.z_index = maxZ + 1;
    insertCanvasItemInOrder(item.el, item, kind);
    return true;
}

function bringItemsToFront(entries) {
    if (!entries || entries.length === 0) return false;
    if (entries.length === 1) {
        return bringItemToFront(entries[0].item, entries[0].kind);
    }

    const groupCardIds = new Set();
    const groupNoteIds = new Set();
    entries.forEach(entry => {
        if (entry.kind === 'card') groupCardIds.add(entry.item.id);
        else groupNoteIds.add(entry.item.id);
    });

    const sorted = entries.slice().sort((a, b) => compareStackEntries(
        getItemZIndex(a.item), a.kind, a.item.id,
        getItemZIndex(b.item), b.kind, b.item.id
    ));

    let maxNonGroupZ = -Infinity;
    let nonGroupCount = 0;
    cards.forEach(c => {
        if (!groupCardIds.has(c.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(c);
            if (z > maxNonGroupZ) maxNonGroupZ = z;
        }
    });
    notes.forEach(n => {
        if (!groupNoteIds.has(n.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(n);
            if (z > maxNonGroupZ) maxNonGroupZ = z;
        }
    });

    const minGroupZ = getItemZIndex(sorted[0].item);
    if (nonGroupCount === 0 || minGroupZ > maxNonGroupZ) {
        sorted.forEach(entry => {
            if (entry.item && entry.item.el) {
                insertCanvasItemInOrder(entry.item.el, entry.item, entry.kind);
            }
        });
        return false;
    }

    const { maxZ } = getBoardStackSummary();
    let nextZ = maxZ;
    sorted.forEach(entry => {
        nextZ += 1;
        entry.item.z_index = nextZ;
        if (entry.item && entry.item.el) {
            insertCanvasItemInOrder(entry.item.el, entry.item, entry.kind);
        }
    });
    return true;
}

// ---- Card creation ----

function addCard(cardData) {
    const card = { ...cardData, z_index: getItemZIndex(cardData) };
    card.el = createCardElement(card);
    insertCanvasItemInOrder(card.el, card, 'card');
    cards.push(card);
    refreshExportButton();
    return card;
}

function createCardElement(card) {
    const el = document.createElement('div');
    el.className = 'card';
    if (card.inactive) el.classList.add('card-inactive');
    el.style.left = card.pos_x + 'px';
    el.style.top = card.pos_y + 'px';
    el.dataset.id = card.id;

    const colorEntry = getColorEntry(card.color);
    el.style.background = colorEntry.bg;
    if (colorEntry.dark) el.classList.add('card-dark');

    const pinPos = card.pin_position || 'center';
    const colorDotsHtml = CARD_COLORS.map(c => {
        const isActive = (card.color || '') === c.value;
        const extraStyle = c.value === '' ? 'box-shadow:inset 0 0 0 1px #c0a888;' : '';
        return `<span class="card-color-dot${isActive ? ' active' : ''}" data-color="${c.value}" style="background:${c.bg};${extraStyle}" title="${c.label}"></span>`;
    }).join('');

    el.innerHTML = `
        <div class="card-pin pin-${pinPos}"></div>
        <div class="card-colors">${colorDotsHtml}</div>
        <div class="card-content">
            <div class="card-title">${escHtml(card.title)}</div>
            ${card.description ? `<div class="card-description">${escHtml(card.description)}</div>` : ''}
            ${card.image_path ? `<img src="${card.image_path}" class="card-image" alt="">` : ''}
        </div>
    `;

    el.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        openEditPanel(card);
    });

    el.querySelectorAll('.card-color-dot').forEach(dot => {
        dot.addEventListener('mousedown', e => e.stopPropagation());
        dot.addEventListener('click', async (e) => {
            e.stopPropagation();
            const newColor = dot.dataset.color;
            if ((card.color || '') === newColor) return;
            card.color = newColor || null;
            applyCardColor(card);
            await fetch(`/api/cards/${card.id}`, {
                method: 'PUT',
                headers: authHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({ color: card.color }),
            });
        });
    });

    makeDraggable(el, card);
    return el;
}

function applyCardColor(card) {
    const colorEntry = getColorEntry(card.color);
    card.el.style.background = colorEntry.bg;
    card.el.classList.toggle('card-dark', colorEntry.dark);
    card.el.querySelectorAll('.card-color-dot').forEach(dot => {
        dot.classList.toggle('active', dot.dataset.color === (card.color || ''));
    });
}

async function onCreateCard(e) {
    e.preventDefault();
    if (!currentBoardId) return;

    const form = e.target;
    clearCreateCardError();
    if (!validateImageSize('card-image', 'card-form-error')) return;

    const fd = new FormData(form);

    let x, y;
    if (pendingCreatePos) {
        x = pendingCreatePos.x;
        y = pendingCreatePos.y;
    } else {
        const pos = computeNewItemPosition(210, 130);
        x = pos.x;
        y = pos.y;
    }
    fd.append('pos_x', x.toFixed(0));
    fd.append('pos_y', y.toFixed(0));

    const res = await fetch(`/api/boards/${currentBoardId}/cards`, {
        method: 'POST',
        headers: authHeaders(),
        body: fd,
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (!res.ok) {
        setFormError('card-form-error', await getErrorMessage(res, 'Unable to create card.'));
        return;
    }

    const cardData = await res.json();
    closeModal();
    addCard(cardData);
    updateFitButtonState();
}

// ---- Drag & drop ----

function resolveDragTargets(targetItem, targetKind) {
    const isTargetSelected = targetKind === 'card'
        ? selectedCardIds.has(targetItem.id)
        : selectedNoteIds.has(targetItem.id);
    const totalSelected = selectedCardIds.size + selectedNoteIds.size;

    if (isTargetSelected && totalSelected > 1) {
        const targets = [];
        cards.forEach(c => {
            if (selectedCardIds.has(c.id) && c.el) {
                targets.push({ item: c, kind: 'card', el: c.el, startPosX: c.pos_x, startPosY: c.pos_y });
            }
        });
        notes.forEach(n => {
            if (selectedNoteIds.has(n.id) && n.el) {
                targets.push({ item: n, kind: 'note', el: n.el, startPosX: n.pos_x, startPosY: n.pos_y });
            }
        });
        if (targets.length > 0) return targets;
    }

    if (!isTargetSelected && totalSelected > 0) {
        deselectAll();
    }
    return [{
        item: targetItem,
        kind: targetKind,
        el: targetItem.el,
        startPosX: targetItem.pos_x,
        startPosY: targetItem.pos_y,
    }];
}

function isDragTargetAlive(target) {
    if (!target || !target.item || !target.el) return false;
    if (target.kind === 'card') {
        return cards.some(c => c.id === target.item.id);
    }
    return notes.some(n => n.id === target.item.id);
}

function applyDragTargetsDelta(dragTargets, deltaX, deltaY) {
    let movedAnyCard = false;
    const cardPayloads = [];
    const notePayloads = [];

    for (let i = 0; i < dragTargets.length; i++) {
        const t = dragTargets[i];
        if (!isDragTargetAlive(t)) continue;
        t.item.pos_x = t.startPosX + deltaX;
        t.item.pos_y = t.startPosY + deltaY;
        t.el.style.left = t.item.pos_x + 'px';
        t.el.style.top = t.item.pos_y + 'px';
        if (t.kind === 'card') {
            movedAnyCard = true;
            cardPayloads.push({
                id: t.item.id,
                pos_x: t.item.pos_x,
                pos_y: t.item.pos_y,
                z_index: t.item.z_index,
            });
        } else {
            notePayloads.push({
                id: t.item.id,
                pos_x: t.item.pos_x,
                pos_y: t.item.pos_y,
                z_index: t.item.z_index,
            });
        }
    }

    if (movedAnyCard) {
        renderConnections();
    }

    if (window.DetectiveRealtime && currentBoardId) {
        if (dragTargets.length === 1) {
            if (cardPayloads.length === 1) {
                const c = cardPayloads[0];
                window.DetectiveRealtime.emitCardDrag(currentBoardId, c.id, c.pos_x, c.pos_y, c.z_index);
            } else if (notePayloads.length === 1) {
                const n = notePayloads[0];
                window.DetectiveRealtime.emitNoteDrag(currentBoardId, n.id, n.pos_x, n.pos_y, n.z_index);
            }
        } else if (cardPayloads.length > 0 || notePayloads.length > 0) {
            window.DetectiveRealtime.emitItemsDrag(currentBoardId, cardPayloads, notePayloads);
        }
    }
}

function restoreDragTargets(dragTargets) {
    if (!dragTargets) return;
    let movedAnyCard = false;
    dragTargets.forEach(t => {
        if (!isDragTargetAlive(t)) return;
        t.item.pos_x = t.startPosX;
        t.item.pos_y = t.startPosY;
        t.el.style.left = t.item.pos_x + 'px';
        t.el.style.top = t.item.pos_y + 'px';
        if (t.kind === 'card') movedAnyCard = true;
    });
    if (movedAnyCard) {
        renderConnections();
    }
}

function clearDraggingClass(dragTargets, fallbackEl) {
    if (dragTargets && dragTargets.length > 0) {
        dragTargets.forEach(t => {
            if (t.el) t.el.classList.remove('dragging');
        });
    } else if (fallbackEl) {
        fallbackEl.classList.remove('dragging');
    }
}

function persistDragTargets(dragTargets, zIndexChanged) {
    if (!dragTargets || dragTargets.length === 0) return;
    const alive = dragTargets.filter(isDragTargetAlive);
    if (alive.length === 0) return;
    if (alive.length === 1) {
        const only = alive[0];
        if (only.kind === 'card') {
            saveCardPosition(only.item, zIndexChanged);
        } else {
            saveNotePosition(only.item, zIndexChanged);
        }
    } else {
        saveBatchPositions(alive, zIndexChanged);
    }
}

function attachItemDragHandlers(el, item, kind, options = {}) {
    const ignoreTextarea = Boolean(options.ignoreTextarea);
    const onSelect = kind === 'card'
        ? (additive) => toggleSelection(item.id, additive)
        : (additive) => toggleNoteSelection(item.id, additive);

    el.addEventListener('mousedown', (downEvent) => {
        if (downEvent.button !== 0) return;
        if (ignoreTextarea && downEvent.target.tagName === 'TEXTAREA') return;
        downEvent.preventDefault();
        downEvent.stopPropagation();

        const startX = downEvent.clientX;
        const startY = downEvent.clientY;
        let isDragging = false;
        let zIndexChanged = false;
        let dragTargets = null;

        function onMouseMove(e) {
            const dx = e.clientX - startX;
            const dy = e.clientY - startY;
            if (!isDragging && (Math.abs(dx) > 3 || Math.abs(dy) > 3)) {
                isDragging = true;
                isDraggingItem = true;
                clearYarnSpotlight();
                dragTargets = resolveDragTargets(item, kind);
                zIndexChanged = bringItemsToFront(dragTargets);
                dragTargets.forEach(t => t.el.classList.add('dragging'));
            }
            if (isDragging && dragTargets) {
                applyDragTargetsDelta(dragTargets, dx / zoom, dy / zoom);
            }
        }

        function onMouseUp(upEvent) {
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
            clearDraggingClass(dragTargets, el);
            isDraggingItem = false;

            if (!isDragging) {
                onSelect(upEvent.shiftKey);
            } else {
                persistDragTargets(dragTargets, zIndexChanged);
            }
        }

        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
    });

    el.addEventListener('touchstart', (downEvent) => {
        if (downEvent.touches.length !== 1) return;
        if (ignoreTextarea && downEvent.target.tagName === 'TEXTAREA') return;
        downEvent.stopPropagation();
        downEvent.preventDefault();

        const touch = downEvent.touches[0];
        const startX = touch.clientX;
        const startY = touch.clientY;
        let isDragging = false;
        let zIndexChanged = false;
        let dragTargets = null;

        function onTouchMove(e) {
            if (e.touches.length !== 1) {
                cancelTouchDrag();
                return;
            }
            e.preventDefault();
            const t = e.touches[0];
            const dx = t.clientX - startX;
            const dy = t.clientY - startY;
            if (!isDragging && (Math.abs(dx) > 5 || Math.abs(dy) > 5)) {
                isDragging = true;
                isDraggingItem = true;
                clearYarnSpotlight();
                dragTargets = resolveDragTargets(item, kind);
                zIndexChanged = bringItemsToFront(dragTargets);
                dragTargets.forEach(target => target.el.classList.add('dragging'));
            }
            if (isDragging && dragTargets) {
                applyDragTargetsDelta(dragTargets, dx / zoom, dy / zoom);
            }
        }

        function cleanupTouchDrag() {
            setActiveTouchDragCanceller(null);
            document.removeEventListener('touchmove', onTouchMove);
            document.removeEventListener('touchend', onTouchEnd);
            document.removeEventListener('touchcancel', onTouchCancel);
            clearDraggingClass(dragTargets, el);
            isDraggingItem = false;
        }

        function cancelTouchDrag() {
            const wasDragging = isDragging;
            cleanupTouchDrag();
            if (wasDragging) {
                restoreDragTargets(dragTargets);
            }
        }

        function onTouchEnd() {
            cleanupTouchDrag();
            if (!isDragging) {
                onSelect(false);
            } else {
                persistDragTargets(dragTargets, zIndexChanged);
            }
        }

        function onTouchCancel() {
            cleanupTouchDrag();
            if (isDragging) {
                persistDragTargets(dragTargets, zIndexChanged);
            }
        }

        setActiveTouchDragCanceller(cancelTouchDrag);
        document.addEventListener('touchmove', onTouchMove, { passive: false });
        document.addEventListener('touchend', onTouchEnd);
        document.addEventListener('touchcancel', onTouchCancel);
    }, { passive: false });
}

function makeDraggable(el, card) {
    attachItemDragHandlers(el, card, 'card');
}

// ---- Selection ----

function toggleSelection(cardId, additive) {
    const card = cards.find(c => c.id === cardId);
    if (!card) return;

    if (!additive) {
        const totalSelected = selectedCardIds.size + selectedNoteIds.size;
        const wasOnlySelected = selectedCardIds.has(cardId) && totalSelected === 1;
        selectedCardIds.forEach(id => {
            const c = cards.find(x => x.id === id);
            if (c) c.el.classList.remove('selected');
        });
        selectedNoteIds.forEach(id => {
            const n = notes.find(x => x.id === id);
            if (n) n.el.classList.remove('selected');
        });
        selectedNoteIds.clear();
        selectedCardIds.clear();
        if (!wasOnlySelected) {
            selectedCardIds.add(cardId);
            card.el.classList.add('selected');
        }
    } else {
        if (selectedCardIds.has(cardId)) {
            selectedCardIds.delete(cardId);
            card.el.classList.remove('selected');
        } else {
            selectedCardIds.add(cardId);
            card.el.classList.add('selected');
        }
    }

    updateToolbar();
}

function toggleNoteSelection(noteId, additive) {
    const note = notes.find(n => n.id === noteId);
    if (!note) return;

    if (!additive) {
        const totalSelected = selectedCardIds.size + selectedNoteIds.size;
        const wasOnlySelected = selectedNoteIds.has(noteId) && totalSelected === 1;
        selectedCardIds.forEach(id => {
            const c = cards.find(x => x.id === id);
            if (c) c.el.classList.remove('selected');
        });
        selectedCardIds.clear();
        selectedNoteIds.forEach(id => {
            const n = notes.find(x => x.id === id);
            if (n) n.el.classList.remove('selected');
        });
        selectedNoteIds.clear();
        if (!wasOnlySelected) {
            selectedNoteIds.add(noteId);
            note.el.classList.add('selected');
        }
    } else {
        if (selectedNoteIds.has(noteId)) {
            selectedNoteIds.delete(noteId);
            note.el.classList.remove('selected');
        } else {
            selectedNoteIds.add(noteId);
            note.el.classList.add('selected');
        }
    }

    updateToolbar();
}

function deselectAll() {
    selectedCardIds.forEach(id => {
        const c = cards.find(x => x.id === id);
        if (c) c.el.classList.remove('selected');
    });
    selectedCardIds.clear();
    selectedNoteIds.forEach(id => {
        const n = notes.find(x => x.id === id);
        if (n) n.el.classList.remove('selected');
    });
    selectedNoteIds.clear();
    updateToolbar();
}

// ---- Toolbar & Contextual Selection Bar ----

function updateToolbar() {
    const selectionBar = document.getElementById('selection-bar');
    const selectionCount = document.getElementById('selection-count');
    const connectBtn = document.getElementById('connect-btn');
    const disconnectBtn = document.getElementById('disconnect-btn');
    const deleteBtn = document.getElementById('delete-selected-btn');
    const editBtn = document.getElementById('edit-selected-btn');

    const totalSelected = selectedCardIds.size + selectedNoteIds.size;
    const hasSelection = Boolean(currentBoardId) && totalSelected > 0;

    if (selectionBar) {
        selectionBar.classList.toggle('visible', hasSelection);
        selectionBar.setAttribute('aria-hidden', hasSelection ? 'false' : 'true');
    }
    if (selectionCount) {
        selectionCount.textContent = `${totalSelected} selected`;
    }

    if (deleteBtn) {
        deleteBtn.style.display = hasSelection ? 'inline-flex' : 'none';
    }

    if (editBtn) {
        editBtn.style.display = (hasSelection && selectedCardIds.size === 1 && selectedNoteIds.size === 0)
            ? 'inline-flex'
            : 'none';
    }

    if (connectBtn && disconnectBtn) {
        if (hasSelection && selectedCardIds.size === 2 && selectedNoteIds.size === 0) {
            const [id1, id2] = [...selectedCardIds];
            if (areConnected(id1, id2)) {
                connectBtn.style.display = 'none';
                disconnectBtn.style.display = 'inline-flex';
            } else {
                connectBtn.style.display = 'inline-flex';
                disconnectBtn.style.display = 'none';
            }
        } else {
            connectBtn.style.display = 'none';
            disconnectBtn.style.display = 'none';
        }
    }

    refreshExportButton();
}

// Export lives in export.js (owner view only); guard so board.js works without it.
function refreshExportButton() {
    if (typeof updateExportButton === 'function') updateExportButton();
}

function editSelectedCard() {
    if (selectedCardIds.size !== 1 || selectedNoteIds.size !== 0) return;
    const [id] = [...selectedCardIds];
    const card = cards.find(c => c.id === id);
    if (card) openEditPanel(card);
}

// ---- Connections ----

function areConnected(id1, id2) {
    return connections.some(c =>
        (c.card_id_1 === id1 && c.card_id_2 === id2) ||
        (c.card_id_1 === id2 && c.card_id_2 === id1)
    );
}

async function connectCards() {
    const [id1, id2] = [...selectedCardIds];
    const res = await fetch('/api/connections', {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ card_id_1: id1, card_id_2: id2 }),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        const conn = await res.json();
        connections.push(conn);
        renderConnections();
        updateToolbar();
    }
}

async function disconnectCards() {
    const [id1, id2] = [...selectedCardIds];
    const res = await fetch('/api/connections', {
        method: 'DELETE',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ card_id_1: id1, card_id_2: id2 }),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        connections = connections.filter(c =>
            !((c.card_id_1 === id1 && c.card_id_2 === id2) ||
              (c.card_id_1 === id2 && c.card_id_2 === id1))
        );
        renderConnections();
        updateToolbar();
    }
}

// ---- SVG yarn rendering ----

function renderConnections() {
    clearYarnSpotlight();
    const svg = document.getElementById('connections-svg');
    svg.innerHTML = '';
    // Re-append SVG to canvas so it's always the last child (painted on top of all cards).
    document.getElementById('canvas').appendChild(svg);

    const CARD_WIDTH = 210;
    const PIN_Y_OFFSET = 4;

    function pinCenterX(card) {
        const pos = card.pin_position || 'center';
        if (pos === 'left') return card.pos_x + 32;
        if (pos === 'right') return card.pos_x + CARD_WIDTH - 32;
        return card.pos_x + CARD_WIDTH / 2;
    }

    connections.forEach(conn => {
        const card1 = cards.find(c => c.id === conn.card_id_1);
        const card2 = cards.find(c => c.id === conn.card_id_2);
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

// ---- Delete selected items ----

async function deleteSelected() {
    const cardCount = selectedCardIds.size;
    const noteCount = selectedNoteIds.size;
    const total = cardCount + noteCount;
    let msg;
    if (total === 1) {
        msg = cardCount === 1 ? 'Delete this card?' : 'Delete this note?';
    } else {
        msg = `Delete these ${total} items?`;
    }
    if (!confirm(msg)) return;

    const cardIdsToDelete = [...selectedCardIds];
    for (const id of cardIdsToDelete) {
        const res = await fetch(`/api/cards/${id}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (res.ok) {
            const card = cards.find(c => c.id === id);
            if (card) card.el.remove();
            cards = cards.filter(c => c.id !== id);
            connections = connections.filter(c => c.card_id_1 !== id && c.card_id_2 !== id);
            selectedCardIds.delete(id);
        }
    }

    const noteIdsToDelete = [...selectedNoteIds];
    for (const id of noteIdsToDelete) {
        const res = await fetch(`/api/notes/${id}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (res.ok) {
            const note = notes.find(n => n.id === id);
            if (note) note.el.remove();
            notes = notes.filter(n => n.id !== id);
            selectedNoteIds.delete(id);
        }
    }

    renderConnections();
    updateToolbar();
    closeEditPanel();
}

async function deleteEditingCard() {
    if (!editingCardId) return;
    selectedCardIds.clear();
    selectedCardIds.add(editingCardId);
    selectedNoteIds.clear();
    await deleteSelected();
}

// ---- Notes ----

function addNote(noteData) {
    const note = { ...noteData, z_index: getItemZIndex(noteData) };
    note.el = createNoteElement(note);
    insertCanvasItemInOrder(note.el, note, 'note');
    notes.push(note);
    refreshExportButton();
    return note;
}

function createNoteElement(note) {
    const el = document.createElement('div');
    el.className = 'note';
    el.style.left = note.pos_x + 'px';
    el.style.top = note.pos_y + 'px';
    el.dataset.id = note.id;

    const textEl = document.createElement('div');
    textEl.className = 'note-text';
    textEl.textContent = note.content;
    el.appendChild(textEl);

    el.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        startNoteEdit(note, el);
    });

    makeNoteDraggable(el, note);
    return el;
}

function startNoteEdit(note, el) {
    const textEl = el.querySelector('.note-text');
    if (!textEl) return;

    const originalContent = note.content;

    const textarea = document.createElement('textarea');
    textarea.className = 'note-edit-area';
    textarea.value = note.content;
    el.replaceChild(textarea, textEl);
    textarea.focus();
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);

    let saved = false;

    function save() {
        if (saved) return;
        saved = true;
        const newContent = textarea.value;
        const newTextEl = document.createElement('div');
        newTextEl.className = 'note-text';
        newTextEl.textContent = newContent;
        if (textarea.parentNode === el) {
            el.replaceChild(newTextEl, textarea);
        }
        if (newContent !== originalContent) {
            note.content = newContent;
            saveNoteContent(note);
        }
    }

    function cancel() {
        if (saved) return;
        saved = true;
        const newTextEl = document.createElement('div');
        newTextEl.className = 'note-text';
        newTextEl.textContent = originalContent;
        if (textarea.parentNode === el) {
            el.replaceChild(newTextEl, textarea);
        }
    }

    textarea.addEventListener('blur', save);
    textarea.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            e.preventDefault();
            textarea.removeEventListener('blur', save);
            cancel();
        }
    });
}

async function saveNoteContent(note) {
    const res = await fetch(`/api/notes/${note.id}`, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ content: note.content }),
    });
    if (res.status === 401) handleUnauthorized();
}

async function saveNotePosition(note, includeZIndex = false) {
    const body = { pos_x: note.pos_x, pos_y: note.pos_y };
    if (includeZIndex) {
        body.z_index = getItemZIndex(note);
    }
    const res = await fetch(`/api/notes/${note.id}`, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
    });
    if (res.status === 401) {
        handleUnauthorized();
        return;
    }
    if (res.ok) {
        const updated = await res.json();
        if (typeof updated.z_index === 'number') {
            note.z_index = updated.z_index;
            if (note.el) note.el.dataset.zIndex = String(updated.z_index);
        }
    }
}

function makeNoteDraggable(el, note) {
    attachItemDragHandlers(el, note, 'note', { ignoreTextarea: true });
}

// ---- Note Modal ----

function openNoteModal() {
    if (!currentBoardId) return;
    document.getElementById('note-modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('note-content').focus(), 50);
}

function closeNoteModal() {
    document.getElementById('note-modal-overlay').classList.remove('open');
    document.getElementById('note-form').reset();
    pendingNoteCreatePos = null;
}

async function onCreateNote(e) {
    e.preventDefault();
    if (!currentBoardId) return;

    const content = document.getElementById('note-content').value;

    let x, y;
    if (pendingNoteCreatePos) {
        x = pendingNoteCreatePos.x;
        y = pendingNoteCreatePos.y;
    } else {
        const pos = computeNewItemPosition(160, 130);
        x = pos.x;
        y = pos.y;
    }

    const res = await fetch(`/api/boards/${currentBoardId}/notes`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ content, pos_x: Math.round(x), pos_y: Math.round(y) }),
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (res.ok) {
        const noteData = await res.json();
        closeNoteModal();
        addNote(noteData);
        updateFitButtonState();
    }
}

// ---- Save card position ----

async function saveCardPosition(card, includeZIndex = false) {
    const body = { pos_x: card.pos_x, pos_y: card.pos_y };
    if (includeZIndex) {
        body.z_index = getItemZIndex(card);
    }
    const res = await fetch(`/api/cards/${card.id}`, {
        method: 'PUT',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
    });
    if (res.status === 401) {
        handleUnauthorized();
        return;
    }
    if (res.ok) {
        const updated = await res.json();
        if (typeof updated.z_index === 'number') {
            card.z_index = updated.z_index;
            if (card.el) card.el.dataset.zIndex = String(updated.z_index);
        }
    }
}

async function saveBatchPositions(dragTargets, includeZIndex = false) {
    if (!currentBoardId || !dragTargets || dragTargets.length === 0) return;
    const cardUpdates = [];
    const noteUpdates = [];

    dragTargets.forEach(t => {
        if (!isDragTargetAlive(t)) return;
        const entry = { id: t.item.id, pos_x: t.item.pos_x, pos_y: t.item.pos_y };
        if (includeZIndex) {
            entry.z_index = getItemZIndex(t.item);
        }
        if (t.kind === 'card') cardUpdates.push(entry);
        else noteUpdates.push(entry);
    });

    if (cardUpdates.length === 0 && noteUpdates.length === 0) return;

    const res = await fetch(`/api/boards/${currentBoardId}/positions`, {
        method: 'PATCH',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ cards: cardUpdates, notes: noteUpdates }),
    });
    if (res.status === 401) {
        handleUnauthorized();
        return;
    }
    if (res.ok) {
        const result = await res.json();
        if (Array.isArray(result.cards)) {
            result.cards.forEach(updated => {
                const card = cards.find(c => c.id === updated.id);
                if (card && typeof updated.z_index === 'number') {
                    const changed = card.z_index !== updated.z_index;
                    card.z_index = updated.z_index;
                    if (card.el) {
                        card.el.dataset.zIndex = String(updated.z_index);
                        if (changed) insertCanvasItemInOrder(card.el, card, 'card');
                    }
                }
            });
        }
        if (Array.isArray(result.notes)) {
            result.notes.forEach(updated => {
                const note = notes.find(n => n.id === updated.id);
                if (note && typeof updated.z_index === 'number') {
                    const changed = note.z_index !== updated.z_index;
                    note.z_index = updated.z_index;
                    if (note.el) {
                        note.el.dataset.zIndex = String(updated.z_index);
                        if (changed) insertCanvasItemInOrder(note.el, note, 'note');
                    }
                }
            });
        }
    }
}

// ---- Modal ----

function openModal() {
    if (!currentBoardId) return;
    clearCreateCardError();
    document.getElementById('modal-overlay').classList.add('open');
    setTimeout(() => document.getElementById('card-title').focus(), 50);
}

function closeModal() {
    document.getElementById('modal-overlay').classList.remove('open');
    document.getElementById('card-form').reset();
    clearCreateCardError();
    document.querySelectorAll('#modal-color-picker .color-dot').forEach(d => d.classList.remove('color-dot-selected'));
    document.querySelector('#modal-color-picker .color-dot[data-color=""]').classList.add('color-dot-selected');
    document.getElementById('modal-card-color').value = '';
    pendingCreatePos = null;
}

// ---- Edit Panel ----

function openEditPanel(card) {
    editingCardId = card.id;
    clearEditCardError();
    document.getElementById('edit-card-title').value = card.title || '';
    document.getElementById('edit-card-description').value = card.description || '';
    document.getElementById('edit-card-image').value = '';

    const imgWrap = document.getElementById('edit-current-image-wrap');
    const img = document.getElementById('edit-current-image');
    if (card.image_path) {
        img.src = card.image_path;
        imgWrap.style.display = '';
    } else {
        imgWrap.style.display = 'none';
        img.src = '';
    }

    const pinPos = card.pin_position || 'center';
    document.querySelectorAll('input[name="pin_position"]').forEach(r => {
        r.checked = r.value === pinPos;
    });

    document.getElementById('edit-card-inactive').checked = !!card.inactive;

    const cardColor = card.color || '';
    document.querySelectorAll('#edit-color-picker .color-dot').forEach(dot => {
        dot.classList.toggle('color-dot-selected', dot.dataset.color === cardColor);
    });
    document.getElementById('edit-card-color').value = cardColor;

    document.getElementById('edit-panel').classList.add('open');
    setTimeout(() => document.getElementById('edit-card-title').focus(), 50);
}

function closeEditPanel() {
    document.getElementById('edit-panel').classList.remove('open');
    editingCardId = null;
    document.getElementById('edit-card-form').reset();
    clearEditCardError();
    document.getElementById('edit-current-image-wrap').style.display = 'none';
}

async function onSaveEditCard(e) {
    e.preventDefault();
    if (!editingCardId) return;

    clearEditCardError();
    if (!validateImageSize('edit-card-image', 'edit-card-form-error')) return;

    const fd = new FormData(e.target);
    const res = await fetch(`/api/cards/${editingCardId}`, {
        method: 'PUT',
        headers: authHeaders(),
        body: fd,
    });
    if (res.status === 401) { handleUnauthorized(); return; }
    if (!res.ok) {
        setFormError('edit-card-form-error', await getErrorMessage(res, 'Unable to save card changes.'));
        return;
    }

    const updated = await res.json();
    const card = cards.find(c => c.id === editingCardId);
    if (card) {
        card.title = updated.title;
        card.description = updated.description;
        card.image_path = updated.image_path;
        card.pin_position = updated.pin_position;
        card.inactive = updated.inactive;
        card.color = updated.color || null;
        updateCardElement(card);
        renderConnections();
    }
    closeEditPanel();
}

function updateCardElement(card) {
    const pinEl = card.el.querySelector('.card-pin');
    pinEl.className = `card-pin pin-${card.pin_position || 'center'}`;

    card.el.classList.toggle('card-inactive', !!card.inactive);

    applyCardColor(card);

    const content = card.el.querySelector('.card-content');
    content.innerHTML = `
        <div class="card-title">${escHtml(card.title)}</div>
        ${card.description ? `<div class="card-description">${escHtml(card.description)}</div>` : ''}
        ${card.image_path ? `<img src="${card.image_path}" class="card-image" alt="">` : ''}
    `;
}

// ---- Header Board Actions & Responsive Overflow ----

let boardActionsOverflowOpen = false;

function updateHeaderBoardActions() {
    const container = document.getElementById('header-board-actions');
    if (!container) return;
    container.style.display = currentUser ? 'flex' : 'none';
    const exportBtn = document.getElementById('export-btn');
    if (exportBtn) {
        exportBtn.style.display = (currentUser && currentBoardId) ? 'inline-flex' : 'none';
    }
    if (!currentUser) {
        closeBoardActionsOverflow();
    }
}

function toggleBoardActionsOverflow(event) {
    if (event) event.stopPropagation();
    const menu = document.getElementById('board-actions-menu');
    const btn = document.getElementById('board-actions-overflow-btn');
    if (!menu || !btn) return;
    boardActionsOverflowOpen = !boardActionsOverflowOpen;
    menu.classList.toggle('open', boardActionsOverflowOpen);
    btn.setAttribute('aria-expanded', boardActionsOverflowOpen ? 'true' : 'false');
    if (boardActionsOverflowOpen) {
        closeNotificationsDropdown();
    }
}

function closeBoardActionsOverflow() {
    boardActionsOverflowOpen = false;
    const menu = document.getElementById('board-actions-menu');
    const btn = document.getElementById('board-actions-overflow-btn');
    if (menu) menu.classList.remove('open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

// ---- Share ----

function updateShareButton() {
    const btn = document.getElementById('share-btn');
    if (!btn) return;
    btn.style.display = (currentBoardId && currentBoardIsOwner) ? 'inline-flex' : 'none';
    const label = btn.querySelector('.btn-label');
    const isShared = Boolean(currentBoardIsOwner && currentBoardShareToken);
    if (isShared) {
        if (label) label.textContent = 'Stop sharing';
        btn.classList.add('share-btn-active');
        btn.setAttribute('aria-pressed', 'true');
        btn.title = 'Stop sharing this board';
    } else {
        if (label) label.textContent = 'Share';
        btn.classList.remove('share-btn-active');
        btn.setAttribute('aria-pressed', 'false');
        btn.title = 'Share board';
    }
    updateShareBanner();
}

function updateShareBanner() {
    const banner = document.getElementById('share-url-banner');
    if (currentBoardIsOwner && currentBoardShareToken) {
        const shareUrl = window.location.origin + '/share/' + currentBoardShareToken;
        document.getElementById('share-banner-input').value = shareUrl;
        document.getElementById('share-banner-copy-btn').textContent = 'Copy';
        banner.style.display = 'flex';
        document.body.classList.add('has-share-banner');
    } else {
        banner.style.display = 'none';
        document.body.classList.remove('has-share-banner');
    }
    syncHeaderMetrics();
}

async function copyShareBannerUrl() {
    const input = document.getElementById('share-banner-input');
    try {
        await navigator.clipboard.writeText(input.value);
    } catch {
        input.select();
        document.execCommand('copy');
    }
    const btn = document.getElementById('share-banner-copy-btn');
    btn.textContent = 'Copied!';
    setTimeout(() => { btn.textContent = 'Copy'; }, 2000);
}

async function onShareToggle() {
    if (!currentBoardId || !currentBoardIsOwner) return;
    if (currentBoardShareToken) {
        if (!confirm('Stop sharing this board?\nThe share link will stop working.')) return;
        const res = await fetch(`/api/boards/${currentBoardId}/share`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (res.ok) {
            currentBoardShareToken = null;
            updateShareButton();
        }
    } else {
        const res = await fetch(`/api/boards/${currentBoardId}/share`, {
            method: 'POST',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (res.ok) {
            const data = await res.json();
            currentBoardShareToken = data.share_token;
            updateShareButton();
            openShareModal(window.location.origin + data.share_url);
        }
    }
}

function openShareModal(shareUrl) {
    document.getElementById('share-url-input').value = shareUrl;
    document.getElementById('share-copy-btn').textContent = 'Copy';
    document.getElementById('share-modal-overlay').classList.add('open');
}

function closeShareModal() {
    document.getElementById('share-modal-overlay').classList.remove('open');
}

async function copyShareUrl() {
    const input = document.getElementById('share-url-input');
    try {
        await navigator.clipboard.writeText(input.value);
    } catch {
        input.select();
        document.execCommand('copy');
    }
    const btn = document.getElementById('share-copy-btn');
    btn.textContent = 'Copied!';
    setTimeout(() => { btn.textContent = 'Copy'; }, 2000);
}

// ---- Help Modal ----

function openHelpModal() {
    document.getElementById('help-modal-overlay').classList.add('open');
}

function closeHelpModal() {
    document.getElementById('help-modal-overlay').classList.remove('open');
}

// ---- Feedback Modal ----

function openFeedbackModal() {
    const form = document.getElementById('feedback-form');
    form.reset();
    setFormError('feedback-form-error', '');
    const successEl = document.getElementById('feedback-form-success');
    successEl.style.display = 'none';
    successEl.textContent = '';
    const submitBtn = document.getElementById('feedback-submit-btn');
    submitBtn.disabled = false;
    submitBtn.textContent = 'Submit';
    document.getElementById('feedback-modal-overlay').classList.add('open');
    document.getElementById('feedback-title').focus();
}

function closeFeedbackModal() {
    document.getElementById('feedback-modal-overlay').classList.remove('open');
}

async function onSubmitFeedback(e) {
    e.preventDefault();
    setFormError('feedback-form-error', '');
    const successEl = document.getElementById('feedback-form-success');
    successEl.style.display = 'none';
    successEl.textContent = '';

    const typeInput = document.querySelector('input[name="feedback_type"]:checked');
    const feedbackType = typeInput ? typeInput.value : 'bug';
    const title = document.getElementById('feedback-title').value.trim();
    const description = document.getElementById('feedback-description').value.trim();

    if (!title || !description) {
        setFormError('feedback-form-error', 'Title and description are required.');
        return;
    }

    const submitBtn = document.getElementById('feedback-submit-btn');
    submitBtn.disabled = true;
    submitBtn.textContent = 'Submitting...';

    try {
        const res = await fetch('/api/feedback', {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({
                type: feedbackType,
                title,
                description,
            }),
        });
        if (res.status === 401) {
            closeFeedbackModal();
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            setFormError(
                'feedback-form-error',
                await getErrorMessage(res, 'Unable to submit feedback.')
            );
            return;
        }
        const data = await res.json();
        document.getElementById('feedback-form').reset();
        successEl.textContent = '';
        successEl.appendChild(
            document.createTextNode(`Thank you! Issue #${data.issue_number} was created. `)
        );
        if (data.issue_url) {
            const link = document.createElement('a');
            link.href = data.issue_url;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = 'View on GitHub';
            successEl.appendChild(link);
        }
        successEl.style.display = 'block';
    } catch (_) {
        setFormError('feedback-form-error', 'Network error while submitting feedback.');
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Submit';
    }
}

// ---- Collaborators Modal ----

let currentBoardIsOwner = false;
let collaboratorsModalBoardId = null;
let pendingCollaboratorUsernames = [];
let currentCollaborators = [];

function updateCollaborateButton() {
    const btn = document.getElementById('collaborate-btn');
    if (!btn) return;
    btn.style.display = (currentBoardId && currentBoardIsOwner) ? 'inline-flex' : 'none';
}

function initCollaboratorsChipInput() {
    const chipBox = document.getElementById('collaborators-chip-box');
    const input = document.getElementById('collaborators-username-input');
    if (!chipBox || !input) return;

    chipBox.addEventListener('click', () => input.focus());

    input.addEventListener('keydown', (e) => {
        if (e.key === ',' || (e.key === 'Enter' && input.value.trim() !== '')) {
            e.preventDefault();
            commitCollaboratorInput(input.value);
            input.value = '';
        } else if (e.key === 'Backspace' && input.value === '' && pendingCollaboratorUsernames.length > 0) {
            pendingCollaboratorUsernames.pop();
            renderCollaboratorChips();
        }
    });

    input.addEventListener('paste', (e) => {
        const text = (e.clipboardData || window.clipboardData).getData('text');
        if (text && (text.includes(',') || /\s/.test(text.trim()))) {
            e.preventDefault();
            commitCollaboratorInput(text);
            input.value = '';
        }
    });
}

function commitCollaboratorInput(rawText) {
    const parts = (rawText || '').split(/[\s,]+/);
    let changed = false;
    for (const part of parts) {
        const clean = part.trim().toLowerCase();
        if (clean && !pendingCollaboratorUsernames.includes(clean)) {
            pendingCollaboratorUsernames.push(clean);
            changed = true;
        }
    }
    if (changed) {
        renderCollaboratorChips();
    }
}

function renderCollaboratorChips() {
    const container = document.getElementById('collaborators-chips');
    if (!container) return;
    container.innerHTML = '';
    pendingCollaboratorUsernames.forEach((username) => {
        const chip = document.createElement('span');
        chip.className = 'collaborator-chip';
        chip.appendChild(document.createTextNode(username));

        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'collaborator-chip-remove';
        removeBtn.title = `Remove ${username}`;
        removeBtn.setAttribute('aria-label', `Remove ${username}`);
        removeBtn.textContent = '\u00d7';
        removeBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            pendingCollaboratorUsernames = pendingCollaboratorUsernames.filter(u => u !== username);
            renderCollaboratorChips();
        });

        chip.appendChild(removeBtn);
        container.appendChild(chip);
    });
}

async function openCollaboratorsModal(boardId) {
    const targetBoardId = (typeof boardId === 'number') ? boardId : currentBoardId;
    if (typeof boardId !== 'number' && !currentBoardIsOwner) return;
    if (!targetBoardId) return;
    collaboratorsModalBoardId = targetBoardId;
    pendingCollaboratorUsernames = [];
    renderCollaboratorChips();
    document.getElementById('collaborators-username-input').value = '';
    setFormError('collaborators-form-error', '');
    setCollaboratorsSuccess('');
    document.getElementById('collaborators-list').innerHTML = '<p class="collaborators-empty">Loading...</p>';
    updateRemoveSelectedButton();
    document.getElementById('collaborators-modal-overlay').classList.add('open');
    document.getElementById('collaborators-username-input').focus();
    await loadCollaborators();
}

function closeCollaboratorsModal() {
    collaboratorsModalBoardId = null;
    const overlay = document.getElementById('collaborators-modal-overlay');
    if (overlay) overlay.classList.remove('open');
}

function setCollaboratorsSuccess(message) {
    const el = document.getElementById('collaborators-form-success');
    if (!el) return;
    if (message) {
        el.textContent = message;
        el.style.display = 'block';
    } else {
        el.textContent = '';
        el.style.display = 'none';
    }
}

async function loadCollaborators() {
    if (!collaboratorsModalBoardId) return;
    try {
        const res = await fetch(`/api/boards/${collaboratorsModalBoardId}/collaborators`, {
            headers: authHeaders(),
        });
        if (res.status === 401) {
            closeCollaboratorsModal();
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            setFormError(
                'collaborators-form-error',
                await getErrorMessage(res, 'Unable to load collaborators.')
            );
            currentCollaborators = [];
            renderCollaboratorsList();
            return;
        }
        const data = await res.json();
        currentCollaborators = data.collaborators || [];
        renderCollaboratorsList();
    } catch (_) {
        setFormError('collaborators-form-error', 'Network error while loading collaborators.');
    }
}

function renderCollaboratorsList() {
    const listEl = document.getElementById('collaborators-list');
    if (!listEl) return;
    listEl.innerHTML = '';

    if (!currentCollaborators.length) {
        const empty = document.createElement('p');
        empty.className = 'collaborators-empty';
        empty.textContent = 'No collaborators yet.';
        listEl.appendChild(empty);
        updateRemoveSelectedButton();
        return;
    }

    currentCollaborators.forEach((collab) => {
        const row = document.createElement('div');
        row.className = 'collaborator-row';
        row.dataset.userId = collab.user_id;

        const label = document.createElement('label');
        label.className = 'collaborator-row-label';

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'collaborator-select-cb';
        checkbox.value = String(collab.user_id);
        checkbox.addEventListener('change', updateRemoveSelectedButton);

        const nameSpan = document.createElement('span');
        nameSpan.className = 'collaborator-username';
        nameSpan.textContent = collab.username;

        label.appendChild(checkbox);
        label.appendChild(nameSpan);

        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'collaborator-remove-btn';
        removeBtn.textContent = 'Remove';
        removeBtn.addEventListener('click', () => removeSingleCollaborator(collab.user_id, removeBtn));

        row.appendChild(label);
        row.appendChild(removeBtn);
        listEl.appendChild(row);
    });

    updateRemoveSelectedButton();
}

function updateRemoveSelectedButton() {
    const btn = document.getElementById('collaborators-remove-selected-btn');
    if (!btn) return;
    const checked = document.querySelectorAll('#collaborators-list .collaborator-select-cb:checked');
    if (checked.length > 0) {
        btn.style.display = 'inline-block';
        btn.textContent = `Remove selected (${checked.length})`;
    } else {
        btn.style.display = 'none';
    }
}

async function onSubmitCollaborators(e) {
    e.preventDefault();
    if (!collaboratorsModalBoardId) return;
    setFormError('collaborators-form-error', '');
    setCollaboratorsSuccess('');

    const input = document.getElementById('collaborators-username-input');
    if (input.value.trim() !== '') {
        commitCollaboratorInput(input.value);
        input.value = '';
    }

    if (pendingCollaboratorUsernames.length === 0) {
        setFormError('collaborators-form-error', 'Enter at least one username.');
        return;
    }

    const addBtn = document.getElementById('collaborators-add-btn');
    addBtn.disabled = true;
    addBtn.textContent = 'Adding...';

    try {
        const res = await fetch(`/api/boards/${collaboratorsModalBoardId}/collaborators`, {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ usernames: pendingCollaboratorUsernames }),
        });
        if (res.status === 401) {
            closeCollaboratorsModal();
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            setFormError(
                'collaborators-form-error',
                await getErrorMessage(res, 'Unable to add collaborators.')
            );
            return;
        }
        const data = await res.json();
        currentCollaborators = data.collaborators || [];
        const added = data.added || [];
        pendingCollaboratorUsernames = [];
        renderCollaboratorChips();
        renderCollaboratorsList();
        loadBoards();
        if (added.length > 0) {
            setCollaboratorsSuccess(`Added ${added.join(', ')}.`);
        } else {
            setCollaboratorsSuccess('Already collaborating on this board.');
        }
    } catch (_) {
        setFormError('collaborators-form-error', 'Network error while adding collaborators.');
    } finally {
        addBtn.disabled = false;
        addBtn.textContent = 'Add';
    }
}

async function removeSingleCollaborator(userId, btnEl) {
    if (!collaboratorsModalBoardId) return;
    setFormError('collaborators-form-error', '');
    setCollaboratorsSuccess('');
    if (btnEl) btnEl.disabled = true;

    try {
        const res = await fetch(`/api/boards/${collaboratorsModalBoardId}/collaborators/${userId}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) {
            closeCollaboratorsModal();
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            setFormError(
                'collaborators-form-error',
                await getErrorMessage(res, 'Unable to remove collaborator.')
            );
            if (btnEl) btnEl.disabled = false;
            return;
        }
        const data = await res.json();
        currentCollaborators = data.collaborators || [];
        renderCollaboratorsList();
        loadBoards();
    } catch (_) {
        setFormError('collaborators-form-error', 'Network error while removing collaborator.');
        if (btnEl) btnEl.disabled = false;
    }
}

async function removeSelectedCollaborators() {
    if (!collaboratorsModalBoardId) return;
    const checked = Array.from(
        document.querySelectorAll('#collaborators-list .collaborator-select-cb:checked')
    );
    const userIds = checked.map(cb => Number(cb.value)).filter(n => Number.isInteger(n));
    if (userIds.length === 0) return;

    setFormError('collaborators-form-error', '');
    setCollaboratorsSuccess('');

    const btn = document.getElementById('collaborators-remove-selected-btn');
    if (btn) btn.disabled = true;

    try {
        const res = await fetch(`/api/boards/${collaboratorsModalBoardId}/collaborators`, {
            method: 'DELETE',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ user_ids: userIds }),
        });
        if (res.status === 401) {
            closeCollaboratorsModal();
            handleUnauthorized();
            return;
        }
        if (!res.ok) {
            setFormError(
                'collaborators-form-error',
                await getErrorMessage(res, 'Unable to remove selected collaborators.')
            );
            return;
        }
        const data = await res.json();
        currentCollaborators = data.collaborators || [];
        renderCollaboratorsList();
        loadBoards();
    } catch (_) {
        setFormError('collaborators-form-error', 'Network error while removing collaborators.');
    } finally {
        if (btn) btn.disabled = false;
    }
}

// ---- In-App Notifications ----

let notificationsList = [];
let notificationsUnreadCount = 0;
let notificationsDropdownOpen = false;

function formatRelativeTime(isoString) {
    if (!isoString) return '';
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return '';
    const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (diffSec < 60) return 'just now';
    const diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr}h ago`;
    const diffDay = Math.floor(diffHr / 24);
    if (diffDay < 30) return `${diffDay}d ago`;
    return date.toLocaleDateString();
}

function formatNotificationMessage(n) {
    if (n.type === 'update') {
        const title = n.title || n.board_name || 'Latest news';
        return `New update: ${title}`;
    }
    const actor = n.actor_username ? `@${n.actor_username}` : 'Someone';
    const boardName = n.board_name || 'a board';
    switch (n.type) {
        case 'board_shared':
            return `${actor} shared "${boardName}" with you`;
        case 'access_revoked':
            return `${actor} revoked your access to "${boardName}"`;
        case 'collaborator_left':
            return `${actor} left "${boardName}"`;
        default:
            return `${actor} updated "${boardName}"`;
    }
}

function updateNotificationsBadge() {
    const badge = document.getElementById('notifications-badge');
    if (!badge) return;
    const count = Math.max(0, Number(notificationsUnreadCount) || 0);
    if (count > 0) {
        badge.textContent = count > 99 ? '99+' : String(count);
        badge.style.display = 'inline-flex';
    } else {
        badge.textContent = '0';
        badge.style.display = 'none';
    }
    const markAllBtn = document.getElementById('notifications-mark-all-btn');
    if (markAllBtn) {
        markAllBtn.disabled = count === 0;
    }
}

function renderNotificationsList() {
    const listEl = document.getElementById('notifications-list');
    if (!listEl) return;
    listEl.innerHTML = '';

    if (!notificationsList.length) {
        const empty = document.createElement('div');
        empty.className = 'notifications-empty';
        empty.textContent = 'No notifications yet.';
        listEl.appendChild(empty);
        return;
    }

    notificationsList.forEach((n) => {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'notification-item' + (n.is_read ? '' : ' unread');
        item.setAttribute('role', 'menuitem');
        item.dataset.notificationId = String(n.id);

        const dot = document.createElement('span');
        dot.className = 'notification-unread-dot';
        dot.setAttribute('aria-hidden', 'true');

        const body = document.createElement('span');
        body.className = 'notification-body';

        const msg = document.createElement('span');
        msg.className = 'notification-message';
        msg.textContent = formatNotificationMessage(n);

        const meta = document.createElement('span');
        meta.className = 'notification-time';
        meta.textContent = formatRelativeTime(n.created_at);

        body.appendChild(msg);
        body.appendChild(meta);
        item.appendChild(dot);
        item.appendChild(body);

        item.addEventListener('click', () => onNotificationClick(n));
        listEl.appendChild(item);
    });
}

async function loadNotifications() {
    if (!getToken()) return;
    try {
        const res = await fetch('/api/notifications', { headers: authHeaders() });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) return;
        const data = await res.json();
        notificationsList = Array.isArray(data.notifications) ? data.notifications : [];
        notificationsUnreadCount = Number(data.unread_count) || 0;
        updateNotificationsBadge();
        renderNotificationsList();
    } catch (_) {
        // Ignore transient network errors when refreshing notifications.
    }
}

function clearNotifications() {
    notificationsList = [];
    notificationsUnreadCount = 0;
    closeNotificationsDropdown();
    updateNotificationsBadge();
    const listEl = document.getElementById('notifications-list');
    if (listEl) listEl.innerHTML = '';
}

function toggleNotificationsDropdown(event) {
    if (event) event.stopPropagation();
    const dropdown = document.getElementById('notifications-dropdown');
    const btn = document.getElementById('notifications-btn');
    if (!dropdown || !btn) return;
    notificationsDropdownOpen = !notificationsDropdownOpen;
    dropdown.classList.toggle('open', notificationsDropdownOpen);
    btn.setAttribute('aria-expanded', notificationsDropdownOpen ? 'true' : 'false');
    if (notificationsDropdownOpen) {
        closeBoardActionsOverflow();
        renderNotificationsList();
        loadNotifications();
    }
}

function closeNotificationsDropdown() {
    notificationsDropdownOpen = false;
    const dropdown = document.getElementById('notifications-dropdown');
    const btn = document.getElementById('notifications-btn');
    if (dropdown) dropdown.classList.remove('open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

async function markNotificationRead(notificationId) {
    const target = notificationsList.find((item) => item.id === notificationId);
    if (target && !target.is_read) {
        target.is_read = true;
        notificationsUnreadCount = Math.max(0, notificationsUnreadCount - 1);
        updateNotificationsBadge();
        renderNotificationsList();
    }
    try {
        const res = await fetch(`/api/notifications/${notificationId}/read`, {
            method: 'PATCH',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
    } catch (_) {
        // Keep optimistic state; next loadNotifications() will resync.
    }
}

async function markAllNotificationsRead() {
    if (notificationsUnreadCount === 0) return;
    notificationsList.forEach((item) => { item.is_read = true; });
    notificationsUnreadCount = 0;
    updateNotificationsBadge();
    renderNotificationsList();
    try {
        const res = await fetch('/api/notifications/read-all', {
            method: 'POST',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
    } catch (_) {
        // Next loadNotifications() will resync.
    }
}

async function onNotificationClick(notification) {
    if (notification.type === 'update') {
        const slug = typeof notification.update_slug === 'string'
            ? notification.update_slug.trim()
            : '';
        const url = slug ? `/updates/${encodeURIComponent(slug)}` : '/updates/';
        window.open(url, '_blank', 'noopener,noreferrer');
        closeNotificationsDropdown();
        if (!notification.is_read) {
            await markNotificationRead(notification.id);
        }
        return;
    }
    if (!notification.is_read) {
        await markNotificationRead(notification.id);
    }
    if (notification.type === 'board_shared') {
        closeNotificationsDropdown();
        if (notification.board_id) {
            const loaded = await loadBoard(notification.board_id);
            if (!loaded) {
                alert('This board is no longer accessible.');
            }
        } else {
            alert('This board is no longer accessible.');
        }
    }
}

// ---- Real-time board sync ----

const TOAST_DEFAULT_DURATION_MS = 5000;
const recentEvictionToasts = new Map(); // boardId -> timestamp

function getToastContainer() {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.className = 'toast-container';
        container.setAttribute('aria-live', 'polite');
        container.setAttribute('aria-atomic', 'false');
        document.body.appendChild(container);
    }
    return container;
}

function showToast(message, options) {
    if (!message) return;
    const opts = options || {};
    const durationMs = typeof opts.durationMs === 'number' ? opts.durationMs : TOAST_DEFAULT_DURATION_MS;
    const container = getToastContainer();

    const toast = document.createElement('div');
    toast.className = 'toast' + (opts.type === 'warning' ? ' toast-warning' : '');
    toast.setAttribute('role', 'status');

    const msgEl = document.createElement('span');
    msgEl.className = 'toast-message';
    msgEl.textContent = message;

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'toast-close';
    closeBtn.setAttribute('aria-label', 'Dismiss notification');
    closeBtn.textContent = '\u00d7';

    toast.appendChild(msgEl);
    toast.appendChild(closeBtn);
    container.appendChild(toast);

    let dismissed = false;
    let dismissTimer = null;

    const dismiss = () => {
        if (dismissed) return;
        dismissed = true;
        if (dismissTimer) {
            clearTimeout(dismissTimer);
            dismissTimer = null;
        }
        toast.classList.remove('toast-visible');
        setTimeout(() => {
            if (toast.parentNode) toast.parentNode.removeChild(toast);
        }, 220);
    };

    closeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        dismiss();
    });

    if (typeof opts.onClick === 'function') {
        toast.classList.add('toast-clickable');
        toast.addEventListener('click', () => {
            dismiss();
            opts.onClick();
        });
    }

    requestAnimationFrame(() => {
        toast.classList.add('toast-visible');
    });

    if (durationMs > 0) {
        dismissTimer = setTimeout(dismiss, durationMs);
    }
}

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
    const displayName = boardName || currentBoardName || 'this board';

    if (currentBoardId === targetId) {
        if (window.DetectiveRealtime) {
            window.DetectiveRealtime.leaveBoard(targetId);
        }
        closeEditPanel();
        if (collaboratorsModalBoardId === targetId) {
            closeCollaboratorsModal();
        }
        closeShareModal();
        currentBoardId = null;
        clearBoard();
        document.getElementById('no-board-msg').style.display = '';
        document.getElementById('toolbar').style.display = 'none';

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

let realtimeNoticeTimer = null;

function showRealtimeNotice(message) {
    if (!message) return;
    let toast = document.getElementById('realtime-notice');
    if (!toast) {
        toast = document.createElement('div');
        toast.id = 'realtime-notice';
        toast.setAttribute('role', 'status');
        toast.setAttribute('aria-live', 'polite');
        toast.style.cssText = [
            'position:fixed',
            'bottom:72px',
            'left:50%',
            'transform:translateX(-50%)',
            'background:rgba(42,30,20,0.92)',
            'color:#fffef0',
            'padding:8px 16px',
            'border-radius:6px',
            'font-size:13px',
            'z-index:2500',
            'box-shadow:0 4px 12px rgba(0,0,0,0.35)',
            'pointer-events:none',
            'transition:opacity 0.2s ease',
        ].join(';');
        document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.style.opacity = '1';
    if (realtimeNoticeTimer) clearTimeout(realtimeNoticeTimer);
    realtimeNoticeTimer = setTimeout(() => {
        if (toast) toast.style.opacity = '0';
    }, 3500);
}

function syncEditPanelWithCard(card) {
    if (editingCardId !== card.id) return;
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
            imgWrap.style.display = '';
        } else {
            imgWrap.style.display = 'none';
            img.src = '';
        }
    }

    const pinPos = card.pin_position || 'center';
    document.querySelectorAll('input[name="pin_position"]').forEach(r => {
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
}

function applyRemoteBatchPositions(payload) {
    if (!payload || payload.board_id !== currentBoardId) return;
    let movedAnyCard = false;
    const toReorder = [];

    if (Array.isArray(payload.cards)) {
        payload.cards.forEach(entry => {
            if (!entry || entry.id == null) return;
            const card = cards.find(c => c.id === entry.id);
            if (!card || !card.el || card.el.classList.contains('dragging')) return;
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
            const note = notes.find(n => n.id === entry.id);
            if (!note || !note.el || note.el.classList.contains('dragging')) return;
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

function initRealtimeSync() {
    if (!window.DetectiveRealtime) return;
    window.DetectiveRealtime.setHandlers({
        'card:created': (payload) => {
            if (!payload || payload.board_id !== currentBoardId || !payload.card) return;
            if (cards.some(c => c.id === payload.card.id)) return;
            addCard(payload.card);
        },
        'card:updated': (payload) => {
            if (!payload || payload.board_id !== currentBoardId || !payload.card) return;
            const updated = payload.card;
            const card = cards.find(c => c.id === updated.id);
            if (!card) {
                addCard(updated);
                renderConnections();
                return;
            }
            card.title = updated.title;
            card.description = updated.description;
            card.image_path = updated.image_path;
            card.pos_x = updated.pos_x;
            card.pos_y = updated.pos_y;
            card.pin_position = updated.pin_position;
            card.inactive = updated.inactive;
            card.color = updated.color || null;
            if (typeof updated.z_index === 'number') {
                card.z_index = updated.z_index;
            }
            if (!card.el.classList.contains('dragging')) {
                card.el.style.left = card.pos_x + 'px';
                card.el.style.top = card.pos_y + 'px';
                if (typeof updated.z_index === 'number') {
                    insertCanvasItemInOrder(card.el, card, 'card');
                }
            }
            updateCardElement(card);
            renderConnections();
            syncEditPanelWithCard(card);
        },
        'card:deleted': (payload) => {
            if (!payload || payload.board_id !== currentBoardId) return;
            const id = payload.card_id;
            const card = cards.find(c => c.id === id);
            if (card && card.el) card.el.remove();
            cards = cards.filter(c => c.id !== id);
            connections = connections.filter(c => c.card_id_1 !== id && c.card_id_2 !== id);
            selectedCardIds.delete(id);
            renderConnections();
            updateToolbar();
            refreshExportButton();
            if (editingCardId === id) {
                closeEditPanel();
                showRealtimeNotice('The card you were editing was deleted.');
            }
        },
        'note:created': (payload) => {
            if (!payload || payload.board_id !== currentBoardId || !payload.note) return;
            if (notes.some(n => n.id === payload.note.id)) return;
            addNote(payload.note);
        },
        'note:updated': (payload) => {
            if (!payload || payload.board_id !== currentBoardId || !payload.note) return;
            const updated = payload.note;
            const note = notes.find(n => n.id === updated.id);
            if (!note) {
                addNote(updated);
                return;
            }
            note.content = updated.content;
            note.pos_x = updated.pos_x;
            note.pos_y = updated.pos_y;
            if (typeof updated.z_index === 'number') {
                note.z_index = updated.z_index;
            }
            if (!note.el.classList.contains('dragging')) {
                note.el.style.left = note.pos_x + 'px';
                note.el.style.top = note.pos_y + 'px';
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
            if (!payload || payload.board_id !== currentBoardId) return;
            const id = payload.note_id;
            const note = notes.find(n => n.id === id);
            if (note && note.el) note.el.remove();
            notes = notes.filter(n => n.id !== id);
            selectedNoteIds.delete(id);
            updateToolbar();
            refreshExportButton();
        },
        'connection:created': (payload) => {
            if (!payload || payload.board_id !== currentBoardId || !payload.connection) return;
            const conn = payload.connection;
            if (connections.some(c => c.id === conn.id) || areConnected(conn.card_id_1, conn.card_id_2)) {
                return;
            }
            connections.push(conn);
            renderConnections();
            updateToolbar();
        },
        'connection:deleted': (payload) => {
            if (!payload || payload.board_id !== currentBoardId) return;
            const connId = payload.connection_id;
            const id1 = payload.card_id_1;
            const id2 = payload.card_id_2;
            connections = connections.filter(c => {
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
            if (payload.board_id === currentBoardId) {
                currentBoardName = payload.name;
            }
            const item = document.querySelector(`.board-item[data-board-id="${payload.board_id}"] .board-item-name`);
            if (item) {
                item.textContent = payload.name;
            }
        },
        'card:drag': (payload) => {
            if (!payload || payload.board_id !== currentBoardId) return;
            const card = cards.find(c => c.id === payload.card_id);
            if (!card || !card.el || card.el.classList.contains('dragging')) return;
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
            if (!payload || payload.board_id !== currentBoardId) return;
            const note = notes.find(n => n.id === payload.note_id);
            if (!note || !note.el || note.el.classList.contains('dragging')) return;
            note.pos_x = payload.pos_x;
            note.pos_y = payload.pos_y;
            note.el.style.left = note.pos_x + 'px';
            note.el.style.top = note.pos_y + 'px';
            if (typeof payload.z_index === 'number') {
                note.z_index = payload.z_index;
                insertCanvasItemInOrder(note.el, note, 'note');
            }
        },
        'items:drag': (payload) => {
            applyRemoteBatchPositions(payload);
        },
        'items:positions': (payload) => {
            applyRemoteBatchPositions(payload);
        },
        'presence:update': (payload) => {
            if (!payload || payload.board_id !== currentBoardId) return;
            renderPresenceBar(Array.isArray(payload.users) ? payload.users : []);
        },
        'cursor:move': (payload) => {
            renderRemoteCursor(payload);
        },
        'cursor:remove': (payload) => {
            if (!payload || payload.board_id !== currentBoardId || payload.user_id == null) return;
            removeRemoteCursor(payload.user_id);
        },
        'notification:new': (payload) => {
            if (!payload || !payload.notification) return;
            const notif = payload.notification;
            if (typeof payload.unread_count === 'number') {
                notificationsUnreadCount = payload.unread_count;
            } else if (!notif.is_read) {
                notificationsUnreadCount += 1;
            }
            const existingIdx = notificationsList.findIndex(item => item.id === notif.id);
            if (existingIdx !== -1) {
                notificationsList[existingIdx] = notif;
            } else {
                notificationsList.unshift(notif);
            }
            updateNotificationsBadge();
            renderNotificationsList();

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
            if (payload && payload.board_id != null && collaboratorsModalBoardId === payload.board_id) {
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
    if (!currentUser || !entry) return false;
    if (currentUser.id != null && entry.user_id != null) {
        return Number(entry.user_id) === Number(currentUser.id);
    }
    if (currentUser.username && entry.username) {
        return entry.username === currentUser.username;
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
    layer.style.setProperty('--canvas-zoom', String(zoom));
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
    path.setAttribute('fill', color || '#2563eb');
    path.setAttribute('stroke', '#ffffff');
    path.setAttribute('stroke-width', '1.5');
    path.setAttribute('stroke-linejoin', 'round');
    svg.appendChild(path);

    const label = document.createElement('span');
    label.className = 'remote-cursor-label';
    label.style.backgroundColor = color || '#2563eb';
    label.textContent = username || 'Collaborator';

    inner.appendChild(svg);
    inner.appendChild(label);
    cursorEl.appendChild(inner);
    return cursorEl;
}

function renderRemoteCursor(payload) {
    if (!payload || payload.board_id !== currentBoardId) return;
    if (payload.user_id == null || isCurrentUserEntry(payload)) return;
    const x = Number(payload.x);
    const y = Number(payload.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;

    const layer = getCursorsLayer();
    if (!layer) return;

    const userId = Number(payload.user_id);
    const color = typeof payload.color === 'string' && payload.color ? payload.color : '#2563eb';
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

function clearRemoteCursors() {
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
        bar.style.display = 'none';
        return;
    }

    others.forEach((u) => {
        const pill = document.createElement('span');
        pill.className = 'presence-avatar';
        pill.style.backgroundColor = u.color || '#2563eb';
        pill.title = u.username ? `${u.username} (online)` : 'Online collaborator';
        pill.setAttribute('aria-label', pill.title);
        pill.dataset.userId = String(u.user_id);
        pill.textContent = getPresenceInitials(u.username);
        bar.appendChild(pill);
    });
    bar.style.display = 'flex';
}

function clearPresenceBar() {
    const bar = document.getElementById('presence-bar');
    if (!bar) return;
    bar.innerHTML = '';
    bar.style.display = 'none';
}

// ---- Utilities ----

function escHtml(str) {
    const div = document.createElement('div');
    div.appendChild(document.createTextNode(str || ''));
    return div.innerHTML;
}
