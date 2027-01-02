// Clipboard image paste, board drag & drop, client-side optimization, and import choice modal.

import {
    state,
    MAX_IMAGE_BYTES,
    authHeaders,
    getErrorMessage,
    setFormError,
} from './state.js';
import { viewport, computeNewItemPosition, updateFitButtonState } from '../viewport.js';
import { addCard, updateCardElement, openModalWithImage, setUploadDropzoneFile } from './cards.js';
import { CARD_BOUNDS } from './resize.js';
import { renderConnections } from './yarn.js';
import { handleUnauthorized } from './modals.js';
import { syncEditPanelWithCard } from './realtime-sync.js';
import { showToast } from './toast.js';
import { isConfirmOpen } from './confirm.js';
import { hasClipboardItems, pasteFromClipboard } from './clipboard.js';

export const MAX_MULTI_DROP_FILES = 10;

const PHOTO_FRAME_X = 16;
const PHOTO_FRAME_Y = 20;
const PHOTO_TARGET_MIN_INNER = 180;
const PHOTO_TARGET_MAX_INNER = 324;
const PHOTO_DEFAULT_WIDTH = 260;
const OPTIMIZE_MAX_SIDE = 1920;
const OPTIMIZE_MIN_LONG_SIDE = 640;
const IMAGE_EXTENSIONS = new Set(['jpg', 'jpeg', 'png', 'webp', 'bmp', 'gif']);
const GRID_COLUMNS = 3;
const GRID_GAP = 24;

const MMB_PASTE_SUPPRESS_MS = 250;

let activeImport = null;
let dragDepth = 0;
let currentDropTargetEl = null;
let isMiddleMouseDown = false;
let lastMiddleMouseTs = -Infinity;
let lastPasteShortcutTs = -Infinity;
const lastBoardPointer = { x: 0, y: 0, inside: false };

function isMiddleClickPaste() {
    const now = performance.now();
    if (lastPasteShortcutTs >= lastMiddleMouseTs && now - lastPasteShortcutTs < 500) {
        return false;
    }
    return (
        state.isPanning ||
        isMiddleMouseDown ||
        now - lastMiddleMouseTs < MMB_PASTE_SUPPRESS_MS
    );
}

function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}

