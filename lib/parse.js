'use strict';

const fs = require('fs');
const path = require('path');

const pdfjs = require('pdfjs-dist/build/pdf.js');

// SJTU standard undergraduate period -> clock times.
// Source: 上海交通大学学生上课时间表 (aligned with pdf-handler.py).
const PERIOD_TIMES = {
  1: { start: '08:00', end: '08:45' },
  2: { start: '08:55', end: '09:40' },
  3: { start: '10:00', end: '10:45' },
  4: { start: '10:55', end: '11:40' },
  5: { start: '12:00', end: '12:45' },
  6: { start: '12:55', end: '13:40' },
  7: { start: '14:00', end: '14:45' },
  8: { start: '14:55', end: '15:40' },
  9: { start: '16:00', end: '16:45' },
  10: { start: '16:55', end: '17:40' },
  11: { start: '18:00', end: '18:45' },
  12: { start: '18:55', end: '19:40' },
  13: { start: '20:00', end: '20:45' },
  14: { start: '20:55', end: '21:40' },
};

// Day-of-week header text -> 1..7. Tolerant of Mon/Monday/星期一 etc.
const DAY_HEADERS = [
  { re: /^星?期一$|^周一$|^Mon(day)?$/i, day: 1 },
  { re: /^星?期二$|^周二$|^Tue(sday)?$/i, day: 2 },
  { re: /^星?期三$|^周三$|^Wed(nesday)?$/i, day: 3 },
  { re: /^星?期四$|^周四$|^Thu(rsday)?$/i, day: 4 },
  { re: /^星?期五$|^周五$|^Fri(day)?$/i, day: 5 },
  { re: /^星?期六$|^周六$|^Sat(urday)?$/i, day: 6 },
  { re: /^星?期日$|^星?期天$|^周日$|^Sun(day)?$/i, day: 7 },
];

function headerToDay(text) {
  for (const h of DAY_HEADERS) if (h.re.test(text.trim())) return h.day;
  return null;
}

// Parse a "weeks" string like "1-16周", "2-16周", "4周,8周,12周,15周", "1-16周 单周"
function parseWeeks(raw) {
  let s = raw.replace(/周/g, '').trim();
  let oddOnly = false, evenOnly = false;
  if (/单/.test(s)) { oddOnly = true; s = s.replace(/单/g, ''); }
  if (/双/.test(s)) { evenOnly = true; s = s.replace(/双/g, ''); }
  s = s.replace(/[，,、\s]+/g, ',').replace(/,+$/, '').replace(/^,+/, '');
  let weeks = [];
  for (const part of s.split(',').filter(Boolean)) {
    const m = part.match(/^(\d+)\s*-\s*(\d+)$/);
    if (m) {
      let a = +m[1], b = +m[2];
      for (let w = a; w <= b; w++) weeks.push(w);
    } else if (/^\d+$/.test(part)) {
      weeks.push(+part);
    }
  }
  if (oddOnly) weeks = weeks.filter((w) => w % 2 === 1);
  if (evenOnly) weeks = weeks.filter((w) => w % 2 === 0);
  return [...new Set(weeks)].sort((a, b) => a - b);
}

// Course-type markers that trail a course name (◇理论 ●实验 ☆课设 ○实习 ★上机 ▲其他).
const MARKERS = '◇●☆○★▲';

async function extractPages(filePath) {
  const data = new Uint8Array(fs.readFileSync(filePath));
  const cMapUrl =
    path.join(path.dirname(require.resolve('pdfjs-dist/build/pdf.js')), '..', 'cmaps') + path.sep;
  const doc = await pdfjs.getDocument({
    data,
    cMapUrl,
    cMapPacked: true,
    isEvalSupported: false,
    useSystemFonts: true,
  }).promise;
  const pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const page = await doc.getPage(i);
    const viewport = page.getViewport({ scale: 1 });
    const s = viewport.transform;
    const content = await page.getTextContent();
    const items = content.items.map((it) => {
      const px = it.transform[4];
      const py = it.transform[5];
      // Apply the page viewport transform (handles rotated pages) -> device space
      // where x grows right and y grows down (top-left origin). it.width is the
      // text run's horizontal advance in device space (scale 1).
      const left = s[0] * px + s[2] * py + s[4];
      const top = s[1] * px + s[3] * py + s[5];
      return { str: it.str, x: left, top, width: it.width };
    });
    pages.push({ width: viewport.width, height: viewport.height, items });
  }
  await doc.destroy();
  return pages;
}

