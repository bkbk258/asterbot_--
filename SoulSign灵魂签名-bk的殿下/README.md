# Soul Sign 灵魂签名

> 让 Bot 像真人一样自动更新 QQ 个性签名

## 功能

- 🎭 **角色驱动** - 签名内容完全由角色人格设定决定，不同角色写出完全不同风格的签名
- ⏰ **两种模式** - 定时模式（每天固定时间）/ 自由模式（1-N 天随机间隔）
- 💰 **极致省 token** - 只在真正更新签名时调一次 LLM，没有额外的判断请求
- 🔌 **完全独立** - 不依赖其他插件，即装即用

## 更新模式

| 模式 | 说明 | 适合场景 |
|------|------|----------|
| fixed | 每天在设定时间更新 | 规律作息的角色 |
| free | 1-N 天随机间隔更新 | 更像真人的不规律更新 |

## 配置说明

所有配置通过 AstrBot WebUI 设置：

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| platform_id | 平台适配器 ID | (必填) |
| mode | 更新模式 (fixed/free) | free |
| fixed_time | 定时模式更新时间 | 09:00 |
| free_interval_days | 自由模式间隔区间(天) | 1-3 |
| timezone | 时区 | Asia/Shanghai |
| max_length | 签名最大字数 | 50 |
| provider_id | 使用的模型 | (默认模型) |

## 用户命令

| 命令 | 说明 |
|------|------|
| /签名 状态 | 查看当前签名和下次更新时间 |
| /签名 更新 | 手动触发签名更新 |

## 技术原理

通过 NapCat 的 `set_qq_profile` API 的 `personal_note` 字段更新 QQ 个性签名。

## 要求

- AstrBot >= 4.18.0
- NapCat（OneBot v11 适配器）
- NapCat 需与 AstrBot 通过 WebSocket 连接

## 安装

将插件目录放入 AstrBot 的 `data/plugins/` 目录下，重启 AstrBot 即可。

## 作者

**bk的殿下**
