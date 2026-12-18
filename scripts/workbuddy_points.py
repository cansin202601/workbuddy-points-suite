#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy 积分助手 —— 签到 + 派猫猫旅行（通用云端版）

作者：利嘉眼睛哥
版权：© 2026 利嘉眼睛哥 · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫 · 保留所有权利

特性：
  - 零第三方依赖，仅用 Python 标准库，可运行于任意有 Python 3 的环境（含云端定时调度）。
  - Windows 下若本机 WorkBuddy 客户端正在运行，可自动从其主进程内存读取当前有效的
    accessToken（只读、不修改、不写磁盘，约 1~3 秒），无需手动导出 token。
  - Windows 之外的环境保持原有行为：不依赖本机客户端，不读取任何本地文件。
  - 不含任何账号凭证：accessToken / uid / domain 全部由使用者在运行时提供或自动读取。
  - 幂等安全：今日已签 / 今日已派 / 旅行中 均自动跳过，不重复操作。
  - 输出脱敏：token 仅以 eyJ...xxxx 形态出现，不打印明文。
  - 有限重试：网络错误 / 5xx 自动重试 2 次；状态查询失败时幂等兜底并标记 uncertain。
  - 运行记录：每次运行追加到 ~/.workbuddy/points-suite/history.jsonl，并自动刷新结果面板
    panel.html（--no-record 可关闭；数据目录可用 WORKBUDDY_POINTS_DATA 覆盖）。

凭证提供方式（优先级从高到低）：
  1. 命令行参数：--token <accessToken> [--uid <uid>] [--domain <domain>]
  2. 环境变量：WORKBUDDY_TOKEN [--uid 时可用 WORKBUDDY_UID]
  3. 自动读取（Windows，需本机 WorkBuddy 客户端已登录且正在运行）：
     本脚本会列出所有名称含 WorkBuddy 的进程，读取其可读内存区域，匹配
     JWT（eyJ 开头，typ=Bearer，iss 含 workbuddy），取过期时间最晚的一个。
     可用 --no-auto-token 关闭此行为。
  4. uid / domain 若未提供，会尝试从 accessToken 的 JWT 载荷中自动解析（sub / iss）。

用法示例：
  python workbuddy_points.py                       # 签到 + 派猫（默认 all，自动取 token）
  export WORKBUDDY_TOKEN="eyJ..."
  python workbuddy_points.py                       # 签到 + 派猫（默认 all）
  python workbuddy_points.py --mode checkin        # 只签到
  python workbuddy_points.py --mode travel         # 只派猫
  python workbuddy_points.py --token "eyJ..." --uid "xxx" --domain "www.workbuddy.cn"
