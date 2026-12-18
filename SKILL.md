---
name: workbuddy-points-suite
description: WorkBuddy 积分与登录态工具套件（Windows，Python 3，零第三方依赖，支持 WorkBuddy 最新版本 5.13.1）。包含三个能力：(1) 每日自动签到「Buddy 加油站」+「派猫猫旅行」收猫/派猫领积分（幂等、可云端定时）；(2) 从本机运行中的 WorkBuddy 客户端只读进程内存，取出当前登录态的明文 accessToken（不写盘、不联网），并查看 uid/昵称/到期时间；(3) 结果面板（单文件 HTML，展示签到、收猫、派猫的历史与统计）。新机安装后会自动初始化：试跑一次、生成面板、并按预设定时创建每日 6 个时段的定时任务。当用户要求「签到领积分」「派猫猫旅行」「每日自动领 WorkBuddy 积分」「安装/启用这个技能」「看看积分面板」「查签到状态」「获取我的 WorkBuddy token / accessToken / 明文 token」「token 过期了重新取一下」时使用。作者：利嘉眼睛哥。
---

> **版权信息**
> 作者：**利嘉眼睛哥**
> 功能：**WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫**
> 适配：**支持 WorkBuddy 最新版本 5.13.1**
> 版权声明：© 2026 利嘉眼睛哥，保留所有权利。本套件仅供个人学习与本机本人账号使用，请勿用于商业转售或批量滥用。

# WorkBuddy 积分 & Token 套件

一套技能覆盖 WorkBuddy 日常积分自动化、登录态读取与结果展示。各脚本互相独立、均只使用 Python 标准库。

## 目录

