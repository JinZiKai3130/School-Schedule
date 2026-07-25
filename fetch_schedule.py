#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_schedule.py — 从上海交通大学教学信息服务网下载“列表”式课表 PDF。

流程：
  1. 本地网页（http://127.0.0.1:5173）输入 jAccount 账号 / 密码（含图形验证码）。
  2. 登录后抓取可选学期列表，让用户选择。
  3. 下载该学期的“列表”式课表 PDF，保存到 pdf/ 目录。

依赖：
    pip install flask playwright
    python -m playwright install chromium
    # Linux 额外系统库（需 sudo）：
    sudo python -m playwright install-deps chromium

运行：
    python fetch_schedule.py
然后浏览器打开 http://127.0.0.1:5173

说明：
  jAccount 登录（RSA 加密、验证码）由真实 Chromium 完成，无需手动逆向。
  SJTU 页面的 DOM 可能变化；若某步找不到元素，工具会把页面 HTML 与截图
  存到 debug/ 目录，并提示。可据此调整下方 SELECTORS 或用“手动抓取”功能
  粘贴 PDF 下载链接直接下载。
"""

import base64
import json
import os
import re
import threading
import time
import traceback
from urllib.parse import urljoin

from flask import Flask, request as flask_request, jsonify, Response

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

# ============================== 配置 ==============================

SJTU_URL = "https://i.sjtu.edu.cn/kbcx/xskbcx_cxXskbcxIndex.html?gnmkdm=N253508&layout=default"
PORT = 5173
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(SCRIPT_DIR, "pdf")
DEBUG_DIR = os.path.join(SCRIPT_DIR, "debug")
# 持久化浏览器配置目录：保留 jAccount SSO cookie，重启后多数情况免登录
BROWSER_PROFILE_DIR = os.path.join(SCRIPT_DIR, ".browser_profile")
# 已保存账号（多账号支持；仅本机保存，勿提交）
ACCOUNTS_FILE = os.path.join(SCRIPT_DIR, "accounts.json")

# jAccount SSO 登录页元素选择器（SSO 精确 ID 优先，避免命中隐藏的同名 SMS 表单项）
SEL_USER = ['#input-login-user', 'input#user', 'input[name="user"]', 'input[name="account"]', 'input[name="username"]', 'input[placeholder*="账号" i]', 'input[placeholder*="用户" i]', 'input[placeholder*="account" i]']
SEL_PASS = ['#input-login-pass', 'input#pass', 'input[name="pass"]', 'input[type="password"]', 'input[name="password"]']
SEL_CAPTCHA_INPUT = ['#input-login-captcha', 'input#captcha', 'input[name="captcha"]:not(#input-login-sms)', 'input[name="captcharesponse"]', 'input[id*="captcha" i]', 'input[placeholder*="验证码" i]']
SEL_CAPTCHA_IMG = ['#captcha-img', 'img#captchaimg', 'img[id*="captcha" i]', 'img[src*="captcha" i]', 'img[src*="Captcha" i]', 'img[id*="vcode" i]', 'img[src*="vcode" i]']
SEL_SUBMIT = ['#submit-password-button', 'button#submit', 'button[type="submit"]', 'input[type="submit"]:not(#submit-sms-button)', 'input[type="submit"]', 'button#loginBtn', 'a#submit', 'button:has-text("登录")', 'button:has-text("Login")', 'a:has-text("登录")']

# i.sjtu.edu.cn 原生登录页（未带一卡通的访客用）；学生应走 jAccount SSO
SEL_NATIVE_USER = ['input#yhm', 'input[name="yhm"]']
SEL_NATIVE_PASS = ['input#mm:not(#hidMm)', 'input#mm']
SEL_NATIVE_SUBMIT = ['button#dl', 'button:has-text("登")']
# 从原生登录页跳到 jAccount SSO 的入口链接
SEL_JACCOUNT_LINK = ['a#authJwglxtLoginURL', 'a[href*="jaccountlogin"]', 'a:has-text("jAccount")', 'a:has-text("统一身份")']

# 课表页（i.sjtu.edu.cn）相关
SEL_SEMESTER_SELECT = ['select#xnxq01id', 'select[name*="xnxq" i]', 'select[name*="学期"]', 'select#semester', 'select[name*="semester" i]']
EXPORT_KEYWORDS = ['导出', '打印', 'PDF', '下载', 'export', 'print', 'download']
LAYOUT_KEYWORDS = ['列表', 'list', 'list']

app = Flask(__name__)


# ============================== 全局会话 ==============================

class Session:
    def __init__(self):
        self.lock = threading.Lock()
        self.pw = None
        self.ctx = None
        self.page = None
        self.account = None
        self.password = None
        self.remember = True
        self.logged_in = False

    def ensure(self, headed=False):
        if self.pw is None:
            self.pw = sync_playwright().start()
        if self.ctx is None:
            os.makedirs(BROWSER_PROFILE_DIR, exist_ok=True)
            args = ['--disable-blink-features=AutomationControlled']
            try:
                self.ctx = self.pw.chromium.launch_persistent_context(
                    user_data_dir=BROWSER_PROFILE_DIR,
                    headless=not headed,
                    args=args,
                    user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
                    viewport={'width': 1280, 'height': 900},
                    accept_downloads=True,
                )
            except Exception as e:
                # 配置目录被锁（上次进程未释放）时，提示
                raise RuntimeError(f"启动持久化浏览器失败：{e}（可删除 {BROWSER_PROFILE_DIR} 后重试）")
        if self.page is None:
            self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()

    def reset(self):
        try:
            if self.ctx:
                self.ctx.close()
        except Exception:
            pass
        try:
            if self.pw:
                self.pw.stop()
        except Exception:
            pass
        self.pw = self.ctx = self.page = None
        self.logged_in = False


S = Session()


# ============================== 账号存储 ==============================

def load_accounts():
    """读取本机已保存账号列表：[{account, password, label, saved_at}]。"""
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def save_accounts(accs):
    tmp = ACCOUNTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(accs, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ACCOUNTS_FILE)
    try:
        os.chmod(ACCOUNTS_FILE, 0o600)
    except Exception:
        pass


def upsert_account(account, password, label=None):
    """新增/更新一个账号（按 account 去重）；返回该账号在列表中的索引。"""
    if not account:
        return -1
    accs = load_accounts()
    for i, a in enumerate(accs):
        if a.get("account") == account:
            if password:
                a["password"] = password
            if label:
                a["label"] = label
            a["saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            save_accounts(accs)
            return i
    accs.append({
        "account": account,
        "password": password or "",
        "label": label or account,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    save_accounts(accs)
    return len(accs) - 1


def persist_current_account():
    """登录成功后保存当前账号（若 remember）。"""
    if S.remember and S.account:
        upsert_account(S.account, S.password)


def account_label(a):
    """展示标签：优先 label，否则 account。"""
    return a.get("label") or a.get("account") or ""


def log(msg):
    print(f"[fetch_schedule] {msg}", flush=True)


def dump_debug(name):
    """把当前页面 HTML + 截图存到 debug/，便于排查。"""
    os.makedirs(DEBUG_DIR, exist_ok=True)
    try:
        if S.page:
            html = S.page.content()
            with open(os.path.join(DEBUG_DIR, f"{name}.html"), "w", encoding="utf-8") as f:
                f.write(html)
            S.page.screenshot(path=os.path.join(DEBUG_DIR, f"{name}.png"), full_page=True)
            log(f"debug dump -> debug/{name}.html / .png  (url={S.page.url})")
    except Exception as e:
        log(f"debug dump failed: {e}")


# ============================== 页面操作辅助 ==============================

def query_first(page, selectors):
    for sel in selectors:
        try:
            el = page.query_selector(sel)
        except Exception:
            el = None
        if el:
            return el, sel
    return None, None


def is_on_schedule_page(page):
    url = page.url
    return 'i.sjtu.edu.cn' in url and 'jaccount' not in url and ('kbcx' in url or 'xskbcx' in url)


def is_on_jaccount_sso(page):
    """是否在 jAccount 统一认证 SSO 页。"""
    return 'jaccount.sjtu.edu.cn' in page.url or 'jaccount' in page.url


def is_on_isjtu_native_login(page):
    """是否在 i.sjtu.edu.cn 原生登录页（含 #yhm 输入框）。"""
    for sel in SEL_NATIVE_USER:
        try:
            if page.query_selector(sel):
                return True
        except Exception:
            pass
    return False


