#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""workbuddy-points-suite 结果面板生成器。

作者：利嘉眼睛哥
版权：© 2026 利嘉眼睛哥 · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫 · 保留所有权利

读取本机运行记录（history.jsonl），生成单文件 HTML 面板（无外部依赖、离线可看）：
今日状态 / 指标卡 / 近 7 日签到积分 / 每日记录 / 最近运行日志。

用法：
  python panel.py                 # 读取运行历史，生成 panel.html
  python panel.py --open          # 生成并在浏览器打开
  python panel.py --out <path>    # 指定输出路径
  python panel.py --data-dir <d>  # 指定数据目录（默认 ~/.workbuddy/points-suite）

数据目录可用环境变量 WORKBUDDY_POINTS_DATA 覆盖。
"""

import argparse
import html
import json
import os
import webbrowser

DEFAULT_DATA_DIR = os.path.join(os.path.expanduser("~"), ".workbuddy", "points-suite")


def default_data_dir():
    return os.environ.get("WORKBUDDY_POINTS_DATA") or DEFAULT_DATA_DIR


def load_history(path):
    """读取 history.jsonl，容错损坏行；返回 list[dict]。"""
    rows = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except OSError:
        pass
    return rows


def _esc(v):
    return html.escape("" if v is None else str(v), quote=True)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------------------------------------------------------------------------
# 状态 → 文案/色调
# ---------------------------------------------------------------------------

def checkin_state(c):
    """返回 (label, tone, desc)。"""
    c = c if isinstance(c, dict) else {}
    st = c.get("status")
    credit = c.get("credit")
    if st == "success":
        desc = "今日签到成功"
        if _is_num(credit):
            desc += "，获得 %s 积分" % credit
        return ("签到成功", "ok", desc)
    if st == "already_signed":
        return ("今日已签", "ok", "今日已完成签到（幂等跳过）")
    if st == "error":
        reason = c.get("reason") or c.get("hint") or "请查看运行日志"
        return ("签到失败", "err", str(reason)[:80])
    return ("未签到", "muted", "暂无签到记录")


def travel_state(t):
    """返回 (label, tone, desc)。"""
    t = t if isinstance(t, dict) else {}
    claim, depart, skip = t.get("claim"), t.get("depart"), t.get("skip")
    state_before = t.get("state_before")
    if claim == "success" and depart == "success":
        return ("收猫 + 派猫", "ok", "已领取到家奖励，并派出新的一只")
    if depart == "success":
        return ("已派出", "ok", "猫猫已出发，1~4 小时后到家")
    if claim == "success":
        return ("已收猫", "ok", "到家奖励已领取")
    if skip == "traveling":
        return ("旅行中", "info", "猫还在路上，到点自动收")
    if skip == "daily_limit_reached":
        return ("今日已派过", "muted", "每日限派 1 次，明天继续")
    if state_before == "idle":
        return ("空闲待派", "warn", "尚未派出")
    if isinstance(claim, str) and claim.startswith("failed"):
        return ("收猫失败", "err", claim[:80])
    if t.get("uncertain"):
        return ("待核对", "warn", str(t.get("hint") or "状态查询失败，已兜底尝试")[:80])
    return ("无记录", "muted", "暂无旅行记录")


def _badge(label, tone):
    cls = {"ok": "b-ok", "err": "b-err", "info": "b-info", "warn": "b-warn"}.get(tone, "b-muted")
    return '<span class="badge %s">%s</span>' % (cls, _esc(label))


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------

CSS = """
:root{
  --bg:#f4f6fb; --card:#ffffff; --text:#172033; --muted:#71809b; --line:#e6eaf2;
  --brand:#3b6ef6; --brand2:#6b93ff;
  --ok:#0f9d58; --ok-soft:#e9f8ef; --err:#d93025; --err-soft:#fdecea;
  --warn:#b26a00; --warn-soft:#fff4e0; --info:#2563eb; --info-soft:#e8f1ff;
  --muted-soft:#eef1f6;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
  font:14px/1.6 "Segoe UI","Microsoft YaHei",system-ui,-apple-system,sans-serif;}
