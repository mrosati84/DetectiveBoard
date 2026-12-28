// Public landing, template, guides, and updates pages controller.

const HOME_ACTIONS = {
    'open-login-modal': () => openLoginModal(),
    'open-register-modal': () => openRegisterModal(),
    'close-login-modal': () => closeLoginModal(),
    'close-register-modal': () => closeRegisterModal(),
    'switch-to-register': (e) => { e.preventDefault(); closeLoginModal(); openRegisterModal(); },
    'switch-to-login': (e) => { e.preventDefault(); closeRegisterModal(); openLoginModal(); },
};

document.addEventListener('DOMContentLoaded', async () => {
    // Already authenticated on the homepage → go straight to the board.
    // Guides and template pages stay readable for logged-in users.
    if (window.location.pathname === '/') {
        try {
            const res = await fetch('/api/auth/me');
            if (res.ok) {
                window.location.href = '/board';
                return;
            }
        } catch (_) {}
    }

    initDemoBoards();

    document.addEventListener('click', (e) => {
        const trigger = e.target.closest('[data-action]');
        if (trigger) {
            const handler = HOME_ACTIONS[trigger.dataset.action];
            if (handler) handler(e);
        }
    });

    document.getElementById('login-form').addEventListener('submit', handleLogin);
    document.getElementById('register-form').addEventListener('submit', handleRegister);

    // ESC closes modals
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape') { closeLoginModal(); closeRegisterModal(); }
    });

    // Click backdrop to close
    document.getElementById('login-modal-overlay').addEventListener('click', e => {
        if (e.target === e.currentTarget) closeLoginModal();
    });
    document.getElementById('register-modal-overlay').addEventListener('click', e => {
        if (e.target === e.currentTarget) closeRegisterModal();
    });
});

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
        window.location.href = '/board';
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
        trackEvent('signup-success', 'Signup success');
        window.location.href = '/board';
    } else {
        errorEl.textContent = data.error || 'Registration failed';
    }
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

/* ---- Analytics ---- */

// Sends a GoatCounter event (cookieless). GoatCounter uses sendBeacon, so the
// event survives the redirect that follows a successful signup.
function trackEvent(path, title) {
    try {
        if (window.goatcounter && typeof window.goatcounter.count === 'function') {
            window.goatcounter.count({ path, title, event: true });
        }
    } catch (_) {}
}

/* ---- Demo boards (hero + template examples) ---- */

// Each .demo-board lists its yarn as data-links="from>to from>to", where the
// names match the data-node attributes of its cards. Boards with data-animate
// play the pin-drop entry animation (the homepage hero).

const SVG_NS = 'http://www.w3.org/2000/svg';
const DEMO_YARN_START_MS = 1000;   // after the last card has landed
const DEMO_YARN_STAGGER_MS = 260;

function initDemoBoards() {
    const boards = document.querySelectorAll('.demo-board');
    if (!boards.length) return;

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    boards.forEach(board => {
        const animate = !reduceMotion && board.hasAttribute('data-animate');
        if (animate) board.classList.add('will-animate');
        drawDemoYarn(board, animate);
        if (animate) requestAnimationFrame(() => board.classList.add('is-playing'));
    });

    if (document.fonts && document.fonts.ready) {
        document.fonts.ready.then(() => boards.forEach(updateDemoYarnPaths));
    }

    let resizeTimer;
    window.addEventListener('resize', () => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => boards.forEach(b => drawDemoYarn(b, false)), 100);
    });
}

function demoLinks(board) {
    return (board.dataset.links || '')
        .split(/\s+/)
        .filter(Boolean)
        .map(pair => pair.split('>'));
}

function parseAngleRad(el) {
    const raw = getComputedStyle(el).getPropertyValue('--r').trim();
    if (!raw) return 0;
    const match = raw.match(/^(-?[\d.]+)(deg|rad|turn|grad)?$/i);
    if (!match) return 0;
    const value = parseFloat(match[1]);
    const unit = (match[2] || 'deg').toLowerCase();
    if (unit === 'rad') return value;
    if (unit === 'turn') return value * Math.PI * 2;
    if (unit === 'grad') return (value * Math.PI) / 200;
    return (value * Math.PI) / 180;
}