def click_jaccount_login(page, timeout=20000):
    """从 i.sjtu.edu.cn 原生登录页点击“通过 jAccount 登录”跳到 SSO。返回是否已到 SSO。"""
    link, sel = query_first(page, SEL_JACCOUNT_LINK)
    if not link:
        return False
    try:
        # 用 expect_navigation 等待跳转；若超时也没关系，继续后续判断
        with page.expect_navigation(timeout=timeout, wait_until='domcontentloaded'):
            link.click()
    except PWTimeout:
        pass
    except Exception:
        # 退而求其次：直接点
        try:
            link.click()
            page.wait_for_load_state('networkidle', timeout=timeout)
        except Exception:
            pass
    # 可能需要再等 SSO 表单渲染
    try:
        page.wait_for_load_state('networkidle', timeout=15000)
    except PWTimeout:
        pass
    return is_on_jaccount_sso(page)


def get_captcha_image_b64(page):
    img, sel = query_first(page, SEL_CAPTCHA_IMG)
    if not img:
        return None
    try:
        data = img.screenshot()
        return base64.b64encode(data).decode('ascii')
    except Exception:
        return None


def get_captcha_bytes(page):
    """取验证码图片原始字节：优先按 src 用会话 cookie 请求；退回元素截图。"""
    img, _ = query_first(page, SEL_CAPTCHA_IMG)
    if not img:
        return None
    src = img.get_attribute('src')
    if src:
        full = urljoin(page.url, src)
        try:
            resp = page.request.get(full)
            if resp.ok:
                return resp.body()
        except Exception:
            pass
    try:
        return img.screenshot()
    except Exception:
        return None


_OCR = None


def _get_ocr():
    """惰性加载 ddddocr 模型（单例）。"""
    global _OCR
    if _OCR is None:
        import ddddocr  # pip install ddddocr
        _OCR = ddddocr.DdddOcr(show_ad=False)
    return _OCR


def ocr_captcha(img_bytes):
    """识别验证码图片为字符串；无可用引擎返回 None，识别失败返回 ''。优先 ddddocr，退回 pytesseract。"""
    if not img_bytes:
        return None
    try:
        return _get_ocr().classification(img_bytes).strip()
    except Exception:
        pass
    try:
        import io
        import pytesseract
        from PIL import Image
        img = Image.open(io.BytesIO(img_bytes))
        return pytesseract.image_to_string(
            img,
            config='--psm 7 -c tessedit_char_whitelist=0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ',
        ).strip()
    except ImportError:
        return None
    except Exception:
        return ''


def refresh_captcha_js(page):
    """刷新页面验证码（调用页面自带 refreshCaptcha 或点击图片）。"""
    try:
        page.evaluate("if(typeof refreshCaptcha==='function'){refreshCaptcha();}")
        page.wait_for_timeout(600)
    except Exception:
        img, _ = query_first(page, SEL_CAPTCHA_IMG)
        if img:
            try:
                img.click()
                page.wait_for_timeout(600)
            except Exception:
                pass


def auto_login_with_captcha(page, max_tries=4):
    """
    自动识别并提交验证码，最多 max_tries 次。
    返回 ('ok'|'manual_captcha'|'fail', info)；info 在 manual_captcha 时为验证码图片 b64。
    """
    for i in range(max_tries):
        img_bytes = get_captcha_bytes(page)
        cap_b64 = get_captcha_image_b64(page)
        if not img_bytes:
            return 'manual_captcha', cap_b64
        code = ocr_captcha(img_bytes)
        if code is None:
            # 无 OCR 引擎，直接回退人工
            return 'manual_captcha', cap_b64
        log(f"captcha OCR 第 {i + 1} 次: {code!r}")
        if not code or len(code) < 3:
            refresh_captcha_js(page)
            continue
        inp, _ = query_first(page, SEL_CAPTCHA_INPUT)
        if not inp or not fill_input(page, inp, code):
            return 'manual_captcha', cap_b64
        submit_login(page)
        st, info = login_result(page)
        if st == 'ok':
            return 'ok', None
        if st == 'captcha':
            refresh_captcha_js(page)
            continue
        return 'fail', info or '账号或密码可能有误'
    return 'manual_captcha', get_captcha_image_b64(page)


def need_captcha(page):
    for sel in SEL_CAPTCHA_INPUT:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                return True
        except Exception:
            pass
    return False


def fill_input(page, el, value):
    """健壮填值：普通 fill → force fill → 直接设 value 并派发事件（jQuery 表单用 .val() 读取）。"""
    try:
        el.fill(value, timeout=4000)
        return True
    except Exception:
        pass
    try:
        el.fill(value, force=True, timeout=4000)
        return True
    except Exception:
        pass
    try:
        el.evaluate(
            "(el, v) => { el.value = v; el.dispatchEvent(new Event('input',{bubbles:true}));"
            " el.dispatchEvent(new Event('change',{bubbles:true})); }",
            value,
        )
        return True
    except Exception:
        return False