function formatFileSize(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function getFileExtension(name) {
    if (!name || typeof name !== 'string') return '';
    const idx = name.lastIndexOf('.');
    if (idx === -1 || idx === name.length - 1) return '';
    return name.slice(idx + 1).toLowerCase();
}

function getBaseName(name, fallback = 'image') {
    if (!name || typeof name !== 'string') return fallback;
    const idx = name.lastIndexOf('.');
    const base = (idx > 0 ? name.slice(0, idx) : name).trim();
    return base || fallback;
}

function isImageFile(file) {
    if (!file) return false;
    if (file.type && file.type.startsWith('image/')) return true;
    const ext = getFileExtension(file.name);
    return IMAGE_EXTENSIONS.has(ext);
}

function isEditableTarget(el) {
    if (!(el instanceof Element)) return false;
    return Boolean(el.closest('input, textarea, select, [contenteditable]')) || el.isContentEditable;
}

function truncateLabel(text, maxLen = 24) {
    const clean = (text || '').trim();
    if (clean.length <= maxLen) return clean;
    return `${clean.slice(0, maxLen - 1)}…`;
}

function isAnyModalOpen() {
    if (document.querySelector('.modal-overlay.open')) return true;
    const editPanel = document.getElementById('edit-panel');
    return Boolean(editPanel && editPanel.classList.contains('open'));
}

function hasDraggedFiles(e) {
    const dt = e.dataTransfer;
    if (!dt || !dt.types) return false;
    return Array.from(dt.types).includes('Files');
}

function clientToWorld(clientX, clientY) {
    const board = document.getElementById('board');
    if (!board) return { x: 200, y: 150 };
    const rect = board.getBoundingClientRect();
    return {
        x: Math.round((clientX - rect.left - viewport.panX) / viewport.zoom),
        y: Math.round((clientY - rect.top - viewport.panY) / viewport.zoom),
    };
}

export function computePhotoCardSize(naturalWidth, naturalHeight) {
    const nw = Number(naturalWidth);
    const nh = Number(naturalHeight);
    if (!Number.isFinite(nw) || !Number.isFinite(nh) || nw <= 0 || nh <= 0) {
        return { width: PHOTO_DEFAULT_WIDTH, height: null };
    }

    const longSide = Math.max(nw, nh);
    const targetMaxSide = Math.min(PHOTO_TARGET_MAX_INNER, Math.max(PHOTO_TARGET_MIN_INNER, longSide));
    const scale = targetMaxSide / longSide;

    let innerW = nw * scale;
    let innerH = nh * scale;
    const minInnerW = CARD_BOUNDS.minWidth - PHOTO_FRAME_X;
    const maxInnerW = CARD_BOUNDS.maxWidth - PHOTO_FRAME_X;
    const minInnerH = 60 - PHOTO_FRAME_Y;
    const maxInnerH = CARD_BOUNDS.maxHeight - PHOTO_FRAME_Y;

    if (innerW < minInnerW) {
        const s = minInnerW / innerW;
        innerW *= s;
        innerH *= s;
    } else if (innerW > maxInnerW) {
        const s = maxInnerW / innerW;
        innerW *= s;
        innerH *= s;
    }

    if (innerH < minInnerH) {
        const s = minInnerH / innerH;
        innerW *= s;
        innerH *= s;
    } else if (innerH > maxInnerH) {
        const s = maxInnerH / innerH;
        innerW *= s;
        innerH *= s;
    }

    const width = Math.round(clamp(innerW + PHOTO_FRAME_X, CARD_BOUNDS.minWidth, CARD_BOUNDS.maxWidth));
    const height = Math.round(clamp(innerH + PHOTO_FRAME_Y, 60, CARD_BOUNDS.maxHeight));
    return { width, height };
}

function loadImageElement(file) {
    return new Promise((resolve, reject) => {
        const url = URL.createObjectURL(file);
        const img = new Image();
        img.onload = () => {
            resolve({ img, url });
        };
        img.onerror = () => {
            URL.revokeObjectURL(url);
            reject(new Error('Could not decode image file.'));
        };
        img.src = url;
    });
}

function canvasToBlob(canvas, type, quality) {
    return new Promise((resolve) => {
        canvas.toBlob((blob) => resolve(blob), type, quality);
    });
}

function drawToCanvas(img, width, height, fillBackground = null) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width));
    canvas.height = Math.max(1, Math.round(height));
    const ctx = canvas.getContext('2d');
    if (!ctx) {
        throw new Error('Canvas 2D context is unavailable.');
    }
    if (fillBackground) {
        ctx.fillStyle = fillBackground;
        ctx.fillRect(0, 0, canvas.width, canvas.height);
    }
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas;
}

function ensureMatchingFileExtension(file) {
    const expectedExt = file.type === 'image/png' ? 'png' : 'jpg';
    const currentExt = getFileExtension(file.name);
    const validForType = expectedExt === 'png'
        ? currentExt === 'png'
        : (currentExt === 'jpg' || currentExt === 'jpeg');
    if (validForType) return file;

    const base = getBaseName(file.name, 'screenshot');
    const safeName = `${base}.${expectedExt}`;
    return new File([file], safeName, {
        type: file.type,
        lastModified: file.lastModified || Date.now(),
    });
}

