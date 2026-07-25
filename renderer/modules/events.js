'use strict';
// P1-5: Temporary events & rescheduling.
// Events are one-time (by date). A 'reschedule' event marks an original course
// slot as "已调课" on that date and shows the moved course at its new time.
window.App = window.App || {};
App.events = (function () {
  function isoDate(d) {
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }
  const $ = (id) => App.$(id);

  function eventsForDate(date) {
    const ds = isoDate(date);
    return (App.state.temporaryEvents || []).filter((e) => e.date === ds);
  }

  // Merge courses + events for a date into a sorted list of display entries.
  function entriesForDate(date) {
    const courses = App.coursesForDate(date);
    const evs = eventsForDate(date);
    const ds = isoDate(date);
    // A course on THIS date is "rescheduled" if some reschedule event has
    // origDate === this date and targets this course's key. (The moved course
    // itself is displayed on its target date via evs below.)
    const reschedMap = new Map(); // courseKey -> reschedule event
    for (const ev of (App.state.temporaryEvents || [])) {
      if (ev.kind === 'reschedule' && ev.origDate === ds && ev.origCourseKey) {
        reschedMap.set(ev.origCourseKey, ev);
      }
    }
    const out = [];
    for (const c of courses) {
      const key = App.courseKey(c);
      const resched = reschedMap.get(key);
      out.push({
        kind: 'course',
        course: c,
        name: c.name,
        startTime: c.startTime,
        endTime: c.endTime,
        location: c.location,
        instructor: c.instructor,
        rescheduled: !!resched,
        rescheduleTo: resched ? `${resched.startTime}-${resched.endTime}` : null,
      });
    }
    for (const ev of evs) {
      if (ev.kind === 'reschedule') {
        // The moved course shows at the new time (label = original name + ↦).
        out.push({
          kind: 'event',
          event: ev,
          name: `${ev.title || '调课'} ↦`,
          startTime: ev.startTime,
          endTime: ev.endTime,
          location: ev.location || '',
          instructor: '',
          rescheduled: false,
          isMovedCourse: true,
        });
      } else {
        out.push({
          kind: 'event',
          event: ev,
          name: ev.title || '事件',
          startTime: ev.startTime,
          endTime: ev.endTime,
          location: ev.location || '',
          instructor: '',
          rescheduled: false,
        });
      }
    }
    out.sort((a, b) => a.startTime.localeCompare(b.startTime));
    return out;
  }

  // Overlap test for [s1,e1] vs [s2,e2] "HH:mm" strings on the same date.
  function overlaps(s1, e1, s2, e2) {
    return s1 < e2 && s2 < e1;
  }

  // Detect conflicts for a new event on `date` with [start,end].
  function conflicts(date, start, end, ignoreId) {
    const hits = [];
    const courseList = App.coursesForDate(date);
    for (const c of courseList) {
      if (overlaps(start, end, c.startTime, c.endTime)) {
        hits.push(`${c.name} (${c.startTime}-${c.endTime})`);
      }
    }
    for (const ev of eventsForDate(date)) {
      if (ev.id === ignoreId) continue;
      if (overlaps(start, end, ev.startTime, ev.endTime)) {
        hits.push(`${ev.title || '事件'} (${ev.startTime}-${ev.endTime})`);
      }
    }
    return hits;
  }

  function uid() { return 'e' + Date.now() + Math.floor(Math.random() * 1000); }

  async function persist() {
    await App.api.storeSet('temporaryEvents', App.state.temporaryEvents);
  }

  async function addOneTime() {
    const title = $('evTitle').value.trim();
    const date = $('evDate').value;
    const start = $('evStart').value;
    const end = $('evEnd').value;
    const loc = $('evLoc').value.trim();
    if (!title || !date || !start || !end) { alert('请填写标题、日期、起止时间'); return; }
    if (start >= end) { alert('结束时间需晚于开始时间'); return; }
    const d = App.parseLocalDate(date);
    const hits = conflicts(d, start, end);
    if (hits.length && !confirm(`时间冲突: ${hits.join('、')}\n仍然添加?`)) return;
    App.state.temporaryEvents.push({ id: uid(), kind: 'event', title, date, startTime: start, endTime: end, location: loc });
    await persist();
    refreshList();
    App.render && App.render();
    App.checkReminders && App.checkReminders();
  }

  async function addReschedule() {
    const courseName = $('rsCourse').value;
    const targetDate = $('rsDate').value;
    const start = $('rsStart').value;
    const end = $('rsEnd').value;
    const loc = $('rsLoc').value.trim();
    if (!courseName || !targetDate || !start || !end) { alert('请选择课程并填写日期和起止时间'); return; }
    if (start >= end) { alert('结束时间需晚于开始时间'); return; }
    // The course dropdown is populated from the currently selected (source) day;
    // the original slot lives there. rsDate is the TARGET day to move it to.
    const sourceDate = App.state.selectedDate;
    const sourceList = App.coursesForDate(sourceDate);
    const orig = sourceList.find((c) => c.name === courseName);
    if (!orig) { alert('当前所选日期没有此课程，无法调课'); return; }
    const origKey = App.courseKey(orig);
    const dTarget = App.parseLocalDate(targetDate);
    const hits = conflicts(dTarget, start, end);
    if (hits.length && !confirm(`目标日时间冲突: ${hits.join('、')}\n仍然调课?`)) return;
    App.state.temporaryEvents.push({
      id: uid(),
      kind: 'reschedule',
      title: orig.name,
      origDate: isoDate(sourceDate),
      origCourseKey: origKey,
      origStartTime: orig.startTime,
      origEndTime: orig.endTime,
      date: targetDate, // target day where the moved course shows
      startTime: start,
      endTime: end,
      location: loc || orig.location,
    });
    await persist();
    refreshList();
    App.render && App.render();
    App.checkReminders && App.checkReminders();
  }

  async function remove(id) {
    App.state.temporaryEvents = App.state.temporaryEvents.filter((e) => e.id !== id);
    await persist();
    refreshList();
    App.render && App.render();
  }

  function refreshList() {
    const box = $('evList');
    if (!box) return;
    const all = [...(App.state.temporaryEvents || [])].sort((a, b) => (a.date || '').localeCompare(b.date || ''));
    if (!all.length) { box.innerHTML = '<div class="muted small">暂无事件</div>'; return; }
    box.innerHTML = all.map((e) => `
      <div class="ev-item">
        <div class="ev-item-main">
          <span class="ev-tag ${e.kind === 'reschedule' ? 'rs' : 'ev'}">${e.kind === 'reschedule' ? '调课' : '事件'}</span>
          <span class="ev-name">${App.escapeHtml(e.title)}</span>
          <span class="ev-when">${e.date} ${e.startTime}-${e.endTime}</span>
          ${e.location ? `<span class="ev-loc">📍 ${App.escapeHtml(e.location)}</span>` : ''}
        </div>
        <button class="icon-btn ev-del" data-id="${e.id}" title="删除">✕</button>
      </div>`).join('');
    box.querySelectorAll('.ev-del').forEach((b) => b.addEventListener('click', () => remove(b.dataset.id)));
  }

  // Populate the "reschedule" course dropdown from the currently selected date.
  function refreshCourseOptions() {
    const sel = $('rsCourse');
    if (!sel) return;
    const list = App.coursesForDate(App.state.selectedDate);
    const names = [...new Set(list.map((c) => c.name))];
    sel.innerHTML = names.length
      ? names.map((n) => `<option value="${App.escapeHtml(n)}">${App.escapeHtml(n)}</option>`).join('')
      : '<option value="">(该日无课程)</option>';
    // Default the reschedule date to the selected day.
    if (!$('rsDate').value) {
      const p = (n) => String(n).padStart(2, '0');
      const d = App.state.selectedDate;
      $('rsDate').value = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    }
  }

  function init() {
    $('evAdd').addEventListener('click', addOneTime);
    $('rsAdd').addEventListener('click', addReschedule);
    $('rsDate').addEventListener('change', refreshCourseOptions);
    // Refresh course options when the selected day changes.
    App.onDayChanged && App.onDayChanged(refreshCourseOptions);
    refreshList();
  }

  return { init, entriesForDate, refreshList, refreshCourseOptions, conflicts };
})();
