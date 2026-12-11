// Canonical hand-drawn SVG symbol catalog and color palette.

const SVG_NS = 'http://www.w3.org/2000/svg';

export const DEFAULT_SYMBOL_COLOR = '#d9412e';
export const SYMBOL_DEFAULT_SIZE = 120;

export const SYMBOL_COLORS = [
    { hex: '#d9412e', name: 'Crimson Red' },
    { hex: '#2a1e14', name: 'Dark Ink' },
    { hex: '#f5e6c8', name: 'Cream / Chalk' },
    { hex: '#2e8b57', name: 'Forest Green' },
    { hex: '#e8b931', name: 'Ochre Yellow' },
];

export const SYMBOL_GROUPS = [
    {
        id: 'annotations',
        label: 'Annotations',
        symbols: [
            {
                type: 'x',
                label: 'Cross',
                paths: [
                    'M 18 19 Q 49 48 82 81',
                    'M 81 18 Q 51 50 19 82',
                ],
            },
            {
                type: 'circle',
                label: 'Circle',
                paths: [
                    'M 52 13 C 77 12 89 31 87 53 C 85 75 68 88 47 87 C 24 86 12 69 13 47 C 14 25 32 13 56 15',
                ],
            },
            {
                type: 'square',
                label: 'Square',
                paths: [
                    'M 16 18 Q 50 15 84 18 Q 86 50 83 83 Q 50 86 17 83 Q 14 50 16 18',
                ],
            },
            {
                type: 'triangle',
                label: 'Triangle',
                paths: [
                    'M 50 14 Q 68 48 86 83 Q 50 86 14 83 Q 31 48 50 14',
                ],
            },
            {
                type: 'arrow',
                label: 'Arrow',
                paths: [
                    'M 14 51 Q 48 48 83 50',
                    'M 62 29 Q 73 40 84 50 Q 72 60 61 72',
                ],
            },
            {
                type: 'question',
                label: 'Question',
                paths: [
                    'M 32 32 C 33 17 48 13 59 17 C 71 21 73 35 64 44 C 57 51 49 54 49 65',
                    'M 49 80 C 51 80 52 82 50 84 C 48 84 47 81 49 80',
                ],
            },
            {
                type: 'exclamation',
                label: 'Exclamation',
                paths: [
                    'M 50 15 Q 52 40 49 65',
                    'M 49 80 C 51 80 52 82 50 84 C 48 84 47 81 49 80',
                ],
            },
            {
                type: 'check',
                label: 'Checkmark',
                paths: [
                    'M 17 53 Q 30 66 41 79 Q 59 48 85 21',
                ],
            },
        ],
    },
    {
        id: 'investigative',
        label: 'Investigative',
        symbols: [
            {
                type: 'house',
                label: 'House',
                paths: [
                    'M 12 49 Q 31 32 50 16 Q 69 32 88 49',
                    'M 23 44 Q 22 64 23 84 Q 50 86 77 84 Q 78 64 77 44',
                    'M 43 84 L 43 60 Q 50 58 57 60 L 57 84',
                ],
            },
            {
                type: 'person',
                label: 'Person',
                paths: [
                    'M 50 15 C 62 15 67 25 65 36 C 63 46 53 50 45 48 C 35 45 33 34 36 24 C 38 17 45 15 51 15',
                    'M 19 85 C 21 66 34 56 50 56 C 66 56 79 66 81 85',
                ],
            },
            {
                type: 'star',
                label: 'Star',
                paths: [
                    'M 50 13 L 61 38 L 87 41 L 67 59 L 73 85 L 50 71 L 27 85 L 33 59 L 13 41 L 39 38 Z',
                ],
            },
            {
                type: 'skull',
                label: 'Skull',
                paths: [
                    'M 24 58 C 19 46 21 25 36 18 C 48 12 65 15 74 26 C 82 37 80 51 74 59 L 70 72 L 69 83 L 31 83 L 30 72 Z',
                    'M 34 45 C 34 39 42 39 42 45 C 42 51 34 51 34 45',
                    'M 58 45 C 58 39 66 39 66 45 C 66 51 58 51 58 45',
                    'M 47 61 L 50 55 L 53 61',
                    'M 42 74 L 42 83',
                    'M 50 74 L 50 83',
                    'M 58 74 L 58 83',
                ],
            },
            {
                type: 'magnifier',
                label: 'Magnifier',
                paths: [
                    'M 44 16 C 60 15 72 28 71 44 C 70 60 57 71 41 70 C 25 69 15 56 16 40 C 17 25 29 16 45 16',
                    'M 64 63 Q 75 74 86 85',
                    'M 29 33 Q 33 26 42 25',
                ],
            },
            {
                type: 'key',
                label: 'Key',
                paths: [
                    'M 30 33 C 42 32 48 42 47 52 C 46 63 36 69 26 67 C 16 65 12 54 14 44 C 16 36 23 33 31 33',
                    'M 47 50 Q 67 49 87 50',
                    'M 70 50 L 70 63',
                    'M 82 50 L 82 61',
                ],
            },
            {
                type: 'pin',
                label: 'Map Pin',
                paths: [
                    'M 50 86 C 36 69 22 53 23 37 C 24 22 36 13 50 13 C 64 13 76 22 77 37 C 78 53 64 69 50 86',
                    'M 50 28 C 57 28 61 33 60 40 C 59 46 53 49 47 48 C 41 47 38 41 40 35 C 41 30 45 28 51 28',
                ],
            },
            {
                type: 'eye',
                label: 'Eye',
                paths: [
                    'M 12 50 Q 50 18 88 50 Q 50 82 12 50',
                    'M 50 35 C 59 35 65 42 64 51 C 63 60 56 65 47 64 C 39 63 34 56 35 47 C 36 39 43 35 51 35',
                    'M 50 48 C 52 48 53 50 51 52 C 49 52 48 49 50 48',
                ],
            },
        ],
    },
];

