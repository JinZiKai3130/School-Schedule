'use strict';
// P1-8: Collapse / minimize mode. When collapsed, the window shrinks to a slim
// bar showing the app title and a live countdown to the next class.
window.App = window.App || {};
App.collapse = (function () {
  function nextUp() {
    const now = App.nowTime();
    const today = App.dayStart(now);
    const list = App.entriesForDate ? App.entriesForDate(today) : App.coursesForDate(today);
    // Find the soonest entry not yet finished.
    let next = null;
    for (const e of list) {
      const st = App.dateAtTime(today, e.startTime);
      const en = App.dateAtTime(today, e.endTime);
      if (now >= en) continue;
      if (!next || st < next.start) next = { start: st, end: en, name: e.name, location: e.location };
    }
    return next;
  }

  function fmtCountdown() {
    const n = nextUp();
    const el = App.$('collapsedText');
    if (!el) return '';
    if (!n) { el.textContent = '今日无课'; return; }
    const now = App.nowTime();
    if (now >= n.start && now < n.end) {
      const remain = Math.max(0, Math.round((n.end - now) / 60000));
      el.textContent = `${n.name} · 还有 ${remain} 分钟下课`;
    } else {
      const mins = Math.round((n.start - now) / 60000);
      if (mins <= 0) el.textContent = `${n.name} · 即将开始`;
      else if (mins < 60) el.textContent = `${n.name} · ${mins} 分钟后`;
      else el.textContent = `${n.name} · ${n.startTime}`;
    }
    return el.textContent;
  }

  function render() {
    const collapsed = !!App.state.collapsed;
    const bar = App.$('collapsedBar');
    const content = App.$('content');
    if (bar) bar.classList.toggle('hidden', !collapsed);
    if (content) content.style.display = collapsed ? 'none' : '';
    if (collapsed) fmtCountdown();
  }

  async function toggle() {
    App.state.collapsed = !App.state.collapsed;
    if (App.state.collapsed) {
      App.api.collapseWindow();
    } else {
      App.api.expandWindow();
    }
    App.render && App.render();
    fmtCountdown();
  }

  function init() {
    const b = App.$('btnCollapse');
    if (b) b.addEventListener('click', toggle);
    // Faster countdown tick (every 20s) while collapsed.
    setInterval(() => { if (App.state.collapsed) fmtCountdown(); }, 20000);
  }

  return { init, render, toggle, fmtCountdown };
})();
