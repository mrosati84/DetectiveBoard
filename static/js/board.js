// Board lifecycle, left menu / board CRUD, UI action wiring, and DOMContentLoaded bootstrap.

import { state, authHeaders, escHtml, getErrorMessage, updateEmptyBoardState } from './board/state.js';
export { updateEmptyBoardState };
import { showConfirm, isConfirmOpen } from './board/confirm.js';
import { showToast } from './board/toast.js';
import { iconMarkup } from './board/icons.js';
import {
    viewport,
    syncHeaderMetrics,
    updateTransform,
    fitToContent,
    initViewportInteractions,
} from './viewport.js';
import { realtime } from './realtime.js';
import { getItemZIndex, compareStackEntries } from './board/stacking.js';
import {
    clearYarnSpotlight,
    connectCards,
    disconnectCards,
    renderConnections,
} from './board/yarn.js';
import {
    addCard,
    initUploadDropzones,
    clearUploadInput,
    onCreateCard,
    openModal,
    closeModal,
    closeEditPanel,
    onSaveEditCard,
} from './board/cards.js';
import {
    initImageIntake,
    closeImageImportModal,
} from './board/image-intake.js';
import {
    addNote,
    openNoteModal,
    closeNoteModal,
    onCreateNote,
} from './board/notes.js';
import {
    initSymbolPicker,
    toggleSymbolPopover,
    closeSymbolPopover,
    isSymbolPopoverOpen,
    selectActiveSymbolColor,
    recolorSelectedSymbols,
    addSymbol,
} from './board/symbols.js';
import {
    deselectAll,
    updateToolbar,
    editSelectedCard,
    deleteSelected,
    deleteEditingCard,
} from './board/selection.js';
import { copySelectedItems } from './board/clipboard.js';
import {
    initMarqueeSelection,
    cancelMarqueeSelection,
    consumeMarqueeClickSuppression,
} from './board/marquee.js';
import {
    checkAuth,
    handleLogin,
    handleRegister,
    logout,
    openLoginModal,
    closeLoginModal,
    openRegisterModal,
    closeRegisterModal,
    handleUnauthorized,
    updateHeaderBoardActions,
    toggleBoardActionsOverflow,
    closeBoardActionsOverflow,
    isBoardActionsOverflowOpen,
    updateShareButton,
    updateShareBanner,
    copyShareBannerUrl,
    onShareToggle,
    closeShareModal,
    copyShareUrl,
    openHelpModal,
    closeHelpModal,
    openFeedbackModal,
    closeFeedbackModal,
    onSubmitFeedback,
    updateCollaborateButton,
    initCollaboratorsChipInput,
    openCollaboratorsModal,
    closeCollaboratorsModal,
    onSubmitCollaborators,
    removeSelectedCollaborators,
} from './board/modals.js';
import {
    isNotificationsDropdownOpen,
    toggleNotificationsDropdown,
    closeNotificationsDropdown,
    markAllNotificationsRead,
} from './board/notifications.js';
import {
    initRealtimeSync,
    clearRemoteCursors,
    clearPresenceBar,
} from './board/realtime-sync.js';
import { initExport, openExportModal, closeExportModal } from './export.js';

// ---- Action delegation ----