.wrap{max-width:1040px;margin:0 auto;padding:28px 20px 48px}
header.top{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:18px}
h1{font-size:22px;margin:0;letter-spacing:.01em}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;
  box-shadow:0 1px 2px rgba(16,24,40,.04)}
.card .k{color:var(--muted);font-size:12px;letter-spacing:.04em}
.card .v{font-size:24px;font-weight:700;margin-top:6px;line-height:1.25;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.card .s{color:var(--muted);font-size:12px;margin-top:6px}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:1px 9px;border-radius:999px;white-space:nowrap}
.b-ok{background:var(--ok-soft);color:var(--ok)}
.b-err{background:var(--err-soft);color:var(--err)}
.b-warn{background:var(--warn-soft);color:var(--warn)}
.b-info{background:var(--info-soft);color:var(--info)}
.b-muted{background:var(--muted-soft);color:var(--muted)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:18px}
h2{font-size:15px;margin:0 0 12px}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:var(--muted);font-weight:600;font-size:12px;padding:0 8px 8px;white-space:nowrap}
td{padding:9px 8px;border-top:1px solid var(--line);vertical-align:top}
td.num{text-align:right;font-variant-numeric:tabular-nums}
th.num{text-align:right}
.bars{display:flex;align-items:flex-end;gap:10px;height:140px;padding:6px 4px 0}
.bar-col{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:6px;height:100%;min-width:36px}
.bar{width:100%;max-width:46px;border-radius:8px 8px 4px 4px;background:linear-gradient(180deg,var(--brand2),var(--brand));min-height:4px}
.bar.zero{background:#dfe4ee}
.bar-v{font-size:11px;color:var(--muted)}
.bar-l{font-size:11px;color:var(--muted)}
.status-line{display:flex;flex-direction:column;gap:12px}
.status-line .row{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.status-line .who{color:var(--muted);font-size:12px;margin-bottom:2px}
.status-line .desc{font-size:13px}
.empty{color:var(--muted);text-align:center;padding:22px 0;font-size:13px}
.muted{color:var(--muted)}
footer{color:var(--muted);font-size:12px;margin-top:22px;text-align:center;line-height:1.9}
footer .copy{color:var(--text);font-weight:600}
footer .copy .author{color:var(--brand)}
.top-copy{font-size:12px;color:var(--muted);margin:0 0 10px;letter-spacing:.02em}
.top-copy .author{color:var(--brand);font-weight:600}
@media (max-width:860px){.cards{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}
"""


def _fmt_credit(v):
    if _is_num(v):
        return ("+%s" % v) if v >= 0 else str(v)
    return "—"


def render_panel(rows, generated_at=None):
    """把运行记录渲染成完整 HTML 字符串。"""
    now_str = generated_at or __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M")

    # ---- 最新一条 / 汇总 ----
    latest = rows[-1] if rows else {}
    last_c = latest.get("checkin") if isinstance(latest.get("checkin"), dict) else {}
    last_t = latest.get("travel") if isinstance(latest.get("travel"), dict) else {}

    streak = None
    total_credits = None
    for r in reversed(rows):
        c = r.get("checkin") if isinstance(r.get("checkin"), dict) else {}
        if streak is None and _is_num(c.get("streak_days")):
            streak = c.get("streak_days")
        if total_credits is None and _is_num(c.get("total_credits")):
            total_credits = c.get("total_credits")

    c_label, c_tone, c_desc = checkin_state(last_c)
    t_label, t_tone, t_desc = travel_state(last_t)

    # 今日（最近记录日期）获得积分：取当天所有记录 credit 之和
    last_day = str(latest.get("ts") or "")[:10]
    today_credit = 0
    for r in rows:
        if last_day and str(r.get("ts") or "")[:10] == last_day:
            v = (r.get("checkin") or {}).get("credit")
            if _is_num(v):
                today_credit += v

    # ---- 按天聚合（最近 7 个有记录的自然日）----
    by_day = {}
    for r in rows:
        day = str(r.get("ts") or "")[:10]
        if day:
            by_day.setdefault(day, []).append(r)
    day_keys = sorted(by_day)[-7:]

    day_rows = []
    chart = []
    for day in reversed(day_keys):
        ents = by_day[day]
        last = ents[-1]
        lc = last.get("checkin") if isinstance(last.get("checkin"), dict) else {}
        lt = last.get("travel") if isinstance(last.get("travel"), dict) else {}
        cl, ct, _ = checkin_state(lc)
        tl, tt, _ = travel_state(lt)
        day_credit = 0
        for e in ents:
            v = (e.get("checkin") or {}).get("credit")
            if _is_num(v):
                day_credit += v
        day_rows.append(
            "<tr>"
            "<td>%s</td>"
            "<td>%s</td>"
            "<td class='num'>%s</td>"
            "<td class='num'>%s</td>"
            "<td>%s</td>"
            "</tr>"
            % (
                _esc(day), _badge(cl, ct), _esc(_fmt_credit(day_credit)),
                _esc(lc.get("streak_days") if _is_num(lc.get("streak_days")) else "—"),
                _badge(tl, tt),
            )
        )
        chart.append((day, day_credit))

    # 柱状图（按时间正序）
    chart = sorted(chart, key=lambda x: x[0])
    max_credit = max([c for _, c in chart] + [1])
    bars = []
    for day, val in chart:
        pct = int(round(max(0.0, float(val)) / max_credit * 100))
        cls = "bar" if val else "bar zero"
        bars.append(
            "<div class='bar-col'>"
            "<div class='bar-v'>%s</div>"
            "<div class='%s' style='height:%d%%'></div>"
            "<div class='bar-l'>%s</div>"
            "</div>" % (_esc(_fmt_credit(val)) if val else "0", cls, max(pct, 4), _esc(day[5:]))
        )

    # ---- 最近运行日志（倒序，最多 12 条）----
    log_rows = []
    for r in list(reversed(rows))[:12]:
        lc = r.get("checkin") if isinstance(r.get("checkin"), dict) else {}
        lt = r.get("travel") if isinstance(r.get("travel"), dict) else {}
        cl, ct, _ = checkin_state(lc)
        tl, tt, _ = travel_state(lt)
        note = ""
        if r.get("reason"):
            note = str(r.get("reason"))
        elif r.get("warning"):
            note = str(r.get("warning"))
        log_rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='muted'>%s</td></tr>"
            % (
                _esc(r.get("ts") or "—"), _esc(r.get("mode") or "—"),
                _badge(cl, ct), _badge(tl, tt), _esc(note),
            )
        )

    # ---- 组装 HTML ----
    streak_txt = ("%s 天" % streak) if _is_num(streak) else "—"
    total_txt = ("%s" % total_credits) if _is_num(total_credits) else "—"
    days_left = latest.get("token_days_left")
    days_left_txt = ("token 剩余 %s 天" % days_left) if _is_num(days_left) else "token 未记录"

    cards_html = (
        "<div class='card'><div class='k'>连续签到</div>"
        "<div class='v'>%s</div>"
        "<div class='s'>累计 %s 积分</div></div>"
        % (_esc(streak_txt), _esc(total_txt))
    )
    cards_html += (
        "<div class='card'><div class='k'>今日签到</div>"
        "<div class='v'>%s</div>"
        "<div class='s'>%s</div></div>"
        % (_badge(c_label, c_tone),
           ("今日获得 +%s 积分" % today_credit) if today_credit else "今日暂无新增积分")
    )
    cards_html += (
        "<div class='card'><div class='k'>猫猫旅行</div>"
        "<div class='v'>%s</div>"
        "<div class='s'>%s</div></div>"
        % (_badge(t_label, t_tone), _esc(t_desc))
    )
    cards_html += (
        "<div class='card'><div class='k'>最近运行</div>"
        "<div class='v' style='font-size:15px;font-weight:600'>%s</div>"
        "<div class='s'>%s · %s</div></div>"
        % (_esc(latest.get("ts") or "—"), _esc("mode=" + str(latest.get("mode") or "—")),
           _esc(days_left_txt))
    )

    day_table = (
        "<table><thead><tr><th>日期</th><th>签到</th><th class='num'>签到积分</th>"
        "<th class='num'>连续天数</th><th>猫猫旅行</th></tr></thead><tbody>%s</tbody></table>"
        % ("".join(day_rows) or "<tr><td colspan='5'><div class='empty'>暂无记录</div></td></tr>")
    )
    log_table = (
        "<table><thead><tr><th>时间</th><th>模式</th><th>签到</th><th>猫猫</th>"
        "<th>备注</th></tr></thead><tbody>%s</tbody></table>"
        % ("".join(log_rows) or "<tr><td colspan='5'><div class='empty'>暂无运行日志</div></td></tr>")
    )

    if chart:
        chart_html = "<div class='bars'>%s</div>" % "".join(bars)
    else:
        chart_html = "<div class='empty'>暂无积分数据</div>"

    status_html = (
        "<div class='status-line'>"
        "<div class='row'><div><div class='who'>签到</div>"
        "<div class='desc'>%s</div></div>%s</div>"
        "<div class='row'><div><div class='who'>猫猫旅行</div>"
        "<div class='desc'>%s</div></div>%s</div>"
        "</div>"
        % (_esc(c_desc), _badge(c_label, c_tone), _esc(t_desc), _badge(t_label, t_tone))
    )

    doc = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>WorkBuddy 积分面板</title>
<style>%s</style></head>
<body><div class="wrap">
<div class="top-copy">© 2026 <span class="author">利嘉眼睛哥</span> · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫</div>
<header class="top">
  <div><h1>WorkBuddy 积分面板</h1>
  <div class="sub">每日签到 + 派猫猫旅行 · 数据来自本机运行记录 · 生成于 %s</div></div>
</header>
<div class="cards">%s</div>
<div class="grid2">
  <div class="card"><h2>近 7 日签到积分</h2>%s</div>
  <div class="card"><h2>当前状态</h2>%s</div>
</div>
<div class="card" style="margin-bottom:18px"><h2>每日记录</h2>%s</div>
<div class="card"><h2>最近运行日志</h2>%s</div>
<footer>
  <div class="copy">© 2026 <span class="author">利嘉眼睛哥</span> · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫</div>
  <div>由 workbuddy-points-suite 生成 · 每次运行脚本后自动刷新 · 命中「已签 / 旅行中 / 今日已派」属正常幂等跳过</div>
</footer>
</div></body></html>"""

    return doc % (_esc(CSS), _esc(now_str), cards_html, chart_html, status_html, day_table, log_table)


def build(data_dir=None, out=None, history=None):
    """读取 history.jsonl → 生成 panel.html，返回 (panel_path, history 条数)。"""
    d = data_dir or default_data_dir()
    os.makedirs(d, exist_ok=True)
    hp = history or os.path.join(d, "history.jsonl")
    rows = load_history(hp)
    html_str = render_panel(rows)
    panel_path = out or os.path.join(d, "panel.html")
    with open(panel_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(html_str)
    return panel_path, len(rows)


def main():
    parser = argparse.ArgumentParser(description="生成 WorkBuddy 积分结果面板（单文件 HTML）")
    parser.add_argument("--data-dir", default=None, help="数据目录（默认 ~/.workbuddy/points-suite）")
    parser.add_argument("--out", default=None, help="面板输出路径（默认 <data-dir>/panel.html）")
    parser.add_argument("--open", action="store_true", help="生成后用浏览器打开")
    args = parser.parse_args()
    try:
        path, n = build(args.data_dir, args.out)
    except Exception as e:  # pragma: no cover - 兜底提示
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, "panel": path, "records": n}, ensure_ascii=False))
    if args.open:
        try:
            webbrowser.open("file:///" + path.replace("\\", "/"))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
