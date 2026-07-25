'use strict';
// P1-6: Themes & color customization.
// Presets: light, dark, morandi, cyberpunk, eyecare, follow (-> light/dark).
window.App = window.App || {};
App.themes = (function () {
  const PRESETS = [
    { id: 'light', label: '浅色' },
    { id: 'dark', label: '深色' },
    { id: 'morandi', label: '莫兰迪' },
    { id: 'cyberpunk', label: '赛博朋克' },
    { id: 'eyecare', label: '护眼绿' },
    { id: 'follow', label: '跟随系统' },
  ];

  function resolve(theme) {
    if (theme === 'follow') {
      return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light';
    }
    return theme || 'light';
  }

  function apply() {
    const theme = App.state.settings.theme || 'light';
    document.documentElement.setAttribute('data-theme', resolve(theme));
    const cc = App.state.settings.customColors;
    const root = document.documentElement;
    if (cc && cc.primary) root.style.setProperty('--primary', cc.primary);
    else root.style.removeProperty('--primary');
    if (cc && cc.bg) root.style.setProperty('--bg', cc.bg);
    else root.style.removeProperty('--bg');
    // Re-tint the app background by current opacity (bg var may have changed).
    if (typeof App.applyOpacity === 'function') App.applyOpacity(App.state.settings.opacity);
  }

  function syncUI() {
    const sel = App.$('themeSelect');
    const cp = App.$('themePrimary');
    const cb = App.$('themeBg');
    if (sel) sel.value = App.state.settings.theme || 'light';
    const cc = App.state.settings.customColors || {};
    if (cp) cp.value = cc.primary || '';
    if (cb) cb.value = cc.bg || '';
  }

  function init() {
    const sel = App.$('themeSelect');
    const cp = App.$('themePrimary');
    const cb = App.$('themeBg');
    const reset = App.$('themeReset');
    if (sel) {
      sel.innerHTML = PRESETS.map((p) => `<option value="${p.id}">${p.label}</option>`).join('');
      sel.addEventListener('change', async () => {
        App.state.settings.theme = sel.value;
        await App.api.storeSet('theme', sel.value);
        apply();
      });
    }
    const saveCustom = async () => {
      const cc = {
        primary: cp && cp.value ? cp.value : undefined,
        bg: cb && cb.value ? cb.value : undefined,
      };
      App.state.settings.customColors = (cc.primary || cc.bg) ? cc : null;
      await App.api.storeSet('customColors', App.state.settings.customColors);
      apply();
    };
    if (cp) cp.addEventListener('change', saveCustom);
    if (cb) cb.addEventListener('change', saveCustom);
    if (reset) reset.addEventListener('click', async () => {
      App.state.settings.customColors = null;
      await App.api.storeSet('customColors', null);
      if (cp) cp.value = '';
      if (cb) cb.value = '';
      apply();
    });
    // React to system theme changes when in 'follow' mode.
    if (window.matchMedia) {
      window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
        if ((App.state.settings.theme || 'light') === 'follow') apply();
      });
    }
  }

  return { init, apply, syncUI, PRESETS };
})();
