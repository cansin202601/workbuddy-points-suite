# WorkBuddy 积分 & Token 套件 (workbuddy-points-suite)

> **版权信息**
> **作者：利嘉眼睛哥**
> **功能：WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫**
> **适配：支持 WorkBuddy 最新版本 5.13.1**
> 版权声明：© 2026 利嘉眼睛哥，保留所有权利。仅供个人学习与本机本人账号使用；转载或分享请保留作者署名与版权信息，不得商业转售或批量滥用。本套件为第三方辅助工具，与 WorkBuddy 官方无隶属关系。

一个 WorkBuddy 技能包（**支持最新版本 5.13.1**）：每日自动签到「Buddy 加油站」+「派猫猫旅行」收猫/派猫领积分，读取本机 WorkBuddy 明文 accessToken，并提供一个单文件 HTML 结果面板。**新机装好后会自动初始化：试跑一次、生成并展示面板、按预设定时创建每天 6 个时段的定时任务；之后每次运行都会展示面板并简要反馈结果。**

## 内容

```
workbuddy-points-suite/
├── SKILL.md
├── presets/
│   └── automations.json        # 预设定时任务清单（00:00 / 03:00 / 09:00 / 12:00 / 15:00 / 18:00）
└── scripts/
    ├── workbuddy_points.py     # 签到 + 收猫/派猫（Windows 自动取 token；记录并刷新面板；输出 panel 路径）
    ├── get_token.py            # 读取当前登录态的明文 accessToken / 查看 uid、到期时间
    ├── panel.py                # 结果面板生成器（单文件 HTML）
    └── setup.py                # 安装 / 初始化向导
```

## 安装（新机）

### 方式 A：从 GitHub 克隆（推荐）

```bash
git clone https://github.com/cansin202601/workbuddy-points-suite.git ~/.workbuddy/skills/workbuddy-points-suite
```

Windows 用户把 `~` 换成 `C:\Users\<你>`（即克隆到 `C:\Users\<你>\.workbuddy\skills\workbuddy-points-suite`）。

### 方式 B：解压 zip 复制

1. 解压后把 `workbuddy-points-suite` 整个目录放进 WorkBuddy 用户技能目录：
   - Windows: `C:\Users\<你>\.workbuddy\skills\workbuddy-points-suite\`
   - macOS / Linux: `~/.workbuddy/skills/workbuddy-points-suite/`
2. 重新打开会话（确保本机 WorkBuddy 客户端已登录运行），对 WorkBuddy 说一句 **「安装这个技能」** / **「启用自动签到」**——技能需要这句话触发加载，之后 AI 会自动完成初始化，无需再问：
   - 运行 `scripts/setup.py`：检查环境 + 试跑一次（自动取本机 token → 签到 → 收猫/派猫）→ 生成结果面板
   - 按 `presets/automations.json` 创建 6 条每日定时任务（同名已存在则跳过）
   - 用 `present_files` 打开结果面板给你看，并汇报本次结果

也可以手动初始化：

```bash
python ~/.workbuddy/skills/workbuddy-points-suite/scripts/setup.py
```

## 快速使用

```bash
# 签到 + 收猫/派猫（默认 all；Windows 自动从本机 WorkBuddy 客户端读取 token）
python ~/.workbuddy/skills/workbuddy-points-suite/scripts/workbuddy_points.py

# 只签到 / 只跑猫猫旅行
python workbuddy_points.py --mode checkin
python workbuddy_points.py --mode travel

# 运行后自动用浏览器打开结果面板
python workbuddy_points.py --open-panel

# 取明文 token（也可 --json / --mask / --kind refresh）
python get_token.py
python get_token.py --mask

# 重新生成结果面板 / 在浏览器打开
python panel.py
python panel.py --open
```

脚本运行结束会在 JSON 中返回 `panel` 字段（结果面板路径）。在 WorkBuddy 里由 AI 调用 `present_files` 打开该文件；在命令行可直接用 `--open-panel` 或 `panel.py --open`。

## 定时运行与结果反馈

- 每天 00:00 / 03:00 / 09:00 / 12:00 / 15:00 / 18:00 自动执行 `workbuddy_points.py --mode all`
- 脚本幂等：今日已签、猫在旅行中、今日已派过都会安全跳过
- 每次运行自动追加 `~/.workbuddy/points-suite/history.jsonl` 并刷新 `~/.workbuddy/points-suite/panel.html`
- 定时任务的 prompt 要求每次运行后：先用 `present_files` 展示结果面板，再用 2~4 行中文汇报结果（签到 / 连续天数 / 累计积分、猫猫收派结果、异常或 token 到期提醒）

## 结果面板

数据保存在 `~/.workbuddy/points-suite/`（可用环境变量 `WORKBUDDY_POINTS_DATA` 覆盖）：

- `history.jsonl`：每次运行的记录（只有结果摘要，不含 token）
- `panel.html`：单文件 HTML 面板，展示连续签到、累计积分、今日签到、猫猫状态、近 7 日积分、每日记录与最近运行日志，页脚带作者版权信息

## 要求

- Python 3.6+，零第三方依赖
- 自动取 token 仅支持 Windows 且本机 WorkBuddy 客户端已登录运行（同一用户权限）
- 定时任务依赖 WorkBuddy 客户端在触发时运行；错过某次由下一时段覆盖
- 云端/其它环境请在环境变量 `WORKBUDDY_TOKEN` 中注入 accessToken 后运行 `workbuddy_points.py`

## 安全说明

- 脚本不包含任何账号凭证；token 只输出到 stdout，不写磁盘
- 运行记录与面板只保存结果摘要（状态 / 积分 / 天数），不含 token
- 取 token 为只读进程内存扫描，不修改客户端、不解密磁盘上的加密凭证
- accessToken 等同账号登录态，请勿分享给他人或写入公开仓库

## 版权信息

- **作者**：利嘉眼睛哥
- **作品**：WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫（`workbuddy-points-suite`）
- **版权**：© 2026 利嘉眼睛哥，保留所有权利。
- **使用许可**：仅供个人学习与本机本人账号使用；转载或分享请保留本版权信息与作者署名，不得用于商业转售或批量滥用。

## 声明

积分接口逆向自 WorkBuddy 客户端公开 HTTP API，官方更新后路径或字段可能变化，届时需按 SKILL.md 中的接口说明核对调整。
