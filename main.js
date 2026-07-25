'use strict';

const { app, BrowserWindow, ipcMain, dialog, Notification, nativeImage, Tray, Menu, globalShortcut } = require('electron');
const path = require('path');
const fs = require('fs');
const { extractCourses } = require('./lib/parse.js');

// Windows needs an explicit AppUserModelID for notifications to show the app name.
if (process.platform === 'win32') {
  app.setAppUserModelId('com.sjtu.classnotify');
}

// --- Tiny JSON store (no external dependency) ---
const STORE_PATH = path.join(app.getPath('userData'), 'config.json');
const DEFAULTS = {
  courses: [],
  reminderMinutes: [10, 5],
  semesterStart: '',
  alwaysOnTop: true,
  opacity: 0.92,
  launchAtStartup: false,
  windowBounds: null,
  // New feature data (single-schedule, flat).
  temporaryEvents: [],
  courseExtras: {},
  theme: 'light',
  customColors: null,
  collapsed: false,
  expandedBounds: null,
};

let storeCache = null;
function loadStore() {
  try {
    return { ...DEFAULTS, ...JSON.parse(fs.readFileSync(STORE_PATH, 'utf8')) };
  } catch (_) {
    return { ...DEFAULTS };
  }
}
function saveStore() {
  try {
    fs.writeFileSync(STORE_PATH, JSON.stringify(storeCache, null, 2));
  } catch (e) {
    console.error('Failed to save store:', e.message);
  }
}
function storeGet(key) {
  if (storeCache === null) storeCache = loadStore();
  return key in storeCache ? storeCache[key] : DEFAULTS[key];
}
function storeSet(key, value) {
  if (storeCache === null) storeCache = loadStore();
  storeCache[key] = value;
  saveStore();
}

// The full backup blob for import/export.
function exportBlob() {
  return {
    version: 1,
    exportedAt: new Date().toISOString(),
    courses: storeGet('courses'),
    temporaryEvents: storeGet('temporaryEvents'),
    courseExtras: storeGet('courseExtras'),
    settings: {
      reminderMinutes: storeGet('reminderMinutes'),
      semesterStart: storeGet('semesterStart'),
      opacity: storeGet('opacity'),
      alwaysOnTop: storeGet('alwaysOnTop'),
      theme: storeGet('theme'),
      customColors: storeGet('customColors'),
    },
  };
}
function applyBlob(blob) {
  if (!blob || typeof blob !== 'object') throw new Error('Invalid backup file');
  if (Array.isArray(blob.courses)) storeSet('courses', blob.courses);
  if (Array.isArray(blob.temporaryEvents)) storeSet('temporaryEvents', blob.temporaryEvents);
  if (blob.courseExtras && typeof blob.courseExtras === 'object') storeSet('courseExtras', blob.courseExtras);
  if (blob.settings && typeof blob.settings === 'object') {
    const s = blob.settings;
    if (s.reminderMinutes) storeSet('reminderMinutes', s.reminderMinutes);
    if ('semesterStart' in s) storeSet('semesterStart', s.semesterStart);
    if ('opacity' in s) storeSet('opacity', s.opacity);
    if ('alwaysOnTop' in s) storeSet('alwaysOnTop', s.alwaysOnTop);
    if ('theme' in s) storeSet('theme', s.theme);
    if ('customColors' in s) storeSet('customColors', s.customColors);
  }
}

// --- Single instance ---
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const w = mainWin;
    if (w) {
      if (w.isMinimized()) w.restore();
      w.show();
      w.focus();
    }
  });
  app.whenReady().then(onReady);
}

let mainWin = null;
let tray = null;

function createWindow() {
  const bounds = storeGet('windowBounds') || { width: 320, height: 480 };
  const alwaysOnTop = storeGet('alwaysOnTop');
  const collapsed = storeGet('collapsed');
  const height = collapsed ? 60 : (bounds.height || 480);
  mainWin = new BrowserWindow({
    width: bounds.width || 320,
    height,
    x: Number.isFinite(bounds.x) ? bounds.x : undefined,
    y: Number.isFinite(bounds.y) ? bounds.y : undefined,
    minWidth: 280,
    minHeight: collapsed ? 60 : 360,
    frame: false,
    transparent: true,
    resizable: true,
    alwaysOnTop,
    skipTaskbar: false,
    backgroundColor: '#00000000',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: false,
      nodeIntegration: false,
    },
  });

  mainWin.setAlwaysOnTop(alwaysOnTop, 'screen-saver');
  mainWin.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  // DevTools shortcut for debugging (frameless window has no menu).
  mainWin.webContents.on('before-input-event', (_e, input) => {
    if (input.type !== 'keyDown') return;
    const isDev =
      input.key === 'F12' ||
      (input.control && input.shift && (input.key === 'I' || input.key === 'i'));
    if (isDev) mainWin.webContents.toggleDevTools();
  });

  // Debounced bounds persistence (only meaningful when expanded).
  let saveTimer = null;
  const saveBounds = () => {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      if (!storeGet('collapsed')) storeSet('windowBounds', { ...mainWin.getBounds() });
    }, 300);
  };
  mainWin.on('resize', saveBounds);
  mainWin.on('move', saveBounds);
  mainWin.on('close', () => {
    if (saveTimer) clearTimeout(saveTimer);
    if (!storeGet('collapsed')) storeSet('windowBounds', { ...mainWin.getBounds() });
  });
  mainWin.on('closed', () => {
    mainWin = null;
  });
}

