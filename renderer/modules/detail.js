'use strict';
// P1-7: Rich course information — detail popover on card click.
// Shows parsed fields + editable notes / material link, persisted per course name.
window.App = window.App || {};
App.detail = (function () {
  let current = null;

  function weeksLabel(ws) {
    if (!ws || !ws.length) return '';
    if (ws.length > 6) return `第 ${ws[0]}-${ws[ws.length - 1]} 周`;
    return `第 ${ws.join(',')} 周`;
  }

  function open(course) {
    current = course;
    const extras = (App.state.courseExtras || {})[course.name] || {};
    const $ = App.$;
    $('dName').textContent = course.name;
    $('dInstr').textContent = course.instructor || '—';
    $('dLoc').textContent = course.location || '未排地点';
    $('dPeriod').textContent = `第${course.startPeriod}${course.endPeriod !== course.startPeriod ? '-' + course.endPeriod : ''}节`;
    $('dTime').textContent = `${course.startTime}-${course.endTime}`;
    $('dWeeks').textContent = weeksLabel(course.weeks);
    $('dCredits').textContent = course.credits || '—';
    $('dNotes').value = extras.notes || '';
    $('dLink').value = extras.materialLink || '';
    $('detail').classList.remove('hidden');
    setTimeout(() => $('dNotes').focus(), 0);
  }

  function close() {
    const el = App.$('detail');
    if (el) el.classList.add('hidden');
    current = null;
  }

  async function save() {
    if (!current) return;
    const extras = { ...(App.state.courseExtras || {}) };
    extras[current.name] = {
      notes: App.$('dNotes').value,
      materialLink: App.$('dLink').value,
    };
    App.state.courseExtras = extras;
    await App.api.storeSet('courseExtras', extras);
    close();
    App.render && App.render();
  }

  function init() {
    const $ = App.$;
    $('dClose').addEventListener('click', close);
    $('dSave').addEventListener('click', save);
    // Click outside the card content closes.
    $('detail').addEventListener('click', (e) => {
      if (e.target.id === 'detail') close();
    });
    // Wire card clicks at delegation level (course list).
    const list = $('courseList');
    if (list) {
      list.addEventListener('click', (e) => {
        const card = e.target.closest('.course');
        if (!card || card.classList.contains('empty-day')) return;
        const key = card.dataset.key;
        const c = App.coursesForDate(App.state.selectedDate).find((x) => App.courseKey(x) === key);
        if (c) open(c);
      });
    }
  }

  return { init, open, close, save };
})();