export async function prepareImageFile(rawFile) {
    if (!isImageFile(rawFile)) {
        throw new Error('Only image files are supported.');
    }

    const isDirectJpegOrPng = rawFile.type === 'image/jpeg' || rawFile.type === 'image/png';
    const fitsLimit = rawFile.size > 0 && rawFile.size <= MAX_IMAGE_BYTES;

    let decoded = null;
    try {
        decoded = await loadImageElement(rawFile);
    } catch (err) {
        if (isDirectJpegOrPng && fitsLimit) {
            return {
                file: ensureMatchingFileExtension(rawFile),
                width: null,
                height: null,
                wasOptimized: false,
            };
        }
        throw err;
    }

    const { img, url } = decoded;
    try {
        const naturalW = img.naturalWidth || 0;
        const naturalH = img.naturalHeight || 0;

        if (isDirectJpegOrPng && fitsLimit) {
            return {
                file: ensureMatchingFileExtension(rawFile),
                width: naturalW || null,
                height: naturalH || null,
                wasOptimized: false,
            };
        }

        if (naturalW <= 0 || naturalH <= 0) {
            throw new Error('Invalid image dimensions.');
        }

        const baseName = getBaseName(rawFile.name, 'screenshot');
        let targetW = naturalW;
        let targetH = naturalH;
        const longSide = Math.max(targetW, targetH);
        if (longSide > OPTIMIZE_MAX_SIDE) {
            const scale = OPTIMIZE_MAX_SIDE / longSide;
            targetW = Math.round(targetW * scale);
            targetH = Math.round(targetH * scale);
        }

        // Try lossless PNG first when source is PNG or WebP so crisp screenshots stay sharp.
        if (rawFile.type === 'image/png' || rawFile.type === 'image/webp') {
            const pngCanvas = drawToCanvas(img, targetW, targetH);
            const pngBlob = await canvasToBlob(pngCanvas, 'image/png');
            if (pngBlob && pngBlob.size > 0 && pngBlob.size <= MAX_IMAGE_BYTES) {
                return {
                    file: new File([pngBlob], `${baseName}.png`, { type: 'image/png' }),
                    width: targetW,
                    height: targetH,
                    wasOptimized: true,
                };
            }
        }

        // Fall back to progressive JPEG compression (with white background for alpha).
        const firstQualities = [0.92, 0.85, 0.78, 0.70, 0.60, 0.50];
        let jpegCanvas = drawToCanvas(img, targetW, targetH, '#ffffff');
        for (const q of firstQualities) {
            const blob = await canvasToBlob(jpegCanvas, 'image/jpeg', q);
            if (blob && blob.size > 0 && blob.size <= MAX_IMAGE_BYTES) {
                return {
                    file: new File([blob], `${baseName}.jpg`, { type: 'image/jpeg' }),
                    width: targetW,
                    height: targetH,
                    wasOptimized: true,
                };
            }
        }

        // Downscale up to 3 passes while keeping the longest side >= 640px.
        const retryQualities = [0.82, 0.70, 0.55];
        for (let pass = 0; pass < 3; pass++) {
            const currentLong = Math.max(targetW, targetH);
            const nextLong = currentLong * 0.75;
            if (nextLong < OPTIMIZE_MIN_LONG_SIDE) break;
            targetW = Math.max(1, Math.round(targetW * 0.75));
            targetH = Math.max(1, Math.round(targetH * 0.75));
            jpegCanvas = drawToCanvas(img, targetW, targetH, '#ffffff');
            for (const q of retryQualities) {
                const blob = await canvasToBlob(jpegCanvas, 'image/jpeg', q);
                if (blob && blob.size > 0 && blob.size <= MAX_IMAGE_BYTES) {
                    return {
                        file: new File([blob], `${baseName}.jpg`, { type: 'image/jpeg' }),
                        width: targetW,
                        height: targetH,
                        wasOptimized: true,
                    };
                }
            }
        }

        throw new Error('Image could not be compressed under 1 MB.');
    } finally {
        URL.revokeObjectURL(url);
    }
}

// ---- API actions ----

async function createPhotoCard(prepared, pos) {
    const size = computePhotoCardSize(prepared.width, prepared.height);
    const fd = new FormData();
    fd.append('image', prepared.file, prepared.file.name);
    fd.append('pos_x', String(Math.round(pos.x)));
    fd.append('pos_y', String(Math.round(pos.y)));
    if (size.width != null) fd.append('width', String(size.width));
    if (size.height != null) fd.append('height', String(size.height));

    const res = await fetch(`/api/boards/${state.currentBoardId}/cards`, {
        method: 'POST',
        headers: authHeaders(),
        body: fd,
    });
    if (res.status === 401) {
        handleUnauthorized();
        return null;
    }
    if (!res.ok) {
        throw new Error(await getErrorMessage(res, 'Unable to add photo card.'));
    }
    const cardData = await res.json();
    const card = addCard(cardData);
    updateFitButtonState();
    return card;
}

