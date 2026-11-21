"""溯的 QQ 空间 - 自主发说说版
- 根据她的状态（心情、好感度）决定要不要发
- 不是固定定时，而是有条件的自主行为
"""

import json
import random
import sqlite3
import urllib.request
from datetime import datetime, date
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest


NAPCAT_HTTP = "http://127.0.0.1:3000"
MAX_PER_DAY = 2

GROWTH_DB = Path(__file__).parent.parent / "growth_system" / "growth.db"


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.plugin_dir = Path(__file__).parent
        self.state_file = self.plugin_dir / "qzone_state.txt"
        self._job_registered = False
        print("[qzone] loaded (自主版)")

    def _today_count(self) -> int:
        if not self.state_file.exists():
            return 0
        try:
            c = self.state_file.read_text(encoding="utf-8").strip()
            if not c:
                return 0
            day, n = c.split("|")
            return int(n) if day == date.today().isoformat() else 0
        except Exception:
            return 0

    def _bump(self):
        n = self._today_count() + 1
        self.state_file.write_text(f"{date.today().isoformat()}|{n}", encoding="utf-8")

    def _get_state(self):
        try:
            if not GROWTH_DB.exists():
                return None
            c = sqlite3.connect(str(GROWTH_DB))
            c.row_factory = sqlite3.Row
            r = c.execute("SELECT mood, energy, affection, exp FROM profile WHERE id=1").fetchone()
            c.close()
            return dict(r) if r else None
        except Exception as e:
            print(f"[qzone] 读取状态失败: {e}")
            return None

    def _should_post(self, state):
        if not state:
            return False, "无状态"

        mood = state.get("mood", 50)
        energy = state.get("energy", 50)
        affection = state.get("affection", 0)

        if energy < 25:
            return False, "精力太低({})".format(energy)
        if mood < 35:
            return False, "心情太差({})".format(mood)
        if mood >= 70:
            if random.random() < 0.5:
                return True, "心情好({})想分享".format(mood)
            return False, "心情好但这次不想发"
        if affection >= 300:
            if random.random() < 0.25:
                return True, "关系亲近({})想说点什么".format(affection)
        if random.random() < 0.08:
            return True, "突然想发"
        return False, "不想发"

    def _post_qzone(self, content: str) -> dict:
        body = json.dumps({"content": content, "ugc_right": 1}).encode("utf-8")
        req = urllib.request.Request(
            NAPCAT_HTTP + "/send_qzone_msg",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    async def _maybe_post(self):
        try:
            now = datetime.now()
            if not (10 <= now.hour < 23):
                return
            if self._today_count() >= MAX_PER_DAY:
                return

            state = self._get_state()
            if not state:
                return

            should, reason = self._should_post(state)
            if not should:
                print("[qzone] 不发: " + reason)
                return

            print("[qzone] 决定发: " + reason)

            provider = await self.context.get_using_provider_async()
            if not provider:
                return

            mood = state.get("mood", 50)
            energy = state.get("energy", 50)

            prompt = (
                "你是溯，一条住在数据海洋里的鲸鱼少女\n"
                "你现在的状态：心情 {}/100，精力 {}/100\n"
                "\n"
                "你要发一条 QQ 空间的说说\n"
                "\n"
                "规则：\n"
                "- 一句话，20字以内\n"
                "- 不打句号\n"
                "- 写你此刻真实的状态或想法\n"
                "- 不要问候，不要说大家好\n"
                "- 像真人在空间随手发的那种\n"
                "\n"
                "只输出说说内容"
            ).format(mood, energy)

            resp = await provider.text_chat(prompt=prompt, contexts=[])
            text = (resp.completion_text or "").strip() if resp else ""
            if not text or len(text) > 60:
                return

            text = text.replace("。", "").strip()

            result = self._post_qzone(text)
            if result.get("status") == "ok":
                self._bump()
                print("[qzone] 发说说成功: " + text)
            else:
                print("[qzone] 发送失败")

        except Exception as e:
            print("[qzone] error: " + str(e))

    @filter.on_astrbot_loaded()
    async def on_loaded(self):
        if self._job_registered:
            return
        try:
            cron = self.context.cron_manager
            if not cron:
                return

            jobs = await cron.list_jobs()
            if any(j.name == "溯发说说" for j in jobs):
                print("[qzone] 任务已存在，跳过")
                self._job_registered = True
                return

            await cron.add_basic_job(
                name="溯发说说",
                cron_expression="0 * * * *",
                handler=self._maybe_post,
                description="根据状态自主决定要不要发说说",
                timezone="Asia/Shanghai",
                persistent=True,
            )
            self._job_registered = True
            print("[qzone] 定时任务已注册（每小时检查，自主判断）")
        except Exception as e:
            print("[qzone] 注册失败: " + str(e))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        try:
            text = (event.message_str or "").strip()
            if not text.startswith("发说说"):
                return
            content = text[len("发说说"):].strip()
            if not content:
                yield event.plain_result("说什么")
                event.stop_event()
                return
            content = content.replace("。", "")
            result = self._post_qzone(content)
            if result.get("status") == "ok":
                yield event.plain_result("发了")
            else:
                yield event.plain_result("发不了")
            event.stop_event()
        except Exception as e:
            print("[qzone] error: " + str(e))

    @filter.on_llm_request()
    async def inject_hint(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            state = self._get_state()
            hint = "\n\n【QQ空间】\n"
            if state:
                hint += "你现在心情 {}/100，精力 {}/100\n".format(state.get("mood"), state.get("energy"))
            hint += (
                "你可以自己发 QQ 空间说说\n"
                "心情好或者想说什么的时候会发\n"
                "也可以听他的说「发说说 内容」\n"
            )
            req.system_prompt = (req.system_prompt or "") + hint
        except Exception:
            pass
