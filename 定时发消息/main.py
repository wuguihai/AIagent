"""让机器人主动发一条消息
启动时读取 send_msg.txt，发到指定群，然后清空
"""

from pathlib import Path

from astrbot.api import star
from astrbot.api.event import filter


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.plugin_dir = Path(__file__).parent
        self.cmd_file = self.plugin_dir / "send_msg.txt"
        print("[send_msg] loaded")

    @filter.on_astrbot_loaded()
    async def on_loaded(self):
        try:
            if not self.cmd_file.exists():
                return

            content = self.cmd_file.read_text(encoding="utf-8").strip()
            if not content:
                return

            # 格式: 群号|消息内容
            if "|" not in content:
                print("[send_msg] 格式错误，应为: 群号|消息")
                return

            group_id, msg = content.split("|", 1)
            group_id = group_id.strip()
            msg = msg.strip()

            # 清空文件
            self.cmd_file.write_text("", encoding="utf-8")

            # 找平台
            platform = self.context.get_platform(filter.PlatformAdapterType.AIOCQHTTP)
            if not platform:
                print("[send_msg] 找不到 aiocqhttp 平台")
                return

            from astrbot.core.message.components import Plain
            from astrbot.core.platform.message_session import MessageSesion
            from astrbot.core.platform.message_type import MessageType

            session = MessageSesion(
                platform_name=platform.meta().name,
                message_type=MessageType.GROUP_MESSAGE,
                session_id=group_id,
            )

            await self.context.send_message(session, [Plain(text=msg)])
            print(f"[send_msg] ✅ 已发送到群 {group_id}: {msg}")

        except Exception as e:
            print(f"[send_msg] error: {e}")