async function attachImageToCard(card, prepared) {
    const fd = new FormData();
    fd.append('image', prepared.file, prepared.file.name);

    const res = await fetch(`/api/cards/${card.id}`, {
        method: 'PUT',
        headers: authHeaders(),
        body: fd,
    });
    if (res.status === 401) {
        handleUnauthorized();
        return null;
    }
    if (!res.ok) {
        throw new Error(await getErrorMessage(res, 'Unable to attach image to card.'));
    }
    const updated = await res.json();
    const localCard = state.cards.find(c => c.id === card.id);
    if (localCard) {
        localCard.title = updated.title;
        localCard.description = updated.description;
        localCard.image_path = updated.image_path;
        localCard.pin_position = updated.pin_position;
        localCard.inactive = updated.inactive;
        localCard.color = updated.color || null;
        if ('width' in updated) localCard.width = updated.width ?? null;
        if ('height' in updated) localCard.height = updated.height ?? null;
        updateCardElement(localCard);
        renderConnections();
        syncEditPanelWithCard(localCard);
    }
    return updated;
}

function computePhotoPosition(worldPos, prepared) {
    const size = computePhotoCardSize(prepared.width, prepared.height);
    const estW = size.width || PHOTO_DEFAULT_WIDTH;
    const estH = size.height || 200;
    if (worldPos && Number.isFinite(worldPos.x) && Number.isFinite(worldPos.y)) {
        return {
            x: Math.round(worldPos.x - estW / 2),
            y: Math.round(worldPos.y - Math.min(28, estH / 2)),
        };
    }
    return computeNewItemPosition(estW, estH);
}

// ---- Image Import Choice Modal ----

export function isImageImportOpen() {
    return activeImport !== null;
}

export function closeImageImportModal() {
    if (activeImport) {
        activeImport.finish();
    }
}

function setModalBusy(busy) {
    const actionsEl = document.getElementById('image-import-actions');
    if (!actionsEl) return;
    actionsEl.querySelectorAll('button').forEach((btn) => {
        btn.disabled = busy;
        if (busy) {
            btn.setAttribute('aria-busy', 'true');
        } else {
            btn.removeAttribute('aria-busy');
        }
    });
}

function renderPreview(container, preparedList, previewUrls) {
    container.innerHTML = '';

    if (preparedList.length === 1) {
        const item = preparedList[0];
        const url = URL.createObjectURL(item.file);
        previewUrls.push(url);

        const wrap = document.createElement('div');
        wrap.className = 'image-import-preview-single';

        const img = document.createElement('img');
        img.className = 'image-import-preview-img';
        img.src = url;
        img.alt = 'Preview of image to import';
        wrap.appendChild(img);

        const meta = document.createElement('div');
        meta.className = 'image-import-meta';

        const parts = [];
        if (item.width && item.height) parts.push(`${item.width} × ${item.height} px`);
        parts.push(formatFileSize(item.file.size));
        const infoText = document.createElement('span');
        infoText.textContent = parts.join(' · ');
        meta.appendChild(infoText);

        if (item.wasOptimized) {
            const badge = document.createElement('span');
            badge.className = 'image-import-badge';
            badge.textContent = 'Optimized';
            meta.appendChild(badge);
        }

        wrap.appendChild(meta);
        container.appendChild(wrap);
        return;
    }

    const summary = document.createElement('p');
    summary.className = 'image-import-summary';
    const totalBytes = preparedList.reduce((acc, item) => acc + item.file.size, 0);
    const optimizedCount = preparedList.filter(item => item.wasOptimized).length;
    summary.textContent = `${preparedList.length} images · ${formatFileSize(totalBytes)}${
        optimizedCount > 0 ? ` (${optimizedCount} optimized)` : ''
    }`;
    container.appendChild(summary);

    const grid = document.createElement('div');
    grid.className = 'image-import-preview-grid';
    const shown = preparedList.slice(0, 6);
    shown.forEach((item) => {
        const url = URL.createObjectURL(item.file);
        previewUrls.push(url);
        const thumb = document.createElement('img');
        thumb.className = 'image-import-thumb';
        thumb.src = url;
        thumb.alt = item.file.name;
        grid.appendChild(thumb);
    });
    if (preparedList.length > shown.length) {
        const more = document.createElement('div');
        more.className = 'image-import-more';
        more.textContent = `+${preparedList.length - shown.length}`;
        grid.appendChild(more);
    }
    container.appendChild(grid);
}

