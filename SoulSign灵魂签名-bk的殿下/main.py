"""
Soul Sign - QQ 个性签名自动更新插件
让 Bot 像真人一样自动更新 QQ 个性签名，签名内容完全由角色人格驱动。
v1.0.0: 定时/自由两种模式，NapCat set_qq_profile API，极致省 token
v1.1.0: 多 Bot 支持，每个 Bot 独立调度和状态
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import time as time_module
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Dict, Optional, Tuple

from astrbot.api import logger, AstrBotConfig
from astrbot.api.event import filter, AstrMessageEvent, MessageChain
from astrbot.core.message.message_event_result import MessageEventResult
from astrbot.api.star import Context, Star, register

# 尝试导入 StarTools
try:
    from astrbot.api.star import StarTools
    HAS_STARTOOLS = True
except ImportError:
    HAS_STARTOOLS = False


# ============================================================
# 工具函数
# ============================================================

def _now_tz(tz_name: str | None) -> datetime:
    """获取指定时区的当前时间"""
    if tz_name:
        try:
            import zoneinfo
            return datetime.now(zoneinfo.ZoneInfo(tz_name))
        except Exception:
            pass
    return datetime.now()


def _parse_hhmm(s: str) -> Optional[Tuple[int, int]]:
    """解析 HH:MM 格式"""
    if not s:
        return None
    m = re.match(r"^([01]?\d|2[0-3]):([0-5]\d)$", s.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def _parse_range(val: str, fallback_min: float = 1, fallback_max: float = 3) -> Tuple[float, float]:
    """解析 '1-3' 格式的区间，返回 (min, max)"""
    val = str(val).strip()
    if not val:
        return fallback_min, fallback_max
    if "-" in val:
        parts = val.split("-", 1)
        try:
            a, b = float(parts[0]), float(parts[1])
            return (min(a, b), max(a, b))
        except ValueError:
            return fallback_min, fallback_max
    try:
        v = float(val)
        return v, v
    except ValueError:
        return fallback_min, fallback_max


# ============================================================
# 状态数据
# ============================================================

@dataclass
class SignState:
    """单个 Bot 的签名状态"""
    last_update_ts: float = 0.0        # 上次更新签名的时间戳
    next_update_ts: float = 0.0        # 下次计划更新的时间戳
    current_sign: str = ""             # 当前签名内容
    total_updates: int = 0             # 累计更新次数

    def to_dict(self) -> dict:
        return {
            "last_update_ts": self.last_update_ts,
            "next_update_ts": self.next_update_ts,
            "current_sign": self.current_sign,
            "total_updates": self.total_updates,
        }

    @staticmethod
    def from_dict(d: dict) -> "SignState":
        return SignState(
            last_update_ts=d.get("last_update_ts", 0.0),
            next_update_ts=d.get("next_update_ts", 0.0),
            current_sign=d.get("current_sign", ""),
            total_updates=d.get("total_updates", 0),
        )


# ============================================================
# 主插件类
# ============================================================

@register(
    "astrbot_plugin_soul_sign",
    "bk的殿下",
    "让 Bot 像真人一样自动更新 QQ 个性签名，签名内容完全由角色人格驱动",
    "1.1.0",
    repo="",
)
class SoulSignPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.cfg = config
        self._states: Dict[str, SignState] = {}  # 平台ID → 状态
        self._scheduler_task: Optional[asyncio.Task] = None
        self._heartbeat_count = 0

        # 数据目录
        if HAS_STARTOOLS:
            data_dir = str(StarTools.get_data_dir() / "astrbot_plugin_soul_sign")
        else:
            data_dir = os.path.join(os.getcwd(), "data", "plugin_data", "astrbot_plugin_soul_sign")
        os.makedirs(data_dir, exist_ok=True)
        self._state_file = os.path.join(data_dir, "sign_states.json")
        self._load_states()

    async def initialize(self):
        """插件启动"""
        # 为所有配置的平台初始化状态
        for pid in self._get_platform_ids():
            if pid not in self._states:
                self._states[pid] = SignState()
            if self._states[pid].next_update_ts == 0.0:
                self._schedule_next_update(pid)

        # 启动调度器
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())
        pids = self._get_platform_ids()
        logger.info(f"[SoulSign] 插件已启动，管理 {len(pids)} 个 Bot: {', '.join(pids) if pids else '(未配置)'}")

    async def terminate(self):
        """插件卸载时清理"""
        if self._scheduler_task and not self._scheduler_task.done():
            self._scheduler_task.cancel()
        self._save_states()
        logger.info("[SoulSign] 插件已卸载")

    # ============================================================
    # 配置读取
    # ============================================================

    def _get_cfg(self, *keys, default=None):
        """从插件配置读取值"""
        node = self.cfg
        for k in keys:
            if isinstance(node, dict):
                node = node.get(k, None)
            else:
                return default
            if node is None:
                return default
        return node

    def _get_platform_ids(self) -> list[str]:
        """解析配置中的平台 ID 列表（逗号分隔）"""
        raw = self._get_cfg("sign_settings", "platform_id", default="")
        if not raw or not raw.strip():
            return []
        # 支持中英文逗号、空格分隔
        ids = re.split(r"[,，\s]+", raw.strip())
        return [pid.strip() for pid in ids if pid.strip()]

    # ============================================================
    # 状态持久化（多平台）
    # ============================================================

    def _load_states(self):
        """从文件加载所有平台状态"""
        # 兼容旧版单平台格式
        if os.path.exists(self._state_file):
            try:
                with open(self._state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    # 判断是旧格式（单个状态）还是新格式（平台字典）
                    if "last_update_ts" in data:
                        # 旧格式：迁移到新格式
                        pids = self._get_platform_ids()
                        old_state = SignState.from_dict(data)
                        if pids:
                            self._states[pids[0]] = old_state
                        logger.info("[SoulSign] 已从旧版状态格式迁移")
                    else:
                        # 新格式
                        for pid, state_data in data.items():
                            self._states[pid] = SignState.from_dict(state_data)
                logger.debug(f"[SoulSign] 已加载 {len(self._states)} 个平台状态")
            except Exception as e:
                logger.warning(f"[SoulSign] 加载状态失败: {e}")
        else:
            # 也尝试读取旧文件名
            old_file = os.path.join(os.path.dirname(self._state_file), "sign_state.json")
            if os.path.exists(old_file):
                try:
                    with open(old_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    pids = self._get_platform_ids()
                    old_state = SignState.from_dict(data)
                    if pids:
                        self._states[pids[0]] = old_state
                    logger.info("[SoulSign] 已从旧版文件迁移状态")
                except Exception:
                    pass

    def _save_states(self):
        """保存所有平台状态到文件"""
        try:
            data = {pid: st.to_dict() for pid, st in self._states.items()}
            with open(self._state_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"[SoulSign] 保存状态失败: {e}")

    # ============================================================
    # 调度逻辑
    # ============================================================

    async def _scheduler_loop(self):
        """主调度循环，每 60 秒检查一次"""
        await asyncio.sleep(10)  # 启动延迟，等待平台连接
        logger.info("[SoulSign] 调度器已启动")

        while True:
            try:
                await self._tick()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[SoulSign] 调度器异常: {e}")
            await asyncio.sleep(60)

    async def _tick(self):
        """每次调度检查：遍历所有平台"""
        if not self._get_cfg("enable", default=True):
            return

        platform_ids = self._get_platform_ids()
        if not platform_ids:
            return

        tz = self._get_cfg("sign_settings", "timezone", default="Asia/Shanghai")
        now = _now_tz(tz)
        now_ts = now.timestamp()
        mode = self._get_cfg("sign_settings", "mode", default="free")

        # 心跳日志（每 10 分钟）
        self._heartbeat_count += 1
        if self._heartbeat_count % 10 == 0:
            summary_parts = []
            for pid in platform_ids:
                st = self._states.get(pid)
                if st:
                    sign = st.current_sign or "(无)"
                    if st.next_update_ts > 0:
                        nxt = datetime.fromtimestamp(st.next_update_ts).strftime("%m-%d %H:%M")
                    else:
                        nxt = "定时"
                    summary_parts.append(f"{pid}: 「{sign}」→{nxt}")
                else:
                    summary_parts.append(f"{pid}: 未初始化")
            logger.info(f"[SoulSign] ❤️ 心跳 | {' | '.join(summary_parts)}")

        # 逐个平台检查
        for pid in platform_ids:
            st = self._states.get(pid)
            if not st:
                st = SignState()
                self._states[pid] = st
                self._schedule_next_update(pid)
                continue

            try:
                if mode == "fixed":
                    fixed_time_str = self._get_cfg("sign_settings", "fixed_time", default="09:00")
                    parsed = _parse_hhmm(fixed_time_str)
                    if not parsed:
                        continue

                    target_time = time(parsed[0], parsed[1])
                    now_time = now.time()
                    target_dt = now.replace(hour=parsed[0], minute=parsed[1], second=0, microsecond=0)
                    target_ts = target_dt.timestamp()

                    if now_time >= target_time and st.last_update_ts < target_ts:
                        logger.info(f"[SoulSign] [{pid}] 定时模式触发: {fixed_time_str}")
                        await self._do_update(pid, now)

                elif mode == "free":
                    if st.next_update_ts > 0 and now_ts >= st.next_update_ts:
                        logger.info(f"[SoulSign] [{pid}] 自由模式触发: 到达计划更新时间")
                        await self._do_update(pid, now)

            except Exception as e:
                logger.error(f"[SoulSign] [{pid}] 检查时出错: {e}")

    def _schedule_next_update(self, platform_id: str):
        """计算并设置指定平台的下次更新时间"""
        tz = self._get_cfg("sign_settings", "timezone", default="Asia/Shanghai")
        now = _now_tz(tz)
        mode = self._get_cfg("sign_settings", "mode", default="free")

        st = self._states.get(platform_id)
        if not st:
            st = SignState()
            self._states[platform_id] = st

        if mode == "fixed":
            st.next_update_ts = 0.0
        elif mode == "free":
            interval_str = self._get_cfg("sign_settings", "free_interval_days", default="1-3")
            min_days, max_days = _parse_range(interval_str, 1, 3)

            random_days = random.uniform(min_days, max_days)
            random_seconds = random_days * 86400

            next_time = now + timedelta(seconds=random_seconds)
            st.next_update_ts = next_time.timestamp()

            logger.info(
                f"[SoulSign] [{platform_id}] 下次更新: "
                f"{next_time.strftime('%m-%d %H:%M')} (约 {random_days:.1f} 天后)"
            )

        self._save_states()

    # ============================================================
    # 核心：生成签名 + 调用 API
    # ============================================================

    async def _do_update(self, platform_id: str, now: datetime):
        """执行指定平台的签名更新"""
        st = self._states.get(platform_id)
        if not st:
            return

        # 1. 获取角色人格设定
        persona = await self._get_persona(platform_id)

        # 2. 获取最近对话摘要（预留）
        recent_summary = await self._get_recent_summary(platform_id)

        # 3. 构建 prompt
        max_length = self._get_cfg("sign_settings", "max_length", default=50)
        prompt = self._build_prompt(now, persona, recent_summary, max_length)

        # 4. 调用 LLM 生成签名
        new_sign = await self._generate_sign(prompt, platform_id)
        if not new_sign:
            logger.warning(f"[SoulSign] [{platform_id}] LLM 未返回有效签名")
            st.next_update_ts = now.timestamp() + 3600
            self._save_states()
            return

        # 5. 调用 NapCat API 更新签名
        success = await self._set_qq_sign(platform_id, new_sign)

        if success:
            st.last_update_ts = now.timestamp()
            st.current_sign = new_sign
            st.total_updates += 1
            logger.info(f"[SoulSign] [{platform_id}] ✅ 签名已更新: {new_sign}")
        else:
            logger.error(f"[SoulSign] [{platform_id}] ❌ 签名更新失败: {new_sign}")

        # 6. 计算下次更新时间
        self._schedule_next_update(platform_id)

    def _build_prompt(self, now: datetime, persona: str, recent_summary: str, max_length: int) -> str:
        """构建签名生成 prompt"""
        override = self._get_cfg("sign_settings", "prompt_override", default="")
        if override:
            return override.format(
                now=now.strftime("%Y-%m-%d %H:%M %A"),
                persona=persona,
                recent_chat_summary=recent_summary,
                max_length=max_length,
            )

        now_str = now.strftime("%Y年%m月%d日 %H:%M %A")

        prompt = f"""你正在更新自己的 QQ 个性签名。

