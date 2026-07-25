'use strict';
// P2-14: In-app keyboard shortcuts. The global Ctrl+Shift+S show/hide is
// registered in the main process; here we handle in-app keybindings only.
window.App = window.App || {};
App.shortcuts = (function () {
  function isTyping(el) {
    if (!el) return false;
    const tag = el.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
  }

  function onKey(e) {
    if (isTyping(e.target)) {
      // Esc closes popovers even while typing.
      if (e.key === 'Escape') App.detail && App.detail.close();
      return;
    }
    switch (e.key) {
      case 'ArrowLeft':
        App.shiftDay && App.shiftDay(-1); e.preventDefault(); break;
      case 'ArrowRight':
        App.shiftDay && App.shiftDay(1); e.preventDefault(); break;
      case 't': case 'T':
        App.today && App.today(); break;
      case 's': case 'S':
        App.$('settings').classList.toggle('hidden'); break;
      case 'Escape':
        App.detail && App.detail.close();
        App.$('settings') && App.$('settings').classList.add('hidden');
        break;
    }
  }

  function init() {
    document.addEventListener('keydown', onKey);
  }

  return { init };
})();
