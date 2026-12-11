// Unified stacking order (z_index via DOM order inside #canvas).

import { state } from './state.js';

export function getItemZIndex(item) {
    const z = Number(item && item.z_index);
    return Number.isFinite(z) ? z : 0;
}

function kindRank(kind) {
    if (kind === 'note') return 0;
    if (kind === 'card') return 1;
    return 2;
}

export function compareStackEntries(zA, kindA, idA, zB, kindB, idB) {
    if (zA !== zB) return zA - zB;
    const rankA = kindRank(kindA);
    const rankB = kindRank(kindB);
    if (rankA !== rankB) return rankA - rankB;
    return (Number(idA) || 0) - (Number(idB) || 0);
}

export function insertCanvasItemInOrder(el, item, kind) {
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
        if (!child.classList.contains('card') && !child.classList.contains('note') && !child.classList.contains('symbol')) continue;
        const childZ = Number(child.dataset.zIndex) || 0;
        const childKind = child.dataset.stackKind || (
            child.classList.contains('note') ? 'note'
                : (child.classList.contains('symbol') ? 'symbol' : 'card')
        );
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

export function getBoardStackSummary() {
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
    state.cards.forEach(inspect);
    state.notes.forEach(inspect);
    state.symbols.forEach(inspect);
    return { maxZ, topCount };
}

export function bringItemToFront(item, kind) {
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

export function bringItemsToFront(entries) {
    if (!entries || entries.length === 0) return false;
    if (entries.length === 1) {
        return bringItemToFront(entries[0].item, entries[0].kind);
    }

    const groupCardIds = new Set();
    const groupNoteIds = new Set();
    const groupSymbolIds = new Set();
    entries.forEach(entry => {
        if (entry.kind === 'card') groupCardIds.add(entry.item.id);
        else if (entry.kind === 'note') groupNoteIds.add(entry.item.id);
        else groupSymbolIds.add(entry.item.id);
    });

    const sorted = entries.slice().sort((a, b) => compareStackEntries(
        getItemZIndex(a.item), a.kind, a.item.id,
        getItemZIndex(b.item), b.kind, b.item.id
    ));

    let maxNonGroupZ = -Infinity;
    let nonGroupCount = 0;
    state.cards.forEach(c => {
        if (!groupCardIds.has(c.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(c);
            if (z > maxNonGroupZ) maxNonGroupZ = z;
        }
    });
    state.notes.forEach(n => {
        if (!groupNoteIds.has(n.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(n);
            if (z > maxNonGroupZ) maxNonGroupZ = z;
        }
    });
    state.symbols.forEach(s => {
        if (!groupSymbolIds.has(s.id)) {
            nonGroupCount += 1;
            const z = getItemZIndex(s);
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