- [何时使用](#何时使用)
- [目录结构](#目录结构)
- [首次安装（新机自动初始化）](#首次安装新机自动初始化)
- [能力一：积分助手](#能力一积分助手签到--派猫猫旅行)
- [能力二：明文 token 读取器](#能力二明文-token-读取器)
- [结果面板](#结果面板)
- [预设定时任务](#预设定时任务)
- [凭证优先级](#凭证优先级)
- [输出示例](#输出示例)
- [工作原理](#工作原理)
- [安全边界](#安全边界)
- [能力边界与限制](#能力边界与限制)
- [反模式与 FAQ](#反模式与-faq)
- [自检 / 验证清单](#自检--验证清单)
- [云端定时任务](#云端定时任务示例)
- [版权信息](#版权信息)

## 何时使用

**积分类**（走 `scripts/workbuddy_points.py`）：

- 「帮我签到」「签到领积分」「领一下今天的积分」「今天还没签到」→ `--mode all` 或 `checkin`
- 「派猫猫旅行」「猫猫旅行领奖」「猫回家了领一下」「自动派猫」→ `--mode travel`
- 「每日自动领 WorkBuddy 积分」「定时签到」「云端签到」「连续签到别断」→ 配置定时任务
- 「查一下签到没有」「积分到账了吗」→ 运行一次看输出的 `checkin.status` / `travel`

**凭证类**（走 `scripts/get_token.py`）：

- 「获取我的 WorkBuddy token」「把明文 accessToken 取出来」「token 过期了重新取一下」
- 「看看我的登录态 / 到期时间 / uid / 昵称」
- 需要给其他脚本或 HTTP 接口调用提供 `Authorization: Bearer <token>`

**安装与面板**：

- 「安装这个技能」「启用自动签到」「新机配置」「自动添加定时」→ 按下文 [首次安装](#首次安装新机自动初始化) 流程执行
- 「看看积分面板」「今天签到结果」「收猫了吗」「这周领了多少」→ 运行 `panel.py` 生成并展示面板

**不适用**：非 Windows 环境（取 token 仅支持 Windows；积分脚本在云端需自行注入 token）、客户端未登录/未运行（取 token）。

## 目录结构

```
workbuddy-points-suite/
├── SKILL.md
├── presets/
│   └── automations.json      # 预设定时任务清单（6 个每日时段）
└── scripts/
    ├── workbuddy_points.py   # 签到 + 收猫/派猫（自带自动取 token，可独立运行；每次运行记录并刷新面板）
    ├── get_token.py          # 单独取明文 token / 查看登录态信息
    ├── panel.py              # 结果面板生成器（输出单文件 HTML）
    └── setup.py              # 安装/初始化向导（检查环境 + 试跑 + 生成面板 + 输出定时清单）
```

数据文件（不属于技能目录，重装技能不会丢）：

```
~/.workbuddy/points-suite/
├── history.jsonl             # 每次运行的记录（JSON Lines）
└── panel.html                # 结果面板（每次运行自动刷新）
```

> 可用环境变量 `WORKBUDDY_POINTS_DATA` 覆盖数据目录。`workbuddy_points.py` 与 `get_token.py` 无相互依赖：云端部署只拷 `workbuddy_points.py` 即可（配 `WORKBUDDY_TOKEN`）；同目录有 `panel.py` 时生成完整版面板，缺少 `panel.py` 时脚本内置兜底渲染仍会生成单文件 `panel.html`。

## 首次安装（新机自动初始化）

把 `workbuddy-points-suite` 目录放入 `~/.workbuddy/skills/`（Windows：`C:\Users\<你>\.workbuddy\skills\`）后，**AI 应立即执行以下初始化流程**（用户说「安装这个技能」「启用」「开启每日自动积分」「帮我装个自动签到」等时同样执行，无需再询问）：

> 说明：技能不会在文件夹被复制后自行运行——需要用户发一句触发语（如「安装这个技能」「签到领积分」），或会话中匹配到 `description` 里的场景时加载本 SKILL.md，然后按下面流程初始化。

1. **运行安装向导**（检查环境 + 试跑一次「签到 + 收猫 + 派猫」+ 生成结果面板 + 输出定时清单）：

   ```bash
   python ~/.workbuddy/skills/workbuddy-points-suite/scripts/setup.py
   ```

   输出是一段 JSON：`token_available` 表示能否自动取到 token；`presets` / `preset_prompt` 是定时任务清单与指令模板；`panel` 是结果面板路径。

2. **创建预设定时任务**（来自 `presets/automations.json`，每天 6 个时段：00:00 / 03:00 / 09:00 / 12:00 / 15:00 / 18:00）：

   - 先 `automation_update(mode="list")` 查看已有任务；**同名已存在**时核对其 prompt 是否包含最新的「必须展示面板 / present_files」要求，缺失则用 `automation_update(mode="update")` 更新 prompt（不重复创建）；不存在才 `create`（幂等）
   - 对每个不存在的 preset 调用 `automation_update(mode="create")`：
     - `scheduleType="recurring"`、`status="ACTIVE"`
     - `name` = preset.name，`rrule` = preset.rrule
     - `prompt` = preset 顶层 `prompt`，并把其中的 `{{SCRIPT_PATH}}` 替换为本机脚本绝对路径（如 `C:\Users\<你>\.workbuddy\skills\workbuddy-points-suite\scripts\workbuddy_points.py`）
   - 注意：rrule 校验器只接受单个 `BYHOUR`，所以预设是 6 条独立任务而非一条多值

3. **展示结果并反馈**：**必须**用 `present_files` 打开 `panel` 路径（`~/.workbuddy/points-suite/panel.html`，也就是本次运行输出 JSON 的 `panel` 字段），并用 2~4 行中文向用户汇报本次试跑结果：今日签到（新签 / 已签过、连续天数、累计积分）、猫猫旅行（收猫 / 派猫 / 旅行中 / 今日已派过 / 空闲待派）。不要输出完整 JSON，不要输出明文 token。

4. 若 `token_available=false`：说明原因（客户端未运行 / 未登录 / 非 Windows），引导用户启动并登录本机 WorkBuddy 客户端后重跑 `setup.py`，或手动注入 `WORKBUDDY_TOKEN`；**预设定时任务仍要照常创建**（客户端登录后即可生效）。

> 初始化完成后，定时任务每次运行 `workbuddy_points.py --mode all` 会自动写 `history.jsonl` 并刷新 `panel.html`，无需人工维护。

## 能力一：积分助手（签到 + 派猫猫旅行）

通过 accessToken 直接调用 WorkBuddy 成长体系的官方 HTTP 接口，无需点击客户端 UI。**幂等安全**：今日已签 / 今日已派 / 旅行中 均自动跳过。

### 用法

```bash
# 脚本位于 <skills>/workbuddy-points-suite/scripts/（Windows 常见路径：~/.workbuddy/skills/workbuddy-points-suite/scripts/）
cd ~/.workbuddy/skills/workbuddy-points-suite/scripts

python workbuddy_points.py                    # 签到 + 派猫（默认 all；Windows 自动取 token）
python workbuddy_points.py --mode checkin     # 只签到
python workbuddy_points.py --mode travel      # 只派猫
python workbuddy_points.py --show-token       # 输出中显示脱敏 token
python workbuddy_points.py --no-auto-token    # 禁用自动读取，仅用 --token / 环境变量
python workbuddy_points.py --open-panel       # 运行后用默认浏览器打开结果面板

export WORKBUDDY_TOKEN="eyJ..."               # 也可手动注入
python workbuddy_points.py --token "eyJ..." --uid "xxx" --domain "www.workbuddy.cn"
```

### 参数

| 参数 | 说明 | 默认 |
|---|---|---|
| `--token` | accessToken（或环境变量 `WORKBUDDY_TOKEN`；Windows 未提供时自动读取） | 自动 |
| `--no-auto-token` | 禁用自动从本机客户端读取 token | 关 |
| `--mode` | `all` / `checkin` / `travel` | `all` |
| `--uid` | 用户 UID（可选，自动从 token `sub` 解析） | 自动 |
| `--domain` | X-Domain（可选，自动从 token `iss` 解析） | 自动 / `www.workbuddy.cn` |
| `--location-id` | 派猫地点 ID（积分由系统随机，与地点无关） | `1` |
| `--endpoint` | API 基址 | `https://copilot.tencent.com` |
| `--no-record` | 不写运行记录、不刷新结果面板 | 关 |
| `--open-panel` | 运行结束后用默认浏览器打开结果面板 | 关 |

### 接口（逆向自客户端，公开 HTTP）

基址 `https://copilot.tencent.com`，请求头 `Authorization: Bearer <token>` + `X-User-Id` + `X-Domain`。

- 签到：`POST /v2/billing/meter/checkin-activity-status`（查状态）、`POST /v2/billing/meter/daily-checkin`（领取）
- 派猫：`GET /activity/growth/buddy/travel/status`、`POST /activity/growth/buddy/travel/depart`、`POST /activity/growth/buddy/travel/claim`、`GET /activity/growth/buddy/travel/config`

规则：每人每日派 1 次（自然日重置），旅行 1~4 小时随机，奖励 5~10 积分随机。**猫回家后须在下次派之前领取，逾期作废**——脚本按「先领后派」处理：只要状态不是 `idle`（含 `arrived` 和 `traveling`）都会幂等尝试一次领取，避免状态刷新滞后导致漏领（无未领奖励时返回 403，属正常，不计为失败）。

### 输出约定

- `checkin.status`：`success` 新签成功 / `already_signed` 今日已签跳过 / `error` 失败
- `travel`：`state_before` 运行前状态；`claim` 领取结果；`depart` 派出结果；`skip` 为 `traveling` / `daily_limit_reached` 时属正常跳过
- `token_source`：`arg` / `env` / `local_client`
- `token_days_left` 小于 3 会附带 `warning`；`status=error` 且 `reason=token_expired` 表示凭证过期需更新
- `uncertain: true`：状态查询失败后走了幂等兜底路径，需人工核对一次（幂等保证不会重复领取）

## 能力二：明文 token 读取器

从本机已登录且正在运行的 WorkBuddy 客户端里，读取当前有效的明文 `accessToken`（`eyJ` 开头的 JWT）。只读、不修改目标进程、不写文件、不联网。

### 用法

```bash
cd ~/.workbuddy/skills/workbuddy-points-suite/scripts

python get_token.py                    # 直接打印明文 accessToken（适合命令替换）
python get_token.py --json             # uid / domain / nickname / exp / days_left 等结构化信息
python get_token.py --mask             # 只输出脱敏形式 eyJhb...m59A（适合发给人看）
python get_token.py --kind refresh     # refresh token（typ=Offline）

export WORKBUDDY_TOKEN="$(python get_token.py)"   # 注入给其他脚本
```

PowerShell：

```powershell
$env:WORKBUDDY_TOKEN = (python scripts/get_token.py)
```

### 参数

| 参数 | 说明 | 默认 |
|---|---|---|
| `--json` | 输出结构化 JSON（含 token、uid、domain、nickname、iat、exp、days_left 等） | 关 |
| `--mask` | 只输出脱敏形式（可用在 `--json` 中，将其 `token` 字段脱敏） | 关 |
| `--kind` | `bearer`=accessToken（`typ=Bearer`） / `refresh`=refresh token（`typ=Offline`） | `bearer` |

退出码：`0` 成功；`2` 未找到（未运行 / 未登录 / 非 Windows）。成功且剩余不足 3 天时，stderr 会打印到期预警。

`reason` 取值：`unsupported_platform` / `client_not_running` / `token_not_found` / `enum_process_failed`。

## 结果面板

> **AI 每次运行 `workbuddy_points.py` 后必须展示面板**：脚本输出的 JSON 里有 `panel` 字段（默认 `~/.workbuddy/points-suite/panel.html`），执行完脚本后要调用 `present_files` 把该文件打开给用户看，然后再做 2~4 行文字汇报。**即使返回 no_token / client_not_running / token_not_found / token_expired 等失败结果，只要 JSON 有 `panel` 字段也必须展示**；若 `panel` 字段缺失但 `~/.workbuddy/points-suite/panel.html` 已存在也要展示，文件不存在则先运行 `panel.py` 生成再展示。只跑脚本不展示面板，用户端看不到任何界面反馈。

每次 `workbuddy_points.py` 运行（包括取不到 token / token 过期的失败分支）都会：
1. 把本次结果追加到 `~/.workbuddy/points-suite/history.jsonl`（含 `ts` / `mode` / `token_days_left` / `checkin` / `travel` / `status` 等字段）
2. 自动调用同目录的 `panel.py` 刷新 `~/.workbuddy/points-suite/panel.html`（若同目录缺少 `panel.py` 或渲染失败，脚本内置兜底渲染器仍会写入单文件 `panel.html`，保证任何电脑、任何结果都产出面板）

也可以用 `panel.py` 手动生成：

```bash
python panel.py             # 重新生成 panel.html
python panel.py --open      # 生成并在浏览器打开
```

面板内容（单文件 HTML，离线可看，无外部依赖）：
- 指标卡：连续签到天数 / 累计积分、今日签到状态与今日新增积分、猫猫旅行当前状态、最近运行时间与 token 剩余天数
- 近 7 日签到积分柱状图
- 当前状态详情（签到 / 猫猫旅行）
- 每日记录表（日期 · 签到 · 签到积分 · 连续天数 · 猫猫状态）
- 最近 12 条运行日志（时间 · 模式 · 签到 · 猫猫 · 备注）

状态文案映射：`already_signed`→「今日已签」、`success`→「签到成功」、`traveling`→「旅行中」、`depart=success`→「已派出」、`claim=success`→「已收猫」、`daily_limit_reached`→「今日已派过」、`idle` 未派→「空闲待派」。

> 面板数据目录可用 `WORKBUDDY_POINTS_DATA` 覆盖；记录和面板只保存结果摘要，不包含 token。

## 预设定时任务

`presets/automations.json` 定义了每天 6 个时段的预设定时任务（00:00 / 03:00 / 09:00 / 12:00 / 15:00 / 18:00），每条 `rrule` 为 `FREQ=DAILY;BYHOUR=<h>;BYMINUTE=0`；顶层 `prompt` 是执行指令模板（含 `{{SCRIPT_PATH}}` 占位符，创建时替换为本机脚本绝对路径）。

创建规则见 [首次安装](#首次安装新机自动初始化) 第 2 步：先 list 查同名，已存在则核对并更新 prompt（不重复创建），不存在再逐条 create。预设定时内置的语义是「能签到就签到、有积分领积分、有猫派猫、没猫收猫」，脚本幂等，多跑只有首次实际生效。

每条定时的 prompt 还要求**每次运行后必须向用户反馈结果**：先用 `present_files` 展示结果面板（脚本输出 JSON 的 `panel` 字段，默认 `~/.workbuddy/points-suite/panel.html`；失败结果同样必须展示），再用 2~4 行汇报今日签到状态/连续天数/累计积分、猫猫收派结果、异常或 token 到期提醒；同时每次运行都会自动刷新结果面板，用户随时可查看历史。

> **其他电脑同步更新**：把最新的 `scripts/` 全部文件（尤其是 `workbuddy_points.py` 与 `panel.py`）和 `presets/automations.json` 拷过去，然后在该机触发一次「安装这个技能 / 更新定时任务」，让 AI 按上述规则把已有 6 条定时任务的 prompt 更新为新版（关键新增：无论成功失败都调用 `present_files` 展示 panel）。

## 凭证优先级

`workbuddy_points.py` 获取 token 的优先级从高到低：

1. `--token` 命令行参数
2. 环境变量 `WORKBUDDY_TOKEN`
3. Windows 自动读取（客户端已登录运行）：枚举名称含 `WorkBuddy` 的进程 → 只读扫描内存 → 筛选 `typ=Bearer` 且 `iss` 含 `workbuddy` 的 JWT → 取 `exp` 最晚者（剩余有效期 >27 天即提前结束扫描，典型 3~6 秒）
4. `--no-auto-token` 可禁用第 3 步

## 输出示例

积分脚本 `--mode all`：

```json
{
  "date": "2026-12-18 09:43:00",
  "mode": "all",
  "token_source": "local_client",
  "token_days_left": 27.2,
  "checkin": {"status": "already_signed", "message": "今日已签到, 安全跳过 (幂等)", "streak_days": 72, "total_credits": 7200},
  "travel": {"state_before": "idle", "depart": "success", "location_id": 1},
  "status": "ok"
}
```

`get_token.py --json`：

```json
{
  "ok": true,
  "kind": "bearer",
  "token": "eyJhbGciOiJSUzI1NiIs...",
  "uid": "c970a63e-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "domain": "www.workbuddy.cn",
  "nickname": "示例昵称",
  "typ": "Bearer",
  "iat": "2026-12-18 09:46:42",
  "exp": "2027-01-15 09:46:42",
  "days_left": 28.0,
  "token_len": 1695,
  "pid_count": 7
}
```

> 以上为结构示意，实际字段值随运行结果变化。

## 工作原理

### 积分流程
完全走公开 HTTP 接口（见上）。网络错误 / 5xx 自动重试 2 次（间隔 1 秒），4xx 与成功响应不重试；状态查询最终失败时按幂等原则兜底领取并标记 `uncertain`。`--mode travel` 内先 `claim` 后 `depart`。

### 自动取 token（Windows）
1. 用 `CreateToolhelp32Snapshot` 枚举名称含 `WorkBuddy` 的进程（不依赖 `wmic`/`tasklist`）
2. 对每个进程 `OpenProcess(VM_READ | QUERY_INFORMATION)`，`VirtualQueryEx` 遍历已提交且可读的私有内存区域（跳过镜像/保护页），按 8MB 分块 `ReadProcessMemory`
3. 在内存块里匹配 JWT：ASCII 形态 + UTF-16LE 形态（Node/V8 双字节字符串）
4. 解析 JWT 载荷（不校验签名），只保留 `typ=Bearer`（或 `--kind refresh` 时 `typ=Offline`）且 `iss` 含 `workbuddy`、未过期的
5. 取 `exp` 最晚者；剩余有效期超过 27 天（说明是本轮新鲜令牌）提前结束扫描

为什么不用抓包：WorkBuddy 的 API 请求由 Electron 主进程的 Node HTTPS 直发，**不走系统代理**，且 Node 不信任自签证书，mitmproxy/Fiddler 抓不到它的登录请求。内存读取是可行且只读的方式。

## 安全边界

- **只读**：仅 `OpenProcess` + `ReadProcessMemory`，不写入、不注入、不修改目标进程。
- **不落盘保存 token**：token 只输出到 stdout / 传给子进程环境变量；运行记录 `history.jsonl` 与 `panel.html` 只保存结果摘要（状态 / 积分 / 天数），不含任何 token 或凭证。
- **不联网**（`get_token.py`）：脚本没有任何网络请求；积分脚本只访问 `copilot.tencent.com` 官方接口。
- **不绕过磁盘加密**：不尝试解密 `workbuddy-desktop.info` 里的 `$wbEncrypted` 密文信封（那需要客户端原生密钥，属于绕过凭证保护）；读的是运行态内存里的明文会话。
- **凭证即登录态**：输出的 token 等同账号登录凭证，仅用于本机本人账号。不要发到公开/共享渠道，不要写进公开仓库或文档；对话中粘贴后会留在聊天记录里。
- 不内置、不保存任何账号凭证；`--show-token` 也只输出脱敏形式。

## 能力边界与限制

- **取 token 仅 Windows**：非 Windows 需自行提供 token；`workbuddy_points.py` 在云端/其它平台仅认 `--token` / 环境变量。
- **凭证来源有限**：不解密磁盘密文信封；不做登录、不做抓包。
- **不处理兑换/抽奖**：仅调用签到与旅行接口，不涉及积分兑换、抽奖等。
- **接口可能变更**：接口逆向自客户端，WorkBuddy 服务更新后路径/字段可能调整；大面积 `http=404` 时需核对。
- **不跨账号**：一次运行只处理一个 token 对应的账号；多账号需分别注入凭证运行。
- **派出未执行的边界**：仅当派猫状态查询最终失败时才跳过派出（领取仍会幂等尝试），重跑一次即可补齐，不会重复领分。
- **时间基准**：`token_days_left` 按 JWT `exp` 与当前北京时间计算；token 典型有效期约 28 天，过期后重取即可。

## 反模式与 FAQ

**反模式**
- 不要把真实 token 写进脚本、公开仓库、共享文档或聊天记录 —— 用环境变量注入。
- 不要为提高「及时性」无限加密调度频次 —— 每天一次已足够，多次运行只有首次实际派/领。
- 不要手动反复调用领取接口试图「补分」—— 幂等由服务端保证，重复调用无收益且可能触发风控。
- 不要随意修改 `--endpoint` 指向非官方地址 —— 可能把 token 发给不可信服务。

**FAQ**

| 问题 | 可能原因 | 处理 |
|---|---|---|
| `reason=no_token` | 未传 token，环境变量也没设，且自动读取失败 | 确认客户端已登录运行，或显式设置 `WORKBUDDY_TOKEN` |
| `reason=token_expired` | token 过期 | `python get_token.py` 重取并更新 |
| `client_not_running` | 没有名称含 WorkBuddy 的进程 | 启动并登录 WorkBuddy 客户端后重试 |
| `token_not_found` | 进程在但没找到符合条件的 JWT | 确认客户端已完成登录（不是登录页），稍等重试 |
| `unsupported_platform` | 非 Windows | 取 token 无解，改用自行提供的 token |
| `checkin.status=already_signed` | 今日已签 | 正常，无需处理 |
| `travel.skip=traveling` | 猫还在路上 | 正常，等到家后再运行 |
| `travel.skip=daily_limit_reached` | 今日已派过 | 正常，明天再派 |
| `claim=failed:http=403` | 无可领的旅行奖励 | 正常（接口语义），非错误 |
| `uncertain=true` | 状态查询失败后走了兜底 | 重跑一次核对，幂等不会重复领 |
| 出现 `warning: token 将在 X 天内到期` | token 临期 | 尽快重取凭证避免中断 |
| 内存里有多个 token 版本 | 客户端多次签发（08:45 / 09:22 / 09:46…） | 脚本按 `exp` 最晚挑最新签发的；旧版本同会话仍有效但先过期 |
| 拿到的是 `typ=Offline` | 那是 refresh token | 默认只要 `typ=Bearer`；需要时用 `--kind refresh` |
| `len` 约 1695 但接口 401 | 可能拿到内部网关的 channel token | 已用 `typ=Bearer` + `iss=workbuddy` 过滤；若出现再核对 iss |
| 权限报错 / OpenProcess 失败 | 客户端以更高权限运行 | 用同一用户运行脚本即可，通常无需管理员 |

## 自检 / 验证清单

- [ ] `python --version` 为 Python 3.6+
- [ ] `python get_token.py --mask` 输出形如 `eyJhb...xxxx`
- [ ] `python get_token.py --json` 中 `ok=true`、`typ=Bearer`、`days_left > 0`
- [ ] `python workbuddy_points.py --mode checkin` 输出合法 JSON 且 `checkin.status` 有值
- [ ] 再次运行同一命令应为 `already_signed`（验证幂等）
- [ ] 未加 `--show-token` 时输出不含明文 token（仅脱敏 `eyJ...xxxx`）
- [ ] `python workbuddy_points.py --mode travel` 观察 `state_before` 与 `claim`/`depart`/`skip`
- [ ] 运行 `python panel.py` 可生成 `panel.html`；`~/.workbuddy/points-suite/history.jsonl` 新增一条记录
- [ ] `history.jsonl` 与 `panel.html` 中不含明文 token（只有结果摘要）
- [ ] `python setup.py` 输出 `token_available=true`、`preset_count=6`，且 `next_steps` 正常

## 云端定时任务（示例）

把 token 配置为调度平台的密钥/环境变量，定时执行（只需 `workbuddy_points.py` 单个文件）：

```bash
export WORKBUDDY_TOKEN="eyJ..."
python workbuddy_points.py --mode all
```

每天一次即可：签到幂等；派猫在单次运行内「先领后派」，符合活动规则。多次运行只有首次实际派/领，其余自动跳过。

## 版权信息

- **作者**：利嘉眼睛哥
- **作品**：WorkBuddy 自动领取每日积分 · 签到 · 派猫 · 收猫（`workbuddy-points-suite`）
- **版权**：© 2026 利嘉眼睛哥，保留所有权利。
- **使用许可**：仅供个人学习与本机本人账号使用；转载或分享请保留本版权信息与作者署名，不得用于商业转售或批量滥用。
- 本套件为第三方辅助工具，与 WorkBuddy 官方无隶属关系；接口与积分规则以官方为准，因官方调整或使用不当造成的损失由使用者自行承担。
