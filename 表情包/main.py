"""溯的表情包系统 v3
- 只保留发表情功能
- 存储功能已关闭
"""

import random
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image


SEND_TRIGGERS = ["发表情", "来个表情", "发个表情", "表情包", "发张表情"]

CATEGORY_KEYWORDS = {
    "开心": ["开心", "高兴", "乐", "笑", "嘿嘿", "耶", "好耶", "爽"],
    "生气": ["生气", "气死", "烦", "讨厌", "滚", "怒"],
    "难过": ["难过", "哭", "委屈", "伤心", "emo", "失望"],
    "撒娇": ["撒娇", "可爱", "萌", "抱抱", "亲亲", "蹭"],
}


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.plugin_dir = Path(__file__).parent
        self.sticker_dir = self.plugin_dir.parent.parent / "表情包"
        self.sticker_dir.mkdir(parents=True, exist_ok=True)

        total = 0
        for sub in self.sticker_dir.iterdir():
            if sub.is_dir():
                n = len([f for f in sub.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif")])
                total += n
                if n:
                    print("[sticker] {}: {} 张".format(sub.name, n))
        print("[sticker] 表情包目录: {} (共 {} 张)".format(self.sticker_dir, total))
        print("[sticker] 存储功能已关闭")

    def _all_stickers(self):
        imgs = []
        for sub in self.sticker_dir.iterdir():
            if sub.is_dir():
                for f in sub.iterdir():
                    if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
                        imgs.append(f)
        return imgs

    def _guess_category(self, text):
        if not text:
            return None
        for cat, words in CATEGORY_KEYWORDS.items():
            for w in words:
                if w in text:
                    return cat
        return None

    def _pick(self, category=None):
        if category:
            sub = self.sticker_dir / category
            if sub.exists():
                imgs = [f for f in sub.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif")]
                if imgs:
                    return random.choice(imgs)

        imgs = self._all_stickers()
        return random.choice(imgs) if imgs else None

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        try:
            text = (event.message_str or "").strip()
            if not any(t in text for t in SEND_TRIGGERS):
                return

            category = self._guess_category(text)
            img = self._pick(category) or self._pick()
            if not img:
                yield event.plain_result("没表情")
                event.stop_event()
                return

            yield event.chain_result([Image.fromFileSystem(str(img))])
            event.stop_event()
            print("[sticker] 发送: {}".format(img.name))

        except Exception as e:
            print("[sticker] error: {}".format(e))

    @filter.on_llm_request()
    async def inject_hint(self, event: AstrMessageEvent, req):
        try:
            counts = {}
            for sub in self.sticker_dir.iterdir():
                if sub.is_dir():
                    n = len([f for f in sub.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif")])
                    if n:
                        counts[sub.name] = n

            total = sum(counts.values())
            if total == 0:
                hint = "\n\n【表情包】\n你还没有表情包\n"
            else:
                detail = "、".join("{}:{}张".format(k, v) for k, v in counts.items())
                hint = (
                    "\n\n【表情包】\n"
                    "你有 {} 张表情（{}）\n".format(total, detail)
                    + "想发表情就说「发表情」\n"
                    + "合适的时机才发，不要每句都发\n"
                )
            req.system_prompt = (req.system_prompt or "") + hint
        except Exception as e:
            print("[sticker] inject error: {}".format(e))
