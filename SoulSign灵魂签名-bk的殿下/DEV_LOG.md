# Soul Sign 灵魂签名 - 开发日志

> 版本: v1.1.0 | 作者: bk的殿下 | 最后更新: 2026-04-29

---

## 一、插件定位

**核心理念**: 签名也是人格的一部分。

Soul Sign 让 Bot 像真人一样自动更新 QQ 个性签名。签名内容完全由角色人格驱动——一个港片大佬的签名和一个文艺青年的签名应该完全不同。

**设计亮点**:
- 两种更新模式: 定时（每天固定时间）和自由（随机间隔天数）
- 极致省 token: 每次更新只调一次 LLM，一句话就够
- 不会覆盖昵称: 更新签名前先获取当前昵称，传入 set_qq_profile 避免清空

## 二、技术架构

### 文件结构
```
astrbot_plugin_soul_sign/
├── main.py              # 主插件代码（~595行）
├── metadata.yaml        # 插件元信息
├── _conf_schema.json    # 配置项定义
├── logo.png             # 插件图标
├── requirements.txt     # 无额外依赖
├── CHANGELOG.md         # 变更日志
└── README.md            # 使用说明
```

### 核心流程
```
插件启动 → initialize()
  ├── 为每个 platform_id 初始化状态
  ├── 如果 next_update_ts == 0，立即 _schedule_next_update() 计算下次时间
  └── 启动 _scheduler_loop()（延迟 10 秒，等平台连接）

每 60 秒 _tick()
  ├── 检查 enable 总开关
  ├── 遍历所有 platform_id
  │    ├── fixed 模式: 当前时间 >= fixed_time 且今天没更新过 → 触发
  │    └── free 模式: 当前时间 >= next_update_ts → 触发
  └── 触发 → _do_update(platform_id, now)

_do_update():
  1. 获取角色人格设定（_get_persona）
  2. 获取最近对话摘要（预留，当前返回空）
  3. 构建签名生成 prompt
  4. 调 LLM 生成签名（_generate_sign）
  5. 调 NapCat API 更新签名（_set_qq_sign）
  6. 计算下次更新时间（_schedule_next_update）
```

### 关键设计决策

1. **两种更新模式**
   - `fixed`: 每天固定时间更新，适合"朝九晚五"型角色
   - `free`: 每隔 N-M 天随机更新，更像真人的不规律习惯
   - free 模式下，间隔是 `random.uniform(min_days, max_days) * 86400` 秒

2. **NapCat set_qq_profile API**
   - QQ 签名的更新通过 NapCat 的 `set_qq_profile` action 实现
   - 关键参数: `nickname`（必填，不能丢）、`personal_note`（签名内容）
   - 必须先 `get_login_info` 拿到当前昵称，否则 nickname 传空会清掉 Bot 的 QQ 昵称

3. **旧版状态格式迁移**
   - v1.0.0 用单个 JSON 对象存状态（只支持一个 Bot）
   - v1.1.0 改为 `{platform_id: state}` 字典格式
   - `_load_states()` 会检测旧格式并自动迁移，确保升级不丢数据

4. **签名清理**
   - LLM 生成的签名可能带引号包裹 `「」` `""` `''` `『』`
   - `_generate_sign()` 统一去掉首尾引号
   - 超过 `max_length` 的部分直接截断

## 三、配置项说明

| 配置路径 | 类型 | 默认值 | 说明 |
|---------|------|--------|------|
| `enable` | bool | true | 插件总开关 |
| `sign_settings.platform_id` | string | "" | 平台 ID，逗号隔开多个 |
| `sign_settings.mode` | string | free | 更新模式: fixed/free |
| `sign_settings.fixed_time` | string | 09:00 | 定时模式的更新时间 |
| `sign_settings.free_interval_days` | string | 1-3 | 自由模式的更新间隔（天） |
| `sign_settings.timezone` | string | Asia/Shanghai | 时区 |
| `sign_settings.max_length` | int | 50 | 签名最大字数 |
| `sign_settings.provider_id` | string | "" | 指定模型 |
| `sign_settings.prompt_override` | text | "" | 自定义 prompt |

## 四、所有快捷命令

### /签名 (别名: /sign, /qm)

不带参数时显示命令帮助。

| 子命令 | 作用 | 示例 |
|--------|------|------|
| `/签名 状态` | 查看所有 Bot 的当前签名、下次更新时间、累计更新次数 | `/sign status` |
| `/签名 更新` | 手动触发所有 Bot 的签名更新（立即调 LLM 生成并设置） | `/qm 更新` |

### 命令回复示例

**`/签名 状态`**:
```
📝 签名状态

【宋志豪】
  签名: 老子最近心情唔好，别来烦我。
  下次: 04-30 14:22
  累计: 3 次
```