function formatCardActionLabel(card) {
    const verb = card.image_path ? 'Replace image on' : 'Attach to';
    const cleanTitle = (card.title || '').trim();
    if (!cleanTitle) {
        return card.image_path ? 'Replace image on photo' : 'Attach to photo';
    }
    return `${verb} "${truncateLabel(cleanTitle)}"`;
}

export async function openImageImportModal({
    files,
    worldPos = null,
    targetCard = null,
    selectedCard = null,
}) {
    if (!state.currentBoardId || !files || files.length === 0) return;

    const preparedList = [];
    for (const rawFile of files) {
        try {
            const prepared = await prepareImageFile(rawFile);
            preparedList.push(prepared);
        } catch (err) {
            showToast(err instanceof Error ? err.message : 'Unable to process image.', { type: 'error' });
        }
    }
    if (preparedList.length === 0) return;

    if (activeImport) {
        activeImport.finish();
    }

    const overlay = document.getElementById('image-import-modal-overlay');
    const titleEl = document.getElementById('image-import-modal-title');
    const previewEl = document.getElementById('image-import-preview');
    const actionsEl = document.getElementById('image-import-actions');
    if (!overlay || !titleEl || !previewEl || !actionsEl) return;

    setFormError('image-import-error', '');
    const previousFocus = document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    const previewUrls = [];
    renderPreview(previewEl, preparedList, previewUrls);

    let settled = false;
    let isBusy = false;

    const cleanup = () => {
        if (settled) return;
        settled = true;
        activeImport = null;
        overlay.classList.remove('open');
        overlay.removeEventListener('click', onBackdropClick);
        document.removeEventListener('keydown', onKeyDown, true);
        previewUrls.forEach((url) => URL.revokeObjectURL(url));
        previewEl.innerHTML = '';
        actionsEl.innerHTML = '';
        setFormError('image-import-error', '');
        if (previousFocus && previousFocus.isConnected) {
            previousFocus.focus();
        }
    };

    const runAction = async (handler, keepOpenOnError = true) => {
        if (isBusy || settled) return;
        isBusy = true;
        setFormError('image-import-error', '');
        setModalBusy(true);
        try {
            await handler();
            cleanup();
        } catch (err) {
            const msg = err instanceof Error ? err.message : 'Unable to import image.';
            if (keepOpenOnError && !settled) {
                setFormError('image-import-error', msg);
            }
            showToast(msg, { type: 'error' });
        } finally {
            isBusy = false;
            if (!settled) setModalBusy(false);
        }
    };

    const handleAddPhotos = async () => {
        if (preparedList.length === 1) {
            const pos = computePhotoPosition(worldPos, preparedList[0]);
            await createPhotoCard(preparedList[0], pos);
            return;
        }
        const sizes = preparedList.map(item => computePhotoCardSize(item.width, item.height));
        const maxColW = Math.max(...sizes.map(s => s.width || PHOTO_DEFAULT_WIDTH));
        const rowH = Math.max(...sizes.map(s => s.height || 200));
        const startPos = worldPos && Number.isFinite(worldPos.x) && Number.isFinite(worldPos.y)
            ? { x: Math.round(worldPos.x), y: Math.round(worldPos.y) }
            : computeNewItemPosition(maxColW, rowH);

        for (let i = 0; i < preparedList.length; i++) {
            const col = i % GRID_COLUMNS;
            const row = Math.floor(i / GRID_COLUMNS);
            const pos = {
                x: startPos.x + col * (maxColW + GRID_GAP),
                y: startPos.y + row * (rowH + GRID_GAP),
            };
            const created = await createPhotoCard(preparedList[i], pos);
            if (!created) return;
        }
    };

    const handleAttachToCard = async (card) => {
        await attachImageToCard(card, preparedList[0]);
    };

    const handleCreateFullCard = () => {
        const prepared = preparedList[0];
        const pos = worldPos ? { x: worldPos.x, y: worldPos.y } : null;
        cleanup();
        openModalWithImage(prepared, pos);
    };

    const buttonDefs = [];
    if (preparedList.length > 1) {
        titleEl.textContent = `Add ${preparedList.length} Images`;
        buttonDefs.push({
            id: 'image-import-add-photos-btn',
            label: `Add ${preparedList.length} Photos`,
            className: 'btn-primary',
            primary: true,
            onClick: () => runAction(handleAddPhotos),
        });
        buttonDefs.push({
            id: 'image-import-cancel-btn',
            label: 'Cancel',
            className: 'btn-secondary',
            onClick: () => cleanup(),
        });
    } else if (targetCard) {
        titleEl.textContent = 'Attach Image';
        buttonDefs.push({
            id: 'image-import-attach-btn',
            label: formatCardActionLabel(targetCard),
            className: 'btn-primary',
            primary: true,
            onClick: () => runAction(() => handleAttachToCard(targetCard)),
        });
        buttonDefs.push({
            id: 'image-import-add-photos-btn',
            label: 'Add as New Photo',
            className: 'btn-secondary',
            onClick: () => runAction(handleAddPhotos),
        });
        buttonDefs.push({
            id: 'image-import-full-card-btn',
            label: 'Create Full Card…',
            className: 'btn-secondary',
            onClick: handleCreateFullCard,
        });
    } else {
        titleEl.textContent = 'Add Image';
        buttonDefs.push({
            id: 'image-import-add-photos-btn',
            label: 'Add as Photo',
            className: 'btn-primary',
            primary: true,
            onClick: () => runAction(handleAddPhotos),
        });
        buttonDefs.push({
            id: 'image-import-full-card-btn',
            label: 'Create Full Card…',
            className: 'btn-secondary',
            onClick: handleCreateFullCard,
        });
        if (selectedCard) {
            buttonDefs.push({
                id: 'image-import-attach-btn',
                label: formatCardActionLabel(selectedCard),
                className: 'btn-secondary',
                onClick: () => runAction(() => handleAttachToCard(selectedCard)),
            });
        }
    }

    actionsEl.innerHTML = '';
    let primaryBtn = null;
    const buttons = [];
    buttonDefs.forEach((def) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.id = def.id;
        btn.className = def.className;
        btn.textContent = def.label;
        btn.addEventListener('click', def.onClick);
        actionsEl.appendChild(btn);
        buttons.push(btn);
        if (def.primary) primaryBtn = btn;
    });

    const onBackdropClick = (e) => {
        if (e.target === overlay && !isBusy) cleanup();
    };

    const onKeyDown = (e) => {
        if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            if (!isBusy) cleanup();
            return;
        }
        if (e.key === 'Enter' && primaryBtn && !isBusy) {
            const active = document.activeElement;
            if (active instanceof HTMLButtonElement && overlay.contains(active)) {
                // Let the focused button handle Enter natively.
                return;
            }
            e.preventDefault();
            e.stopPropagation();
            primaryBtn.click();
            return;
        }
        if (e.key === 'Tab') {
            const closeBtn = overlay.querySelector('.modal-close');
            const focusables = [closeBtn, ...buttons].filter(Boolean);
            if (focusables.length === 0) return;
            const currentIdx = focusables.indexOf(document.activeElement);
            if (e.shiftKey) {
                if (currentIdx <= 0) {
                    e.preventDefault();
                    focusables[focusables.length - 1].focus();
                }
            } else if (currentIdx === -1 || currentIdx === focusables.length - 1) {
                e.preventDefault();
                focusables[0].focus();
            }
        }
    };

    activeImport = { finish: cleanup };
    overlay.addEventListener('click', onBackdropClick);
    document.addEventListener('keydown', onKeyDown, true);
    overlay.classList.add('open');

    requestAnimationFrame(() => {
        if (!settled && primaryBtn) primaryBtn.focus();
    });
}