def click_submit(page, el):
    """健壮点击：普通 click → force click → JS click → 直接调 checkForm。"""
    try:
        el.click(timeout=4000)
        return True
    except Exception:
        pass
    try:
        el.click(force=True, timeout=4000)
        return True
    except Exception:
        pass
    try:
        el.evaluate("el => el.click()")
        return True
    except Exception:
        pass
    try:
        page.evaluate("checkForm(document.getElementById('submit-password-button'))")
        return True
    except Exception:
        return False


def do_login_fill(page, native=False):
    """
    填写账号密码，返回是否需要验证码。
    native=True：在 i.sjtu.edu.cn 原生登录页填 #yhm/#mm（页面自带 RSA 加密 JS）。
    native=False（默认）：先点“通过 jAccount 登录”跳到 SSO，再填 #input-login-user/#input-login-pass。
    """
    if not native:
        # 若在原生登录页，先跳到 jAccount SSO
        if is_on_isjtu_native_login(page):
            if not click_jaccount_login(page):
                dump_debug('jaccount_link_not_found')
                raise RuntimeError("未找到“通过 jAccount 登录”入口，见 debug/jaccount_link_not_found.*（可尝试勾选“教务系统账号密码”登录方式）")
        if not is_on_jaccount_sso(page):
            dump_debug('jaccount_sso_unexpected')
        # 确保“密码登录”标签可见（SSO 页可能默认显示二维码/短信）
        try:
            page.evaluate("if(typeof switchLoginType==='function'){switchLoginType('password');}")
        except Exception:
            pass
        try:
            page.wait_for_selector('#input-login-user', state='visible', timeout=12000)
        except PWTimeout:
            pass
        sel_u, sel_p = SEL_USER, SEL_PASS
    else:
        sel_u, sel_p = SEL_NATIVE_USER, SEL_NATIVE_PASS

    u, _ = query_first(page, sel_u)
    if not u or not fill_input(page, u, S.account):
        dump_debug('login_no_user')
        raise RuntimeError("找不到账号输入框或不可用，见 debug/login_no_user.*")

    p, _ = query_first(page, sel_p)
    if not p or not fill_input(page, p, S.password):
        dump_debug('login_no_pass')
        raise RuntimeError("找不到密码输入框或不可用，见 debug/login_no_pass.*")

    return need_captcha(page)


def submit_login(page):
    btn, _ = query_first(page, SEL_SUBMIT)
    native_btn = query_first(page, SEL_NATIVE_SUBMIT)[0]
    target = btn or native_btn
    if target:
        if not click_submit(page, target):
            try:
                page.keyboard.press('Enter')
            except Exception:
                dump_debug('login_no_submit')
                raise RuntimeError("找不到登录按钮，见 debug/login_no_submit.*")
    else:
        try:
            page.keyboard.press('Enter')
        except Exception:
            dump_debug('login_no_submit')
            raise RuntimeError("找不到登录按钮，见 debug/login_no_submit.*")
    # jAccount SSO 用 AJAX 提交（checkForm → ulogin → 成功后 window.location 跳转），
    # 因此轮询等待跳到课表页，最多 30s。
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            if is_on_schedule_page(page):
                return
        except Exception:
            pass
        try:
            page.wait_for_timeout(400)
        except Exception:
            return
    try:
        page.wait_for_load_state('networkidle', timeout=5000)
    except PWTimeout:
        pass


def login_result(page):
    """返回 ('ok'|'captcha'|'fail', info)。"""
    if is_on_schedule_page(page):
        return 'ok', None
    if is_on_jaccount_sso(page) or is_on_isjtu_native_login(page):
        if need_captcha(page):
            cap = get_captcha_image_b64(page)
            return 'captcha', cap
        return 'fail', '仍在登录页（账号/密码可能有误，或需要验证码）'
    # 兜底
    return 'ok' if 'sjtu.edu.cn' in page.url else 'fail', page.url


# ---- 课表页：学期 / 导出 ----

def _select_options(sel):
    items = []
    for o in sel.query_selector_all('option'):
        v = o.get_attribute('value') or ''
        t = (o.inner_text() or '').strip()
        if t and v:  # 跳过 "---请选择---" 空值项
            items.append({'value': v, 'text': t})
    return items


def _selected_option(sel):
    """取 <select> 当前选中项 {value, text}（页面上 selected 的，即默认/当前学期）。"""
    if not sel:
        return None
    try:
        idx = sel.evaluate("el => el.selectedIndex")
        opts = sel.query_selector_all('option')
        if 0 <= idx < len(opts):
            o = opts[idx]
            v = o.get_attribute('value') or ''
            t = (o.inner_text() or '').strip()
            if v:
                return {'value': v, 'text': t}
    except Exception:
        pass
    return None


def get_year_term(page):
    """
    SJTU 课表页有两个下拉：学年 #xnm（值 2025→"2025-2026"）、学期 #xqm
    （值 3→"1"、12→"2"、16→"3"，正方编码）。
    返回 (years, terms, default_year, default_term)，default_* 是页面当前选中项（=当前学期）。
    """
    years, terms = [], []
    yn, _ = query_first(page, ['select#xnm', 'select[name="xnm"]', 'select[id*="xn" i]'])
    if yn:
        years = _select_options(yn)
    xq, _ = query_first(page, ['select#xqm', 'select[name="xqm"]', 'select[id*="xq" i]'])
    if xq:
        terms = _select_options(xq)
    # 兜底：扫描所有 select
    if not years or not terms:
        for s in page.query_selector_all('select'):
            opts = _select_options(s)
            if not opts:
                continue
            if not years and any(re.search(r'\d{4}\s*-\s*\d{4}', it['text']) for it in opts):
                years = opts; yn = s
            elif not terms and all(re.fullmatch(r'\d+', it['text']) for it in opts) and len(opts) <= 4:
                terms = opts; xq = s
    default_year = _selected_option(yn) or (years[0] if years else None)
    default_term = _selected_option(xq) or (terms[0] if terms else None)
    return years, terms, default_year, default_term


