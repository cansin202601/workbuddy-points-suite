#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""workbuddy-token: 读取本机运行中的 WorkBuddy 客户端当前登录态的明文 accessToken。

作者：利嘉眼睛哥
版权：© 2026 利嘉眼睛哥 · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫 · 保留所有权利

原理（只读，不修改目标进程、不写盘、不联网）：
  1. 用 Toolhelp32 枚举名称含 "WorkBuddy" 的进程；
  2. 打开进程（VM_READ | QUERY_INFORMATION），遍历可读的私有内存区域，按 8MB 分块读取；
  3. 在内存块中匹配 JWT（ASCII 与 UTF-16LE 两种存储形态）；
  4. 解析载荷，筛选 typ=Bearer（或 --kind refresh 时的 typ=Offline）且 iss 含 workbuddy 的；
  5. 取过期时间（exp）最晚的一个；拿到剩余 27 天以上的新鲜令牌即提前结束扫描。

仅支持 Windows + Python 3.6+，零第三方依赖。

用法：
  python get_token.py                                  # 打印明文 accessToken
  python get_token.py --json                           # 结构化输出
  python get_token.py --mask                           # 只输出脱敏形式
  python get_token.py --kind refresh                   # 读取 refresh token (typ=Offline)
  export WORKBUDDY_TOKEN="$(python get_token.py)"      # 直接注入积分脚本
"""
import argparse
import base64
import datetime
import json
import os
import re
import sys
import time

_JWT_ASCII_RE = re.compile(rb"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_JWT_FULL_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_JWT_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-.")
_EARLY_STOP_SECONDS = 27 * 86400  # 客户端轮换令牌（有效期约 28 天）：足够新鲜即提前结束


def parse_jwt(token):
    """解析 JWT 载荷（不校验签名，仅取字段），失败返回 {}。"""
    try:
        seg = token.split(".")[1]
        seg += "=" * (-len(seg) % 4)
        return json.loads(base64.urlsafe_b64decode(seg))
    except Exception:
        return {}


def mask(secret):
    if not isinstance(secret, str) or len(secret) <= 10:
        return "<empty/short>"
    return secret[:5] + "..." + secret[-4:]


def jwt_candidates_from_buffer(data):
    """从一段内存数据里提取所有形似 JWT 的字符串（兼容 ASCII 与 UTF-16LE 存储）。"""
    out = set()
    for m in _JWT_ASCII_RE.finditer(data):
        out.add(m.group(0).decode("ascii", "ignore"))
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


def iter_workbuddy_pids():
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


def scan_pid_jwts(pid):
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
                        found |= jwt_candidates_from_buffer(buf.raw[:got.value])
                    off += want
            addr = nxt
            if addr >= 0x7FFFFFFFFFFF:
                break
    finally:
        k32.CloseHandle(handle)
    return found


def detect(kind="bearer"):
    """返回 (token, payload) 或 (None, meta)。"""
    if os.name != "nt":
        return None, {"reason": "unsupported_platform"}
    want_typ = "Offline" if kind == "refresh" else "Bearer"
    try:
        pids = iter_workbuddy_pids()
    except Exception as e:
        return None, {"reason": "enum_process_failed: %s" % e}
    if not pids:
        return None, {"reason": "client_not_running"}
    now = time.time()
    best = None
    seen = set()
    early_stopped = False
    for pid in pids:
        try:
            toks = scan_pid_jwts(pid)
        except Exception:
            continue
        for tok in toks:
            if tok in seen:
                continue
            seen.add(tok)
            payload = parse_jwt(tok)
            if payload.get("typ") != want_typ:
                continue
            iss = str(payload.get("iss") or "")
            if "workbuddy" not in iss.lower():
                continue
            exp = payload.get("exp")
            if not isinstance(exp, (int, float)) or exp <= now + 60:
                continue
            if best is None or exp > best[0]:
                best = (exp, tok, payload)
        if best is not None and best[0] - now > _EARLY_STOP_SECONDS:
            early_stopped = True
            break
    if best:
        return best[1], {"reason": "ok", "pid_count": len(pids), "early_stopped": early_stopped}
    return None, {"reason": "token_not_found", "pid_count": len(pids)}


def fmt_ts(ts):
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def main():
    parser = argparse.ArgumentParser(
        description="读取本机运行中的 WorkBuddy 客户端明文 accessToken（Windows，只读过程内存）")
    parser.add_argument("--kind", choices=["bearer", "refresh"], default="bearer",
                        help="bearer=accessToken（默认）；refresh=refresh token（typ=Offline）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON（含 token 与载荷摘要）")
    parser.add_argument("--mask", action="store_true", help="只输出脱敏形式（前 5 后 4 位）")
    args = parser.parse_args()

    token, meta = detect(args.kind)
    if not token:
        err = {"ok": False, "reason": meta.get("reason"), "kind": args.kind,
               "hint": "确认本机 WorkBuddy 客户端已登录并正在运行（需 Windows）"}
        if meta.get("pid_count") is not None:
            err["pid_count"] = meta["pid_count"]
        if args.json:
            print(json.dumps(err, ensure_ascii=False))
        else:
            sys.stderr.write(json.dumps(err, ensure_ascii=False) + "\n")
        return 2

    pl = parse_jwt(token)
    exp = pl.get("exp")
    now = time.time()
    days_left = round((exp - now) / 86400.0, 1) if isinstance(exp, (int, float)) else None

    if args.json:
        iss = str(pl.get("iss") or "")
        domain = iss.split("://", 1)[1].split("/", 1)[0] if "://" in iss else "www.workbuddy.cn"
        out = {
            "ok": True,
            "kind": args.kind,
            "token": mask(token) if args.mask else token,
            "uid": pl.get("sub"),
            "domain": domain,
            "nickname": pl.get("nickname"),
            "typ": pl.get("typ"),
            "iat": fmt_ts(pl.get("iat")) if isinstance(pl.get("iat"), (int, float)) else None,
            "exp": fmt_ts(exp) if isinstance(exp, (int, float)) else None,
            "days_left": days_left,
            "token_len": len(token),
            "pid_count": meta.get("pid_count"),
        }
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(mask(token) if args.mask else token)
    if days_left is not None and days_left <= 3:
        sys.stderr.write("WARNING: token 将在 %.1f 天内到期，请重新登录客户端刷新\n" % days_left)
    return 0


if __name__ == "__main__":
    sys.exit(main())
