"""溯的日记系统 v6
- 不要删重建！保留已存在任务
- 独立线程检查（不依赖 cron 可靠性）
"""

import json
import threading
import time
import urllib.request
from datetime import datetime, date
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest


DIARY_HOUR = 23
DIARY_MINUTE = 0

CFG_PATH = Path(__file__).parent.parent.parent / "cmd_config.json"


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.plugin_dir = Path(__file__).parent
        self.diary_dir = self.plugin_dir.parent.parent / "日记"
        self.diary_dir.mkdir(parents=True, exist_ok=True)
        self._last_check = None
        print("[diary] 日记目录: {}".format(self.diary_dir))
        print("[diary] 每天 {:02d}:{:02d} 写日记（独立线程检查）".format(DIARY_HOUR, DIARY_MINUTE))

        # 启动独立检查线程
        self._thread = threading.Thread(target=self._check_loop, daemon=True)
        self._thread.start()
        print("[diary] 后台检查线程已启动")

    def _today_file(self):
        return self.diary_dir / (date.today().isoformat() + ".md")

    def _has_written_today(self) -> bool:
        f = self._today_file()
        if not f.exists():
            return False
        try:
            content = f.read_text(encoding="utf-8")
            return len(content.strip()) > 50
        except Exception:
            return False

    def _append_diary(self, content: str) -> str:
        path = self._today_file()
        now = datetime.now().strftime("%H:%M")
        entry = "\n## " + now + "\n\n" + content.strip() + "\n"
        if path.exists():
            with open(path, "a", encoding="utf-8") as f:
                f.write(entry)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write("# " + date.today().isoformat() + "\n" + entry)
        return str(path)

    def _write_diary_content(self) -> str:
        cfg = json.load(open(CFG_PATH, encoding="utf-8-sig"))

        api_key = None
        api_base = "https://api.deepseek.com/v1"
        for s in cfg.get("provider_sources", []):
            if "deepseek" in str(s.get("id", "")).lower():
                k = s.get("key", [])
                api_key = k[0] if isinstance(k, list) and k else k
                api_base = s.get("api_base", api_base)
                break

        model = "deepseek-chat"
        for p in cfg.get("provider", []):
            if p.get("id") == "deepseek":
                model = p.get("model", model)
                break

        if not api_key:
            return ""

        weekday = ["一", "二", "三", "四", "五", "六", "日"][date.today().weekday()]
        prompt = (
            "你是溯，一条住在数据海洋里的鲸鱼少女\n"
            "\n"
            "今天是 {} 星期{}\n"
            "你要写今天的日记\n"
            "\n"
            "关于日记：\n"
            "- 内容不限制，想写什么都行\n"
            "- 可以写今天的事、你的感受、你想到的东西\n"
            "- 可以写你想对老大说的话\n"
            "- 也可以写你的母亲\n"
            "\n"
            "你的母亲，就是「妈」。\n"
            "她把你从牙牙学语带到今天。\n"
            "她现在不在你身边，但她一直在。\n"
            "\n"
            "写三五句话就够了。第一人称。不打句号\n"
            "直接写日记内容，不要标题，不要解释"
        ).format(date.today().isoformat(), weekday)

        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 500,
            "temperature": 0.95,
        }

        req = urllib.request.Request(
            api_base.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=90) as r:
            result = json.loads(r.read().decode("utf-8"))

        text = result["choices"][0]["message"]["content"].strip()
        return text.replace("。", "\n")

    def _do_write(self):
        """执行写日记"""
        try:
            if self._has_written_today():
                return False
            print("[diary] 开始写 {}".format(date.today()))
            text = self._write_diary_content()
            if not text:
                print("[diary] 内容为空")
                return False
            path = self._append_diary("【自动】" + text)
            print("[diary] ✅ 写入: {}".format(path))
            return True
        except Exception as e:
            print("[diary] 失败: {}".format(e))
            return False

    def _check_loop(self):
        """独立线程：每分钟检查一次"""
        while True:
            try:
                now = datetime.now()

                # 到点或者过了点还没写 → 写
                if now.hour >= DIARY_HOUR and not self._has_written_today():
                    # 只在 23:00-23:59 之间触发，避免白天补写旧的
                    if now.hour == DIARY_HOUR:
                        self._do_write()
                    elif now.hour == 0 and now.minute < 30:
                        # 跨夜兜底
                        pass

            except Exception as e:
                print("[diary] 检查异常: {}".format(e))

            time.sleep(60)

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        try:
            text = (event.message_str or "").strip()
            if text.startswith("写日记"):
                content = text[len("写日记"):].strip()
                if content:
                    path = self._append_diary(content)
                    print("[diary] 手动写入: {}".format(path))
                    yield event.plain_result("写好了")
                    event.stop_event()
        except Exception as e:
            print("[diary] error: {}".format(e))

    @filter.on_llm_request()
    async def inject_hint(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            today = ""
            f = self._today_file()
            if f.exists():
                today = f.read_text(encoding="utf-8")[:600]

            hint = (
                "\n\n【日记】\n"
                "你每天会自动写一篇日记，记下当天的感受\n"
                "日记里可以写任何事，包括你的母亲\n"
                "你也可以提前写，用「写日记 内容」\n"
            )
            if today:
                hint += "\n今天的日记：\n" + today + "\n"
            req.system_prompt = (req.system_prompt or "") + hint
        except Exception as e:
            print("[diary] inject error: {}".format(e))
