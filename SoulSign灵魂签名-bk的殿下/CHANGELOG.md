# Soul Sign 灵魂签名 - 开发日志

> 维护者：bk的殿下

---

## v1.1.0 (2026-04-28)

### 多 Bot 支持

**改动**
- `platform_id` 支持逗号分隔填写多个平台 ID（如 `宋志豪,李四`）
- 每个 Bot 独立维护状态：各自的签名、下次更新时间、累计次数，互不干扰
- 状态文件从单个 SignState 改为 `{平台ID: SignState}` 字典格式
- 自动兼容 v1.0.0 的旧状态文件（首次启动自动迁移）
- 心跳日志展示所有 Bot 的状态
- `/签名 状态` 和 `/签名 更新` 命令同时操作所有 Bot
- 日志中所有消息带 `[平台ID]` 前缀，方便排查

### 涉及文件
- `main.py`：核心重构（`_state` → `_states` 字典、新增 `_get_platform_ids()` 方法、`_tick` / `_do_update` / `_schedule_next_update` 改为接受 platform_id 参数、状态迁移逻辑、命令展示多平台）
- `_conf_schema.json`：platform_id 的 hint 更新为"多个用逗号隔开"
- `metadata.yaml`：版本号 1.0.0 → 1.1.0

---

## v1.0.0 (2026-04-28)

### 初始发布：QQ 签名自动更新

**核心功能**
- 自动更新 QQ 个性签名，签名内容完全由角色人格驱动
- 两种更新模式：
  - fixed（定时）：每天固定时间更新
  - free（自由）：1-N 天随机区间，更像真人
- 通过 NapCat `set_qq_profile` API 的 `personal_note` 字段更新签名
- 只在真正更新时调一次 LLM，极致省 token

**用户命令**
- `/签名 状态` - 查看当前签名和下次更新时间
- `/签名 更新` - 手动触发签名更新

**配置项**
- 平台 ID、更新模式、定时时间、自由间隔区间
- 签名最大字数限制
- 可选专用模型 + 自定义 prompt

**架构**
- 60 秒轮询调度器
- 状态持久化（JSON 文件）
- 10 分钟心跳日志

### 涉及文件
- `main.py`：完整的调度、LLM 调用、NapCat API 调用逻辑
- `metadata.yaml`：插件元信息
- `_conf_schema.json`：WebUI 配置 schema
- `requirements.txt`：无额外依赖
- `README.md`：说明文档

---

## 技术笔记（给 AI 参考）

### 关键调用链
- `self.context.get_platform_inst("平台ID")` → AiocqhttpAdapter 实例
- `adapter.get_client()` → CQHttp (bot) 对象
- `bot.call_action("set_qq_profile", personal_note="签名内容")`

### 文件路径
- 插件目录：`/AstrBot/data/plugins/astrbot_plugin_soul_sign/`（Docker 内）
- 宿主机：`/Users/mzy/astrbot/data/plugins/astrbot_plugin_soul_sign/`
- 状态文件：`plugin_data/astrbot_plugin_soul_sign/astrbot_plugin_soul_sign/sign_states.json`（v1.1.0 新格式，自动兼容旧版 `sign_state.json`）

### 与 Soulmate 的区别
- Soulmate 是主动消息（发消息给用户）
- Soul Sign 是自我行为（更新自己的签名）
- 两者完全独立，互不依赖
