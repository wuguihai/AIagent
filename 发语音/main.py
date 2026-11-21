"""关键词语音触发插件 v3
- 精确匹配指令，避免误触发
- 默认全部关闭
"""

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.core.star.session_llm_manager import SessionServiceManager


# 精确指令（整句以这些开头才算）
VOICE_COMMANDS = [
    "说句话", "说一句", "念给我听", "读给我听", "用嘴说",
    "听听你的声音", "发个语音", "来句语音", "**语音**"
]

# 精确关闭指令
NO_VOICE_COMMANDS = [
    "打字回我", "发文字", "不用语音", "别发语音", "文字回复"
]


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.initialized = set()

    @filter.event_message_type(filter.EventMessageType.ALL, priority=1)
    async def control_voice(self, event: AstrMessageEvent):
        try:
            text = (event.message_str or "").strip()
            session = event.unified_msg_origin

            # 每条消息都先强制关闭，再按条件打开
            await SessionServiceManager.set_tts_status_for_session(session, False)

            if not text:
                return

            # 关闭指令
            for cmd in NO_VOICE_COMMANDS:
                if text.startswith(cmd):
                    print(f"[voice] {session}: OFF (command)")
                    return

            # 开启指令（必须以命令开头）
            for cmd in VOICE_COMMANDS:
                if text.startswith(cmd):
                    await SessionServiceManager.set_tts_status_for_session(session, True)
                    print(f"[voice] {session}: ON (cmd={cmd})")
                    return

        except Exception as e:
            print(f"[voice] error: {e}")