"""
import argparse
import base64
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

# 官方接口（WorkBuddy 成长体系公开 HTTP 接口）
ENDPOINT = "https://copilot.tencent.com"
CHECKIN_STATUS_PATH = "/v2/billing/meter/checkin-activity-status"
CHECKIN_CLAIM_PATH = "/v2/billing/meter/daily-checkin"
TRAVEL_STATUS_PATH = "/activity/growth/buddy/travel/status"
TRAVEL_CONFIG_PATH = "/activity/growth/buddy/travel/config"
TRAVEL_DEPART_PATH = "/activity/growth/buddy/travel/depart"
TRAVEL_CLAIM_PATH = "/activity/growth/buddy/travel/claim"

DEFAULT_DOMAIN = "www.workbuddy.cn"
MAX_RETRIES = 2   # 网络错误 / 5xx 最多重试次数
RETRY_DELAY = 1   # 重试间隔（秒）


def bj_now():
    """北京时间字符串。"""
    return (datetime.datetime.now(datetime.timezone.utc) +
            datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")


def mask(secret):
    """凭证脱敏：仅保留前 5 后 4 位。"""
    if not isinstance(secret, str) or len(secret) <= 10:
        return "<empty/short>"
    return secret[:5] + "..." + secret[-4:]


def parse_jwt(token):
    """解析 JWT 载荷（不校验签名，仅取字段），失败返回 {}。"""
    try:
        seg = token.split(".")[1]
        seg += "=" * (-len(seg) % 4)
        return json.loads(base64.urlsafe_b64decode(seg))
    except Exception:
        return {}


def resolve_identity(token, uid_arg, domain_arg):
    """从 token 解析 uid / domain / 过期时间，命令行/环境变量优先。"""
    payload = parse_jwt(token)
    uid = (uid_arg or os.environ.get("WORKBUDDY_UID") or payload.get("sub") or "")
    domain = (domain_arg or os.environ.get("WORKBUDDY_DOMAIN") or "")
    if not domain:
        iss = payload.get("iss") or ""  # e.g. https://www.workbuddy.cn/auth/realms/copilot
        if "://" in iss:
            domain = iss.split("://", 1)[1].split("/", 1)[0]
        domain = domain or DEFAULT_DOMAIN
    exp = payload.get("exp")
    days_left = None
    if isinstance(exp, (int, float)):
        days_left = (exp - datetime.datetime.now().timestamp()) / 86400.0
    return uid, domain, days_left


def is_ok(code, resp):
    """统一判断响应是否成功：HTTP 200 且 code 为 0（兼容字符串 "0" 与缺失）。"""
    if code != 200 or not isinstance(resp, dict):
        return False
    if "code" not in resp:
        return True
    return resp.get("code") == 0 or resp.get("code") == "0"


def make_client(token, uid, domain, endpoint):
    """构造一个带鉴权头的 HTTP POST/GET 请求器（网络错误/5xx 自动有限重试）。"""
    def call_once(method, path, body=None):
        headers = {
            "Accept": "application/json",
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "X-User-Id": uid or "",
            "X-Domain": domain or "",
            "User-Agent": "Mozilla/5.0 WorkBuddy/5.3",
            "Referer": "https://www.workbuddy.cn/",
        }
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(endpoint + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.getcode(), json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace") if e.fp else ""
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"_raw": raw}
        except Exception as e:
            return -1, {"error": "request_failed: %s" % e}

    def call(method, path, body=None):
        code, resp = call_once(method, path, body)
        for _ in range(MAX_RETRIES):
            retryable = (code == -1) or (isinstance(code, int) and 500 <= code <= 599)
            if not retryable:
                break
            time.sleep(RETRY_DELAY)
            code, resp = call_once(method, path, body)
        return code, resp
    return call


def do_checkin(call):
    """每日签到：先查状态，未签才领取；状态查询失败时领取接口幂等兜底。"""
    code, resp = call("POST", CHECKIN_STATUS_PATH, {})
    if not is_ok(code, resp):
        # 状态查询失败（含重试后）：领取接口幂等，直接尝试领取；结果标记 uncertain 供核对
        cc, cr = call("POST", CHECKIN_CLAIM_PATH, {})
        if is_ok(cc, cr):
            d = cr.get("data", {}) or {}
            return {"status": "success", "uncertain": True, "reason": "status_query_failed",
                    "message": "状态查询失败，已直接领取成功（请核对）",
                    "credit": d.get("credit"),
                    "streak_days": d.get("streak_days"),
                    "total_credits": d.get("total_credits"),
                    "is_streak_day": cr.get("is_streak_day")}, d
        return {"status": "error", "uncertain": True, "phase": "status", "http": code,
                "reason": "status_query_failed",
                "hint": "状态查询与兜底领取均未成功，请稍后重跑确认（幂等，不会重复领取）",
                "body": resp, "claim_body": cr}, {}
    data = resp.get("data", {}) or {}
    streak = data.get("streak_days")
    total = data.get("total_credits")
    if data.get("today_checked_in"):
        return {"status": "already_signed", "message": "今日已签到, 安全跳过 (幂等)",
                "streak_days": streak, "total_credits": total}, data
    code, resp = call("POST", CHECKIN_CLAIM_PATH, {})
    if not is_ok(code, resp):
        return {"status": "error", "phase": "claim", "http": code, "body": resp}, data
    d = resp.get("data", {}) or {}
    return {"status": "success", "message": "领取成功",
            "credit": d.get("credit"),
            "streak_days": d.get("streak_days", streak),
            "total_credits": d.get("total_credits", total),
            "is_streak_day": resp.get("is_streak_day")}, d


def do_travel(call, location_id):
    """派猫猫旅行：先领已到家的奖励，再派空闲的猫出去；状态查询失败时幂等兜底。"""
    code, resp = call("GET", TRAVEL_STATUS_PATH)
    if not is_ok(code, resp):
        # 状态查询失败：领取接口幂等，直接尝试领取兜底；未派出部分明确提示供核对
        cc, cr = call("POST", TRAVEL_CLAIM_PATH, {})
        return {"state_before": "unknown", "uncertain": True, "reason": "status_query_failed",
                "claim": "success" if is_ok(cc, cr) else "failed:http=%s" % cc,
                "hint": "状态查询失败，已尝试幂等领取；派出未执行，请重跑确认（幂等，不会重复领取）"}
    data = resp.get("data", {}) or {}
    state = data.get("state")  # idle | traveling | arrived
    limit = bool(data.get("daily_limit_reached"))
    out = {"state_before": state}

    # 收猫：到家（arrived）必领；traveling 时也幂等尝试一次领取，防接口状态滞后漏领
    # （无未领奖励时接口返回 403，属正常，不记 claim 字段）
    if state == "arrived" or state == "traveling":
        cc, cr = call("POST", TRAVEL_CLAIM_PATH, {})
        if is_ok(cc, cr) or state == "arrived":
            out["claim"] = "success" if is_ok(cc, cr) else "failed:http=%s" % cc
            # 领取后刷新状态，决定是否继续派出去
            c2, r2 = call("GET", TRAVEL_STATUS_PATH)
            if is_ok(c2, r2):
                d2 = r2.get("data", {}) or {}
                state, limit = d2.get("state"), bool(d2.get("daily_limit_reached"))

    # 空闲且未达每日上限 -> 派出去
    if state == "idle" and not limit:
        loc = location_id
        if not loc:  # 未指定则取配置的第一个地点
            lc, lr = call("GET", TRAVEL_CONFIG_PATH)
            if is_ok(lc, lr):
                locs = ((lr.get("data", {}) or {}).get("locations") or [])
                if locs:
                    loc = locs[0].get("id", 1)
        dc, dr = call("POST", TRAVEL_DEPART_PATH, {"location_id": loc})
        out["depart"] = "success" if is_ok(dc, dr) else "failed:http=%s" % dc
        out["location_id"] = loc
    elif state == "traveling":
        out["skip"] = "traveling"
    elif limit:
        out["skip"] = "daily_limit_reached"
    return out


# ---------------------------------------------------------------------------
# 自动读取本机 WorkBuddy 客户端的 accessToken（仅 Windows）
# ---------------------------------------------------------------------------
_JWT_ASCII_RE = re.compile(rb"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_JWT_FULL_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_JWT_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-.")


def _jwt_candidates_from_buffer(data):
    """从一段内存数据里提取所有形似 JWT 的字符串（兼容 ASCII 与 UTF-16LE 存储）。"""
    out = set()
    for m in _JWT_ASCII_RE.finditer(data):
        out.add(m.group(0).decode("ascii", "ignore"))
    # UTF-16LE（Node/V8 双字节字符串）：'e\0y\0J\0'
    needle = b"e\x00y\x00J\x00"
    idx = data.find(needle)
    while idx != -1:
        start = idx
        while start >= 2 and data[start - 1] == 0 and chr(data[start - 2]) in _JWT_CHARS:
            start -= 2
        end = idx + 6
        n = len(data)
        while end + 1 < n and data[end + 1] == 0 and chr(data[end]) in _JWT_CHARS:
            end += 2
        try:
            s = data[start:end].decode("utf-16-le")
            if _JWT_FULL_RE.fullmatch(s):
                out.add(s)
        except Exception:
            pass
        idx = data.find(needle, idx + 6)
    return out


def _iter_workbuddy_pids():
    """枚举名称中含 WorkBuddy 的进程 PID（Toolhelp32，不依赖 wmic/tasklist）。"""
    import ctypes
    from ctypes import wintypes as wt

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
            ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
            ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
            ("szExeFile", wt.WCHAR * 260),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    pids = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if "workbuddy" in entry.szExeFile.lower():
                pids.append(int(entry.th32ProcessID))
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return pids


def _scan_pid_jwts(pid):
    """只读扫描单个进程的私有内存区域，返回其中形似 JWT 的字符串集合。"""
    import ctypes
    from ctypes import wintypes as wt

    class MBI(ctypes.Structure):
        _fields_ = [
            ("BaseAddress", ctypes.c_ulonglong), ("AllocationBase", ctypes.c_ulonglong),
            ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
            ("RegionSize", ctypes.c_ulonglong), ("State", wt.DWORD),
            ("Protect", wt.DWORD), ("Type", wt.DWORD),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wt.HANDLE
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    k32.ReadProcessMemory.restype = wt.BOOL
    k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k32.CloseHandle.argtypes = [wt.HANDLE]

    PAGE_NOACCESS = 0x01
    PAGE_GUARD = 0x100
    MEM_COMMIT = 0x1000
    MEM_IMAGE = 0x1000000
    MAX_REGION = 400 * 1024 * 1024
    CHUNK = 8 * 1024 * 1024

    handle = k32.OpenProcess(0x0010 | 0x0400, False, pid)  # VM_READ | QUERY_INFORMATION
    if not handle:
        return set()
    found = set()
    addr = 0
    mbi = MBI()
    buf = ctypes.create_string_buffer(CHUNK)
    got = ctypes.c_size_t(0)
    try:
        while True:
            if not k32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
                break
            base, size = mbi.BaseAddress, mbi.RegionSize
            nxt = max(base + size, addr + 0x1000)
            if (mbi.State == MEM_COMMIT and mbi.Type != MEM_IMAGE and size <= MAX_REGION
                    and not (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))):
                off = 0
                while off < size:
                    want = min(CHUNK, size - off)
                    if k32.ReadProcessMemory(handle, ctypes.c_void_p(base + off), buf, want,
                                             ctypes.byref(got)) and got.value:
                        found |= _jwt_candidates_from_buffer(buf.raw[:got.value])
                    off += want
            addr = nxt
            if addr >= 0x7FFFFFFFFFFF:
                break
    finally:
        k32.CloseHandle(handle)
    return found


def detect_local_client_token():
    """从本机运行中的 WorkBuddy 客户端读取当前有效的 accessToken。

    只读操作：不修改目标进程、不写任何文件。返回 (token, meta)，失败时 token 为 None。
    """
    if os.name != "nt":
        return None, {"reason": "unsupported_platform"}
    try:
        pids = _iter_workbuddy_pids()
    except Exception as e:
        return None, {"reason": "enum_process_failed: %s" % e}
    if not pids:
        return None, {"reason": "client_not_running"}
    now = time.time()
    best = None
    seen = set()
    for pid in pids:
        try:
            toks = _scan_pid_jwts(pid)
        except Exception:
            continue
        for tok in toks:
            if tok in seen:
                continue
            seen.add(tok)
            payload = parse_jwt(tok)
            if payload.get("typ") != "Bearer":
                continue
            iss = str(payload.get("iss") or "")
            if "workbuddy" not in iss.lower():
                continue
            exp = payload.get("exp")
            if not isinstance(exp, (int, float)) or exp <= now + 60:
                continue
            if best is None or exp > best[0]:
                best = (exp, tok)
        # 客户端会轮换 accessToken（有效期约 28 天）：拿到 27 天以上的新鲜令牌即可提前结束
        if best is not None and best[0] - now > 27 * 86400:
            break
    if best:
        return best[1], {"reason": "ok", "pid_count": len(pids)}
    return None, {"reason": "token_not_found"}


# ---------------------------------------------------------------------------
# 运行记录 + 结果面板（供 panel.py 展示）
# ---------------------------------------------------------------------------
_DEFAULT_DATA_DIR = os.path.join(os.path.expanduser("~"), ".workbuddy", "points-suite")


def data_dir():
    return os.environ.get("WORKBUDDY_POINTS_DATA") or _DEFAULT_DATA_DIR


def _fallback_render_panel(d):
    """当同目录缺少 panel.py 或 panel.build 失败时的内置兜底渲染（始终产出单文件 panel.html）。"""
    import html as _html
    hp = os.path.join(d, "history.jsonl")
    rows = []
    try:
        if os.path.exists(hp):
            with open(hp, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            rows.append(obj)
                    except Exception:
                        pass
    except Exception:
        pass
    esc = lambda v: _html.escape("" if v is None else str(v))
    latest = rows[-1] if rows else {}
    lc = latest.get("checkin") if isinstance(latest.get("checkin"), dict) else {}
    lt = latest.get("travel") if isinstance(latest.get("travel"), dict) else {}

    def _c_text(c):
        if not c:
            return "暂无记录"
        st = c.get("status")
        if st == "success":
            return "签到成功 +%s" % (c.get("credit") if c.get("credit") is not None else "")
        if st == "already_signed":
            return "今日已签（连续 %s 天，累计 %s）" % (c.get("streak_days", "-"), c.get("total_credits", "-"))
        if st == "error":
            return "签到失败：%s" % (c.get("reason") or c.get("message") or "")
        return esc(c.get("message") or st)

    def _t_text(t):
        if not t:
            return "暂无记录"
        st = t.get("state") or t.get("state_before") or t.get("status")
        skip = t.get("skip")
        claim = t.get("claim") if isinstance(t.get("claim"), dict) else {}
        depart = t.get("depart") if isinstance(t.get("depart"), dict) else {}
        if skip == "traveling":
            return "旅行中"
        if skip == "daily_limit_reached":
            return "今日已派过"
        if claim.get("status") == "success":
            return "收猫成功"
        if depart.get("status") == "success":
            return "已派出"
        if t.get("claim") or t.get("depart") or t.get("message"):
            return esc(t.get("message") or st or json.dumps(t, ensure_ascii=False)[:80])
        return esc(st or "空闲待派")

    trs = []
    for r in rows[-30:][::-1]:
        rc = r.get("checkin") if isinstance(r.get("checkin"), dict) else {}
        rt = r.get("travel") if isinstance(r.get("travel"), dict) else {}
        note = r.get("reason") or r.get("hint") or ""
        trs.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            esc(r.get("ts")), esc(r.get("mode")), esc(_c_text(rc)), esc(_t_text(rt)), esc(note)))
    if not trs:
        trs.append("<tr><td colspan='5'>暂无运行记录</td></tr>")
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>WorkBuddy 积分面板</title><style>
body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;margin:24px;background:#f6f7f9;color:#1f2328}
h1{font-size:20px;margin:0 0 4px}.meta{color:#666;font-size:12px;margin-bottom:16px}
.top-copy{color:#666;font-size:12px;margin-bottom:10px}.top-copy .author{color:#f08a24;font-weight:600}
.cards{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:18px}.card{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:12px 16px;min-width:180px}
.card b{display:block;font-size:12px;color:#888;font-weight:normal;margin-bottom:4px}.card span{font-size:16px}
table{width:100%%;border-collapse:collapse;background:#fff;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;font-size:13px}
th,td{padding:8px 10px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}th{background:#fafafa;color:#666;font-weight:normal}
footer{color:#888;font-size:12px;margin-top:22px;text-align:center;line-height:1.9}
footer .copy{color:#1f2328;font-weight:600}footer .author{color:#f08a24}
</style></head><body><h1>WorkBuddy 积分面板</h1>
<div class="top-copy">© 2026 <span class="author">利嘉眼睛哥</span> · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫</div>
<div class="meta">生成时间 %s · 共 %d 条记录</div>
<div class="cards"><div class="card"><b>今日签到</b><span>%s</span></div><div class="card"><b>猫猫旅行</b><span>%s</span></div><div class="card"><b>最近状态</b><span>%s</span></div></div>
<table><thead><tr><th>时间</th><th>模式</th><th>签到</th><th>猫猫</th><th>备注</th></tr></thead><tbody>%s</tbody></table>
<footer>
  <div class="copy">© 2026 <span class="author">利嘉眼睛哥</span> · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫</div>
  <div>本套件仅供个人学习与本机本人账号使用，请勿用于商业转售或批量滥用 · 保留所有权利</div>
</footer></body></html>""" % (
        esc(now_str), len(rows), esc(_c_text(lc)), esc(_t_text(lt)),
        esc(latest.get("status") or "暂无"), "".join(trs))
    out_path = os.path.join(d, "panel.html")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(doc)
    return out_path