function createTray() {
  const iconPath = path.join(__dirname, 'assets', 'icon.png');
  const icon = nativeImage.createFromPath(iconPath);
  tray = new Tray(icon.isEmpty() ? nativeImage.createEmpty() : icon);
  tray.setToolTip('SJTU Class Notify');
  const menu = Menu.buildFromTemplate([
    { label: '显示 / 隐藏', click: () => toggleWindow() },
    { type: 'separator' },
    { label: '退出', click: () => app.quit() },
  ]);
  tray.setContextMenu(menu);
  tray.on('click', () => toggleWindow());
}

function toggleWindow() {
  if (!mainWin) { createWindow(); return; }
  if (mainWin.isVisible() && mainWin.isFocused()) {
    mainWin.hide();
  } else {
    if (mainWin.isMinimized()) mainWin.restore();
    mainWin.show();
    mainWin.focus();
  }
}

function onReady() {
  createWindow();
  createTray();
  // Global show/hide shortcut: Ctrl+Shift+S
  try {
    globalShortcut.register('CommandOrControl+Shift+S', toggleWindow);
  } catch (e) {
    console.error('Failed to register global shortcut:', e.message);
  }
}

// --- IPC handlers ---
ipcMain.handle('store:get', (_evt, key) => storeGet(key));
ipcMain.handle('store:set', (_evt, key, value) => {
  storeSet(key, value);
  return true;
});

async function parseAndStore(filePath) {
  const courses = await extractCourses(filePath);
  storeSet('courses', courses);
  return courses;
}

ipcMain.handle('pdf:pickAndParse', async () => {
  const wasOnTop = mainWin && mainWin.isAlwaysOnTop();
  if (wasOnTop) mainWin.setAlwaysOnTop(false);
  if (mainWin) mainWin.focus();
  let res;
  try {
    res = await dialog.showOpenDialog(mainWin, {
      title: '选择 SJTU 课表 PDF',
      filters: [{ name: 'PDF', extensions: ['pdf'] }],
      properties: ['openFile'],
    });
  } finally {
    if (wasOnTop) mainWin && mainWin.setAlwaysOnTop(true, 'screen-saver');
  }
  if (res.canceled || res.filePaths.length === 0) return { canceled: true };
  try {
    const courses = await parseAndStore(res.filePaths[0]);
    return { canceled: false, courses };
  } catch (e) {
    return { canceled: false, error: e.message };
  }
});