当前时间：{now_str}

你的人格设定：
{persona if persona else "（无特定设定，做你自己）"}

{f"最近的聊天情况：{recent_summary}" if recent_summary else ""}

请根据你的性格、当前的时间和心境，写一句 QQ 个性签名。

要求：
- 字数不超过 {max_length} 个字
- 完全用你自己的说话方式和语气
- 像真人一样自然，不要刻意文艺或做作
- 可以是此刻的心情、想法、生活感悟，什么都行
- 不同性格的人签名风格完全不同：有人写段子，有人写歌词，有人发牢骚，有人装深沉
- 你想写什么就写什么，做你自己

直接回复签名内容，不要加引号，不要解释。"""

        return prompt

    async def _generate_sign(self, prompt: str, platform_id: str) -> str:
        """调用 LLM 生成签名"""
        try:
            provider = self._get_provider(platform_id)
            if not provider:
                logger.error(f"[SoulSign] [{platform_id}] 无法获取 LLM Provider")
                return ""

            resp = await provider.text_chat(prompt=prompt, contexts=[])
            if not resp or not resp.completion_text:
                return ""

            # 清理回复
            sign = resp.completion_text.strip()
            # 去掉可能的引号包裹
            if (sign.startswith('"') and sign.endswith('"')) or \
               (sign.startswith("'") and sign.endswith("'")) or \
               (sign.startswith("「") and sign.endswith("」")) or \
               (sign.startswith("『") and sign.endswith("』")):
                sign = sign[1:-1].strip()

            # 截断到最大长度
            max_length = self._get_cfg("sign_settings", "max_length", default=50)
            if len(sign) > max_length:
                sign = sign[:max_length]

            return sign

        except Exception as e:
            logger.error(f"[SoulSign] [{platform_id}] LLM 生成签名失败: {e}")
            return ""

    async def _set_qq_sign(self, platform_id: str, sign_text: str) -> bool:
        """调用 NapCat 的 set_qq_profile API 更新签名"""
        try:
            platform = self.context.get_platform_inst(platform_id)
            if not platform:
                logger.error(f"[SoulSign] [{platform_id}] 找不到平台")
                return False

            bot = platform.get_client()
            if not bot:
                logger.error(f"[SoulSign] [{platform_id}] 获取 bot 客户端失败")
                return False

            # 先获取当前昵称，避免覆盖
            try:
                login_info = await bot.call_action(action="get_login_info")
                nickname = login_info.get("nickname", "") if isinstance(login_info, dict) else ""
            except Exception:
                nickname = ""

            # nickname 是 set_qq_profile 的必填参数
            await bot.call_action(
                action="set_qq_profile",
                nickname=nickname,
                personal_note=sign_text,
            )
            return True

        except Exception as e:
            logger.error(f"[SoulSign] [{platform_id}] 调用 set_qq_profile 失败: {e}")
            return False

    # ============================================================
    # 辅助方法
    # ============================================================

    def _get_provider(self, platform_id: str):
        """获取 LLM Provider"""
        provider_id = self._get_cfg("sign_settings", "provider_id", default="")
        if provider_id:
            p = self.context.get_provider_by_id(provider_id)
            if p:
                return p

        umo = f"{platform_id}:FriendMessage:0"
        return self.context.get_using_provider(umo=umo)

    async def _get_persona(self, platform_id: str) -> str:
        """获取角色人格设定"""
        try:
            persona_mgr = getattr(self.context, "persona_manager", None)
            if not persona_mgr:
                return ""
            umo = f"{platform_id}:FriendMessage:0"
            default_persona = await persona_mgr.get_default_persona_v3(umo=umo)
            if default_persona and default_persona.get("prompt"):
                return default_persona["prompt"]
        except Exception as e:
            logger.warning(f"[SoulSign] [{platform_id}] 获取人格失败: {e}")
        return ""

    async def _get_recent_summary(self, platform_id: str) -> str:
        """获取最近对话摘要（预留，当前返回空）"""
        return ""

    # ============================================================
    # 用户命令
    # ============================================================

    @filter.command("签名", alias={"sign", "qm"})
    async def cmd_sign(self, event: AstrMessageEvent):
        """查看/手动更新签名"""
        # CommandFilter 不会修改 event.message_str，需要手动去掉命令名
        raw = event.message_str.strip()
        for prefix in ("签名", "sign", "qm"):
            if raw.startswith(prefix):
                raw = raw[len(prefix):].strip()
                break
        args = raw

        if args == "状态" or args == "status":
            platform_ids = self._get_platform_ids()
            if not platform_ids:
                yield MessageEventResult().message("📝 未配置任何平台 ID")
                return

            tz = self._get_cfg("sign_settings", "timezone", default="Asia/Shanghai")
            mode = self._get_cfg("sign_settings", "mode", default="free")
            lines = ["📝 签名状态"]

            for pid in platform_ids:
                st = self._states.get(pid)
                if not st:
                    lines.append(f"\n【{pid}】未初始化")
                    continue

                current = st.current_sign or "(无)"
                total = st.total_updates

                if st.next_update_ts > 0:
                    next_str = datetime.fromtimestamp(st.next_update_ts).strftime("%m-%d %H:%M")
                elif mode == "fixed":
                    next_str = f"每天 {self._get_cfg('sign_settings', 'fixed_time', default='09:00')}"
                else:
                    next_str = "未设置"

                lines.append(f"\n【{pid}】")
                lines.append(f"  签名: {current}")
                lines.append(f"  下次: {next_str}")
                lines.append(f"  累计: {total} 次")

            yield MessageEventResult().message("\n".join(lines))

        elif args == "更新" or args == "update":
            platform_ids = self._get_platform_ids()
            if not platform_ids:
                yield MessageEventResult().message("❌ 未配置任何平台 ID")
                return

            tz = self._get_cfg("sign_settings", "timezone", default="Asia/Shanghai")
            now = _now_tz(tz)

            yield MessageEventResult().message(f"正在更新 {len(platform_ids)} 个 Bot 的签名...")

            results = []
            for pid in platform_ids:
                await self._do_update(pid, now)
                st = self._states.get(pid)
                if st and st.current_sign:
                    results.append(f"✅ {pid}: {st.current_sign}")
                else:
                    results.append(f"❌ {pid}: 更新失败")

            yield MessageEventResult().message("\n".join(results))

        else:
            yield MessageEventResult().message(
                "📝 签名命令\n"
                "/签名 状态 - 查看所有 Bot 的签名和下次更新时间\n"
                "/签名 更新 - 手动触发所有 Bot 的签名更新"
            )
