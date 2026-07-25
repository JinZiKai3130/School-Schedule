# SJTU Class Notify

A small, always-on-top desktop window for SJTU students. Import a semester class
schedule PDF, automatically parse it into structured courses, view the daily
schedule, and get a system notification before each class starts. Fully offline —
no login, no cloud sync.

## Features

- **PDF import & parsing** — drag-and-drop or click to import an SJTU schedule PDF.
  The parser uses `pdf.js` to extract positioned text and reconstructs the
  period × weekday grid table that SJTU's `jwc.sjtu.edu.cn` schedule exports use.
  Parsed courses are stored locally, so you only import once.
- **Schedule display** — frameless, semi-transparent, always-on-top, draggable
  window. Shows today's classes by default; browse days with ‹ ›. Each course is
  a card with a colored status strip: **upcoming** (blue) / **in progress**
  (green) / **finished** (grey).
- **Class reminders** — a background timer checks the time against today's
  schedule. When a class is within a reminder threshold, a system notification is
  shown: `[Course] 即将开始 · X 分钟后开始 · [Location] · [time]`. Supports multiple
  thresholds (default `10, 5` minutes). Clicking the notification focuses the
  window and highlights the course.
- **Settings** — reminder minutes, semester start date (to compute the current
  teaching week), window opacity, always-on-top toggle, launch-at-login.

### Enhancements
- **Themes (P1-6)** — preset schemes (浅色 / 深色 / 莎兰迪 / 赛博朋克 / 护眼绿 / 跟随系统) via CSS variables, plus custom primary/background color pickers.
- **Rich course info (P1-7)** — click a course card to open a detail popover with all parsed fields and editable notes / material link (persisted per course name; a 📝 dot marks courses with notes).
- **Collapse / minimize + tray (P1-8)** — a slim title-bar mode showing a live countdown to the next class, a system-tray icon (show/hide/quit), and a global **Ctrl+Shift+S** show/hide shortcut. The red dot hides to tray; quit via the tray menu.
- **Temporary events & rescheduling (P1-5)** — add one-time events (lectures, meetings) on any date/time, or move an existing course to a new time. Moving creates a reschedule event and labels the original slot "已调课"; conflict detection warns on time overlaps with courses or other events.
- **Import / Export (P2-10)** — export the full schedule as JSON backup or an Excel table; capture a weekly grid as a PNG (via `html2canvas`); restore from JSON/Excel.
- **Keyboard shortcuts (P2-14)** — global `Ctrl+Shift+S` (show/hide); in-app `←/→` day nav, `T` today, `S` toggle settings, `Esc` close popovers (disabled while typing in inputs).
- **Dev clock** — a settings panel to simulate "now" for testing reminders/statuses without waiting.

## Install & run

```bash
npm install
npm start
```

Requires Node 18+ and a display (the app is an Electron GUI). On Windows/macOS
just double-click the packaged app after building.

## Build a distributable

```bash
npm run build
```

Produces installers in `dist/` (NSIS on Windows, dmg on macOS, AppImage on Linux)
via `electron-builder`.

## How parsing works

SJTU's schedule PDF is a **landscape grid table**: rows = periods 1–14, columns =
星期一..星期日. Each non-empty cell contains a course block shaped like:

```
课程名◇
(N-M节)A-B周/校区:闵行/场地:东中院3-104/教师:王世勇/课程标记:主修/选课备注:.../学分:5
```

The parser (`lib/parse.js`) does the following:

1. `pdf.js` `getTextContent()` returns text items with their PDF coordinates.
   Because the page is rotated 90°, each item's position is run through the page
   viewport transform to get correct on-screen `(left, top)`.
2. CID (Chinese) fonts need CMap files, so `cMapUrl` / `cMapPacked` are pointed at
   `pdfjs-dist/cmaps`.
3. The weekday header row gives the column left-edges → each item is bucketed
   into a day (Mon..Sun → 1..7). The title/header band is filtered out.
4. Per day column, items are sorted by `(round(top/3), left)` and joined; a single
   regex anchored on `(N-M节)` … `/学分:N` extracts name, period range, weeks,
   location, and teacher. Long course names that wrap across lines are recovered
   correctly because the delimiter is the structured `节)` / `/学分:` line, not the
   name itself.
5. Weeks support ranges (`1-16周`), lists (`4周,8周,12周,15周`), and odd/even
   suffixes (`单周` / `双周`). Periods are mapped to standard SJTU clock times via
   the `PERIOD_TIMES` table in `lib/parse.js` (editable).

Each course is normalized to:

```json
{
  "name": "物理学引论（荣誉）II",
  "instructor": "王世勇",
  "location": "东中院3-104",
  "weeks": [1,2,...,16],
  "dayOfWeek": 4,
  "startPeriod": 1,
  "endPeriod": 2,
  "startTime": "08:00",
  "endTime": "09:40",
  "credits": "5"
}
```

## Project layout

```
.
├── main.js              # Electron main process: window, tray, global shortcut, ipc, store, import/export
├── preload.js           # contextBridge API exposed to the renderer
├── lib/parse.js         # pdf.js text extraction + SJTU grid parser
├── renderer/
│   ├── index.html
│   ├── style.css
│   ├── renderer.js       # core: render, nav, reminders, settings, boot
│   └── modules/
│       ├── themes.js     # P1-6 theme presets + custom colors
│       ├── detail.js     # P1-7 course detail popover
│       ├── collapse.js   # P1-8 collapse mode + countdown
│       ├── events.js     # P1-5 temporary events & rescheduling
│       ├── io.js         # P2-10 import / export (incl. weekly image)
│       └── shortcuts.js  # P2-14 in-app keyboard shortcuts
├── assets/icon.png
└── package.json
```

## Configuration & data

All data is stored as JSON in Electron's `userData` directory (`config.json`):
`courses`, `temporaryEvents`, `courseExtras`, `reminderMinutes`,
`semesterStart`, `alwaysOnTop`, `opacity`, `launchAtStartup`, `windowBounds`,
`theme`, `customColors`, `collapsed`, `expandedBounds`. Use Settings →
导入/导出 for a full JSON backup.

## Notes

- The `PERIOD_TIMES` table in `lib/parse.js` reflects the SJTU standard
  undergraduate clock schedule; edit it if your campus/term differs.
- `semesterStart` should be the **Monday of week 1** so the current teaching week
  can be computed. If unset, all weeks are shown (no week filtering).
- Windows notifications require the `AppUserModelId`, which is set in `main.js`.
