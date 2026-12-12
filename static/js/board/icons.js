// Reusable 16-icon monochrome 24x24 SVG helper (Penpot Section 06).

const ICONS = {
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3 20.5 20.5"/><path d="M7.5 8.5c.63-1.05 1.77-1.7 3-1.7"/>',
    pen: '<path d="M16.5 3.5 20.5 7.5 8.5 19.5 3.5 20.5 4.5 15.5 16.5 3.5z"/><path d="M13.5 6.5 17.5 10.5"/><path d="M13 20.5h7.5"/>',
    dice: '<rect x="3.5" y="3.5" width="17" height="17" rx="3.2"/><circle cx="8.2" cy="8.2" r="1.2" fill="currentColor" stroke="none"/><circle cx="15.8" cy="8.2" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="8.2" cy="15.8" r="1.2" fill="currentColor" stroke="none"/><circle cx="15.8" cy="15.8" r="1.2" fill="currentColor" stroke="none"/>',
    'book-open': '<path d="M2.5 5.5C2.5 4.7 3.2 4 4 4h4.5C10.4 4 12 5.4 12 7.2v12.3c0-1.3-1.3-2.3-2.8-2.3H4c-.8 0-1.5-.7-1.5-1.5V5.5z"/><path d="M21.5 5.5C21.5 4.7 20.8 4 20 4h-4.5C13.6 4 12 5.4 12 7.2v12.3c0-1.3 1.3-2.3 2.8-2.3H20c.8 0 1.5-.7 1.5-1.5V5.5z"/>',
    link: '<path d="M10.2 13.8a4.24 4.24 0 0 1 0-6l3-3a4.24 4.24 0 0 1 6 6l-1.7 1.7"/><path d="M13.8 10.2a4.24 4.24 0 0 1 0 6l-3 3a4.24 4.24 0 0 1-6-6l1.7-1.7"/>',
    export: '<path d="M4 15v3.5c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V15"/><path d="M12 3.5v11"/><path d="M7.5 10.5 12 15l4.5-4.5"/>',
    users: '<circle cx="9.2" cy="8" r="3.4"/><path d="M2.8 19.5c0-3.3 2.8-5.5 6.4-5.5s6.4 2.2 6.4 5.5"/><path d="M15.4 5.2a3.01 3.01 0 0 1 0 5.6"/><path d="M17.2 14.3c2.3.6 4 2.6 4 5.2"/>',
    message: '<path d="M4 5.5c0-1.1.9-2 2-2h12c1.1 0 2 .9 2 2v9c0 1.1-.9 2-2 2H9l-4.5 4v-4H6c-1.1 0-2-.9-2-2v-9z"/><path d="M8 8.5h8"/><path d="M8 12h5.5"/>',
    bug: '<rect x="7.5" y="8" width="9" height="11.5" rx="4.5"/><path d="M9.2 8V6.5a2.8 2.8 0 0 1 5.6 0V8"/><path d="M12 8.5v10.7"/><path d="M9.2 4.8 7.2 3"/><path d="M14.8 4.8 16.8 3"/><path d="M4 11l3.5.8"/><path d="M3.5 14.5h4"/><path d="M4.5 18 8 17"/><path d="M20 11l-3.5.8"/><path d="M20.5 14.5h-4"/><path d="M19.5 18 16 17"/>',
    lightbulb: '<path d="M9 15.5C7.2 14.3 6 12.2 6 9.8a6 6 0 0 1 12 0c0 2.4-1.2 4.5-3 5.7v1.7c0 .7-.6 1.3-1.3 1.3h-3.4c-.7 0-1.3-.6-1.3-1.3v-1.7z"/><path d="M9.5 21h5"/><path d="M12 15.5v-4"/>',
    compass: '<circle cx="12" cy="12" r="8.5"/><path d="M15.5 8.5 13.2 13.2 8.5 15.5 10.8 10.8 15.5 8.5z"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/>',
    pin: '<path d="M14.5 3.5 20.5 9.5 18.5 11.5 16.5 10.5 12.5 14.5 13.5 17 11.5 19 7.5 15 3.5 20.5 9 16.5 5 12.5 7 10.5 9.5 11.5 13.5 7.5 12.5 5.5 14.5 3.5z"/>',
    note: '<path d="M4.5 4.5h15v10.3l-4.7 4.7H4.5v-15z"/><path d="M14.5 19.5v-5h5"/><path d="M8 9h8"/><path d="M8 12.5h4.5"/>',
    connect: '<circle cx="6.2" cy="6.2" r="2.7"/><circle cx="17.8" cy="17.8" r="2.7"/><path d="M8.5 7.5c6 2 1 7 7 9"/>',
    keyboard: '<rect x="2.5" y="5.5" width="19" height="13" rx="2.5"/><path d="M6.5 9.5h1M10.2 9.5h1M13.8 9.5h1M17.2 9.5h.6"/><path d="M6.5 12.5h1M10.2 12.5h1M13.8 12.5h1M17.2 12.5h.6"/><path d="M8 15.5h8"/>',
    check: '<path d="M4.5 12.5 9.8 17.8 19.5 6.8"/>',
};

export function iconMarkup(name, size = 16, className = '') {
    const inner = ICONS[name];
    if (!inner) return '';
    const cls = className ? `ui-icon ${className}` : 'ui-icon';
    return `<svg class="${cls}" viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
}

export function createIconSvg(name, size = 16, className = '') {
    const wrap = document.createElement('span');
    wrap.innerHTML = iconMarkup(name, size, className);
    return wrap.firstElementChild;
}