def select_year_term(page, year_value, term_value):
    """
    设 #xnm/#xqm 的值（用 jQuery .val() + chosen:updated 同步 chosen 显示），
    再点击 #search_go（查询）触发 jqGrid 重新加载该学期的数据。
    SJTU 课表数据只在点“查询”后才刷新，仅改下拉不会刷新。
    """
    js = (
        "([yn, xq]) => {"
        " const a=document.getElementById('xnm'), b=document.getElementById('xqm');"
        " if(a){ a.value=yn; a.selectedIndex=-1;"
        "   for(let i=0;i<a.options.length;i++){ if(a.options[i].value==yn){a.selectedIndex=i;break;} } }"
        " if(b){ b.value=xq; b.selectedIndex=-1;"
        "   for(let i=0;i<b.options.length;i++){ if(b.options[i].value==xq){b.selectedIndex=i;break;} } }"
        " if(window.jQuery){"
        "   const $yn=jQuery('#xnm'), $xq=jQuery('#xqm');"
        "   if($yn.length){ $yn.val(yn).trigger('change').trigger('chosen:updated'); }"
        "   if($xq.length){ $xq.val(xq).trigger('change').trigger('chosen:updated'); }"
        " } else {"
        "   if(a){ a.dispatchEvent(new Event('change',{bubbles:true})); }"
        "   if(b){ b.dispatchEvent(new Event('change',{bubbles:true})); }"
        " }"
        " return [a&&a.value, b&&b.value];"
        "}"
    )
    try:
        got = page.evaluate(js, [year_value, term_value])
        log(f"set year/term -> xnm={got[0]!r} xqm={got[1]!r}")
    except Exception as e:
        log(f"evaluate set failed: {e}")
        yn, _ = query_first(page, ['select#xnm', 'select[name="xnm"]'])
        xq, _ = query_first(page, ['select#xqm', 'select[name="xqm"]'])
        for el, v in ((yn, year_value), (xq, term_value)):
            if el:
                try: el.select_option(v)
                except Exception:
                    try: el.select_option(label=v)
                    except Exception: pass

    # 点击“查询”触发数据加载
    clicked = False
    go = page.query_selector('#search_go')
    if go:
        try:
            go.click()
            clicked = True
        except Exception:
            pass
    if not clicked:
        for sel in ['button#search_go', 'button:has-text("查询")', 'a:has-text("查询")',
                    'input[value*="查询"]', 'button:has-text("搜索")']:
            el = page.query_selector(sel)
            if el:
                try: el.click(); clicked = True; break
                except Exception: pass
    if not clicked:
        dump_debug('no_search_button')
    # 等 jqGrid 重新加载
    try:
        page.wait_for_load_state('networkidle', timeout=15000)
    except PWTimeout:
        pass
    try:
        page.wait_for_timeout(800)
    except Exception:
        pass


def set_list_layout(page):
    """点击“列表”标签（#table2，data-type=list），确保导出列表式。"""
    # 精确选择器优先
    for sel in ['button[href="#table2"]', 'button[data-type="list"]',
                'a[href="#table2"]', 'a[data-type="list"]']:
        el = page.query_selector(sel)
        if el:
            try:
                el.click()
                try: page.wait_for_timeout(500)
                except Exception: pass
                return True
            except Exception:
                pass
    # 兜底：文本匹配
    for sel in ['button', 'a', 'label', 'input[type="radio"]', 'option']:
        for el in page.query_selector_all(sel):
            try:
                txt = (el.inner_text() or el.get_attribute('value') or '').strip()
            except Exception:
                txt = ''
            if txt in ('列表', 'list', 'List', 'LIST'):
                try:
                    el.click()
                    return True
                except Exception:
                    pass
    return False


def try_export_pdf(page, timeout=30000):
    """
    触发 PDF 下载并捕获。优先点击 #shcPDF（输出PDF）按钮并 expect_download；
    失败则扫描“导出/打印/PDF/下载”按钮；再失败扫描含 pdf 的链接。
    返回 (download_obj | raw_bytes | None, kind)。
    """
    # 1) 精确：#shcPDF
    el = page.query_selector('button#shcPDF')
    if el:
        try:
            with page.expect_download(timeout=timeout) as di:
                el.click()
            return di.value, 'download'
        except PWTimeout:
            pass
        except Exception:
            pass

    # 2) 扫描描含导出关键词的按钮/链接
    candidates = []
    for sel in ['button', 'a', 'input[type="button"]', 'input[type="submit"]', 'span', 'li']:
        for el in page.query_selector_all(sel):
            try:
                txt = (el.inner_text() or el.get_attribute('value') or '').strip()
            except Exception:
                txt = ''
            href = el.get_attribute('href') or ''
            if any(k in txt for k in EXPORT_KEYWORDS) or (href and re.search(r'pdf', href, re.I)):
                candidates.append((el, txt, href))

    for el, txt, href in candidates:
        try:
            with page.expect_download(timeout=timeout) as di:
                el.click()
            return di.value, 'download'
        except PWTimeout:
            continue
        except Exception:
            continue

    # 3) 含 pdf 的链接直接访问
    for el, txt, href in candidates:
        if href and re.search(r'pdf', href, re.I):
            full = urljoin(page.url, href)
            try:
                with page.expect_download(timeout=timeout) as di:
                    page.goto(full)
                return di.value, 'download'
            except Exception:
                try:
                    resp = page.request.get(full)
                    if resp.ok:
                        return resp.body(), 'bytes'
                except Exception:
                    pass
    return None, None


def get_student_name(page):
    """从课表页文本取学生姓名（标题为“X的课表”或“X课表”）。"""
    try:
        body = page.inner_text('body')
    except Exception:
        return ''
    # 优先匹配“X的课表”
    m = re.search(r'([\u4e00-\u9fff]{2,4})的课表', body)
    if m:
        return m.group(1)
    m = re.search(r'([\u4e00-\u9fff]{2,4})\s*课表', body)
    return m.group(1) if m else ''


def sem_tag(year_text, term_text):
    """学年文本“2025-2026” + 学期文本“2” → “2025-2026-2”。"""
    y = (year_text or '').strip()
    t = (term_text or '').strip()
    if y and t:
        return f"{y}-{t}"
    return (y or t) or 'unknown'



# ============================== API ==============================

@app.route('/')
def index():
    return Response(INDEX_HTML, mimetype='text/html')


@app.route('/api/accounts', methods=['GET'])
def api_accounts():
    accs = load_accounts()
    out = [{'index': i, 'label': account_label(a), 'account': a.get('account', '')}
           for i, a in enumerate(accs)]
    return jsonify(ok=True, accounts=out)


@app.route('/api/logout', methods=['POST'])
def api_logout():
    """清空持久化 cookie，便于切换账号。"""
    with S.lock:
        try:
            if S.ctx:
                S.ctx.clear_cookies()
            S.logged_in = False
            S.account = S.password = None
            return jsonify(ok=True)
        except Exception as e:
            return jsonify(ok=False, error=str(e)), 500


