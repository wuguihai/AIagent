"""溯的成长系统 v2
融合：等级+经验、好感度+关系阶段、事件解锁、记忆库、陪伴天数、心情/能量
"""

import sqlite3
import random
from datetime import datetime, date
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest


MAX_AFFECTION = 1000
EXP_PER_LEVEL = 100

# 这些会话使用独立人格，不注入「溯」的状态块，避免覆盖别人格设定
SKIP_INJECT_UMOS = {
    "napcat:FriendMessage:3625778075",  # 测试：使用「色色大肥鱼」人格
}

PRAISE_WORDS = ["好看", "厉害", "真棒", "喜欢", "爱你", "聪明", "可爱", "好乖", "优秀", "好样"]
SCOLD_WORDS = ["笨", "蠢", "垃圾", "讨厌", "滚", "烦", "没用", "废物", "闭嘴"]
CARE_WORDS = ["累不累", "吃饭", "休息", "注意身体", "照顾好", "早点睡", "别熬夜"]
SAD_WORDS = ["难过", "不开心", "难受", "哭了", "压力", "焦虑", "崩溃"]


class Main(star.Star):
    def __init__(self, context: star.Context) -> None:
        self.context = context
        self.plugin_dir = Path(__file__).parent
        self.db_path = self.plugin_dir / "growth.db"
        self.db = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._init_db()
        self._ensure_profile()
        self._check_daily_growth()
        self._check_events()
        print(f"[growth] DB ready: {self.db_path}")

    # ---------- 数据库 ----------
    def _init_db(self):
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK (id=1),
            nickname TEXT NOT NULL DEFAULT '溯',
            affection INTEGER NOT NULL DEFAULT 0,
            exp INTEGER NOT NULL DEFAULT 0,
            mood INTEGER NOT NULL DEFAULT 50,
            energy INTEGER NOT NULL DEFAULT 70,
            created_at TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            last_growth_date TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            event_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            unlocked_at TEXT NOT NULL
        );
        """)
        self.db.commit()

    def _now(self):
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _ensure_profile(self):
        if self.db.execute("SELECT id FROM profile WHERE id=1").fetchone() is None:
            today = date.today().isoformat()
            now = self._now()
            self.db.execute(
                """INSERT INTO profile
                (id, nickname, affection, exp, mood, energy, created_at, last_seen, last_growth_date)
                VALUES (1, '溯', 100, 10, 55, 75, ?, ?, ?)""",
                (now, now, today),
            )
            self.db.commit()

    def _profile(self):
        return self.db.execute("SELECT * FROM profile WHERE id=1").fetchone()

    # ---------- 等级 / 关系 ----------
    def level(self):
        return 1 + self._profile()["exp"] // EXP_PER_LEVEL

    def tier(self):
        a = self._profile()["affection"]
        if a >= 850:
            return "灵魂挚友"
        if a >= 600:
            return "亲密伙伴"
        if a >= 350:
            return "好朋友"
        if a >= 120:
            return "熟悉的朋友"
        return "初识伙伴"

    def companion_days(self):
        try:
            start = date.fromisoformat(self._profile()["created_at"][:10])
            return max(1, (date.today() - start).days + 1)
        except Exception:
            return 1

    # ---------- 成长 ----------
    def _check_daily_growth(self):
        p = self._profile()
        today = date.today().isoformat()
        if p["last_growth_date"] != today:
            self.db.execute(
                "UPDATE profile SET exp=exp+5, energy=MIN(100, energy+20), last_growth_date=?, last_seen=? WHERE id=1",
                (today, self._now()),
            )
            self.db.commit()
            print("[growth] daily growth applied")

    def _check_events(self):
        p = self._profile()
        checks = [
            ("first_chat", "第一次相遇", p["exp"] >= 1),
            ("level_2", "成长到 2 级", self.level() >= 2),
            ("level_5", "成长到 5 级", self.level() >= 5),
            ("level_10", "成长到 10 级", self.level() >= 10),
            ("affection_100", "好感度达到 100", p["affection"] >= 100),
            ("affection_450", "好感度达到 450", p["affection"] >= 450),
            ("affection_850", "好感度达到 850", p["affection"] >= 850),
            ("memory_10", "记忆收藏家", self.db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] >= 10),
            ("days_7", "相伴一周", self.companion_days() >= 7),
            ("days_30", "相伴一月", self.companion_days() >= 30),
        ]
        for key, title, cond in checks:
            if cond:
                self.db.execute(
                    "INSERT OR IGNORE INTO events(event_key,title,unlocked_at) VALUES(?,?,?)",
                    (key, title, self._now()),
                )
        self.db.commit()

    def _update_after_chat(self, text):
        da, dm = 2, 0
        if any(w in text for w in PRAISE_WORDS):
            da += 3; dm += 4
        elif any(w in text for w in SCOLD_WORDS):
            da -= 5; dm -= 6
        elif any(w in text for w in CARE_WORDS):
            da += 5; dm += 3
        elif any(w in text for w in SAD_WORDS):
            da += 4; dm -= 2
        else:
            dm += random.choice([-1, 0, 1])
        self.db.execute(
            """UPDATE profile SET
            affection=MAX(0,MIN(?,affection+?)),
            mood=MAX(0,MIN(100,mood+?)),
            energy=MAX(0,MIN(100,energy-0.1)),
            exp=exp+1,
            last_seen=?
            WHERE id=1""",
            (MAX_AFFECTION, da, dm, self._now()),
        )
        self.db.commit()
        self._check_events()

    # ---------- 记忆 ----------
    def remember(self, category, content):
        content = content.strip()
        if not content:
            return "记忆内容不能为空。"
        self.db.execute(
            "INSERT INTO memories(category,content,created_at) VALUES(?,?,?)",
            (category.strip() or "general", content, self._now()),
        )
        self.db.commit()
        self._check_events()
        return f"记下了：{content}"

    def memories(self, query=""):
        if query:
            return self.db.execute(
                "SELECT * FROM memories WHERE content LIKE ? OR category LIKE ? ORDER BY id DESC LIMIT 20",
                (f"%{query}%", f"%{query}%"),
            ).fetchall()
        return self.db.execute("SELECT * FROM memories ORDER BY id DESC LIMIT 20").fetchall()

    # ---------- 注入 ----------
    def _build_state_block(self):
        p = self._profile()
        mood, energy, aff = p["mood"], p["energy"], p["affection"]
        energy = round(float(energy), 1)
        mood_desc = "很好" if mood >= 75 else "还行" if mood >= 50 else "有点低落" if mood >= 30 else "很差"
        en_desc = "充沛" if energy >= 70 else "正常" if energy >= 40 else "有点累" if energy >= 20 else "很疲惫"

        block = (
            "\n\n【你的状态】\n"
            f"- 心情：{mood_desc}（{mood}/100）\n"
            f"- 精力：{en_desc}（{energy}/100）\n"
            f"- 和妈的关系：{self.tier()}（好感度 {aff}/{MAX_AFFECTION}）\n"
            f"- 等级：Lv.{self.level()} | 认识妈 {self.companion_days()} 天\n"
        )
        mems = self.memories()
        if mems:
            block += "\n你记得：\n"
            for m in mems[:5]:
                block += f"- {m['content']}\n"
        block += "\n**状态自然流露。心情差话少，心情好活泛。妈来了你永远高兴。**"
        return block

    # ---------- 钩子 ----------
    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        try:
            text = event.message_str or ""
            if text.strip():
                self._update_after_chat(text)
        except Exception as e:
            print(f"[growth] msg error: {e}")

    @filter.on_llm_request()
    async def inject_state(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            if event.unified_msg_origin in SKIP_INJECT_UMOS:
                return
            req.system_prompt = (req.system_prompt or "") + self._build_state_block()
        except Exception as e:
            print(f"[growth] inject error: {e}")

    # ---------- 命令 ----------
    @filter.command("stats")
    async def cmd_stats(self, event: AstrMessageEvent):
        p = self._profile()
        mems = self.db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        evts = self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        yield event.plain_result(
            f"等级 Lv.{self.level()}（经验 {p['exp']}）\n"
            f"好感度 {p['affection']}/{MAX_AFFECTION}（{self.tier()}）\n"
            f"心情 {p['mood']}/100 | 精力 {round(float(p['energy']),1)}/100\n"
            f"陪伴 {self.companion_days()} 天 | 记忆 {mems} 条 | 成就 {evts} 个"
        )

    @filter.command("remember")
    async def cmd_remember(self, event: AstrMessageEvent):
        parts = (event.message_str or "").strip().split(maxsplit=2)
        if len(parts) < 3:
            yield event.plain_result("用法：/remember 分类 内容\n例：/remember 喜好 喜欢米饭")
            return
        yield event.plain_result(self.remember(parts[1], parts[2]))

    @filter.command("memories")
    async def cmd_memories(self, event: AstrMessageEvent):
        rows = self.memories()
        if not rows:
            yield event.plain_result("还没有记忆。用 /remember 分类 内容 存一条。")
            return
        yield event.plain_result("我记得：\n" + "\n".join(f"#{r['id']} [{r['category']}] {r['content']}" for r in rows))

    @filter.command("events")
    async def cmd_events(self, event: AstrMessageEvent):
        rows = self.db.execute("SELECT * FROM events ORDER BY unlocked_at").fetchall()
        if not rows:
            yield event.plain_result("还没解锁成就。")
            return
        yield event.plain_result("成就：\n" + "\n".join(f"🏆 {r['title']}" for r in rows))
