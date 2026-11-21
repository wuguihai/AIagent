"""转发消息读取插件 v3
- 从 raw_message 提取转发内容
- 用模块级字典缓存（按会话），确保 on_llm_request 能读到
"""

import json
import time
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest


# 会话 -> (内容, 时间戳)
_FORWARD_CACHE: dict = {}
CACHE_TTL = 120  # 2分钟内有效


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        print("[forward] loaded v3")

    def _extract_messages(self, content_list, depth=0, max_depth=2) -> list:
        lines = []
        if not isinstance(content_list, list):
            return lines

        for item in content_list:
            if not isinstance(item, dict):
                continue

            sender = item.get("sender", {}) or {}
            name = sender.get("card") or sender.get("nickname") or "某人"

            msg = item.get("message", [])
            if not isinstance(msg, list):
                continue

            for seg in msg:
                if not isinstance(seg, dict):
                    continue
                seg_type = seg.get("type")
                data = seg.get("data", {}) or {}

                if seg_type == "text":
                    t = (data.get("text") or "").strip()
                    if t:
                        lines.append(f"{name}: {t}")
                elif seg_type == "image":
                    lines.append(f"{name}: [图片]")
                elif seg_type == "forward":
                    if depth < max_depth:
                        sub = self._extract_messages(data.get("content", []), depth + 1, max_depth)
                        if sub:
                            lines.append(f"{name} 转发的聊天：")
                            lines.extend(["  " + s for s in sub])
                elif seg_type in ("face", "mface"):
                    lines.append(f"{name}: [表情]")
                elif seg_type == "record":
                    lines.append(f"{name}: [语音]")

        return lines

    @filter.event_message_type(filter.EventMessageType.ALL, priority=50)
    async def handle_forward(self, event: AstrMessageEvent):
        try:
            raw = event.message_obj.raw_message
            if not isinstance(raw, dict):
                return

            msg_list = raw.get("message", [])
            if not isinstance(msg_list, list):
                return

            session = event.unified_msg_origin

            for seg in msg_list:
                if not isinstance(seg, dict):
                    continue
                if seg.get("type") != "forward":
                    continue

                content = (seg.get("data") or {}).get("content", [])
                lines = self._extract_messages(content)

                if lines:
                    text = "\n".join(lines)
                    _FORWARD_CACHE[session] = (text, time.time())
                    print(f"[forward] 缓存 {len(lines)} 条消息 ({len(text)} 字符) for {session}")
                    print(f"[forward] 预览: {text[:300]}")
                else:
                    print("[forward] 转发内容为空")

        except Exception as e:
            print(f"[forward] error: {e}")

    @filter.on_llm_request()
    async def inject_forward(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            session = event.unified_msg_origin
            cached = _FORWARD_CACHE.get(session)
            if not cached:
                return

            text, ts = cached
            if time.time() - ts > CACHE_TTL:
                _FORWARD_CACHE.pop(session, None)
                return

            block = (
                "\n\n【他刚转发给你的聊天记录】\n"
                f"{text}\n"
                "\n（这是真实的聊天内容，你可以回应）\n"
            )
            req.system_prompt = (req.system_prompt or "") + block
            print(f"[forward] ✅ 注入 {len(text)} 字符到 prompt")

            # 用完就清，避免重复注入
            _FORWARD_CACHE.pop(session, None)

        except Exception as e:
            print(f"[forward] inject error: {e}")
