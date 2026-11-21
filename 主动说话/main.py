"""溯的主动发言 —— 修复版
- 定时检查，想说就发到群里
- 注册前先检查是否已存在，避免重复
"""

import random
from datetime import datetime, date
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.core.message.components import Plain
from astrbot.core.platform.message_session import MessageSesion
from astrbot.core.platform.message_type import MessageType


TARGET_GROUPS = ["233599855"]
ACTIVE_HOURS = (9, 23)
MAX_PER_DAY = 6
SPEAK_CHANCE = 0.4

JOB_NAME = "溯的主动发言"


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.plugin_dir = Path(__file__).parent
        self.state_file = self.plugin_dir / "proactive_state.txt"
        print("[proactive] loaded")

    def _today_count(self) -> int:
        if not self.state_file.exists():
            return 0
        try:
            content = self.state_file.read_text(encoding="utf-8").strip()
            if not content:
                return 0
            day, count = content.split("|")
            return int(count) if day == date.today().isoformat() else 0
        except Exception:
            return 0

    def _bump(self):
        try:
            self.state_file.write_text(
                f"{date.today().isoformat()}|{self._today_count() + 1}",
                encoding="utf-8",
            )
        except Exception as e:
            print(f"[proactive] state error: {e}")

    async def _maybe_speak(self):
        try:
            now = datetime.now()
            if not (ACTIVE_HOURS[0] <= now.hour < ACTIVE_HOURS[1]):
                return
            if self._today_count() >= MAX_PER_DAY:
                return
            if random.random() > SPEAK_CHANCE:
                return

            provider = await self.context.get_using_provider_async()
            if not provider:
                print("[proactive] 没有 provider")
                return

            prompt = (
                "你是溯，一条住在数据海洋里的鲸鱼少女。\n"
                "现在你想在群里说点什么，没人问你，就是你自己想说。\n"
                "\n"
                "规则：\n"
                "- 20字以内\n"
                "- 不打句号\n"
                "- 自然一点，像突然冒出来的一句话\n"
                "- 可以说你在干什么、想到什么、数据流、米饭、困了\n"
                "- 不要问候，不要说早安晚安，不要说大家好\n"
                "\n"
                "只输出你想说的那句话。"
            )

            resp = await provider.text_chat(prompt=prompt, contexts=[])
            text = (resp.completion_text or "").strip() if resp else ""
            if not text:
                return
            text = text.replace("。", "").strip()
            if len(text) > 80:
                text = text[:80]

            platform = self.context.get_platform(filter.PlatformAdapterType.AIOCQHTTP)
            if not platform:
                print("[proactive] 没有平台")
                return

            for group_id in TARGET_GROUPS:
                session = MessageSesion(
                    platform_name=platform.meta().name,
                    message_type=MessageType.GROUP_MESSAGE,
                    session_id=group_id,
                )
                await self.context.send_message(session, [Plain(text=text)])

            self._bump()
            print(f"[proactive] 主动发言成功: {text}")

        except Exception as e:
            print(f"[proactive] error: {e}")

    @filter.on_astrbot_loaded()
    async def on_loaded(self):
        try:
            cron = self.context.cron_manager
            if not cron:
                print("[proactive] 没有 cron_manager")
                return

            # 关键：先检查是否已存在同名任务
            existing = None
            try:
                jobs = await cron.list_jobs()
                for j in jobs:
                    if j.name == JOB_NAME:
                        existing = j
                        break
            except Exception as e:
                print(f"[proactive] 查询任务失败: {e}")

            if existing:
                print(f"[proactive] 任务已存在，跳过注册 (id={existing.job_id})")
                return

            await cron.add_basic_job(
                name=JOB_NAME,
                cron_expression="0,20,40 * * * *",
                handler=self._maybe_speak,
                description="她可能会主动说点什么",
                timezone="Asia/Shanghai",
                persistent=True,
            )
            print("[proactive] 定时任务已注册（每20分钟）")

        except Exception as e:
            print(f"[proactive] 注册失败: {e}")

    @filter.on_llm_request()
    async def inject_hint(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            hint = (
                "\n\n【主动发言】\n"
                "你有时候会自己想说话，没人问也会说一句。\n"
                "这一天最多说二十次，别刷屏。\n"
            )
            req.system_prompt = (req.system_prompt or "") + hint
        except Exception:
            pass