// Match the structured course line, anchored on "(N-M节)" and "/学分:N".
const COURSE_RE = /(?<name>.*?)\((?<sp>\d+)(?:-(?<ep>\d+))?节\)(?<weeks>[^/]+)\/(?<body>.*?)\/学分:(?<credit>\d+(?:\.\d+)?)/gs;

function parsePage(page) {
  const { items } = page;
  // Locate the weekday header row to build column bounds.
  const headerItems = [];
  for (const it of items) {
    const d = headerToDay(it.str);
    if (d != null) headerItems.push({ x: it.x, top: it.top, width: it.width, day: d });
  }
  if (headerItems.length === 0) return [];
  const headerBottom = Math.max(...headerItems.map((h) => h.top)) + 4; // a little slack
  // Each weekday header is centered in its column, so the true column dividers
  // are the MIDPOINTS between consecutive header CENTERS (using the header's
  // left edge + width/2). Using the header left-edge directly (as a previous
  // version did) is off by ~half a column and shifts every course one day left.
  const cols = headerItems
    .filter((h, idx, arr) => idx === arr.findIndex((o) => o.day === h.day))
    .map((h) => ({ center: h.x + (h.width || 0) / 2, day: h.day }))
    .sort((a, b) => a.center - b.center);
  const mids = [];
  for (let i = 0; i < cols.length - 1; i++) mids.push((cols[i].center + cols[i + 1].center) / 2);
  // Estimate the first column's left edge so items in the 节次/label column to
  // the left (上午/中午/下午/晚上, row numbers) are excluded.
  const firstLeft = cols.length ? 2 * cols[0].center - mids[0] : 0;
  const dayOf = (x) => {
    if (x < firstLeft) return null; // not a day column (节次 / section labels)
    for (let i = 0; i < mids.length; i++) if (x < mids[i]) return cols[i].day;
    return cols[cols.length - 1].day;
  };

  const byDay = new Map();
  for (const it of items) {
    if (it.top < headerBottom) continue; // skip title + header band
    const d = dayOf(it.x);
    if (d == null) continue;
    if (!byDay.has(d)) byDay.set(d, []);
    byDay.get(d).push(it);
  }

  const courses = [];
  for (const [day, list] of byDay) {
    list.sort((a, b) => Math.round(a.top / 3) - Math.round(b.top / 3) || a.x - b.x);
    const joined = list.map((w) => w.str).join('');
    let last = 0;
    for (const m of joined.matchAll(COURSE_RE)) {
      // Strip a trailing course-type marker (◇●☆○★▲) and stray punctuation.
      const name = (m.groups.name || '').trim().replace(new RegExp('[' + MARKERS + ']+$'), '').trim();
      const startPeriod = +m.groups.sp;
      const endPeriod = m.groups.ep != null ? +m.groups.ep : startPeriod;
      const weeks = parseWeeks(m.groups.weeks);
      const body = m.groups.body || '';
      const loc = body.match(/场地[:：]([^/]+)/);
      const tch = body.match(/教师[:：]([^/]+)/);
      const startTime = PERIOD_TIMES[startPeriod]?.start || '';
      const endTime = PERIOD_TIMES[endPeriod]?.end || '';
      courses.push({
        name,
        instructor: tch ? tch[1].trim() : '',
        location: loc ? loc[1].trim() : '',
        weeks,
        dayOfWeek: day,
        startPeriod,
        endPeriod,
        startTime,
        endTime,
        credits: m.groups.credit,
      });
      last = m.index + m[0].length;
    }
  }
  return courses;
}

async function extractCourses(filePath) {
  if (!fs.existsSync(filePath)) throw new Error('File does not exist: ' + filePath);
  const pages = await extractPages(filePath);
  const all = [];
  for (const page of pages) all.push(...parsePage(page));
  // De-duplicate identical courses (a course may repeat across pages/merges).
  const seen = new Set();
  const unique = [];
  for (const c of all) {
    const key = `${c.name}|${c.dayOfWeek}|${c.startPeriod}-${c.endPeriod}|${c.weeks.join(',')}`;
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push(c);
  }
  unique.sort((a, b) => a.dayOfWeek - b.dayOfWeek || a.startPeriod - b.startPeriod);
  return unique;
}

module.exports = { extractCourses, PERIOD_TIMES, parseWeeks };
