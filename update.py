#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
update.py — 从 pdf/ 目录读取课表 PDF，解析课程信息并写入 schedule.html。

用法:
    python update.py

如果 pdf/ 下有多个 PDF，会列出供你选择。
解析规则基于上海交通大学课表 PDF 的固定排版（星期/节次/课程信息 三列）。

依赖: pymupdf  (pip install pymupdf)
"""

import os
import re
import sys
import glob

try:
    import fitz  # PyMuPDF
except ImportError:
    sys.exit("缺少依赖 pymupdf，请先运行:  pip install pymupdf")


# ======================== 常量 ========================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(SCRIPT_DIR, "pdf")

# 上海交通大学本科生上课时间表（节次 -> 起止时间）
# 来源: 上海交通大学学生上课时间表
PERIOD_TIMES = {
    1:  ("08:00", "08:45"),
    2:  ("08:55", "09:40"),
    3:  ("10:00", "10:45"),
    4:  ("10:55", "11:40"),
    5:  ("12:00", "12:45"),
    6:  ("12:55", "13:40"),
    7:  ("14:00", "14:45"),
    8:  ("14:55", "15:40"),
    9:  ("16:00", "16:45"),
    10: ("16:55", "17:40"),
    11: ("18:00", "18:45"),
    12: ("18:55", "19:40"),
    13: ("20:00", "20:45"),
    14: ("20:55", "21:40"),
}

# 显示用的时间段行: (标签, 节次) —— 每节课单独一行，左侧标注该节起止时间
SLOT_DEFS = [(f"第{p}节", p) for p in range(1, 15)]

DAY_NAMES_CN = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
DAY_NAMES_SHORT = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
DAY_INDEX = {name: i + 1 for i, name in enumerate(DAY_NAMES_CN)}

# 课程类型标记符
MARKERS = "◇●☆○★▲"

# 科目颜色规则（按出现顺序匹配，命中即采用）
COLOR_RULES = [
    (["物理"], "#22c55e"),  # 物理学 - 绿
    (["英语", "外语", "日语", "德语", "法语", "综合英语"], "#ef4444"),  # 外语 - 红
    (["体育", "乒乓", "篮球", "足球", "网球", "排球", "武术", "游泳", "攀树", "健美", "龙舟"], "#14b8a6"),  # 体育 - 青
    (["马克思", "政治", "思政", "形势", "习近平", "特色社会", "毛概", "近代史", "军事", "军训", "思想道德", "法治", "国家安全", "马克思主义"], "#e11d48"),  # 政治 - 玫红
    (["化学"], "#f97316"),  # 化学 - 橙
    (["生物", "生命科学", "基因"], "#f97316"),  # 生物 - 橙
    (["历史", "文学", "哲学", "人文", "文化", "艺术", "音乐", "写作", "学术写作", "全球化", "心理", "社会"], "#f59e0b"),  # 人文社科 - 琥珀
    (["计算机", "程序", "算法", "编译", "数据结构", "体系结构", "操作系统", "网络", "数据库", "软件", "人工智能", "机器学习", "深度学习", "图形", "计算理论", "分布式", "信息论", "数理逻辑", "离散数学"], "#a855f7"),  # 计算机 - 紫
    (["数学", "分析", "代数", "概率", "统计", "最优化", "运筹", "随机", "矩阵", "微分", "几何", "数论", "计算方法"], "#3b82f6"),  # 数学 - 蓝
    (["学子讲坛", "讲坛", "讲座", "研讨"], "#8b5cf6"),  # 研讨 - 藤紫
    (["课程设计", "实习", "实训", "实践"], "#d946ef"),  # 课设/实践 - 品红
]
DEFAULT_COLOR = "#94a3b8"

# 默认学期起始日（周一），用于计算“第几周”。已知学期见下方 SEMESTER_STARTS 映射。
DEFAULT_SEMESTER_START = "2026-09-07T00:00:00"

# 各学期的实际开学日（周一）。PDF 学期标签命中即用此日期计算“第几周”。
SEMESTER_STARTS = {
    "2025-2026-3": "2026-07-06T00:00:00",
    "2026-2027-1": "2026-09-14T00:00:00",
}


def semester_tag(meta_sem):
    """把 '2025-2026学年第3学期' 归一成 '2025-2026-3'。"""
    m = re.search(r"(\d{4})\s*-\s*(\d{4})\s*学年\s*第\s*(\d+)\s*学期", meta_sem or "")
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{4})-(\d{4})\D+(\d+)", meta_sem or "")
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


# ============ HTML 中不变的 CSS / body / JS 函数（模板） ============

CSS_TEXT = """  :root {
    --bg: #f1f5f9;
    --card: #ffffff;
    --text: #0f172a;
    --muted: #64748b;
    --border: #e2e8f0;
  }

  * { box-sizing: border-box; }

  body {
    margin: 0;
    font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    background: linear-gradient(135deg, #eef2ff 0%, #f8fafc 100%);
    color: var(--text);
    padding: 24px;
    min-height: 100vh;
  }

  .header {
    max-width: 1200px;
    margin: 0 auto 24px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }

  .title {
    font-size: 28px;
    font-weight: 700;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    margin: 0;
  }

  .date-box {
    text-align: right;
  }

  .date-line {
    font-size: 16px;
    font-weight: 600;
  }

  .week-line {
    font-size: 14px;
    color: var(--muted);
    margin-top: 2px;
  }

  .week-badge {
    display: inline-block;
    background: #6366f1;
    color: #fff;
    padding: 2px 10px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 600;
    margin-left: 6px;
  }

  .legend {
    max-width: 1200px;
    margin: 0 auto 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 13px;
    color: var(--muted);
  }

  .legend span {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .legend i {
    width: 12px;
    height: 12px;
    border-radius: 3px;
    display: inline-block;
  }

  .table-wrap {
    max-width: 1200px;
    margin: 0 auto;
    overflow-x: auto;
    border-radius: 16px;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
    background: var(--card);
  }

  table {
    width: 100%;
    border-collapse: collapse;
    min-width: 760px;
  }

  th, td {
    border: 1px solid var(--border);
    padding: 0;
    text-align: center;
    vertical-align: top;
  }

  /* 每节固定行高，rowspan=N 的合并格高度 = N × 行高，于是 3 节连排比 2 节更长 */
  tbody tr { height: 64px; }
  tbody td { position: relative; }

  thead th {
    background: #1e293b;
    color: #fff;
    font-weight: 600;
    padding: 12px 8px;
    font-size: 14px;
    position: sticky;
    top: 0;
    z-index: 2;
  }

  thead th.time-col {
    width: 110px;
    background: #334155;
  }

  tbody td.time-col {
    background: #f8fafc;
    font-weight: 600;
    font-size: 13px;
    color: var(--muted);
    padding: 10px 6px;
    vertical-align: middle;
  }

  .time-label .sect { display: block; color: var(--text); }
  .time-label .range { font-weight: 500; font-size: 12px; }

  /* 用绝对定位填满 td（百分比高度在表格单元格内不可靠），使卡片随 rowspan 变高 */
  .cell {
    position: absolute;
    top: 0; left: 0; right: 0; bottom: 0;
    padding: 6px;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .card {
    flex: 1;
    display: flex;
    flex-direction: column;
    border-radius: 10px;
    padding: 10px 8px;
    text-align: left;
    border-left: 4px solid var(--c, #cbd5e1);
    background: var(--bg-tint, #f8fafc);
    transition: transform .2s ease, box-shadow .2s ease;
  }

  .card .name {
    font-weight: 700;
    font-size: 14px;
    color: var(--c, var(--text));
  }

  .card .meta {
    font-size: 12px;
    color: var(--muted);
    margin-top: 4px;
    line-height: 1.4;
  }

  /* Active (in-session) class */
  .card.active {
    background: linear-gradient(135deg, var(--c, #6366f1), color-mix(in srgb, var(--c, #6366f1) 70%, #000));
    color: #fff;
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--c) 40%, transparent),
                0 8px 20px rgba(15, 23, 42, 0.25);
    animation: pulse 1.6s ease-in-out infinite;
  }

  .card.active .name { color: #fff; }
  .card.active .meta { color: rgba(255,255,255,0.9); }

  .countdown {
    margin-top: auto;
    align-self: flex-start;
    font-size: 12px;
    font-weight: 700;
    background: rgba(255,255,255,0.22);
    padding: 3px 8px;
    border-radius: 6px;
    display: inline-block;
  }

  @keyframes pulse {
    0%, 100% { transform: translateY(0); }
    50% { transform: translateY(-2px); }
  }

  .empty {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #cbd5e1;
    font-size: 13px;
  }

  .footer {
    max-width: 1200px;
    margin: 16px auto 0;
    font-size: 12px;
    color: var(--muted);
    text-align: center;
  }"""

BODY_TEXT = """  <div class="header">
    <h1 class="title">__TITLE__</h1>
    <div class="date-box">
      <div class="date-line" id="dateLine">—</div>
      <div class="week-line">当前周数 <span class="week-badge" id="weekBadge">—</span></div>
    </div>
  </div>

  <div class="legend" id="legend"></div>

  <div class="table-wrap">
    <table id="scheduleTable"></table>
  </div>

  <div class="footer">__FOOTER__</div>

<script>
__SCRIPT__
</script>
</body>
</html>
"""

# 课表页面里用到的渲染/高亮逻辑（保持与数据结构一致，不要轻易改动）
CANONICAL_FUNCTIONS = """  // ---- 工具函数 ----
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function toMinutes(hhmm) {
    const [h, m] = hhmm.split(':').map(Number);
    return h * 60 + m;
  }
  function todayDayIndex() {
    // JS: 0=周日..6=周六。返回 1..7 (周一..周日)
    const d = new Date().getDay();
    return d === 0 ? 7 : d;
  }
  function semesterWeek() {
    const now = new Date();
    const diff = now - SEMESTER_START;
    if (diff < 0) return 0;
    const days = diff / (1000 * 60 * 60 * 24);
    return Math.floor(days / 7) + 1;
  }

  // ---- 渲染表头 / 日期 / 周数 ----
  function renderHeader() {
    const now = new Date();
    const y = now.getFullYear();
    const m = now.getMonth() + 1;
    const d = now.getDate();
    const wds = ['星期日','星期一','星期二','星期三','星期四','星期五','星期六'];
    document.getElementById('dateLine').textContent =
      `${y}年${m}月${d}日 ${wds[now.getDay()]}`;

    const w = semesterWeek();
    document.getElementById('weekBadge').textContent =
      w > 0 ? `第 ${w} 周` : '未开学';
  }

  function renderLegend() {
    const box = document.getElementById('legend');
    box.innerHTML = Object.entries(SUBJECT_COLORS)
      .map(([name, c]) => `<span><i style="background:${c}"></i>${name}</span>`)
      .join('');
  }

  // ---- 渲染课表 ----
  function renderTable() {
    const table = document.getElementById('scheduleTable');
    let html = '<thead><tr>';
    html += '<th class="time-col">时间</th>';
    DAY_NAMES.forEach(n => html += `<th>${n}</th>`);
    html += '</tr></thead><tbody>';

    // covered[day] = 该列上方还有几行被 rowspan 覆盖（这些行不输出 <td>）
    const covered = {};
    for (let d = 1; d <= 7; d++) covered[d] = 0;

    TIME_SLOTS.forEach((slot, rowIdx) => {
      html += '<tr>';
      html += `<td class="time-col"><div class="time-label">
        <span class="sect">${slot.sect}</span>
        <span class="range">${slot.start}-${slot.end}</span>
      </div></td>`;

      for (let day = 1; day <= 7; day++) {
        if (covered[day] > 0) {
          covered[day]--;
          continue;  // 本格已被上方的 rowspan 合并，不输出 <td>
        }
        const cell = (schedule[day] && schedule[day][rowIdx]) || null;
        if (cell && cell.courses && cell.courses.length) {
          const span = cell.span || 1;
          covered[day] = span - 1;
          html += `<td rowspan="${span}"><div class="cell">`;
          cell.courses.forEach((cls, idx) => {
            const color = SUBJECT_COLORS[cls.name] || '#94a3b8';
            const metaLines = [];
            if (cls.room) metaLines.push(cls.room);
            if (cls.teacher) metaLines.push(cls.teacher);
            if (cls.weeks) metaLines.push(cls.weeks);
            html += `<div class="card" data-day="${day}" data-row="${rowIdx}" data-idx="${idx}"
                         style="--c:${color};--bg-tint:${color}1a">
              <div class="name">${cls.name}</div>
              <div class="meta">${metaLines.join('<br>')}</div>
              <div class="countdown" hidden></div>
            </div>`;
          });
          html += `</div></td>`;
        } else {
          html += `<td><div class="cell"><div class="empty">—</div></div></td>`;
        }
      }
      html += '</tr>';
    });
    html += '</tbody>';
    table.innerHTML = html;
  }

  // ---- 高亮当前正在进行的课并倒计时 ----
  function updateActive() {
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes();
    const today = todayDayIndex();

    document.querySelectorAll('.card').forEach(card => {
      const day = Number(card.dataset.day);
      const row = Number(card.dataset.row);
      const idx = Number(card.dataset.idx);
      const slot = TIME_SLOTS[row];
      const cell = (schedule[day] && schedule[day][row]) || null;
      const cls = (cell && cell.courses && cell.courses[idx]) || null;
      const cdEl = card.querySelector('.countdown');
      const isToday = (day === today);
      let inSession = false, endMin = 0;
      if (cls) {
        const startMin = toMinutes(cls.start || slot.start);
        endMin = toMinutes(cls.end || slot.end);
        inSession = isToday && nowMin >= startMin && nowMin <= endMin;
      }

      if (inSession) {
        card.classList.add('active');
        if (cdEl) {
          const remainMin = endMin - nowMin;
          if (remainMin <= 0) {
            cdEl.textContent = '即将下课';
          } else {
            cdEl.textContent = `还有 ${remainMin} 分钟下课`;
          }
          cdEl.hidden = false;
        }
      } else {
        card.classList.remove('active');
        if (cdEl) cdEl.hidden = true;
      }
    });
  }

  // ---- 初始化 ----
  renderHeader();
  renderLegend();
  renderTable();
  updateActive();
  setInterval(updateActive, 1000);
  // 每分钟刷新一次表头（防止跨日/跨分钟时信息过期）
  setInterval(renderHeader, 60000);"""


# ======================== PDF 查找与选择 ========================

def find_pdfs():
    pdfs = []
    if os.path.isdir(PDF_DIR):
        pdfs += sorted(glob.glob(os.path.join(PDF_DIR, "*.pdf")))
    # 兼容：也看脚本所在目录下的 PDF（避免重复）
    for p in sorted(glob.glob(os.path.join(SCRIPT_DIR, "*.pdf"))):
        if p not in pdfs:
            pdfs.append(p)
    return pdfs


def select_pdf(pdfs):
    if len(pdfs) == 1:
        return pdfs[0]
    print("在 pdf/ 目录找到多个课表 PDF，请选择：")
    for i, p in enumerate(pdfs):
        print(f"  [{i + 1}] {os.path.basename(p)}")
    while True:
        try:
            choice = input(f"输入序号 (1-{len(pdfs)}): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            return None
        try:
            idx = int(choice) - 1
        except ValueError:
            print("无效输入，请输入数字。")
            continue
        if 0 <= idx < len(pdfs):
            return pdfs[idx]
        print("超出范围，请重试。")


# ======================== PDF 解析 ========================

def parse_pdf(path):
    """返回 (courses, meta)。courses 为课程 dict 列表，meta 含学期/学生/学号/打印时间。"""
    doc = fitz.open(path)
    rows = []
    full_text = ""
    for page in doc:
        full_text += page.get_text() + "\n"
        for tbl in page.find_tables():
            data = tbl.extract()
            if not data or len(data[0]) < 3:
                continue
            # 只保留课表表格（含“星期X”或“周数”字样）
            is_sched = False
            for r in data:
                cells = [str(c) if c else "" for c in r]
                if any(c.startswith("星期") for c in cells) or any("周数" in c for c in cells):
                    is_sched = True
                    break
            if is_sched:
                rows.extend(data)
    meta = extract_meta(full_text)
    courses = parse_rows(rows)
    return courses, meta


def extract_meta(text):
    meta = {"semester": "", "student": "", "sid": "", "print_date": ""}
    m = re.search(r"(\d{4}-\d{4}学年第\d学期)", text)
    if m:
        meta["semester"] = m.group(1)
    m = re.search(r"([\u4e00-\u9fff]{2,4})的课表", text)
    if m:
        meta["student"] = m.group(1)
    else:
        m = re.search(r"([\u4e00-\u9fff]{2,4})\s*课表", text)
        if m:
            meta["student"] = m.group(1)
    m = re.search(r"学号[：:]\s*(\d+)", text)
    if m:
        meta["sid"] = m.group(1)
    m = re.search(r"打印时间[：:]\s*(\d{4}-\d{2}-\d{2})", text)
    if m:
        meta["print_date"] = m.group(1)
    return meta


def parse_rows(rows):
    """遍历表格所有行，按当前星期/节次解析每个课程单元格。"""
    courses = []
    current_day = None
    current_section = None  # (start_p, end_p)
    for r in rows:
        cells = [str(c) if c else "" for c in r]
        while len(cells) < 3:
            cells.append("")
        c0, c1, c2 = cells[0].strip(), cells[1].strip(), cells[2]

        # 更新当前星期
        for dn in DAY_NAMES_CN:
            if dn in c0:
                current_day = DAY_INDEX[dn]
                break

        # 更新当前节次（仅在显式给出时）
        sec = parse_section(c1)
        if sec is not None:
            current_section = sec

        # 解析课程信息单元格
        if c2.strip() and "周数" in c2:
            course = parse_cell(c2, current_day, current_section)
            if course:
                courses.append(course)
    return courses


def parse_section(s):
    s = s.strip()
    if not s:
        return None
    m = re.match(r"^(\d+)(?:[-–](\d+))?$", s)
    if not m:
        return None
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else start
    return (start, end)


def parse_cell(text, day, section):
    """
    解析一个课程单元格。课表 PDF 中课程名常被插入到“周数:...”信息行中间，
    或与“周数:”同行。本函数把课程名分离出来，并把剩余片段重新拼成完整信息。
    """
    if day is None or section is None:
        return None
    lines = text.split("\n")
    name = None
    info_parts = []
    for ln in lines:
        if name is not None:
            info_parts.append(ln)
            continue
        # 模式 B：课程名 + 标记 + 周数 同行  例如 "足球◇ 周数: 1-16周/..."
        m = re.match(rf"^(.*?)([{MARKERS}])\s*周数", ln)
        if m:
            name = m.group(1).strip()
            idx = ln.find("周数")
            info_parts.append(ln[idx:])
            continue
        # 模式 A：整行只是课程名（以标记结尾，且不含 周数 / 斜杠）
        s = ln.strip()
        if s and s[-1] in MARKERS and "周数" not in s and "/" not in s:
            name = s[:-1].strip()
            continue
        info_parts.append(ln)

    if name is None:
        return None

    info = "".join(info_parts)
    weeks = first_field(info, "周数")
    room = first_field(info, "地点")
    teacher = first_field(info, "教师")

    start_p, end_p = section
    sect_str = f"{start_p}-{end_p}节" if end_p != start_p else f"{start_p}节"
    start_time = PERIOD_TIMES.get(start_p, ("", ""))[0]
    end_time = PERIOD_TIMES.get(end_p, ("", ""))[1]
    return {
        "name": name,
        "room": room,
        "teacher": teacher,
        "weeks": weeks,
        "sect": sect_str,
        "start_period": start_p,
        "end_period": end_p,
        "start": start_time,
        "end": end_time,
        "day": day,
    }


def first_field(info, key):
    """从 '.../key: value/...' 中取 key 的值（到下一个 '/' 之前）。"""
    m = re.search(rf"{key}[：:]\s*([^/]*)", info)
    return m.group(1).strip() if m else ""


# ======================== 构建网格与生成 JS ========================

def merge_courses(clist):
    """合并同一格中同名课程的不同周次/教师/教室（如分单双周的两段）。"""
    if not clist:
        return None
    if len(clist) == 1:
        return clist[0]
    # 同一格出现多门课（理论上不该发生）：只取第一门
    if not all(c["name"] == clist[0]["name"] for c in clist):
        return clist[0]
    base = dict(clist[0])
    weeks, teachers, rooms = [], [], []
    for c in clist:
        if c.get("weeks") and c["weeks"] not in weeks:
            weeks.append(c["weeks"])
        if c.get("teacher") and c["teacher"] not in teachers:
            teachers.append(c["teacher"])
        if c.get("room") and c["room"] not in rooms:
            rooms.append(c["room"])
    base["weeks"] = "; ".join(weeks)
    base["teacher"] = ", ".join(teachers)
    base["room"] = " / ".join(rooms)
    return base


def build_grid(courses):
    """
    每个起始节次格里放一个“课程列表”。同一时段的多门课（如单双周交替的
    数理逻辑 11-12 / 物理学实验 11-14）共享同一格，被堆叠渲染，不再被丢弃。
    同名课程的不同周次段（如数学分析 1-3周(单) 与 2周）会被合并成一项。
    """
    by_start = {}
    for c in courses:
        by_start.setdefault((c["day"], c["start_period"]), []).append(c)
    grid = {d: [None] * 14 for d in range(1, 8)}
    for (d, sp), clist in by_start.items():
        if not (1 <= sp <= 14):
            continue
        # 按课名分组：同名合并，异名保留为列表
        by_name = {}
        for c in clist:
            by_name.setdefault(c["name"], []).append(c)
        merged = [merge_courses(cs) for cs in by_name.values()]
        merged = [m for m in merged if m]
        if not merged:
            continue
        # 合并格的 rowspan 取各课跨节数的最大值（覆盖所有重叠课的节次）
        max_end = max(m["end_period"] for m in merged)
        span = max_end - sp + 1
        for m in merged:
            m["span"] = span
        if grid[d][sp - 1] is None:
            grid[d][sp - 1] = merged
    return grid


def js_str(s):
    s = "" if s is None else str(s)
    s = s.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
    return "'" + s + "'"


def color_for_course(name):
    for kws, color in COLOR_RULES:
        if any(kw in name for kw in kws):
            return color
    return DEFAULT_COLOR


def generate_script(courses, meta, semester_start):
    grid = build_grid(courses)

    # SUBJECT_COLORS（按课程出现顺序去重）
    names = []
    for d in range(1, 8):
        for cell in grid[d]:
            if cell:
                for c in cell:
                    if c["name"] not in names:
                        names.append(c["name"])
    color_lines = ",\n".join(f"    {js_str(n)}: {js_str(color_for_course(n))}" for n in names)
    colors_js = "{\n" + color_lines + "\n  }"

    # TIME_SLOTS（每节课一节，标注该节起止时间）
    slot_lines = []
    for sect, p in SLOT_DEFS:
        st, en = PERIOD_TIMES.get(p, ("", ""))
        slot_lines.append(f"    {{ sect: {js_str(sect)}, start: {js_str(st)}, end: {js_str(en)} }}")
    slots_js = "[\n" + ",\n".join(slot_lines) + "\n  ]"

    # DAY_NAMES
    day_js = "[" + ", ".join(js_str(d) for d in DAY_NAMES_SHORT) + "]"

    # schedule：每格为 null 或 { span, courses: [...] }
    def course_obj_js(c):
        return (
            "{ name: " + js_str(c["name"])
            + ", room: " + js_str(c["room"])
            + ", teacher: " + js_str(c["teacher"])
            + ", weeks: " + js_str(c["weeks"])
            + ", sect: " + js_str(c["sect"])
            + ", start: " + js_str(c["start"])
            + ", end: " + js_str(c["end"])
            + " }"
        )

    def cell_js(cell):
        if cell is None:
            return "null"
        span = cell[0]["span"]
        courses = "[" + ",".join(course_obj_js(c) for c in cell) + "]"
        return "{ span: " + str(span) + ", courses: " + courses + " }"

    sched_days = []
    for d in range(1, 8):
        entries = [cell_js(c) for c in grid[d]]
        body = ",\n      ".join(entries)
        sched_days.append(f"    {d}: [ // {DAY_NAMES_SHORT[d - 1]}\n      {body}\n    ]")
    schedule_js = "{\n" + ",\n".join(sched_days) + "\n  }"

    student = meta.get("student", "")
    semester = meta.get("semester", "")
    src_note = (student or "...") + "课表" + (f" · {semester}" if semester else "")

    data_block = (
        "  // 科目 -> 颜色\n"
        "  const SUBJECT_COLORS = " + colors_js + ";\n\n"
        "  // 时间段：节次 + 起止时间\n"
        "  const TIME_SLOTS = " + slots_js + ";\n\n"
        "  const DAY_NAMES = " + day_js + ";\n\n"
        "  // 课程数据（来源：" + src_note + "）\n"
        "  // 键 = 周几(1=周一 ... 7=周日)，值 = 各节次的格；每格为 null 或 { span, courses: [...] }\n"
        "  // 同一时段的多门课（如单双周交替）共享一格；courses 每项含 name/room/teacher/weeks/sect/start/end\n"
        "  const schedule = " + schedule_js + ";\n"
    )

    script = (
        "  // 学期起始日（周一）。据此计算\"第几周\"\n"
        "  const SEMESTER_START = new Date(" + js_str(semester_start) + ");\n\n"
        + data_block + "\n"
        + CANONICAL_FUNCTIONS
    )
    return script


def generate_footer(meta):
    parts = ["当前正在进行的课程会高亮显示并倒计时。"]
    src = ""
    if meta.get("student") or meta.get("semester"):
        src = meta.get("student", "") + ("(" + meta["semester"] + ")" if meta.get("semester") else "") + "课表"
    if src:
        parts.append("数据来源：" + src)
    if meta.get("sid"):
        parts.append("学号 " + meta["sid"])
    if meta.get("print_date"):
        parts.append("打印时间 " + meta["print_date"])
    return " · ".join(parts)


# ======================== 写入 HTML ========================

def extract_semester_start(html):
    m = re.search(r"SEMESTER_START\s*=\s*new Date\('([^']+)'\)", html)
    return m.group(1) if m else None


def build_html(existing, courses, meta, semester_start):
    script = generate_script(courses, meta, semester_start)
    footer = generate_footer(meta)
    student = meta.get("student", "")
    title = (student + "的课表") if student else "我的课程表"
    if existing:
        # 同步更新 <style>、<script>、<h1.title>、footer，保证 CSS/逻辑/姓名变更写入已存在的 schedule.html
        html = re.sub(
            r"<style>[\s\S]*?</style>",
            "<style>\n" + CSS_TEXT + "\n</style>",
            existing,
            count=1,
        )
        html = re.sub(
            r"<script>[\s\S]*?</script>",
            "<script>\n" + script + "\n</script>",
            html,
            count=1,
        )
        html = re.sub(
            r'(<h1 class="title">)[\s\S]*?(</h1>)',
            lambda m: m.group(1) + title + m.group(2),
            html,
            count=1,
        )
        html = re.sub(
            r'<div class="footer">.*?</div>',
            '<div class="footer">' + footer + "</div>",
            html,
            count=1,
            flags=re.DOTALL,
        )
        return html
    # schedule.html 不存在时用内置模板生成
    head = (
        "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n"
        "<meta charset=\"UTF-8\" />\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\" />\n"
        "<title>课程表</title>\n<style>\n" + CSS_TEXT + "\n</style>\n</head>\n<body>\n"
    )
    body = BODY_TEXT.replace("__FOOTER__", footer).replace("__SCRIPT__", script).replace("__TITLE__", title)
    return head + body


# ======================== 主流程 ========================

def main():
    pdfs = find_pdfs()
    if not pdfs:
        sys.exit(f"未找到 PDF 文件。请把课表 PDF 放入 {PDF_DIR} 目录后重试。")

    selected = select_pdf(pdfs)
    if not selected:
        return
    print(f"正在解析: {os.path.basename(selected)}")

    courses, meta = parse_pdf(selected)
    if not courses:
        sys.exit("未从 PDF 中解析到任何课程，请确认 PDF 为上海交通大学课表格式。")
    print(f"解析到 {len(courses)} 条课程记录。")

    html_path = os.path.join(SCRIPT_DIR, "schedule.html")
    existing = None
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            existing = f.read()

    # 学期起始日：已知学期映射优先；否则沿用 schedule.html 已有值；最后用默认值
    existing_start = extract_semester_start(existing) if existing else None
    tag = semester_tag(meta.get("semester", ""))
    semester_start = SEMESTER_STARTS.get(tag) or existing_start or DEFAULT_SEMESTER_START
    html = build_html(existing, courses, meta, semester_start)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"已写入: {html_path}")
    print(f"  学期: {meta.get('semester', '')}")
    print(f"  学生: {meta.get('student', '')}   学号: {meta.get('sid', '')}")
    print(f"  SEMESTER_START = {semester_start}  (如需准确的“第几周”，请按实际开学日期修改 schedule.html 中该值)")


if __name__ == "__main__":
    main()
