// Auth flow & modals, header overflow, share, help, feedback, and collaborators modals.

import { state, authHeaders, setFormError, getErrorMessage } from './state.js';
import { syncHeaderMetrics } from '../viewport.js';
import { realtime } from '../realtime.js';
import {
    loadNotifications,
    clearNotifications,
    closeNotificationsDropdown,
} from './notifications.js';
import { clearPresenceBar, clearRemoteCursors } from './realtime-sync.js';
import { closeMenu, loadBoards, clearBoard } from '../board.js';
import { showConfirm } from './confirm.js';
import { showToast } from './toast.js';

export { showConfirm };

// ---- Auth ----

export async function checkAuth() {
    try {
        const res = await fetch('/api/auth/me');
        if (res.ok) {
            state.currentUser = await res.json();
            onLoggedIn();
            return;
        }
    } catch (_) {
        // Treat network failure as logged out.
    }
    onLoggedOut();
}

export function onLoggedIn() {
    document.getElementById('auth-username').textContent = state.currentUser.username;
    document.getElementById('auth-logged-out').style.display = 'none';
    document.getElementById('auth-logged-in').style.display = 'flex';
    document.getElementById('menu-toggle').style.display = '';
    document.getElementById('no-board-text').textContent = 'Open the menu to load or create a board';
    document.getElementById('auth-logo').setAttribute('href', '/board');
    updateHeaderBoardActions();
    realtime.connect();
    loadBoards();
    loadNotifications();
}

export function onLoggedOut() {
    realtime.disconnect();
    state.currentUser = null;
    document.getElementById('auth-logged-out').style.display = 'flex';
    document.getElementById('auth-logged-in').style.display = 'none';
    document.getElementById('menu-toggle').style.display = 'none';
    closeMenu();
    closeBoardActionsOverflow();
    clearNotifications();
    clearPresenceBar();
    clearRemoteCursors();
    state.currentBoardId = null;
    clearBoard();
    updateHeaderBoardActions();
    document.getElementById('no-board-msg').style.display = '';
    document.getElementById('toolbar').style.display = 'none';
    document.getElementById('no-board-text').textContent = 'Log in to use DetectiveBoard';
    document.getElementById('auth-logo').setAttribute('href', '/');
}

export async function handleLogin(e) {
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
        state.currentUser = data.user;
        closeLoginModal();
        onLoggedIn();
    } else {
        errorEl.textContent = data.error || 'Login failed';
    }
}

export async function handleRegister(e) {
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
        state.currentUser = data.user;
        closeRegisterModal();
        onLoggedIn();
    } else {
        errorEl.textContent = data.error || 'Registration failed';
    }
}

export async function logout() {
    realtime.disconnect();
    clearNotifications();
    clearPresenceBar();
    clearRemoteCursors();
    try {
        await fetch('/api/auth/logout', { method: 'POST' });
    } catch (_) {
        // Proceed with redirect even if logout request fails.
    }
    window.location.href = '/';
}

export function openLoginModal() {
    document.getElementById('login-modal-overlay').classList.add('open');
    document.getElementById('login-form').reset();
    document.getElementById('login-error').textContent = '';
    setTimeout(() => document.getElementById('login-username').focus(), 50);
}

export function closeLoginModal() {
    document.getElementById('login-modal-overlay').classList.remove('open');
}

export function openRegisterModal() {
    document.getElementById('register-modal-overlay').classList.add('open');
    document.getElementById('register-form').reset();
    document.getElementById('register-error').textContent = '';
    setTimeout(() => document.getElementById('register-username').focus(), 50);
}

export function closeRegisterModal() {
    document.getElementById('register-modal-overlay').classList.remove('open');
}

// Handle 401 globally: clear session state and show login
export function handleUnauthorized() {
    state.currentUser = null;
    onLoggedOut();
    openLoginModal();
}

// ---- Header Board Actions & Responsive Overflow ----

let boardActionsOverflowOpen = false;

export function isBoardActionsOverflowOpen() {
    return boardActionsOverflowOpen;
}

export function updateHeaderBoardActions() {
    const container = document.getElementById('header-board-actions');
    if (!container) return;
    container.style.display = state.currentUser ? 'flex' : 'none';
    const exportBtn = document.getElementById('export-btn');
    if (exportBtn) {
        exportBtn.style.display = (state.currentUser && state.currentBoardId) ? 'inline-flex' : 'none';
    }
    if (!state.currentUser) {
        closeBoardActionsOverflow();
    }
}