const BOARD_ACTIONS = {
    'toggle-board-actions-overflow': (e) => toggleBoardActionsOverflow(e),
    'share-toggle': () => { onShareToggle(); closeBoardActionsOverflow(); },
    'open-collaborators-modal': () => { openCollaboratorsModal(); closeBoardActionsOverflow(); },
    'open-export-modal': () => { openExportModal(); closeBoardActionsOverflow(); },
    'open-help-modal': () => { openHelpModal(); closeBoardActionsOverflow(); },
    'close-board-actions-overflow': () => closeBoardActionsOverflow(),
    'open-feedback-modal-overflow': () => { openFeedbackModal(); closeBoardActionsOverflow(); },
    'open-register-modal': () => openRegisterModal(),
    'open-login-modal': () => openLoginModal(),
    'close-login-modal': () => closeLoginModal(),
    'close-register-modal': () => closeRegisterModal(),
    'switch-to-register': (e) => { e.preventDefault(); closeLoginModal(); openRegisterModal(); },
    'switch-to-login': (e) => { e.preventDefault(); closeRegisterModal(); openLoginModal(); },
    'toggle-notifications': (e) => toggleNotificationsDropdown(e),
    'mark-all-notifications-read': () => markAllNotificationsRead(),
    'open-feedback-modal': () => openFeedbackModal(),
    'logout': () => logout(),
    'copy-share-banner-url': () => copyShareBannerUrl(),
    'fit-to-content': () => fitToContent({ animate: true }),
    'toggle-menu': () => toggleMenu(),
    'edit-selected-card': () => editSelectedCard(),
    'connect-cards': () => connectCards(),
    'disconnect-cards': () => disconnectCards(),
    'delete-selected': () => deleteSelected(),
    'deselect-all': () => deselectAll(),
    'open-card-modal': () => { closeSymbolPopover(); openModal(); },
    'open-note-modal': () => { closeSymbolPopover(); openNoteModal(); },
    'toggle-symbol-popover': (e) => { e.stopPropagation(); toggleSymbolPopover(); },
    'select-symbol-color': (e) => {
        const btn = e.target.closest('[data-color]');
        if (btn) selectActiveSymbolColor(btn.dataset.color);
    },
    'recolor-selected-symbols': (e) => {
        const btn = e.target.closest('[data-color]');
        if (btn) recolorSelectedSymbols(btn.dataset.color);
    },
    'close-edit-panel': () => closeEditPanel(),
    'delete-editing-card': () => deleteEditingCard(),
    'clear-upload': (e) => {
        const trigger = e.target.closest('[data-target]');
        if (trigger) clearUploadInput(trigger.dataset.target);
    },
    'close-card-modal': () => closeModal(),
    'close-image-import-modal': () => closeImageImportModal(),
    'close-note-modal': () => closeNoteModal(),
    'close-share-modal': () => closeShareModal(),
    'copy-share-url': () => copyShareUrl(),
    'close-collaborators-modal': () => closeCollaboratorsModal(),
    'remove-selected-collaborators': () => removeSelectedCollaborators(),
    'close-help-modal': () => closeHelpModal(),
    'close-export-modal': () => closeExportModal(),
    'close-feedback-modal': () => closeFeedbackModal(),
};

// ---- Init ----

