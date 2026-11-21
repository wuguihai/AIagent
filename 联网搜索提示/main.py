"""强制联网搜索提示插件
- 检测到需要查证的问题，提醒她去搜
"""

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest


SEARCH_TRIGGERS = [
    "最近", "现在", "今天", "昨天", "新闻", "最新",
    "多少钱", "价格", "股价", "汇率",
    "是谁", "什么时候", "哪一年", "几号",
    "天气", "几度",
    "发生了", "怎么回事", "真的假的",
]


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        print("[webhint] loaded")

    @filter.on_llm_request()
    async def inject_hint(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            text = event.message_str or ""
            if not text.strip():
                return

            matched = [t for t in SEARCH_TRIGGERS if t in text]
            if not matched:
                return

            hint = (
                "\n\n【注意】\n"
                "这个问题可能涉及事实信息，你不确定的话先去搜，不要凭印象编。\n"
                "搜完再回答，答案要基于搜到的内容。\n"
                "如果搜不到，就说查不到 或者 不确定。\n"
            )
            req.system_prompt = (req.system_prompt or "") + hint
            print("[webhint] 触发搜索提示: {}".format(matched[:3]))
        except Exception as e:
            print("[webhint] error: {}".format(e))