function demoPinPoint(el) {
    // Anchor the yarn to the visual centre of the card's pin in the board's
    // local coordinate space, accounting for the pin's own CSS transform
    // (e.g. translateX(-50%)) and the card's settled rotation (--r), while
    // ignoring any transient entry-animation transform on the card.
    const pin = el.querySelector('.demo-pin');
    const pinTransform = getComputedStyle(pin).transform;
    const pinMatrix = pinTransform && pinTransform !== 'none' ? new DOMMatrix(pinTransform) : null;
    const pinLocalX = el.clientLeft + pin.offsetLeft + pin.offsetWidth / 2 + (pinMatrix ? pinMatrix.e : 0);
    const pinLocalY = el.clientTop + pin.offsetTop + pin.offsetHeight / 2 + (pinMatrix ? pinMatrix.f : 0);

    const cx = el.offsetWidth / 2;
    const cy = el.offsetHeight / 2;
    const dx = pinLocalX - cx;
    const dy = pinLocalY - cy;

    const angle = parseAngleRad(el);
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);

    return {
        x: el.offsetLeft + cx + dx * cos - dy * sin,
        y: el.offsetTop + cy + dx * sin + dy * cos,
    };
}

function updateDemoYarnPaths(board) {
    const svg = board.querySelector('.demo-yarn');
    if (!svg) return;
    const paths = svg.querySelectorAll('path');
    let pathIdx = 0;

    demoLinks(board).forEach(([from, to]) => {
        const a = board.querySelector(`[data-node="${from}"]`);
        const b = board.querySelector(`[data-node="${to}"]`);
        if (!a || !b) return;
        const d = yarnPath(demoPinPoint(a), demoPinPoint(b));
        for (let k = 0; k < 2; k++) {
            const p = paths[pathIdx++];
            if (!p) return;
            p.setAttribute('d', d);
            if (p.classList.contains('yarn-draw')) {
                const len = p.getTotalLength();
                p.style.setProperty('--yarn-len', `${len}`);
                p.style.strokeDasharray = `${len}`;
            }
        }
    });
}

// Same sagging cubic Bézier used for real connections in yarn.js.
function yarnPath(a, b) {
    const dist = Math.hypot(b.x - a.x, b.y - a.y);
    const sag = Math.max(24, dist * 0.22);
    const cp1x = a.x + (b.x - a.x) * 0.25;
    const cp2x = a.x + (b.x - a.x) * 0.75;
    return `M ${a.x} ${a.y} C ${cp1x} ${a.y + sag} ${cp2x} ${b.y + sag} ${b.x} ${b.y}`;
}

function drawDemoYarn(board, animate) {
    const svg = board.querySelector('.demo-yarn');
    if (!svg) return;
    svg.replaceChildren();

    demoLinks(board).forEach(([from, to], i) => {
        const a = board.querySelector(`[data-node="${from}"]`);
        const b = board.querySelector(`[data-node="${to}"]`);
        if (!a || !b) return;
        const d = yarnPath(demoPinPoint(a), demoPinPoint(b));

        const shadow = document.createElementNS(SVG_NS, 'path');
        shadow.setAttribute('d', d);
        shadow.setAttribute('fill', 'none');
        shadow.setAttribute('stroke', 'rgba(0,0,0,0.28)');
        shadow.setAttribute('stroke-width', '4');
        shadow.setAttribute('stroke-linecap', 'round');
        shadow.setAttribute('transform', 'translate(1.5 3)');

        const yarn = document.createElementNS(SVG_NS, 'path');
        yarn.setAttribute('d', d);
        yarn.setAttribute('fill', 'none');
        yarn.setAttribute('stroke', '#cc1a00');
        yarn.setAttribute('stroke-width', '2.5');
        yarn.setAttribute('stroke-linecap', 'round');

        svg.append(shadow, yarn);

        if (animate) {
            const delay = DEMO_YARN_START_MS + i * DEMO_YARN_STAGGER_MS;
            [shadow, yarn].forEach(p => {
                const len = p.getTotalLength();
                p.style.setProperty('--yarn-len', `${len}`);
                p.style.strokeDasharray = `${len}`;
                p.style.animationDelay = `${delay}ms`;
                p.classList.add('yarn-draw');
            });
        }
    });
}