@app.route('/api/login', methods=['POST'])
def api_login():
    data = flask_request.get_json(force=True) or {}
    headed = bool(data.get('headed', False))
    native = bool(data.get('native', False))
    explicit_index = data.get('account_index')  # int | None
    new_account = (data.get('account') or '').strip()
    new_password = data.get('password') or ''
    remember = bool(data.get('remember', True))
    auto_captcha = bool(data.get('auto_captcha', True))
    force = bool(data.get('force', False))

    with S.lock:
        try:
            S.ensure(headed=headed)

            # 显式选了某账号 / 填了新账号 → 清 cookie 强制以该账号重新登录
            if explicit_index is not None or new_account:
                try:
                    S.ctx.clear_cookies()
                except Exception:
                    pass
            elif force:
                try:
                    S.ctx.clear_cookies()
                except Exception:
                    pass

            S.page.goto(SJTU_URL)
            try:
                S.page.wait_for_load_state('networkidle', timeout=25000)
            except PWTimeout:
                pass

            # 已登录（持久 cookie 有效）且未显式指定换账号 → 直接成功
            if is_on_schedule_page(S.page) and explicit_index is None and not new_account:
                S.logged_in = True
                student = get_student_name(S.page)
                # 尝试按学生名关联到已保存账号
                _associate_account_by_student(student)
                return jsonify(ok=True, logged_in=True, student=student, message='已处于登录态')

            # 解析要用的凭据
            if explicit_index is not None:
                accs = load_accounts()
                if not (0 <= explicit_index < len(accs)):
                    return jsonify(ok=False, error='账号不存在'), 400
                S.account = accs[explicit_index].get('account', '')
                S.password = accs[explicit_index].get('password', '')
                S.remember = True
            elif new_account:
                if not new_account or not new_password:
                    return jsonify(ok=False, error='请填写账号和密码'), 400
                S.account = new_account
                S.password = new_password
                S.remember = remember
            else:
                # 未指定：依赖 cookie；不行就用最后一个已保存账号
                accs = load_accounts()
                if accs:
                    S.account = accs[-1].get('account', '')
                    S.password = accs[-1].get('password', '')
                    S.remember = True
                else:
                    S.account = S.password = None

            # 没凭据可登录 → 让前端收集
            if not S.account or not S.password:
                return jsonify(ok=True, logged_in=False, need_creds=True,
                               accounts=[{'index': i, 'label': account_label(a)}
                                         for i, a in enumerate(load_accounts())])

            need = do_login_fill(S.page, native=native)
            if need:
                if auto_captcha:
                    # 自动识别验证码并提交，失败再回退人工
                    st, info = auto_login_with_captcha(S.page, max_tries=4)
                    if st == 'ok':
                        S.logged_in = True
                        _persist_after_login()
                        return jsonify(ok=True, logged_in=True, student=get_student_name(S.page))
                    if st == 'fail':
                        return jsonify(ok=True, logged_in=False, need_captcha=False, error=info or '登录失败')
                    # manual_captcha：info 为图片 b64
                    cap = info
                    if not cap:
                        dump_debug('login_captcha_nofound')
                        return jsonify(ok=False, error='验证码自动识别失败且未定位到图片，见 debug/login_captcha_nofound.*；可取消“自动识别”勾选“有头模式”手动登录'), 500
                    return jsonify(ok=True, logged_in=False, need_captcha=True, captcha=cap, auto_failed=True)
                cap = get_captcha_image_b64(S.page)
                if not cap:
                    dump_debug('login_captcha_nofound')
                    return jsonify(ok=False, error='需要验证码但未定位到验证码图片，见 debug/login_captcha_nofound.*；可勾选“有头模式”手动登录'), 500
                return jsonify(ok=True, logged_in=False, need_captcha=True, captcha=cap)
            submit_login(S.page)
            st, info = login_result(S.page)
            if st == 'ok':
                S.logged_in = True
                _persist_after_login()
                return jsonify(ok=True, logged_in=True, student=get_student_name(S.page))
            if st == 'captcha':
                return jsonify(ok=True, logged_in=False, need_captcha=True, captcha=info)
            return jsonify(ok=True, logged_in=False, need_captcha=False, error=info or '登录失败')
        except Exception as e:
            log(traceback.format_exc())
            return jsonify(ok=False, error=str(e)), 500


def _associate_account_by_student(student):
    """按学生名把当前会话关联到已保存账号（cookie 免登时识别是谁）。"""
    if not student:
        return
    for a in load_accounts():
        if a.get('label') == student or a.get('account') == student:
            S.account = a.get('account', S.account)
            S.password = a.get('password', S.password)
            return


def _persist_after_login():
    """登录成功后，用课表页学生名作为标签保存当前账号。"""
    if S.remember and S.account:
        student = ''
        try:
            student = get_student_name(S.page)
        except Exception:
            pass
        upsert_account(S.account, S.password, label=student or S.account)


@app.route('/api/captcha', methods=['POST'])
def api_captcha():
    data = flask_request.get_json(force=True) or {}
    code = (data.get('code') or '').strip()
    if not code:
        return jsonify(ok=False, error='请输入验证码'), 400
    with S.lock:
        try:
            inp, _ = query_first(S.page, SEL_CAPTCHA_INPUT)
            if not inp or not fill_input(S.page, inp, code):
                dump_debug('captcha_no_input')
                return jsonify(ok=False, error='找不到验证码输入框，见 debug/')
            submit_login(S.page)
            st, info = login_result(S.page)
            if st == 'ok':
                S.logged_in = True
                _persist_after_login()
                return jsonify(ok=True, logged_in=True, student=get_student_name(S.page))
            if st == 'captcha':
                return jsonify(ok=True, logged_in=False, need_captcha=True, captcha=info, error='验证码有误，请重试')
            return jsonify(ok=True, logged_in=False, error=info or '登录失败')
        except Exception as e:
            log(traceback.format_exc())
            return jsonify(ok=False, error=str(e)), 500


@app.route('/api/semesters', methods=['GET'])
def api_semesters():
    with S.lock:
        if not S.logged_in or not S.page:
            return jsonify(ok=False, error='未登录'), 400
        try:
            # 确保在课表页
            if not is_on_schedule_page(S.page):
                S.page.goto(SJTU_URL)
                try:
                    S.page.wait_for_load_state('networkidle', timeout=15000)
                except PWTimeout:
                    pass
            years, terms, dy, dt = get_year_term(S.page)
            student = get_student_name(S.page)
            if not years and not terms:
                dump_debug('semesters')
            return jsonify(ok=True, years=years, terms=terms,
                           default_year=dy, default_term=dt,
                           student=student, url=S.page.url)
        except Exception as e:
            log(traceback.format_exc())
            return jsonify(ok=False, error=str(e)), 500