def record_run(result):
    """把一次运行结果追加到 history.jsonl 并刷新 panel.html（内置兜底，始终产出面板）。

    返回生成的 panel 路径；失败返回 None。
    """
    panel_path = None
    try:
        d = data_dir()
        os.makedirs(d, exist_ok=True)
        rec = {"ts": result.get("date"), "mode": result.get("mode")}
        for k in ("status", "reason", "warning", "hint", "token_days_left"):
            if result.get(k) is not None:
                rec[k] = result.get(k)
        if "checkin" in result:
            rec["checkin"] = result["checkin"]
        if "travel" in result:
            rec["travel"] = result["travel"]
        with open(os.path.join(d, "history.jsonl"), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            if here not in sys.path:
                sys.path.insert(0, here)
            import panel
            built, _ = panel.build(d)
            if built and os.path.exists(built):
                panel_path = built
        except Exception:
            panel_path = None
        if not panel_path:
            try:
                panel_path = _fallback_render_panel(d)
            except Exception:
                panel_path = None
    except Exception:
        try:
            panel_path = _fallback_render_panel(data_dir())
        except Exception:
            panel_path = None
    return panel_path


def main():
    parser = argparse.ArgumentParser(description="WorkBuddy 积分助手（签到 + 派猫猫旅行）")
    parser.add_argument("--token", help="accessToken（也可设环境变量 WORKBUDDY_TOKEN）")
    parser.add_argument("--uid", help="用户 UID（可选，默认从 token 的 sub 解析）")
    parser.add_argument("--domain", help="X-Domain（可选，默认从 token 的 iss 解析或 www.workbuddy.cn）")
    parser.add_argument("--endpoint", default=ENDPOINT, help="API 基址（默认 %s）" % ENDPOINT)
    parser.add_argument("--mode", choices=["all", "checkin", "travel"], default="all",
                        help="执行范围：all=签到+派猫（默认）/ checkin / travel")
    parser.add_argument("--location-id", type=int, default=1,
                        help="派猫地点 ID（默认 1；积分由系统随机，与地点无关）")
    parser.add_argument("--show-token", action="store_true", help="是否在输出中显示脱敏后的 token")
    parser.add_argument("--no-auto-token", action="store_true",
                        help="禁用自动从本机 WorkBuddy 客户端读取 token（仅用 --token / 环境变量）")
    parser.add_argument("--no-record", action="store_true",
                        help="不写入运行记录、不刷新结果面板（默认自动记录）")
    parser.add_argument("--open-panel", action="store_true",
                        help="运行结束后用默认浏览器打开结果面板（panel.html）")
    args = parser.parse_args()

    token = (args.token or os.environ.get("WORKBUDDY_TOKEN") or "").strip()
    token_source = "argument" if (args.token or "").strip() else (
        "env" if (os.environ.get("WORKBUDDY_TOKEN") or "").strip() else "")
    auto_meta = None
    if not token and not args.no_auto_token:
        token, auto_meta = detect_local_client_token()
        if token:
            token_source = "local_client"
    if not token:
        err = {"date": bj_now(), "mode": args.mode, "status": "error", "reason": "no_token",
               "hint": "缺少 accessToken。请通过 --token 传入、设置环境变量 WORKBUDDY_TOKEN，"
                       "或在 Windows 上保持 WorkBuddy 客户端运行以自动读取（--no-auto-token 可禁用）"}
        if auto_meta is not None:
            err["auto_detect"] = auto_meta
        if not args.no_record:
            panel_path = record_run(err)
            if panel_path:
                err["panel"] = panel_path
                if args.open_panel:
                    try:
                        import webbrowser
                        webbrowser.open("file:///" + panel_path.replace("\\", "/"))
                    except Exception:
                        pass
        print(json.dumps(err, ensure_ascii=False))
        return 2

    uid, domain, days_left = resolve_identity(token, args.uid, args.domain)
    result = {"date": bj_now(), "mode": args.mode, "token_source": token_source}
    if args.show_token:
        result["token"] = mask(token)

    if days_left is not None:
        result["token_days_left"] = round(days_left, 1)
        if days_left <= 0:
            result.update(status="error", reason="token_expired",
                          hint="accessToken 已过期。请在已登录的 WorkBuddy 客户端重新获取 token 并更新配置后重跑")
            if not args.no_record:
                panel_path = record_run(result)
                if panel_path:
                    result["panel"] = panel_path
                    if args.open_panel:
                        try:
                            import webbrowser
                            webbrowser.open("file:///" + panel_path.replace("\\", "/"))
                        except Exception:
                            pass
            print(json.dumps(result, ensure_ascii=False))
            return 6
        if days_left <= 3:
            result["warning"] = "token 将在 %.1f 天内到期，请尽快更新" % days_left

    call = make_client(token, uid, domain, args.endpoint)

    if args.mode in ("all", "checkin"):
        res, _ = do_checkin(call)
        result["checkin"] = res
    if args.mode in ("all", "travel"):
        result["travel"] = do_travel(call, args.location_id)

    result["status"] = result.get("status", "ok")
    if not args.no_record:
        panel_path = record_run(result)
        if panel_path:
            result["panel"] = panel_path
            if args.open_panel:
                try:
                    import webbrowser
                    webbrowser.open("file:///" + panel_path.replace("\\", "/"))
                except Exception:
                    pass
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
