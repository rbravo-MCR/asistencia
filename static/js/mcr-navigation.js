(() => {
  'use strict';
  const shell = document.querySelector('[data-app-shell]');
  if (!shell) return;
  const openBtn = document.querySelector('[data-nav-open]');
  const collapseBtn = document.querySelector('[data-nav-collapse]');
  const closeBtn = document.querySelector('[data-nav-close]');
  const backdrop = document.querySelector('[data-nav-backdrop]');
  const sidebar = document.querySelector('[data-sidebar]');
  const storageKey = 'mcr.sidebar.collapsed';
  const desktop = window.matchMedia('(min-width: 901px)');
  let previousFocus = null;
  try { if (localStorage.getItem(storageKey) === 'true') shell.classList.add('is-collapsed'); } catch (_) { /* almacenamiento deshabilitado */ }
  const sync = () => {
    collapseBtn?.setAttribute('aria-expanded', String(!shell.classList.contains('is-collapsed')));
    openBtn?.setAttribute('aria-expanded', String(shell.classList.contains('is-mobile-open')));
    // El off-canvas cerrado no debe entrar en la navegación por teclado.
    if (sidebar) sidebar.inert = !desktop.matches && !shell.classList.contains('is-mobile-open');
  };
  const closeMobile = () => {
    if (!shell.classList.contains('is-mobile-open')) return;
    shell.classList.remove('is-mobile-open');
    sync();
    previousFocus?.focus();
  };
  openBtn?.addEventListener('click', () => {
    previousFocus = document.activeElement;
    shell.classList.add('is-mobile-open');
    sync();
    closeBtn?.focus();
  });
  closeBtn?.addEventListener('click', closeMobile);
  backdrop?.addEventListener('click', closeMobile);
  collapseBtn?.addEventListener('click', () => {
    const collapsed = shell.classList.toggle('is-collapsed');
    try { localStorage.setItem(storageKey, String(collapsed)); } catch (_) { /* sin persistencia */ }
    sync();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeMobile();
    if (event.key !== 'Tab' || !shell.classList.contains('is-mobile-open')) return;
    const focusable = [...sidebar.querySelectorAll('a[href], button:not([disabled])')].filter(el => el.getClientRects().length);
    if (!focusable.length) return;
    const first = focusable[0], last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  desktop.addEventListener('change', () => { shell.classList.remove('is-mobile-open'); sync(); });
  sync();
})();
