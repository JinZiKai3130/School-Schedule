'use strict';

// Surface any uncaught errors to the DevTools console (open with F12).
window.addEventListener('error', (e) => console.error('renderer error:', e.error || e.message));
window.addEventListener('unhandledrejection', (e) => console.error('unhandled rejection:', e.reason));

// `api` is exposed on the global scope by preload.js via contextBridge;
// do not redeclare it with const (that throws "already declared").

// Shared namespace for renderer modules.
window.App = window.App || {};

const DOW_CN = ['周日', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];

const state = {
  courses: [],
  temporaryEvents: [],
  courseExtras: {},
  selectedDate: dayStart(new Date()),
  settings: {
    reminderMinutes: [10, 5],
    semesterStart: '',
    opacity: 0.92,
    alwaysOnTop: true,
    launchAtStartup: false,
    theme: 'light',
    customColors: null,
  },
  collapsed: false,
  reminded: new Set(),
  remindedDay: -1,
  nowOverride: null,
  _dayChangedCbs: [],
};

// ---------- helpers (exposed on App) ----------
function nowTime() {
  return state.nowOverride ? new Date(state.nowOverride) : new Date();
}
function toLocalDateTimeInput(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
function dayStart(d) {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  return x;
}
function dowMon(date) {
  const g = date.getDay();
  return g === 0 ? 7 : g;
}
function parseTime(t) {
  const [h, m] = String(t).split(':').map(Number);
  return [h || 0, m || 0];
}
function dateAtTime(date, time) {
  const [h, m] = parseTime(time);
  const d = new Date(date);
  d.setHours(h, m, 0, 0);
  return d;
}
function fmtDate(date) {
  const m = date.getMonth() + 1;
  const d = date.getDate();
  return `${m}月${d}日 ${DOW_CN[date.getDay()]}`;
}
function parseLocalDate(str) {
  if (!str) return null;
  const m = String(str).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return null;
  return new Date(+m[1], +m[2] - 1, +m[3], 0, 0, 0, 0);
}
function currentTeachingWeek(date) {
  const start = state.settings.semesterStart;
  if (!start) return null;
  const s = dayStart(parseLocalDate(start) || new Date(start));
  const diff = (dayStart(date) - s) / 86400000;
  if (diff < 0) return 0;
  return Math.floor(diff / 7) + 1;
}
function statusOf(course, now, date) {
  const s = dateAtTime(date, course.startTime);
  const e = dateAtTime(date, course.endTime);
  if (now >= e) return 'done';
  if (now >= s) return 'in-progress';
  return 'upcoming';
}
function coursesForDate(date) {
  const dow = dowMon(date);
  const week = currentTeachingWeek(date);
  const preview = week === null || week === 0;
  const list = state.courses.filter(
    (c) => c.dayOfWeek === dow && (preview || c.weeks.includes(week))
  );
  list.sort((a, b) => a.startTime.localeCompare(b.startTime));
  return list;
}
function courseKey(c) {
  return `${c.name}|${c.dayOfWeek}|${c.startPeriod}-${c.endPeriod}`;
}
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (m) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[m]);
}

// ---------- expose App ----------
Object.assign(App, {
  state,
  api,
  $: (id) => document.getElementById(id),
  nowTime, dayStart, dowMon, parseTime, dateAtTime, fmtDate, parseLocalDate,
  currentTeachingWeek, statusOf, coursesForDate, courseKey, escapeHtml,
  render, checkReminders, shiftDay, today,
  applyOpacity,
  onDayChanged: (cb) => state._dayChangedCbs.push(cb),
  notifyDayChanged: () => state._dayChangedCbs.forEach((cb) => { try { cb(); } catch (_) {} }),
  // entriesForDate is provided by App.events (loaded before renderer.js).
  get entriesForDate() { return App.events ? App.events.entriesForDate : coursesForDate; },
});