document.addEventListener('DOMContentLoaded', () => {
    initRealtimeSync();
    initExport();
    initSymbolPicker();
    initUploadDropzones();
    initImageIntake();
    initMarqueeSelection();
    checkAuth();

    document.addEventListener('click', (e) => {
        const trigger = e.target.closest('[data-action]');
        if (trigger) {
            const handler = BOARD_ACTIONS[trigger.dataset.action];
            if (handler) handler(e);
        }
    });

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
        if (consumeMarqueeClickSuppression()) return;
        const board = document.getElementById('board');
        const canvas = document.getElementById('canvas');
        const svg = document.getElementById('connections-svg');
        if (e.target === board || e.target === canvas || e.target === svg || e.target.classList.contains('yarn-hit')) {
            deselectAll();
        }
    });

    document.getElementById('board').addEventListener('dblclick', (e) => {
        if (!state.currentBoardId) return;
        const board = document.getElementById('board');
        const canvas = document.getElementById('canvas');
        const svg = document.getElementById('connections-svg');
        if (e.target !== board && e.target !== canvas && e.target !== svg && !e.target.classList.contains('yarn-hit')) return;
        const rect = board.getBoundingClientRect();
        const worldX = (e.clientX - rect.left - viewport.panX) / viewport.zoom;
        const worldY = (e.clientY - rect.top - viewport.panY) / viewport.zoom;
        if (e.shiftKey) {
            state.pendingNoteCreatePos = {
                x: worldX - 80,
                y: worldY - 65,
            };
            openNoteModal();
        } else {
            state.pendingCreatePos = {
                x: worldX - 105,
                y: worldY - 16,
            };
            openModal();
        }
    });

    document.getElementById('board').addEventListener('pointermove', (e) => {
        if (!state.currentBoardId) return;
        const board = document.getElementById('board');
        const rect = board.getBoundingClientRect();
        const x = (e.clientX - rect.left - viewport.panX) / viewport.zoom;
        const y = (e.clientY - rect.top - viewport.panY) / viewport.zoom;
        realtime.emitCursorMove(state.currentBoardId, x, y);
    });

    // Viewport pan / wheel zoom / mobile touch pan & pinch-zoom (viewport.js)
    initViewportInteractions({
        allowSingleFingerOnItems: false,
        onPanStateChange: (panning) => { state.isPanning = panning; },
        onInteractionStart: clearYarnSpotlight,
    });

    const isEditableTarget = (el) => {
        if (!(el instanceof Element)) return false;
        return Boolean(el.closest('input, textarea, select, [contenteditable]')) || el.isContentEditable;
    };

    document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'c') {
            const hasOpenModal = Boolean(
                isConfirmOpen() ||
                document.querySelector('.modal-overlay.open') ||
                document.getElementById('edit-panel')?.classList.contains('open')
            );
            const hasTextSelection = Boolean(window.getSelection && window.getSelection().toString().length > 0);
            const hasBoardSelection = (
                state.selectedCardIds.size + state.selectedNoteIds.size + state.selectedSymbolIds.size
            ) > 0;
            if (
                state.currentUser &&
                state.currentBoardId &&
                !hasOpenModal &&
                !hasTextSelection &&
                hasBoardSelection &&
                !isEditableTarget(e.target) &&
                !isEditableTarget(document.activeElement)
            ) {
                e.preventDefault();
                copySelectedItems();
            }
            return;
        }
        if (e.key === 'Delete' || e.key === 'Del' || e.key === 'Backspace') {
            if (isConfirmOpen() || isEditableTarget(e.target) || isEditableTarget(document.activeElement)) {
                return;
            }
            if (
                (e.key === 'Delete' || e.key === 'Del') &&
                (state.selectedCardIds.size > 0 || state.selectedNoteIds.size > 0 || state.selectedSymbolIds.size > 0)
            ) {
                deleteSelected();
            }
        }
        if (e.key === 'Escape') {
            if (cancelMarqueeSelection()) return;
            closeMenu();
            closeModal();
            closeImageImportModal();
            closeNoteModal();
            closeSymbolPopover();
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
        if (isNotificationsDropdownOpen()) {
            const wrapper = document.getElementById('notifications-wrapper');
            if (wrapper && !wrapper.contains(e.target)) {
                closeNotificationsDropdown();
            }
        }
        if (isBoardActionsOverflowOpen()) {
            const actionsWrap = document.getElementById('header-board-actions');
            if (actionsWrap && !actionsWrap.contains(e.target)) {
                closeBoardActionsOverflow();
            }
        }
        if (isSymbolPopoverOpen()) {
            const popover = document.getElementById('symbol-picker-popover');
            const triggerBtn = document.getElementById('add-symbol-btn');
            if (
                popover &&
                !popover.contains(e.target) &&
                (!triggerBtn || !triggerBtn.contains(e.target))
            ) {
                closeSymbolPopover();
            }
        }
    });
});

// ---- Menu ----

export function toggleMenu() {
    document.getElementById('menu').classList.toggle('open');
}

export function closeMenu() {
    document.getElementById('menu').classList.remove('open');
}

