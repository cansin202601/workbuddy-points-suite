#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""workbuddy-points-suite 安装/初始化向导。

作者：利嘉眼睛哥
版权：© 2026 利嘉眼睛哥 · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫 · 保留所有权利

新机首次安装时运行一次：
  1) 环境检查（Python 版本、平台、脚本完整性）
  2) 试跑一次「签到 + 派猫」（幂等，已签/旅行中会安全跳过），同时写入运行记录并生成结果面板
  3) 输出预设定时任务清单（presets/automations.json）与下一步指引：由 AI 用 automation_update 创建

用法：
  python setup.py               # 完整初始化（检查 + 试跑 + 面板 + 定时清单）
  python setup.py --skip-run    # 只做环境检查与面板生成，不调用接口
"""

import argparse
import json
import os
import platform
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
POINTS_SCRIPT = os.path.join(HERE, "workbuddy_points.py")
PANEL_SCRIPT = os.path.join(HERE, "panel.py")
PRESETS_FILE = os.path.join(SKILL_DIR, "presets", "automations.json")
DATA_DIR_DEFAULT = os.path.join(os.path.expanduser("~"), ".workbuddy", "points-suite")


def _parse_last_json(text):
    """取 stdout 中最后一段合法 JSON（脚本只会打印一行 JSON）。"""
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except Exception:
            continue
    return None


def load_presets():
    try:
        with open(PRESETS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def main():
    parser = argparse.ArgumentParser(description="workbuddy-points-suite 安装/初始化向导")
    parser.add_argument("--skip-run", action="store_true", help="只做环境检查，不实际调用签到/旅行接口")
    parser.add_argument("--timeout", type=int, default=150, help="试跑超时秒数（默认 150）")
    args = parser.parse_args()

    out = {
        "ok": True,
        "skill_dir": SKILL_DIR,
        "author": "利嘉眼睛哥",
        "copyright": "© 2026 利嘉眼睛哥 · WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫",
        "script": POINTS_SCRIPT,
        "panel_script": PANEL_SCRIPT,
        "python": platform.python_version(),
        "python_ok": sys.version_info >= (3, 6),
        "platform": platform.system(),
    }
    if not out["python_ok"]:
        out["ok"] = False
        out["error"] = "需要 Python 3.6+"
        print(json.dumps(out, ensure_ascii=False))
        return 2

    missing = [p for p in (POINTS_SCRIPT, PANEL_SCRIPT) if not os.path.exists(p)]
    if missing:
        out["ok"] = False
        out["error"] = "缺少脚本文件: " + ", ".join(missing)
        print(json.dumps(out, ensure_ascii=False))
        return 2

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"

    # 1) 试跑一次（幂等）
    run_result = None
    token_available = None
    token_reason = None
    if not args.skip_run:
        try:
            proc = subprocess.run(
                [sys.executable, POINTS_SCRIPT, "--mode", "all"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=args.timeout, env=env,
            )
            run_result = _parse_last_json(proc.stdout) or {
                "status": "error", "reason": "unparsable_output", "raw": proc.stdout[-300:]}
            if run_result.get("status") == "ok":
                token_available = True
            else:
                token_available = False
                token_reason = run_result.get("reason") or run_result.get("auto_detect", {}).get("reason")
        except subprocess.TimeoutExpired:
            run_result = {"status": "error", "reason": "timeout"}
            token_available = False
            token_reason = "timeout"
        except Exception as e:
            run_result = {"status": "error", "reason": "run_failed: %s" % e}
            token_available = False
            token_reason = "run_failed"
    out["run"] = run_result
    out["token_available"] = token_available
    if token_reason:
        out["token_reason"] = token_reason

    # 2) 确保面板存在（试跑时脚本已自动生成；--skip-run 时手动生成一次）
    if args.skip_run:
        try:
            p = subprocess.run(
                [sys.executable, PANEL_SCRIPT], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=60, env=env,
            )
        except Exception:
            p = None

    data_dir = env.get("WORKBUDDY_POINTS_DATA") or DATA_DIR_DEFAULT
    panel_path = os.path.join(data_dir, "panel.html")
    out["data_dir"] = data_dir
    out["panel"] = panel_path
    out["panel_exists"] = os.path.exists(panel_path)

    # 3) 预设定时任务清单
    presets = load_presets()
    automations = presets.get("automations") if isinstance(presets.get("automations"), list) else []
    out["presets_file"] = PRESETS_FILE
    out["preset_count"] = len(automations)
    out["presets"] = automations
    out["preset_prompt"] = presets.get("prompt", "")

    # 4) 下一步
    steps = []
    if token_available:
        steps.append("用 automation_update 按 presets 逐条处理定时任务（先 list 查同名）：不存在的用 create 创建，"
                     "已存在的核对其 prompt，若缺少「必须展示面板 / present_files」或不是最新 presets.prompt，"
                     "用 update 把 prompt 更新为最新版（不重复创建）。scheduleType=recurring、status=ACTIVE、"
                     "rrule 用 preset.rrule、name 用 preset.name，prompt 用 preset.prompt 并把 {{SCRIPT_PATH}} 替换为本机实际脚本绝对路径。")
        steps.append("把 panel 路径的结果面板展示给用户（present_files），并用 2~4 行汇报本次试跑结果。")
    else:
        steps.append("当前取不到 token：在最终回复中说明原因（客户端未运行 / 未登录 / 非 Windows），"
                     "引导用户启动并登录本机 WorkBuddy 客户端后重跑 setup.py，或改用 --token / 环境变量 WORKBUDDY_TOKEN 手动注入。")
        steps.append("同时仍按 presets 处理预设定时任务（客户端登录后即可自动生效；同名不存在则 create，"
                     "已存在但 prompt 不是最新版则 update）：scheduleType=recurring、status=ACTIVE、"
                     "rrule 用 preset.rrule、name 用 preset.name，prompt 用 preset.prompt 并把 {{SCRIPT_PATH}} 替换为本机实际脚本绝对路径。")
        steps.append("把 panel 路径的结果面板展示给用户（present_files；即使本次取不到 token，失败分支也会生成面板）。")
    out["next_steps"] = steps

    print(json.dumps(out, ensure_ascii=False))
    return 0 if token_available is not False else 3


if __name__ == "__main__":
    raise SystemExit(main())
