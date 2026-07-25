'use strict';
// P2-10: Import / Export. JSON & Excel run in the main process; the weekly
// image is captured here with html2canvas (loaded as a <script> in index.html).
window.App = window.App || {};
App.io = (function () {
  const $ = (id) => App.$(id);

  function toast(msg) { alert(msg); }

  async function exportJSON() {
    try {
      const r = await App.api.exportJSON();
      if (r && r.canceled) return;
      toast(r && r.path ? `已导出: ${r.path}` : '导出失败');
    } catch (e) { toast('导出失败: ' + e.message); }
  }

  async function exportExcel() {
    try {
      const r = await App.api.exportExcel();
      if (r && r.canceled) return;
      if (r && r.error) { toast(r.error); return; }
      toast(r && r.path ? `已导出: ${r.path}` : '导出失败');
    } catch (e) { toast('导出失败: ' + e.message); }
  }

  function buildWeeklyGrid() {
    const wrap = $('imageCapture');
    if (!wrap) return null;
    const names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
    const start = App.state.selectedDate || App.dayStart(App.nowTime());
    // Find Monday of that week (dowMon 1..7).
    const dow = App.dowMon(start);
    const monday = new Date(start);
    monday.setDate(monday.getDate() - (dow - 1));
    let html = '<table class="cap-table"><thead><tr><th>时间</th>';
    for (let i = 0; i < 7; i++) {
      const d = new Date(monday); d.setDate(monday.getDate() + i);
      html += `<th>${names[i]} ${d.getMonth() + 1}/${d.getDate()}</th>`;
    }
    html += '</tr></thead><tbody>';
    for (let p = 1; p <= 14; p++) {
      html += `<tr><td class="cap-p">第${p}节</td>`;
      for (let i = 0; i < 7; i++) {
        const d = new Date(monday); d.setDate(monday.getDate() + i);
        const entries = App.events.entriesForDate(d);
        // Only show courses whose startPeriod matches this row.
        const cell = entries.filter((e) => e.course && e.course.startPeriod === p);
        const cellHtml = cell.map((e) => `<div class="cap-card">${App.escapeHtml(e.name)}</div>`).join('') || '<span class="cap-empty">—</span>';
        html += `<td>${cellHtml}</td>`;
      }
      html += '</tr>';
    }
    html += '</tbody></table>';
    wrap.innerHTML = html;
    return wrap;
  }

  async function exportImage() {
    if (typeof html2canvas === 'undefined') { toast('html2canvas 未加载'); return; }
    const wrap = buildWeeklyGrid();
    if (!wrap) return;
    wrap.classList.remove('hidden');
    wrap.style.display = 'block';
    try {
      const canvas = await html2canvas(wrap, { backgroundColor: '#ffffff', scale: 2 });
      const dataURL = canvas.toDataURL('image/png');
      const r = await App.api.saveImage(dataURL);
      if (r && r.canceled) return;
      toast(r && r.path ? `已保存: ${r.path}` : '保存失败');
    } catch (e) {
      toast('截图失败: ' + e.message);
    } finally {
      wrap.classList.add('hidden');
      wrap.style.display = '';
      wrap.innerHTML = '';
    }
  }

  async function importJSON() {
    try {
      const r = await App.api.importJSON();
      if (!r || r.canceled) return;
      if (r.error) { toast('导入失败: ' + r.error); return; }
      if (r.blob) {
        if (Array.isArray(r.blob.courses)) App.state.courses = r.blob.courses;
        if (Array.isArray(r.blob.temporaryEvents)) App.state.temporaryEvents = r.blob.temporaryEvents;
        if (r.blob.courseExtras) App.state.courseExtras = r.blob.courseExtras;
        if (r.blob.settings) Object.assign(App.state.settings, r.blob.settings);
        App.modules && App.modules.syncAll();
        App.render && App.render();
        App.checkReminders && App.checkReminders();
        toast('导入成功');
      }
    } catch (e) { toast('导入失败: ' + e.message); }
  }

  async function importExcel() {
    try {
      const r = await App.api.importExcel();
      if (!r || r.canceled) return;
      if (r.error) { toast('导入失败: ' + r.error); return; }
      if (r.courses) {
        App.state.courses = r.courses;
        App.render && App.render();
        App.checkReminders && App.checkReminders();
        toast(`导入 ${r.courses.length} 条课程`);
      }
    } catch (e) { toast('导入失败: ' + e.message); }
  }

  function init() {
    $('expJSON').addEventListener('click', exportJSON);
    $('expExcel').addEventListener('click', exportExcel);
    $('expImage').addEventListener('click', exportImage);
    $('impJSON').addEventListener('click', importJSON);
    $('impExcel').addEventListener('click', importExcel);
  }

  return { init };
})();