export async function loadBoards() {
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
            item.className = 'board-item' + (b.id === state.currentBoardId ? ' active' : '');
            item.dataset.boardId = b.id;
            item.tabIndex = 0;
            const collabCount = Number(b.collaborators_count || 0);
            const collabBadgeHtml = collabCount > 0
                ? `<button type="button" class="board-collab-badge" title="Shared with ${collabCount} collaborator${collabCount === 1 ? '' : 's'} — click to manage">${iconMarkup('users', 13)} ${collabCount}</button>`
                : '';
            item.innerHTML = `
                <span class="board-item-name">${escHtml(b.name)}</span>
                ${collabBadgeHtml}
                <button type="button" class="board-rename-btn" title="Rename board" aria-label="Rename board">${iconMarkup('pen', 14)}</button>
                <button type="button" class="board-delete-btn" title="Delete board" aria-label="Delete board">&times;</button>
            `;
            item.querySelector('.board-item-name').addEventListener('click', () => {
                document.getElementById('menu').classList.remove('open');
                loadBoard(b.id);
            });
            item.addEventListener('keydown', (e) => {
                if (e.target === item && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    document.getElementById('menu').classList.remove('open');
                    loadBoard(b.id);
                }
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
            item.className = 'board-item board-item-shared' + (b.id === state.currentBoardId ? ' active' : '');
            item.dataset.boardId = b.id;
            item.tabIndex = 0;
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
            item.addEventListener('keydown', (e) => {
                if (e.target === item && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    document.getElementById('menu').classList.remove('open');
                    loadBoard(b.id);
                }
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

let isCreatingBoard = false;

async function onCreateBoard(e) {
    e.preventDefault();
    if (isCreatingBoard) return;
    const input = document.getElementById('new-board-name');
    const name = input.value.trim();
    if (!name) return;

    const btn = document.getElementById('create-board-btn');
    const originalLabel = btn ? btn.textContent : '+';
    isCreatingBoard = true;
    input.disabled = true;
    if (btn) {
        btn.disabled = true;
        btn.setAttribute('aria-busy', 'true');
        btn.setAttribute('aria-label', 'Creating board…');
        btn.textContent = '…';
    }

    try {
        const res = await fetch('/api/boards', {
            method: 'POST',
            headers: authHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ name }),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to create board.'), { type: 'error' });
            return;
        }
        const board = await res.json();
        input.value = '';
        await loadBoards();
        loadBoard(board.id);
    } catch (_) {
        showToast('Network error while creating board.', { type: 'error' });
    } finally {
        isCreatingBoard = false;
        input.disabled = false;
        if (btn) {
            btn.disabled = false;
            btn.removeAttribute('aria-busy');
            btn.removeAttribute('aria-label');
            btn.textContent = originalLabel;
        }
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
    if (collabBadge) collabBadge.hidden = true;
    renameBtn.hidden = true;
    deleteBtn.hidden = true;
    input.focus();
    input.select();

    let done = false;

    const commit = async () => {
        if (done) return;
        done = true;
        const newName = input.value.trim();
        if (newName && newName !== b.name) {
            try {
                const res = await fetch(`/api/boards/${b.id}`, {
                    method: 'PATCH',
                    headers: authHeaders({ 'Content-Type': 'application/json' }),
                    body: JSON.stringify({ name: newName }),
                });
                if (res.status === 401) { handleUnauthorized(); return; }
                if (!res.ok) {
                    showToast(await getErrorMessage(res, 'Failed to rename board.'), { type: 'error' });
                } else if (b.id === state.currentBoardId) {
                    state.currentBoardName = newName;
                }
            } catch (_) {
                showToast('Network error while renaming board.', { type: 'error' });
            }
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
    const confirmed = await showConfirm({
        title: 'Delete Board',
        message: `Delete board "${boardName}"?\nAll cards and connections will be lost.`,
        confirmLabel: 'Delete',
        cancelLabel: 'Cancel',
        danger: true,
    });
    if (!confirmed) return;
    try {
        const res = await fetch(`/api/boards/${boardId}`, {
            method: 'DELETE',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to delete board.'), { type: 'error' });
            return;
        }
        if (state.currentBoardId === boardId) {
            realtime.leaveBoard(boardId);
            state.currentBoardId = null;
            clearBoard();
            document.getElementById('no-board-msg').hidden = false;
            document.getElementById('toolbar').hidden = true;
        }
        loadBoards();
    } catch (_) {
        showToast('Network error while deleting board.', { type: 'error' });
    }
}

async function leaveBoard(boardId, boardName) {
    const confirmed = await showConfirm({
        title: 'Leave Shared Board',
        message: `Leave shared board "${boardName}"?\nYou will lose access until the owner invites you again.`,
        confirmLabel: 'Leave',
        cancelLabel: 'Cancel',
        danger: true,
    });
    if (!confirmed) return;
    try {
        const res = await fetch(`/api/boards/${boardId}/leave`, {
            method: 'POST',
            headers: authHeaders(),
        });
        if (res.status === 401) { handleUnauthorized(); return; }
        if (!res.ok) {
            showToast(await getErrorMessage(res, 'Failed to leave board.'), { type: 'error' });
            return;
        }
        const remaining = await loadBoards();
        if (state.currentBoardId === boardId) {
            if (remaining && remaining.length > 0) {
                await loadBoard(remaining[0].id);
            } else {
                realtime.leaveBoard(boardId);
                state.currentBoardId = null;
                clearBoard();
                document.getElementById('no-board-msg').hidden = false;
                document.getElementById('toolbar').hidden = true;
            }
        }
    } catch (_) {
        showToast('Network error while leaving board.', { type: 'error' });
    }
}

// ---- Board loading ----

export async function loadBoard(boardId) {
    const res = await fetch(`/api/boards/${boardId}`, { headers: authHeaders() });
    if (res.status === 401) { handleUnauthorized(); return false; }
    if (!res.ok) return false;
    const data = await res.json();

    state.currentBoardId = boardId;
    clearBoard();
    state.currentBoardName = data.board.name || '';
    state.currentBoardIsOwner = data.board.is_owner !== false;
    state.currentBoardShareToken = state.currentBoardIsOwner ? (data.board.share_token || null) : null;

    state.connections = data.connections;
    const stackedItems = [
        ...(data.cards || []).map(card => ({ kind: 'card', item: card })),
        ...(data.notes || []).map(note => ({ kind: 'note', item: note })),
        ...(data.symbols || []).map(symbol => ({ kind: 'symbol', item: symbol })),
    ];
    stackedItems.sort((a, b) => compareStackEntries(
        getItemZIndex(a.item), a.kind, a.item.id,
        getItemZIndex(b.item), b.kind, b.item.id,
    ));
    stackedItems.forEach(entry => {
        if (entry.kind === 'card') {
            addCard(entry.item);
        } else if (entry.kind === 'note') {
            addNote(entry.item);
        } else {
            addSymbol(entry.item);
        }
    });
    renderConnections();

    document.getElementById('no-board-msg').hidden = true;
    document.getElementById('toolbar').hidden = false;
    updateEmptyBoardState();
    updateHeaderBoardActions();
    updateShareButton();
    updateCollaborateButton();
    syncHeaderMetrics();
    fitToContent({ animate: false });

    realtime.joinBoard(boardId);

    loadBoards();
    return true;
}

export function clearBoard() {
    cancelMarqueeSelection({ restoreSelection: false });
    clearYarnSpotlight();
    clearRemoteCursors();
    clearPresenceBar();
    closeSymbolPopover();
    closeImageImportModal();
    document.querySelectorAll('.card').forEach(el => el.remove());
    document.querySelectorAll('.note').forEach(el => el.remove());
    document.querySelectorAll('.symbol').forEach(el => el.remove());
    document.getElementById('connections-svg').innerHTML = '';
    state.selectedCardIds.clear();
    state.selectedNoteIds.clear();
    state.selectedSymbolIds.clear();
    state.cards = [];
    state.notes = [];
    state.symbols = [];
    state.connections = [];
    state.currentBoardShareToken = null;
    state.currentBoardIsOwner = false;
    state.currentBoardName = '';
    updateToolbar();
    closeBoardActionsOverflow();
    const emptyHint = document.getElementById('empty-board-hint');
    if (emptyHint) emptyHint.hidden = true;
    document.getElementById('share-btn').hidden = true;
    document.getElementById('collaborate-btn').hidden = true;
    updateHeaderBoardActions();
    updateShareBanner();
    viewport.panX = 0;
    viewport.panY = 0;
    viewport.zoom = 1;
    updateTransform();
}
