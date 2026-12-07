// Shared board state, constants, and common helpers.
// Loaded first among board modules (plain JS, classic <script> tags).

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
let currentBoardIsOwner = false;
let isPanning = false;
let isDraggingItem = false;

// ---- Utilities ----

function escHtml(str) {
    const div = document.createElement('div');
    div.appendChild(document.createTextNode(str || ''));
    return div.innerHTML;
}