export function toggleBoardActionsOverflow(event) {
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

export function closeBoardActionsOverflow() {
    boardActionsOverflowOpen = false;
    const menu = document.getElementById('board-actions-menu');
    const btn = document.getElementById('board-actions-overflow-btn');
    if (menu) menu.classList.remove('open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

// ---- Share ----

export function updateShareButton() {
    const btn = document.getElementById('share-btn');
    if (!btn) return;
    btn.style.display = (state.currentBoardId && state.currentBoardIsOwner) ? 'inline-flex' : 'none';
    const label = btn.querySelector('.btn-label');
    const isShared = Boolean(state.currentBoardIsOwner && state.currentBoardShareToken);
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

export function updateShareBanner() {
    const banner = document.getElementById('share-url-banner');
    if (state.currentBoardIsOwner && state.currentBoardShareToken) {
        const shareUrl = window.location.origin + '/share/' + state.currentBoardShareToken;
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

export async function copyShareBannerUrl() {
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

export async function onShareToggle() {
    if (!state.currentBoardId || !state.currentBoardIsOwner) return;
    if (state.currentBoardShareToken) {
        const confirmed = await showConfirm({
            title: 'Stop Sharing Board',
            message: 'Stop sharing this board?\nThe share link will stop working.',
            confirmLabel: 'Stop Sharing',
            cancelLabel: 'Cancel',
            danger: true,
        });
        if (!confirmed) return;
        try {
            const res = await fetch(`/api/boards/${state.currentBoardId}/share`, {
                method: 'DELETE',
                headers: authHeaders(),
            });
            if (res.status === 401) { handleUnauthorized(); return; }
            if (!res.ok) {
                showToast(await getErrorMessage(res, 'Failed to revoke share link.'), { type: 'error' });
                return;
            }
            state.currentBoardShareToken = null;
            updateShareButton();
        } catch (_) {
            showToast('Network error while revoking share link.', { type: 'error' });
        }
    } else {
        try {
            const res = await fetch(`/api/boards/${state.currentBoardId}/share`, {
                method: 'POST',
                headers: authHeaders(),
            });
            if (res.status === 401) { handleUnauthorized(); return; }
            if (!res.ok) {
                showToast(await getErrorMessage(res, 'Failed to share board.'), { type: 'error' });
                return;
            }
            const data = await res.json();
            state.currentBoardShareToken = data.share_token;
            updateShareButton();
            openShareModal(window.location.origin + data.share_url);
        } catch (_) {
            showToast('Network error while sharing board.', { type: 'error' });
        }
    }
}

export function openShareModal(shareUrl) {
    document.getElementById('share-url-input').value = shareUrl;
    document.getElementById('share-copy-btn').textContent = 'Copy';
    document.getElementById('share-modal-overlay').classList.add('open');
}

export function closeShareModal() {
    document.getElementById('share-modal-overlay').classList.remove('open');
}

export async function copyShareUrl() {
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

export function openHelpModal() {
    document.getElementById('help-modal-overlay').classList.add('open');
}

export function closeHelpModal() {
    document.getElementById('help-modal-overlay').classList.remove('open');
}

// ---- Feedback Modal ----

export function openFeedbackModal() {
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

export function closeFeedbackModal() {
    document.getElementById('feedback-modal-overlay').classList.remove('open');
}

export async function onSubmitFeedback(e) {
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
    if (submitBtn.disabled) return;
    submitBtn.disabled = true;
    submitBtn.setAttribute('aria-busy', 'true');
    submitBtn.textContent = 'Submitting…';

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
        submitBtn.removeAttribute('aria-busy');
        submitBtn.textContent = 'Submit';
    }
}

// ---- Collaborators Modal ----

let collaboratorsModalBoardId = null;
let pendingCollaboratorUsernames = [];
let currentCollaborators = [];

export function getCollaboratorsModalBoardId() {
    return collaboratorsModalBoardId;
}

export function updateCollaborateButton() {
    const btn = document.getElementById('collaborate-btn');
    if (!btn) return;
    btn.style.display = (state.currentBoardId && state.currentBoardIsOwner) ? 'inline-flex' : 'none';
}

export function initCollaboratorsChipInput() {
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

export async function openCollaboratorsModal(boardId) {
    const targetBoardId = (typeof boardId === 'number') ? boardId : state.currentBoardId;
    if (typeof boardId !== 'number' && !state.currentBoardIsOwner) return;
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

export function closeCollaboratorsModal() {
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

export async function loadCollaborators() {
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

export async function onSubmitCollaborators(e) {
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
    if (addBtn.disabled) return;
    addBtn.disabled = true;
    addBtn.setAttribute('aria-busy', 'true');
    addBtn.textContent = 'Adding…';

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
        addBtn.removeAttribute('aria-busy');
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

export async function removeSelectedCollaborators() {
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