// ---- Drag overlay helpers ----

function setDropTargetCard(cardEl) {
    if (currentDropTargetEl === cardEl) return;
    if (currentDropTargetEl) {
        currentDropTargetEl.classList.remove('card-drop-target');
    }
    currentDropTargetEl = cardEl;
    if (currentDropTargetEl) {
        currentDropTargetEl.classList.add('card-drop-target');
    }
}

function showBoardDropOverlay(message) {
    const overlay = document.getElementById('board-drop-overlay');
    const badge = document.getElementById('board-drop-badge');
    if (badge && message) badge.textContent = message;
    if (overlay) overlay.hidden = false;
}

function resetBoardDropState() {
    dragDepth = 0;
    setDropTargetCard(null);
    const overlay = document.getElementById('board-drop-overlay');
    if (overlay) overlay.hidden = true;
}

function extractClipboardImageFiles(clipboardData) {
    if (!clipboardData) return [];
    const files = [];
    if (clipboardData.items && clipboardData.items.length > 0) {
        for (const item of clipboardData.items) {
            if (item.kind === 'file' && item.type && item.type.startsWith('image/')) {
                const file = item.getAsFile();
                if (file) files.push(file);
            }
        }
    }
    if (files.length === 0 && clipboardData.files && clipboardData.files.length > 0) {
        for (const file of clipboardData.files) {
            if (isImageFile(file)) files.push(file);
        }
    }
    return files;
}

