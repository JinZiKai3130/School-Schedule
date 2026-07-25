'use strict';

const { contextBridge, ipcRenderer, webUtils } = require('electron');

// With contextIsolation:true we MUST use contextBridge to expose anything to the
// renderer's main world; assigning window.api directly would be invisible to it.
contextBridge.exposeInMainWorld('api', {
  // Resolve the on-disk path of a File dropped onto the window.
  pathForFile: (file) => {
    try {
      return webUtils && webUtils.getPathForFile ? webUtils.getPathForFile(file) : undefined;
    } catch (_) {
      return undefined;
    }
  },
  // Open the file dialog, parse the PDF in the main process, persist the result.
  pickAndParsePdf: () => ipcRenderer.invoke('pdf:pickAndParse'),

  // Parse a specific file path (used by drag-and-drop where the renderer knows
  // the path of the dropped file).
  parsePdfPath: (filePath) => ipcRenderer.invoke('pdf:parsePath', filePath),

  // Tiny persistent KV store (JSON in userData).
  storeGet: (key) => ipcRenderer.invoke('store:get', key),
  storeSet: (key, value) => ipcRenderer.invoke('store:set', key, value),

  // System notification; clicking it focuses the window and highlights the course.
  notify: (title, body, courseId) => ipcRenderer.send('notify', { title, body, courseId }),
  onFocusCourse: (cb) => {
    const listener = (_e, courseId) => cb(courseId);
    ipcRenderer.on('focus-course', listener);
    return () => ipcRenderer.removeListener('focus-course', listener);
  },

  // Window controls (frameless custom title bar).
  closeWindow: () => ipcRenderer.send('win:close'),
  minimizeWindow: () => ipcRenderer.send('win:minimize'),
  toggleAlwaysOnTop: (enabled) => ipcRenderer.send('win:toggle-top', enabled),

  // Collapse / expand / hide-to-tray (P1-8).
  collapseWindow: () => ipcRenderer.send('win:collapse'),
  expandWindow: () => ipcRenderer.send('win:expand'),
  hideToTray: () => ipcRenderer.send('win:hide-tray'),

  // Import / Export (P2-10).
  exportJSON: () => ipcRenderer.invoke('io:exportJSON'),
  exportExcel: () => ipcRenderer.invoke('io:exportExcel'),
  saveImage: (dataURL) => ipcRenderer.invoke('io:saveImage', dataURL),
  importJSON: () => ipcRenderer.invoke('io:importJSON'),
  importExcel: () => ipcRenderer.invoke('io:importExcel'),

  // Launch-at-login (platform settings live in the main process).
  getStartup: () => ipcRenderer.invoke('startup:get'),
  setStartup: (enabled) => ipcRenderer.invoke('startup:set', enabled),
});