ipcMain.handle('pdf:parsePath', async (_evt, filePath) => {
  if (!filePath) return { error: 'No file path' };
  try {
    const courses = await parseAndStore(filePath);
    return { courses };
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.on('notify', (_evt, { title, body, courseId }) => {
  if (!Notification.isSupported()) return;
  const icon = nativeImage.createFromPath(path.join(__dirname, 'assets', 'icon.png'));
  const n = new Notification({ title, body, icon: icon.isEmpty() ? undefined : icon });
  n.on('click', () => {
    if (mainWin) {
      if (mainWin.isMinimized()) mainWin.restore();
      mainWin.show();
      mainWin.focus();
    }
    if (mainWin) mainWin.webContents.send('focus-course', courseId);
  });
  n.show();
});

ipcMain.on('win:close', () => mainWin && mainWin.close());
ipcMain.on('win:minimize', () => mainWin && mainWin.minimize());
ipcMain.on('win:toggle-top', (_evt, enabled) => {
  if (!mainWin) return;
  storeSet('alwaysOnTop', !!enabled);
  mainWin.setAlwaysOnTop(!!enabled, 'screen-saver');
});

// --- Collapse / expand / hide-to-tray ---
ipcMain.on('win:collapse', () => {
  if (!mainWin) return;
  const cur = mainWin.getBounds();
  storeSet('expandedBounds', { ...cur });
  storeSet('collapsed', true);
  mainWin.setMinimumSize(280, 60);
  mainWin.setBounds({ x: cur.x, y: cur.y, width: cur.width, height: 60 });
});
ipcMain.on('win:expand', () => {
  if (!mainWin) return;
  storeSet('collapsed', false);
  const exp = storeGet('expandedBounds') || storeGet('windowBounds') || null;
  mainWin.setMinimumSize(280, 360);
  if (exp && Number.isFinite(exp.width) && Number.isFinite(exp.height)) {
    mainWin.setBounds({ x: exp.x, y: exp.y, width: exp.width, height: Math.max(exp.height, 360) });
  }
});
ipcMain.on('win:hide-tray', () => {
  if (mainWin) mainWin.hide();
});

ipcMain.handle('startup:set', (_evt, enabled) => {
  storeSet('launchAtStartup', !!enabled);
  app.setLoginItemSettings({ openAtLogin: !!enabled });
  return true;
});
ipcMain.handle('startup:get', () => {
  const settings = app.getLoginItemSettings();
  return !!settings.openAtLogin;
});

// --- Import / Export (P2-10) ---
ipcMain.handle('io:exportJSON', async () => {
  const res = await dialog.showSaveDialog(mainWin, {
    title: '导出 JSON 备份',
    defaultPath: 'sjtu-schedule.json',
    filters: [{ name: 'JSON', extensions: ['json'] }],
  });
  if (res.canceled || !res.filePath) return { canceled: true };
  fs.writeFileSync(res.filePath, JSON.stringify(exportBlob(), null, 2));
  return { canceled: false, path: res.filePath };
});

ipcMain.handle('io:exportExcel', async () => {
  let XLSX;
  try { XLSX = require('xlsx'); } catch (_) { return { error: 'xlsx 模块未安装' }; }
  const courses = storeGet('courses');
  const rows = courses.map((c) => ({
    课程名称: c.name,
    教师: c.instructor || '',
    地点: c.location || '',
    星期: c.dayOfWeek,
    起始节: c.startPeriod,
    结束节: c.endPeriod,
    开始时间: c.startTime,
    结束时间: c.endTime,
    周次: (c.weeks || []).join(','),
    学分: c.credits || '',
  }));
  const ws = XLSX.utils.json_to_sheet(rows);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, 'Courses');
  const res = await dialog.showSaveDialog(mainWin, {
    title: '导出 Excel',
    defaultPath: 'sjtu-schedule.xlsx',
    filters: [{ name: 'Excel', extensions: ['xlsx'] }],
  });
  if (res.canceled || !res.filePath) return { canceled: true };
  XLSX.writeFile(wb, res.filePath);
  return { canceled: false, path: res.filePath };
});

ipcMain.handle('io:saveImage', async (_evt, dataURL) => {
  if (!dataURL || typeof dataURL !== 'string' || !dataURL.startsWith('data:image')) {
    return { error: '无效图片数据' };
  }
  const res = await dialog.showSaveDialog(mainWin, {
    title: '保存周课表图片',
    defaultPath: 'sjtu-week.png',
    filters: [{ name: 'PNG', extensions: ['png'] }],
  });
  if (res.canceled || !res.filePath) return { canceled: true };
  const b64 = dataURL.split(',')[1];
  fs.writeFileSync(res.filePath, Buffer.from(b64, 'base64'));
  return { canceled: false, path: res.filePath };
});

ipcMain.handle('io:importJSON', async () => {
  const res = await dialog.showOpenDialog(mainWin, {
    title: '导入 JSON 备份',
    filters: [{ name: 'JSON', extensions: ['json'] }],
    properties: ['openFile'],
  });
  if (res.canceled || res.filePaths.length === 0) return { canceled: true };
  try {
    const blob = JSON.parse(fs.readFileSync(res.filePaths[0], 'utf8'));
    applyBlob(blob);
    return { canceled: false, blob };
  } catch (e) {
    return { canceled: false, error: e.message };
  }
});

ipcMain.handle('io:importExcel', async () => {
  let XLSX;
  try { XLSX = require('xlsx'); } catch (_) { return { error: 'xlsx 模块未安装' }; }
  const res = await dialog.showOpenDialog(mainWin, {
    title: '导入 Excel',
    filters: [{ name: 'Excel', extensions: ['xlsx', 'xls'] }],
    properties: ['openFile'],
  });
  if (res.canceled || res.filePaths.length === 0) return { canceled: true };
  try {
    const wb = XLSX.readFile(res.filePaths[0]);
    const ws = wb.Sheets[wb.SheetNames[0]];
    const rows = XLSX.utils.sheet_to_json(ws);
    const courses = rows.map((r) => ({
      name: String(r['课程名称'] || r.name || ''),
      instructor: String(r['教师'] || r.instructor || ''),
      location: String(r['地点'] || r.location || ''),
      dayOfWeek: Number(r['星期'] || r.dayOfWeek) || 1,
      startPeriod: Number(r['起始节'] || r.startPeriod) || 1,
      endPeriod: Number(r['结束节'] || r.endPeriod) || 1,
      startTime: String(r['开始时间'] || r.startTime || ''),
      endTime: String(r['结束时间'] || r.endTime || ''),
      weeks: String(r['周次'] || r.weeks || '').split(',').map((x) => parseInt(x, 10)).filter((x) => Number.isFinite(x)),
      credits: r['学分'] != null ? String(r['学分']) : '',
    }));
    storeSet('courses', courses);
    return { canceled: false, courses };
  } catch (e) {
    return { canceled: false, error: e.message };
  }
});

app.on('window-all-closed', () => {
  // Keep running in the tray; only fully quit on explicit quit.
  if (process.platform === 'darwin') return;
  // On Win/Linux, hiding to tray means the app stays alive; if user closed via X,
  // we still keep the tray. Quit is via the tray menu.
});

app.on('before-quit', () => {
  try { globalShortcut.unregisterAll(); } catch (_) { /* noop */ }
});

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