function getSingleSelectedCard() {
    if (
        state.selectedCardIds.size === 1 &&
        state.selectedNoteIds.size === 0 &&
        state.selectedSymbolIds.size === 0
    ) {
        const [id] = [...state.selectedCardIds];
        return state.cards.find(c => c.id === id) || null;
    }
    return null;
}

// ---- Event wiring ----

export function initImageIntake() {
    const board = document.getElementById('board');
    if (!board) return;

    board.addEventListener('pointermove', (e) => {
        const world = clientToWorld(e.clientX, e.clientY);
        lastBoardPointer.x = world.x;
        lastBoardPointer.y = world.y;
        lastBoardPointer.inside = true;
    });

    board.addEventListener('pointerleave', () => {
        lastBoardPointer.inside = false;
    });

    // Track Middle Mouse Button (MMB) pan/click vs explicit Ctrl+V / Cmd+V shortcut
    // so Linux primary-selection paste triggered by MMB never pastes board items or images.
    document.addEventListener('mousedown', (e) => {
        if (e.button === 1) {
            isMiddleMouseDown = true;
            lastMiddleMouseTs = performance.now();
        }
    }, { capture: true });

    document.addEventListener('mouseup', (e) => {
        if (e.button === 1) {
            isMiddleMouseDown = false;
            lastMiddleMouseTs = performance.now();
        }
    }, { capture: true });

    document.addEventListener('auxclick', (e) => {
        if (e.button === 1) {
            lastMiddleMouseTs = performance.now();
            if (!isEditableTarget(e.target)) {
                e.preventDefault();
            }
        }
    }, { capture: true });

    document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'v') {
            lastPasteShortcutTs = performance.now();
            isMiddleMouseDown = false;
        }
    }, { capture: true });

    window.addEventListener('blur', () => {
        isMiddleMouseDown = false;
    });

    // Global paste handler for clipboard images / screenshots and copied board elements.
    document.addEventListener('paste', (e) => {
        if (!state.currentUser || !state.currentBoardId) return;

        if (isMiddleClickPaste() && !isEditableTarget(e.target) && !isEditableTarget(document.activeElement)) {
            e.preventDefault();
            return;
        }

        const files = extractClipboardImageFiles(e.clipboardData);
        if (files.length === 0) {
            if (isConfirmOpen() || isAnyModalOpen()) return;
            if (isEditableTarget(e.target) || isEditableTarget(document.activeElement)) return;
            if (!hasClipboardItems()) return;
            e.preventDefault();
            pasteFromClipboard();
            return;
        }

        const createModal = document.getElementById('modal-overlay');
        if (createModal && createModal.classList.contains('open')) {
            e.preventDefault();
            setUploadDropzoneFile('card-image', files[0]);
            return;
        }

        const editPanel = document.getElementById('edit-panel');
        if (editPanel && editPanel.classList.contains('open')) {
            e.preventDefault();
            setUploadDropzoneFile('edit-card-image', files[0]);
            return;
        }

        if (document.querySelector('.modal-overlay.open')) return;
        if (isEditableTarget(e.target) || isEditableTarget(document.activeElement)) return;

        e.preventDefault();
        const worldPos = lastBoardPointer.inside
            ? { x: lastBoardPointer.x, y: lastBoardPointer.y }
            : null;
        const selectedCard = getSingleSelectedCard();
        openImageImportModal({
            files: files.slice(0, MAX_MULTI_DROP_FILES),
            worldPos,
            targetCard: null,
            selectedCard,
        });
    });

    // Board-wide file drag & drop.
    board.addEventListener('dragenter', (e) => {
        if (!state.currentUser || !state.currentBoardId) return;
        if (isAnyModalOpen() || !hasDraggedFiles(e)) return;
        e.preventDefault();
        dragDepth++;
        showBoardDropOverlay('Drop image to add to board');
    });

    board.addEventListener('dragover', (e) => {
        if (!state.currentUser || !state.currentBoardId) return;
        if (isAnyModalOpen() || !hasDraggedFiles(e)) return;
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';

        const itemCount = e.dataTransfer && e.dataTransfer.items
            ? e.dataTransfer.items.length
            : 1;
        const cardEl = itemCount <= 1 && e.target instanceof Element
            ? e.target.closest('.card')
            : null;

        if (cardEl) {
            setDropTargetCard(cardEl);
            showBoardDropOverlay('Drop to attach to card');
        } else {
            setDropTargetCard(null);
            showBoardDropOverlay(
                itemCount > 1 ? `Drop ${itemCount} images to add to board` : 'Drop image to add to board'
            );
        }
    });

    board.addEventListener('dragleave', (e) => {
        if (!hasDraggedFiles(e)) return;
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0) {
            resetBoardDropState();
        }
    });

    board.addEventListener('drop', (e) => {
        if (!state.currentUser || !state.currentBoardId) return;
        if (isAnyModalOpen() || !hasDraggedFiles(e)) {
            resetBoardDropState();
            return;
        }
        e.preventDefault();
        const dropTargetEl = e.target instanceof Element ? e.target.closest('.card') : null;
        resetBoardDropState();

        const allFiles = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
        const imageFiles = allFiles.filter(isImageFile);
        const ignoredCount = allFiles.length - imageFiles.length;

        if (imageFiles.length === 0) {
            showToast('Only image files (JPG, PNG, WebP) can be dropped on the board.', { type: 'error' });
            return;
        }
        if (ignoredCount > 0) {
            showToast(
                `Ignored ${ignoredCount} non-image file${ignoredCount === 1 ? '' : 's'}.`,
                { type: 'warning' }
            );
        }

        let filesToImport = imageFiles;
        if (imageFiles.length > MAX_MULTI_DROP_FILES) {
            filesToImport = imageFiles.slice(0, MAX_MULTI_DROP_FILES);
            showToast(
                `Importing the first ${MAX_MULTI_DROP_FILES} images (limit per drop).`,
                { type: 'warning' }
            );
        }

        const worldPos = clientToWorld(e.clientX, e.clientY);
        let targetCard = null;
        if (filesToImport.length === 1 && dropTargetEl) {
            const cardId = Number(dropTargetEl.dataset.id);
            targetCard = state.cards.find(c => c.id === cardId) || null;
        }

        openImageImportModal({
            files: filesToImport,
            worldPos,
            targetCard,
            selectedCard: null,
        });
    });

    window.addEventListener('dragend', resetBoardDropState);
    window.addEventListener('blur', resetBoardDropState);
}