**`/签名 更新`**:
```
正在更新 1 个 Bot 的签名...
✅ 宋志豪: 嗰啲年月，都系风里嚟雨里去。
```

## 五、状态持久化

**文件路径**: `data/plugin_data/astrbot_plugin_soul_sign/astrbot_plugin_soul_sign/sign_states.json`

```json
{
  "宋志豪": {
    "last_update_ts": 1777359887.0,
    "next_update_ts": 1777500000.0,
    "current_sign": "嗰啲年月，都系风里嚟雨里去。",
    "total_updates": 3
  }
}
```

## 六、开发中遇到的问题和修复

### Bug 1: 更新签名把 QQ 昵称清空了

**发现方式**: Bot 更新了签名之后，QQ 昵称变成了空白

**根因**: `set_qq_profile` 的 `nickname` 参数是必填的。如果传空字符串，NapCat 会把昵称也清掉

**修复方案**:
```python
# 先获取当前昵称
login_info = await bot.call_action(action="get_login_info")
nickname = login_info.get("nickname", "")

# 带上昵称一起传
await bot.call_action(
    action="set_qq_profile",
    nickname=nickname,       # ← 保留原昵称
    personal_note=sign_text, # ← 只改签名
)
```

### Bug 2: 插件启动后立即更新签名

**发现方式**: 每次重启 Docker，签名就立刻被更新了一次

**根因**: free 模式下，`next_update_ts` 初始为 0，而 `_tick()` 检查 `now_ts >= 0` 永远为 true

**修复方案**: 在 `initialize()` 中检查 `next_update_ts == 0.0` 就调 `_schedule_next_update()`，提前设好下次时间

### Bug 3: 旧版状态文件升级丢失

**发现方式**: 从 v1.0.0 升级到 v1.1.0 后，之前的更新次数等数据丢了

**根因**: v1.0.0 的状态文件是单个 JSON 对象 `{last_update_ts: ..., ...}`，v1.1.0 期望的是 `{platform_id: {last_update_ts: ..., ...}}`

**修复方案**: 在 `_load_states()` 中加了格式判断：
- 如果 JSON 顶层有 `last_update_ts` 字段 → 旧格式，自动迁移到第一个 platform_id
- 也检查旧文件名 `sign_state.json`（单数）→ 新文件名 `sign_states.json`（复数）

## 七、调试指南

### 检查插件是否正常运行
```bash
docker logs -f astrbot --tail 200 | grep "\[SoulSign\]"
```

### 正常的日志应该包含
```
[SoulSign] 插件已启动，管理 1 个 Bot: 宋志豪
[SoulSign] 调度器已启动
[SoulSign] [宋志豪] 下次更新: 04-30 14:22 (约 1.3 天后)   ← free 模式
[SoulSign] ❤️ 心跳 | 宋志豪: 「签名内容」→04-30 14:22     ← 每 10 分钟
[SoulSign] [宋志豪] 自由模式触发: 到达计划更新时间          ← 触发更新
[SoulSign] [宋志豪] ✅ 签名已更新: 新签名内容              ← 更新成功
```

### 常见问题排查

| 现象 | 可能原因 | 检查方法 |
|------|---------|---------|
| 没有日志 | 插件没加载 | 重启容器 `docker restart astrbot` |
| 心跳正常但不更新 | 没到 next_update_ts | 看心跳日志中的下次更新时间 |
| 更新失败 | NapCat API 不可用 | 检查 `set_qq_profile 失败` 错误 |
| 签名太长 | max_length 设太大 | QQ 签名有字数限制，建议 ≤ 50 |

## 八、依赖的 AstrBot / NapCat API

| API | 用途 |
|-----|------|
| `context.get_platform_inst(id)` | 获取平台实例 |
| `platform.get_client()` | 获取 NapCat bot 客户端 |
| `bot.call_action("get_login_info")` | 获取当前昵称（防覆盖） |
| `bot.call_action("set_qq_profile", ...)` | 更新 QQ 签名 |
| `context.get_provider_by_id(id)` | 获取指定 LLM Provider |
| `context.get_using_provider(umo)` | 获取默认 LLM Provider |
| `context.persona_manager.get_default_persona_v3(umo)` | 获取角色人格设定 |

## 九、版本历史

- **v1.0.0**: 基础版，单 Bot 支持，定时/自由两种模式
- **v1.1.0**: 多 Bot 支持，状态格式迁移兼容，心跳日志

## 十、未来计划

- 加入"最近对话摘要"功能（`_get_recent_summary` 目前返回空，预留接口）
- 签名生成后加入审核机制（敏感内容检查）
- 支持根据对话情绪动态调整签名更新频率