// ---------- rendering ----------
function render() {
  const date = state.selectedDate;
  const todayD = dayStart(nowTime());
  const isToday = +date === +todayD;

  App.$('dateLabel').textContent = isToday ? `今天 ${fmtDate(date)}` : fmtDate(date);
  updateDevBadge();
  updateDevDebug();

  // Collapsed mode: only the slim bar.
  if (state.collapsed) {
    App.$('emptyState').classList.add('hidden');
    App.$('schedule').classList.add('hidden');
    App.collapse && App.collapse.render();
    return;
  }
  App.collapse && App.collapse.render();

  const list = (App.entriesForDate)(date);
  const week = currentTeachingWeek(date);
  let weekText;
  if (week === null) weekText = '未设置学期起始';
  else if (week === 0) weekText = '学期前 · 预览';
  else weekText = `第 ${week} 周`;
  App.$('weekLabel').textContent = weekText;
  App.$('dayLabel').textContent = isToday ? '今日课表' : '查看';

  if (state.courses.length === 0 && list.length === 0) {
    App.$('emptyState').classList.remove('hidden');
    App.$('schedule').classList.add('hidden');
    return;
  }
  App.$('emptyState').classList.add('hidden');
  App.$('schedule').classList.remove('hidden');

  const now = nowTime();
  const ul = App.$('courseList');
  ul.innerHTML = '';
  if (list.length === 0) {
    const li = document.createElement('li');
    li.className = 'course empty-day';
    li.innerHTML = '<div class="info" style="text-align:center;color:var(--muted)">这一天没有课程<br><small>使用 ‹ › 查看其他日期</small></div>';
    ul.appendChild(li);
    return;
  }
  for (const e of list) {
    const li = document.createElement('li');
    if (e.kind === 'course' && e.rescheduled) {
      li.className = 'course done rescheduled';
      li.dataset.key = e.course ? courseKey(e.course) : '';
      li.innerHTML = cardHtml(e, '已调课', date, now, isToday, true);
    } else if (e.kind === 'course') {
      const st = isToday ? statusOf(e.course, now, date) : 'upcoming';
      li.className = `course ${st}`;
      li.dataset.key = courseKey(e.course);
      li.innerHTML = cardHtml(e, st === 'in-progress' ? '进行中' : st === 'upcoming' ? '待上' : '已结束', date, now, isToday, false);
    } else {
      // event or moved course
      const st = isToday ? eventStatus(e, now, date) : 'upcoming';
      li.className = `course ${st} event-card`;
      li.dataset.key = e.event ? e.event.id : '';
      const tag = e.isMovedCourse ? '调课' : '事件';
      li.innerHTML = eventCardHtml(e, st === 'in-progress' ? '进行中' : st === 'upcoming' ? '待上' : '已结束', tag);
    }
    ul.appendChild(li);
  }
}

function eventStatus(e, now, date) {
  const s = dateAtTime(date, e.startTime);
  const en = dateAtTime(date, e.endTime);
  if (now >= en) return 'done';
  if (now >= s) return 'in-progress';
  return 'upcoming';
}

function cardHtml(e, badge, date, now, isToday, rescheduled) {
  const c = e.course;
  const periodTxt = `第${c.startPeriod}${c.endPeriod !== c.startPeriod ? '-' + c.endPeriod : ''}节 · ${c.startTime}-${c.endTime}`;
  const extra = (state.courseExtras || {})[c.name];
  const noteDot = extra && (extra.notes || extra.materialLink) ? ' 📝' : '';
  return `
    <div class="strip"></div>
    <div class="info">
      <div class="top">
        <span class="name">${escapeHtml(c.name)}${noteDot}</span>
        <span class="badge">${badge}</span>
      </div>
      <div class="time">${periodTxt}${rescheduled && e.rescheduleTo ? ` · 已调至 ${e.rescheduleTo}` : ''}</div>
      <div class="loc">📍 ${escapeHtml(c.location || '未排地点')} · ${escapeHtml(c.instructor || '')}</div>
    </div>`;
}