@app.route('/api/download', methods=['POST'])
def api_download():
    data = flask_request.get_json(force=True) or {}
    year = data.get('year') or ''
    term = data.get('term') or ''
    year_text = data.get('year_text') or ''
    term_text = data.get('term_text') or term
    if not year or not term:
        return jsonify(ok=False, error='未选择学年或学期'), 400
    with S.lock:
        if not S.logged_in or not S.page:
            return jsonify(ok=False, error='未登录'), 400
        try:
            # 选学年+学期
            select_year_term(S.page, year, term)
            # 切到“列表”显示
            set_list_layout(S.page)
            dump_debug('before_export')
            result, kind = try_export_pdf(S.page)
            if result is None:
                dump_debug('export_failed')
                return jsonify(ok=False, error='未找到导出/PDF 入口，见 debug/export_failed.* 与 debug/before_export.*（可用“手动抓取”填入 PDF 链接）')
            # 保存
            os.makedirs(PDF_DIR, exist_ok=True)
            student = get_student_name(S.page) or '课表'
            fname = f"{student}({sem_tag(year_text, term_text)})课表.pdf"
            fname = re.sub(r'[\\/:\*\?"<>\|]', '_', fname)
            path = os.path.join(PDF_DIR, fname)
            if kind == 'download':
                result.save_as(path)
            else:
                with open(path, 'wb') as f:
                    f.write(result)
            log(f"saved -> {path}")
            return jsonify(ok=True, path=path, filename=fname)
        except Exception as e:
            log(traceback.format_exc())
            return jsonify(ok=False, error=str(e)), 500


@app.route('/api/fetch_raw', methods=['POST'])
def api_fetch_raw():
    """手动抓取：登录态下用浏览器 cookie 直接 GET 用户给的 URL 并保存。"""
    data = flask_request.get_json(force=True) or {}
    url = (data.get('url') or '').strip()
    year_text = data.get('year_text') or ''
    term_text = data.get('term_text') or ''
    if not url:
        return jsonify(ok=False, error='请提供 PDF 链接'), 400
    with S.lock:
        if not S.page:
            return jsonify(ok=False, error='浏览器未启动'), 400
        try:
            # 优先当下载捕获
            try:
                with S.page.expect_download(timeout=30000) as di:
                    S.page.goto(url)
                dl = di.value
                os.makedirs(PDF_DIR, exist_ok=True)
                student = get_student_name(S.page) or '课表'
                fname = f"{student}({sem_tag(year_text, term_text)})课表.pdf"
                fname = re.sub(r'[\\/:\*\?"<>\|]', '_', fname)
                path = os.path.join(PDF_DIR, fname)
                dl.save_as(path)
                return jsonify(ok=True, path=path, filename=fname)
            except PWTimeout:
                pass
            # 否则直接取字节
            resp = S.page.request.get(url)
            if resp.ok:
                ct = resp.headers.get('content-type', '')
                body = resp.body()
                if not body or ('pdf' not in ct.lower() and body[:4] != b'%PDF'):
                    return jsonify(ok=False, error=f'响应非 PDF（content-type={ct}, {len(body)}B）')
                os.makedirs(PDF_DIR, exist_ok=True)
                student = get_student_name(S.page) or '课表'
                fname = f"{student}({sem_tag(year_text, term_text)})课表.pdf"
                fname = re.sub(r'[\\/:\*\?"<>\|]', '_', fname)
                path = os.path.join(PDF_DIR, fname)
                with open(path, 'wb') as f:
                    f.write(body)
                return jsonify(ok=True, path=path, filename=fname)
            return jsonify(ok=False, error=f'HTTP {resp.status}')
        except Exception as e:
            log(traceback.format_exc())
            return jsonify(ok=False, error=str(e)), 500


@app.route('/api/captcha/refresh', methods=['POST'])
def api_captcha_refresh():
    """刷新验证码：优先调用页面自带 refreshCaptcha()，再截图返回。"""
    with S.lock:
        if not S.page:
            return jsonify(ok=False, error='浏览器未启动'), 400
        try:
            try:
                S.page.evaluate("if(typeof refreshCaptcha==='function'){refreshCaptcha();}")
                S.page.wait_for_timeout(700)
            except Exception:
                # 退而求其次：点击验证码图片
                img, _ = query_first(S.page, SEL_CAPTCHA_IMG)
                if img:
                    try:
                        img.click()
                        S.page.wait_for_timeout(700)
                    except Exception:
                        pass
            cap = get_captcha_image_b64(S.page)
            if not cap:
                dump_debug('captcha_refresh_failed')
                return jsonify(ok=False, error='未找到验证码图片')
            return jsonify(ok=True, captcha=cap)
        except Exception as e:
            log(traceback.format_exc())
            return jsonify(ok=False, error=str(e)), 500


@app.route('/api/inspect', methods=['GET'])
def api_inspect():
    """导出当前页面 HTML + 截图到 debug/，便于排查。"""
    with S.lock:
        if not S.page:
            return jsonify(ok=False, error='浏览器未启动'), 400
        name = f"inspect_{int(time.time())}"
        dump_debug(name)
        return jsonify(ok=True, debug=f"debug/{name}.html", url=S.page.url)


@app.route('/api/reset', methods=['POST'])
def api_reset():
    with S.lock:
        S.reset()
    return jsonify(ok=True)


# ============================== 前端 ==============================

INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>SJTU 课表下载</title>
<style>
  :root { --bg:#0f172a; --card:#1e293b; --txt:#e2e8f0; --muted:#94a3b8; --accent:#6366f1; --border:#334155; --ok:#22c55e; --err:#ef4444; --warn:#f59e0b; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:"Segoe UI","PingFang SC","Microsoft YaHei",system-ui,sans-serif; background:linear-gradient(135deg,#0f172a,#1e293b); color:var(--txt); min-height:100vh; display:flex; justify-content:center; align-items:flex-start; padding:32px 16px; }
  .card { width:100%; max-width:480px; background:var(--card); border:1px solid var(--border); border-radius:16px; padding:28px; box-shadow:0 20px 50px rgba(0,0,0,.4); }
  h1 { margin:0 0 6px; font-size:22px; background:linear-gradient(135deg,#818cf8,#c084fc); -webkit-background-clip:text; background-clip:text; color:transparent; }
  .sub { color:var(--muted); font-size:13px; margin:0 0 22px; line-height:1.5; }
  label { display:block; font-size:13px; color:var(--muted); margin:14px 0 6px; }
  input[type=text], input[type=password] { width:100%; padding:11px 12px; border-radius:9px; border:1px solid var(--border); background:#0f172a; color:var(--txt); font-size:14px; outline:none; }
  input:focus { border-color:var(--accent); box-shadow:0 0 0 3px rgba(99,102,241,.2); }
  .row { display:flex; gap:10px; align-items:center; }
  .capimg { height:46px; border-radius:8px; border:1px solid var(--border); cursor:pointer; background:#0f172a; }
  .btn { width:100%; margin-top:18px; padding:12px; border:0; border-radius:10px; background:linear-gradient(135deg,#6366f1,#8b5cf6); color:#fff; font-size:15px; font-weight:700; cursor:pointer; transition:transform .15s; }
  .btn:hover { transform:translateY(-1px); }
  .btn:disabled { opacity:.5; cursor:not-allowed; transform:none; }
  .btn.ghost { background:#334155; margin-top:10px; }
  .btn.primary { background:linear-gradient(135deg,#f59e0b,#ef4444); font-size:16px; padding:14px; box-shadow:0 6px 18px rgba(239,68,68,.25); }
  .row { display:flex; gap:10px; }
  .row > * { margin-top:0; }
  select { width:100%; padding:11px 12px; border-radius:9px; border:1px solid var(--border); background:#0f172a; color:var(--txt); font-size:14px; }
  .log { margin-top:18px; max-height:180px; overflow:auto; background:#0b1220; border:1px solid var(--border); border-radius:10px; padding:12px; font-size:12px; font-family:ui-monospace,Menlo,Consolas,monospace; color:var(--muted); white-space:pre-wrap; }
  .step { display:none; }
  .step.show { display:block; }
  .badge { display:inline-block; font-size:12px; padding:2px 9px; border-radius:999px; margin-left:8px; }
  .ok { color:var(--ok); } .err { color:var(--err); } .warn { color:var(--warn); }
  .chk { display:flex; align-items:center; gap:8px; font-size:13px; color:var(--muted); margin-top:12px; }
  .chk input { width:auto; }
  .hint { font-size:12px; color:var(--muted); margin-top:8px; line-height:1.5; }
  a { color:#818cf8; }
</style>
</head>
<body>
  <div class="card">
    <h1>SJTU 课表下载</h1>
    <p class="sub">登录上海交通大学教学信息服务网，选择学期后下载“列表”式 PDF 课表到 <code>pdf/</code>。</p>

    <div id="step-login" class="step show">
      <div id="account-pick-wrap">
        <label>选择账号</label>
        <select id="account-pick"></select>
      </div>
      <div id="new-account-fields">
        <label>jAccount 账号</label>
        <input type="text" id="account" autocomplete="username" placeholder="如 学号 / jaccount" />
        <label>密码</label>
        <input type="password" id="password" autocomplete="current-password" placeholder="jAccount 密码" />
        <label class="chk"><input type="checkbox" id="remember" checked /> 记住此账号（本机保存，下次免输入）</label>
      </div>
      <div id="saved-account-note" class="hint" style="display:none"></div>
      <label class="chk"><input type="checkbox" id="headed" /> 有头模式（看得到浏览器，便于人工辅助登录）</label>
      <label class="chk"><input type="checkbox" id="native" /> 用教务系统账号密码登录（非 jAccount，访客/无校园卡用户）</label>
      <label class="chk"><input type="checkbox" id="auto" checked /> 自动识别验证码（无需手动输入；识别失败再回退人工）</label>
      <button class="btn" id="btn-login">登录</button>
    </div>

    <div id="step-captcha" class="step">
      <label>图形验证码（点击图片可刷新）</label>
      <div class="row">
        <img id="capimg" class="capimg" alt="验证码" title="点击刷新" />
        <input type="text" id="captcha" placeholder="验证码" style="flex:1" />
      </div>
      <button class="btn" id="btn-captcha">提交验证码</button>
      <p class="hint">若验证码总是错误，可勾选“有头模式”后重新登录，在弹出的浏览器里手动完成。</p>
      <button class="btn ghost" id="btn-back-to-login">返回换账号</button>
    </div>

    <div id="step-semester" class="step">
      <button class="btn primary" id="btn-download-current">⭐ 下载当前学期课表</button>
      <label>或选择其他学年/学期</label>
      <div class="row">
        <select id="year" style="flex:1"></select>
        <select id="term" style="flex:1"></select>
      </div>
      <button class="btn" id="btn-download">下载所选学期</button>
      <div class="row">
        <button class="btn ghost" id="btn-refresh-sem">重新获取</button>
        <button class="btn ghost" id="btn-switch">切换账号</button>
      </div>
      <p class="hint">若自动下载失败，会写入 debug/ 目录。可在下面粘贴 PDF 链接手动抓取。</p>
      <label>手动抓取 PDF 链接（可选）</label>
      <input type="text" id="rawurl" placeholder="https://i.sjtu.edu.cn/.../xxx.pdf?..." />
      <button class="btn ghost" id="btn-raw">用此链接抓取</button>
    </div>

    <div class="log" id="log">就绪。</div>
  </div>

<script>
const $ = s => document.querySelector(s);
const log = (m, cls) => { const l=$('#log'); const s=document.createElement('div'); if(cls) s.className=cls; s.textContent=m; l.appendChild(s); l.scrollTop=l.scrollHeight; };
const show = id => { ['step-login','step-captcha','step-semester'].forEach(x=>$('#'+x).classList.toggle('show', x===id)); };
const post = (u,d) => fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})}).then(r=>r.json());
const get = u => fetch(u).then(r=>r.json());

let CURRENT = {year:null, term:null};  // 当前学期（页面默认选中）

function updateLoginFields(){
  const sel=$('#account-pick');
  const saved = sel.value !== '';
  $('#new-account-fields').style.display = saved ? 'none' : '';
  const note=$('#saved-account-note');
  if(saved){
    const opt=sel.options[sel.selectedIndex];
    note.style.display=''; note.textContent='将使用已保存账号：'+(opt?.textContent||'')+'（密码已保存，点登录即可）';
  } else { note.style.display='none'; }
}

async function loadAccounts(){
  try{
    const r=await get('/api/accounts');
    const sel=$('#account-pick');
    sel.innerHTML='';
    const none=document.createElement('option'); none.value=''; none.textContent='➕ 新账号…'; sel.appendChild(none);
    const accs=r.accounts||[];
    accs.forEach(a=>{ const o=document.createElement('option'); o.value=a.index; o.textContent=a.label||a.account; sel.appendChild(o); });
    if(accs.length){ sel.value=String(accs[accs.length-1].index); }
    updateLoginFields();
    return accs.length;
  }catch(e){ return 0; }
}

$('#account-pick').onchange = updateLoginFields;

// 统一登录入口
async function doLogin(payload){
  $('#btn-login') && ($('#btn-login').disabled=true);
  log(payload && (payload.account_index!=null || payload.account) ? '正在登录…' : '尝试免登录…');
  try{
    const r=await post('/api/login', payload||{});
    if(!r.ok){ log('登录出错: '+(r.error||''),'err'); $('#btn-login').disabled=false; return; }
    if(r.logged_in){ log('登录成功 ✓  '+(r.student?('('+r.student+')'):''),'ok'); loadSemesters(); return; }
    if(r.need_captcha){
      if(r.auto_failed) log('验证码自动识别未通过，请手动输入','warn');
      else log('需要验证码');
      if(r.captcha) $('#capimg').src='data:image/png;base64,'+r.captcha; $('#captcha').value=''; show('step-captcha'); return;
    }
    if(r.need_creds){ log('请选择/输入账号后登录','warn'); show('step-login'); $('#btn-login').disabled=false; return; }
    log('登录失败: '+(r.error||''),'err'); $('#btn-login').disabled=false;
  }catch(e){ log('请求失败: '+e,'err'); $('#btn-login').disabled=false; }
}

$('#btn-login').onclick = async () => {
  const sel=$('#account-pick');
  const headed=$('#headed').checked, native=$('#native').checked, auto_captcha=$('#auto').checked;
  if(sel.value!==''){
    // 用已保存账号
    await doLogin({account_index:parseInt(sel.value,10), headed, native, auto_captcha});
  }else{
    // 新账号
    const account=$('#account').value.trim(), password=$('#password').value;
    if(!account||!password){ log('请填写账号和密码','err'); return; }
    await doLogin({account, password, remember:$('#remember').checked, headed, native, auto_captcha});
  }
};

// 页面加载：若有已保存账号，自动尝试免登录（依赖持久 cookie）
(async () => {
  const n = await loadAccounts();
  if(n>0){ await doLogin({headed:false, native:false, auto_captcha:true}); }
  else { show('step-login'); }
})();

$('#capimg').onclick = async () => {
  log('刷新验证码…');
  const r=await post('/api/captcha/refresh',{});
  if(r.ok && r.captcha) $('#capimg').src='data:image/png;base64,'+r.captcha;
  else log('刷新失败: '+(r.error||''),'err');
};

$('#btn-captcha').onclick = async () => {
  const code=$('#captcha').value.trim();
  if(!code){ log('请输入验证码','err'); return; }
  $('#btn-captcha').disabled=true; log('提交验证码…');
  try{
    const r=await post('/api/captcha',{code});
    if(r.logged_in){ log('登录成功 ✓  '+(r.student?('('+r.student+')'):''),'ok'); loadSemesters(); }
    else if(r.need_captcha){ log(r.error||'验证码错误，重试','warn'); if(r.captcha) $('#capimg').src='data:image/png;base64,'+r.captcha; $('#captcha').value=''; $('#btn-captcha').disabled=false; }
    else log('登录失败: '+(r.error||''),'err'), $('#btn-captcha').disabled=false;
  }catch(e){ log('请求失败: '+e,'err'); $('#btn-captcha').disabled=false; }
};

$('#btn-back-to-login').onclick = async () => { show('step-login'); $('#btn-login').disabled=false; };

async function loadSemesters(){
  log('获取学年/学期列表…'); show('step-semester');
  try{
    const r=await get('/api/semesters');
    if(!r.ok){ log('获取失败: '+(r.error||''),'err'); return; }
    const ysel=$('#year'), tsel=$('#term');
    ysel.innerHTML=''; tsel.innerHTML='';
    (r.years||[]).forEach(s=>{ const o=document.createElement('option'); o.value=s.value; o.textContent=s.text; ysel.appendChild(o); });
    (r.terms||[]).forEach(s=>{ const o=document.createElement('option'); o.value=s.value; o.textContent=s.text; tsel.appendChild(o); });
    // 记录当前学期（页面默认选中）
    CURRENT.year = r.default_year || (r.years&&r.years[0]) || null;
    CURRENT.term = r.default_term || (r.terms&&r.terms[0]) || null;
    // 下拉默认也指向当前学期
    const yi = (r.years||[]).findIndex(o=>o.value===(CURRENT.year||{}).value);
    if(yi>=0) ysel.selectedIndex=yi;
    const ti = (r.terms||[]).findIndex(o=>o.value===(CURRENT.term||{}).value);
    if(ti>=0) tsel.selectedIndex=ti;
    if(r.student) log('学生: '+r.student);
    if(CURRENT.year&&CURRENT.term) log('当前学期: '+CURRENT.year.text+' 第'+CURRENT.term.text+'学期（点上方按钮直接下载）','ok');
    if(!(r.years||[]).length && !(r.terms||[]).length) log('未找到下拉，可点“重新获取”或检查 debug/','warn');
  }catch(e){ log('请求失败: '+e,'err'); }
}
$('#btn-refresh-sem').onclick = loadSemesters;

$('#btn-switch').onclick = async () => {
  log('切换账号…');
  await post('/api/logout',{});
  CURRENT={year:null,term:null};
  await loadAccounts();
  show('step-login'); $('#btn-login').disabled=false;
};

async function downloadOne(year, term, label){
  if(!year||!term){ log('未选择学年或学期','err'); return; }
  $('#btn-download').disabled=true; $('#btn-download-current').disabled=true;
  log('下载中: '+label+' …');
  try{
    const r=await post('/api/download',{year:year.value,term:term.value,year_text:year.text,term_text:term.text});
    if(r.ok){ log('已保存: '+r.path,'ok'); }
    else log('下载失败: '+(r.error||''),'err');
  }catch(e){ log('请求失败: '+e,'err'); }
  finally{ $('#btn-download').disabled=false; $('#btn-download-current').disabled=false; }
}

// 默认：下载当前学期
$('#btn-download-current').onclick = () => {
  const y=CURRENT.year, t=CURRENT.term;
  if(!y||!t){ log('当前学期未获取到，先点“重新获取”','err'); return; }
  downloadOne(y, t, '当前学期 '+y.text+' 第'+t.text+'学期');
};
// 下载所选学期
$('#btn-download').onclick = () => {
  const ysel=$('#year'), tsel=$('#term');
  const y={value:ysel.value, text:ysel.options[ysel.selectedIndex]?.text||ysel.value};
  const t={value:tsel.value, text:tsel.options[tsel.selectedIndex]?.text||tsel.value};
  downloadOne(y, t, '所选 '+y.text+' 第'+t.text+'学期');
};

$('#btn-raw').onclick = async () => {
  const url=$('#rawurl').value.trim();
  const ysel=$('#year'), tsel=$('#term');
  const yt=ysel.options[ysel.selectedIndex]?.text||'';
  const tt=tsel.options[tsel.selectedIndex]?.text||'';
  if(!url){ log('请粘贴 PDF 链接','err'); return; }
  log('手动抓取…');
  try{
    const r=await post('/api/fetch_raw',{url,year_text:yt,term_text:tt});
    if(r.ok) log('已保存: '+r.path,'ok'); else log('失败: '+(r.error||''),'err');
  }catch(e){ log('请求失败: '+e,'err'); }
};
</script>
</body>
</html>
"""


@app.route('/api/health')
def health():
    return jsonify(ok=True, active=S.page is not None, logged_in=S.logged_in)


if __name__ == '__main__':
    os.makedirs(PDF_DIR, exist_ok=True)
    log(f"PDF 目录: {PDF_DIR}")
    log(f"访问 http://127.0.0.1:{PORT}")
    # 单线程：Playwright sync API 需固定线程
    app.run(host='127.0.0.1', port=PORT, threaded=False, use_reloader=False, debug=False)