const SYMBOL_MAP = new Map();
SYMBOL_GROUPS.forEach((group) => {
    group.symbols.forEach((sym) => {
        SYMBOL_MAP.set(sym.type, sym);
    });
});

export function getSymbolDefinition(symbolType) {
    return SYMBOL_MAP.get(symbolType) || SYMBOL_MAP.get('x');
}

export function createSymbolSvg(symbolType, { interactive = true } = {}) {
    const def = getSymbolDefinition(symbolType);
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'symbol-svg');
    svg.setAttribute('viewBox', '0 0 100 100');
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('aria-hidden', 'true');

    if (interactive) {
        const hitLayer = document.createElementNS(SVG_NS, 'g');
        hitLayer.setAttribute('class', 'symbol-hit-layer');
        def.paths.forEach((d) => {
            const path = document.createElementNS(SVG_NS, 'path');
            path.setAttribute('d', d);
            path.setAttribute('fill', 'none');
            path.setAttribute('stroke', 'transparent');
            path.setAttribute('stroke-width', '20');
            path.setAttribute('stroke-linecap', 'round');
            path.setAttribute('stroke-linejoin', 'round');
            path.setAttribute('vector-effect', 'non-scaling-stroke');
            path.setAttribute('pointer-events', 'visibleStroke');
            hitLayer.appendChild(path);
        });
        svg.appendChild(hitLayer);
    }

    const strokeLayer = document.createElementNS(SVG_NS, 'g');
    strokeLayer.setAttribute('class', 'symbol-stroke-layer');
    def.paths.forEach((d) => {
        const path = document.createElementNS(SVG_NS, 'path');
        path.setAttribute('d', d);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', 'currentColor');
        path.setAttribute('stroke-width', '4.5');
        path.setAttribute('stroke-linecap', 'round');
        path.setAttribute('stroke-linejoin', 'round');
        path.setAttribute('vector-effect', 'non-scaling-stroke');
        path.setAttribute('pointer-events', 'none');
        strokeLayer.appendChild(path);
    });
    svg.appendChild(strokeLayer);

    return svg;
}

export function createPickerIconSvg(symbolType) {
    const def = getSymbolDefinition(symbolType);
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'symbol-picker-icon');
    svg.setAttribute('viewBox', '0 0 100 100');
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    svg.setAttribute('aria-hidden', 'true');

    def.paths.forEach((d) => {
        const path = document.createElementNS(SVG_NS, 'path');
        path.setAttribute('d', d);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', 'currentColor');
        path.setAttribute('stroke-width', '6.5');
        path.setAttribute('stroke-linecap', 'round');
        path.setAttribute('stroke-linejoin', 'round');
        svg.appendChild(path);
    });

    return svg;
}
