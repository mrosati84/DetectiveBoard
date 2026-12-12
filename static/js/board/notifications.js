// In-app notifications dropdown, badge, rendering, and navigation.

import { state, authHeaders } from './state.js';
import { handleUnauthorized, closeBoardActionsOverflow } from './modals.js';
import { loadBoard } from '../board.js';
import { showToast } from './toast.js';

export { showToast };

let notificationsList = [];
let notificationsUnreadCount = 0;
let notificationsDropdownOpen = false;

export function isNotificationsDropdownOpen() {
    return notificationsDropdownOpen;
}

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

export function formatNotificationMessage(n) {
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

export function updateNotificationsBadge() {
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

export function renderNotificationsList() {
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

export function pushIncomingNotification(notif, unreadCount) {
    if (typeof unreadCount === 'number') {
        notificationsUnreadCount = unreadCount;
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
}

export async function loadNotifications() {
    if (!state.currentUser) return;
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

export function clearNotifications() {
    notificationsList = [];
    notificationsUnreadCount = 0;
    closeNotificationsDropdown();
    updateNotificationsBadge();
    const listEl = document.getElementById('notifications-list');
    if (listEl) listEl.innerHTML = '';
}

export function toggleNotificationsDropdown(event) {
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

export function closeNotificationsDropdown() {
    notificationsDropdownOpen = false;
    const dropdown = document.getElementById('notifications-dropdown');
    const btn = document.getElementById('notifications-btn');
    if (dropdown) dropdown.classList.remove('open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

export async function markNotificationRead(notificationId) {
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

export async function markAllNotificationsRead() {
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

export async function onNotificationClick(notification) {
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
                showToast('This board is no longer accessible.', { type: 'warning' });
            }
        } else {
            showToast('This board is no longer accessible.', { type: 'warning' });
        }
    }
}