function eventCardHtml(e, badge, tag) {
  return `
    <div class="strip"></div>
    <div class="info">
      <div class="top">
        <span class="name">${escapeHtml(e.name)} <span class="ev-tag ${e.isMovedCourse ? 'rs' : 'ev'}">${tag}</span></span>
        <span class="badge">${badge}</span>
      </div>
      <div class="time">${e.startTime}-${e.endTime}</div>
      <div class="loc">📍 ${escapeHtml(e.location || '未排地点')}</div>
    </div>`;
}

function highlightCourse(key) {
  if (!key) return;
  const el = document.querySelector(`.course[data-key="${cssEscape(key)}"]`);
  if (!el) return;
  el.scrollIntoView({ block: 'center', behavior: 'smooth' });
  el.classList.add('highlight');
  setTimeout(() => el.classList.remove('highlight'), 2600);
}
function cssEscape(s) {
  return window.CSS && CSS.escape ? CSS.escape(s) : s.replace(/["\\]/g, '\\$&');
}

// ---------- dev: simulated clock ----------
function updateDevBadge() {
  const badge = App.$('devBadge');
  if (!badge) return;
  if (state.nowOverride) {
    const d = new Date(state.nowOverride);
    const p = (n) => String(n).padStart(2, '0');
    App.$('devClock').textContent = `${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
    badge.classList.remove('hidden');
  } else {
    badge.classList.add('hidden');
  }
}
function updateDevDebug() {
  const el = App.$('devDebug');
  if (!el) return;
  const d = state.selectedDate;
  const now = nowTime();
  const p = (n) => String(n).padStart(2, '0');
  const iso = (x) => `${x.getFullYear()}-${p(x.getMonth() + 1)}-${p(x.getDate())}T${p(x.getHours())}:${p(x.getMinutes())}`;
  const matched = (App.entriesForDate)(d);
  const names = matched.map((e) => `[d${e.course ? e.course.dayOfWeek : 'E'} ${e.startTime}] ${e.name}`).join(' / ') || '(none)';
  el.textContent =
    `selectedDate = ${iso(d)}\n` +
    `dowMon = ${dowMon(d)}\n` +
    `now = ${iso(now)} (override: ${state.nowOverride ? 'ON' : 'off'})\n` +
    `semesterStart = ${state.settings.semesterStart || '(none)'}  week = ${currentTeachingWeek(d)}\n` +
    `entries = ${matched.length} / courses ${state.courses.length} / events ${state.temporaryEvents.length}\n` +
    `→ ${names}`;
}
function applyDevNow(value) {
  if (!value) {
    state.nowOverride = null;
  } else {
    const d = new Date(value);
    if (Number.isNaN(+d)) { alert('时间格式无效'); return; }
    state.nowOverride = +d;
  }
  state.selectedDate = dayStart(nowTime());
  state.reminded.clear();
  render();
  checkReminders();
}

// ---------- reminders ----------
function resetRemindedIfNewDay(now) {
  const day = now.getDate();
  if (day !== state.remindedDay) {
    state.reminded.clear();
    state.remindedDay = day;
  }
}
function checkReminders() {
  const now = nowTime();
  resetRemindedIfNewDay(now);
  const today = dayStart(now);
  const list = (App.entriesForDate)(today);
  const thresholds = [...state.settings.reminderMinutes].sort((a, b) => b - a);

  for (const e of list) {
    if (e.kind === 'course' && e.rescheduled) continue; // original slot moved
    if (!e.startTime || !e.endTime) continue;
    const start = dateAtTime(today, e.startTime);
    const end = dateAtTime(today, e.endTime);
    if (now >= end) continue;
    const minsUntilStart = (start - now) / 60000;
    const key0 = e.kind === 'event' ? (e.event && e.event.id) : courseKey(e.course);
    for (const t of thresholds) {
      const key = `${key0}|${t}`;
      if (state.reminded.has(key)) continue;
      if (minsUntilStart <= t && minsUntilStart > -0.5) {
        const mins = Math.max(1, Math.round(minsUntilStart));
        const title = `${e.name} 即将开始`;
        const body = `${mins} 分钟后开始 · ${e.location || '未排地点'} · ${e.startTime}-${e.endTime}`;
        api.notify(title, body, key0);
        state.reminded.add(key);
      }
    }
  }
}

// ---------- navigation ----------
function shiftDay(delta) {
  const d = new Date(state.selectedDate);
  d.setDate(d.getDate() + delta);
  state.selectedDate = dayStart(d);
  App.notifyDayChanged();
  render();
}
function today() {
  state.selectedDate = dayStart(nowTime());
  App.notifyDayChanged();
  render();
}

// ---------- import (PDF) ----------
async function handleParseResult(result) {
  if (!result || result.canceled) return;
  if (result.error) { alert('解析失败: ' + result.error); return; }
  if (result.courses) {
    state.courses = result.courses;
    state.reminded.clear();
    App.notifyDayChanged();
    render();
    checkReminders();
  }
}
async function onPickClick() {
  try { await handleParseResult(await api.pickAndParsePdf()); }
  catch (e) { console.error(e); alert('打开文件失败: ' + (e && e.message ? e.message : e)); }
}
async function onDrop(e) {
  e.preventDefault();
  App.$('dropzone').classList.remove('dragover');
  const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
  if (!file) return;
  let filePath = api.pathForFile(file);
  if (!filePath && 'path' in file) filePath = file.path;
  if (!filePath) { await onPickClick(); return; }
  try { await handleParseResult(await api.parsePdfPath(filePath)); }
  catch (e) { console.error(e); alert('导入失败: ' + (e && e.message ? e.message : e)); }
}

// ---------- settings ----------
async function loadSettings() {
  const keys = ['reminderMinutes', 'semesterStart', 'opacity', 'alwaysOnTop', 'launchAtStartup', 'theme', 'customColors'];
  for (const k of keys) state.settings[k] = await api.storeGet(k);
  state.settings.launchAtStartup = await api.getStartup();
  state.temporaryEvents = (await api.storeGet('temporaryEvents')) || [];
  state.courseExtras = (await api.storeGet('courseExtras')) || {};
  state.collapsed = await api.storeGet('collapsed');
  syncSettingsUI();
  App.themes && App.themes.apply();
  applyOpacity(state.settings.opacity);
  App.events && App.events.refreshList();
}
function syncSettingsUI() {
  App.$('reminderMinutes').value = (state.settings.reminderMinutes || []).join(', ');
  App.$('semesterStart').value = state.settings.semesterStart || '';
  App.$('opacity').value = state.settings.opacity;
  App.$('opacityVal').textContent = Math.round(state.settings.opacity * 100) + '%';
  App.$('alwaysOnTop').checked = !!state.settings.alwaysOnTop;
  App.$('launchAtStartup').checked = !!state.settings.launchAtStartup;
  App.themes && App.themes.syncUI();
}
function applyOpacity(v) {
  document.documentElement.style.setProperty('--opacity', v);
  // Blend the theme bg with the opacity (semi-transparent window).
  const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  const app = document.querySelector('.app');
  if (app) app.style.background = bg ? hexToRgba(bg, v) : `rgba(255,255,255,${v})`;
}
function hexToRgba(c, a) {
  const m = c.match(/^#([0-9a-f]{6})$/i);
  if (!m) return c;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
async function saveReminderMinutes() {
  const raw = App.$('reminderMinutes').value.split(/[,\s]+/).map((x) => parseInt(x, 10)).filter((x) => Number.isFinite(x) && x >= 0);
  state.settings.reminderMinutes = raw.length ? raw : [10];
  await api.storeSet('reminderMinutes', state.settings.reminderMinutes);
  state.reminded.clear();
}
async function saveSemesterStart() {
  state.settings.semesterStart = App.$('semesterStart').value || '';
  await api.storeSet('semesterStart', state.settings.semesterStart);
  render();
}
async function saveOpacity() {
  state.settings.opacity = parseFloat(App.$('opacity').value);
  await api.storeSet('opacity', state.settings.opacity);
  App.$('opacityVal').textContent = Math.round(state.settings.opacity * 100) + '%';
  applyOpacity(state.settings.opacity);
}
async function saveAlwaysOnTop() {
  state.settings.alwaysOnTop = App.$('alwaysOnTop').checked;
  await api.storeSet('alwaysOnTop', state.settings.alwaysOnTop);
  api.toggleAlwaysOnTop(state.settings.alwaysOnTop);
}
async function saveLaunchAtStartup() {
  state.settings.launchAtStartup = App.$('launchAtStartup').checked;
  await api.setStartup(state.settings.launchAtStartup);
}

// Re-sync all module UIs after an import.
App.modules = {
  syncAll: () => {
    syncSettingsUI();
    App.themes && App.themes.apply();
    App.events && App.events.refreshList();
  },
};

// ---------- boot ----------
async function init() {
  // Window controls
  // Window controls: red = hide to tray (keep running), tray menu = quit.
  App.$('btnClose').addEventListener('click', () => api.hideToTray());
  App.$('btnMin').addEventListener('click', () => api.minimizeWindow());
  App.$('btnTop').addEventListener('click', () => {
    const next = !state.settings.alwaysOnTop;
    state.settings.alwaysOnTop = next;
    App.$('alwaysOnTop').checked = next;
    saveAlwaysOnTop();
  });

  App.$('prevDay').addEventListener('click', () => shiftDay(-1));
  App.$('nextDay').addEventListener('click', () => shiftDay(1));
  App.$('todayBtn').addEventListener('click', today);

  App.$('settingsBtn').addEventListener('click', () => App.$('settings').classList.toggle('hidden'));
  App.$('closeSettings').addEventListener('click', () => App.$('settings').classList.add('hidden'));

  App.$('btnTray').addEventListener('click', () => api.hideToTray());

  App.$('pickBtn').addEventListener('click', onPickClick);
  App.$('reimportBtn').addEventListener('click', onPickClick);

  const dz = App.$('dropzone');
  dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
  dz.addEventListener('drop', onDrop);

  App.$('reminderMinutes').addEventListener('change', saveReminderMinutes);
  App.$('semesterStart').addEventListener('change', saveSemesterStart);
  App.$('opacity').addEventListener('input', saveOpacity);
  App.$('alwaysOnTop').addEventListener('change', saveAlwaysOnTop);
  App.$('launchAtStartup').addEventListener('change', saveLaunchAtStartup);

  // Dev tools
  App.$('devApply').addEventListener('click', () => applyDevNow(App.$('devNow').value));
  App.$('devReset').addEventListener('click', () => { App.$('devNow').value = ''; applyDevNow(''); });
  App.$('devClearReminded').addEventListener('click', () => {
    state.reminded.clear(); state.remindedDay = -1; render(); alert('提醒记录已清除');
  });
  App.$('devBadge').addEventListener('click', () => { App.$('devNow').value = ''; applyDevNow(''); });

  api.onFocusCourse((key) => {
    if (key) {
      state.selectedDate = dayStart(nowTime());
      App.notifyDayChanged();
      render();
      highlightCourse(key);
    }
  });

  // Modules
  App.themes && App.themes.init();
  App.detail && App.detail.init();
  App.collapse && App.collapse.init();
  App.events && App.events.init();
  App.io && App.io.init();
  App.shortcuts && App.shortcuts.init();

  // Load persisted data
  await loadSettings();
  state.courses = (await api.storeGet('courses')) || [];
  App.notifyDayChanged();
  render();
  checkReminders();

  setInterval(render, 60000);
  setInterval(checkReminders, 20000);
}

document.addEventListener('DOMContentLoaded', () => {
  init().catch((e) => console.error('init failed:', e));
});
