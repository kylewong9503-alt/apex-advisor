"""给 AI 客户端（MCP）用的操作层：不经网页，直接把你对 AI 说的话记进同一个加密库。

分工：AI 客户端负责“听懂”——把你的话拆成几条观察（谁、说了什么、原话里的哪一段）；程序负责“把关”——
原话片段必须能在你的原话里逐字找到（偏移由程序算，不信模型）、观察内容取自原话、草稿要确认才写入（R3）。
这里不再调用任何模型：解析由客户端 AI 做，所以真实姓名会进入你接入的那个 AI（这是你明确选择的）。
"""
from __future__ import annotations

import json
import os
from typing import Optional

from .intake import Intake
from .llm import ScriptedModel
from .privacy import AppLock
from .world import SELF, Person

KINDS = ("behavior", "quote", "hearsay")


def acquire_db_lock(path: str):
    """单写者：同一个库同一时间只允许一个进程写（MCP 服务、网页版都先拿这把锁）。内存里各有一份世界，两个写者会互相覆盖。
    返回要一直持有的文件对象；拿不到就报错。进程退出锁自动释放。"""
    import fcntl
    f = open(path + ".writer", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise RuntimeError("这个库已经被另一个进程占用（网页版或另一个 MCP 客户端）。同一时间只能有一个在写。")
    os.chmod(path + ".writer", 0o600)
    return f


class Kagami:
    CID = "mcp"

    def __init__(self, path: str, passphrase: str) -> None:
        self._wl = acquire_db_lock(path)
        self.lock = AppLock(path, idle_seconds=10 ** 9)  # 本地进程，由客户端的生命周期决定何时结束
        self.lock.unlock(passphrase)
        self.store = self.lock.store
        self.w, _ = self.store.load_world()
        self.intake = Intake(self.store, self.w, ScriptedModel([]))
        self.intake.adopt_world()
        if self.CID not in [c for c, _, _ in self.store.conversations()]:
            self.store.new_conversation(self.CID, "AI 客户端")

    def close(self) -> None:
        self._wl.close()  # 释放单写者锁

    # —— 查询 ——
    def _people(self) -> list:
        return [p for p in self.w.persons.values() if not p.is_self and not p.is_placeholder and not p.merged_into_id]

    def _find(self, name: str) -> Person:
        name = name.strip()
        hit = [p for p in self._people() if name in (p.display_name, p.id, p.shown_code)]
        if len(hit) != 1:
            raise ValueError(f"找不到唯一的人物“{name}”" if not hit else f"有 {len(hit)} 位叫“{name}”的人，请用编号")
        return hit[0]

    def people(self) -> list:
        n: dict = {}
        for o in self.w.observations.values():
            n[o.subject_person_id] = n.get(o.subject_person_id, 0) + 1
        return [{"id": p.id, "name": p.display_name, "observations": n.get(p.id, 0)} for p in self._people()]

    def add_person(self, name: str) -> dict:
        name = name.strip()[:40]
        if not name:
            raise ValueError("名字不能为空")
        for p in self._people():
            if p.display_name == name:
                return {"id": p.id, "name": p.display_name, "created": False}
        pid = self.w._nid("P", self.w.persons)
        while pid in self.w.persons:
            pid += "x"
        self.intake.register_person(Person(pid, name, code=name), aliases=(name,))
        self.store.sync_world(self.w)
        return {"id": pid, "name": name, "created": True}

    def profile(self, name: str) -> dict:
        from .profile import build_profile
        p = self._find(name)
        pf = build_profile(self.w, p.id, self.store)
        return json.loads(json.dumps(pf, ensure_ascii=False, default=str))

    def search(self, query: str, person: str = "") -> list:
        pid = self._find(person).id if person else None
        out = []
        for o in self.w.observations.values():
            if query in o.content and (pid is None or pid in (o.subject_person_id, o.reporter_id)):
                s = self.w.persons.get(o.subject_person_id)
                out.append({"id": o.id, "subject": s.display_name if s else o.subject_person_id, "kind": o.kind,
                            "content": o.content, "interaction": o.interaction_id,
                            "scenes": self.w.interactions.get(o.interaction_id, {}).get("scenes", [])})
        return out[:50]

    # —— 记录：先成草稿，确认才写入 ——
    def record(self, text: str, observations: list, about: str = "", scenes: Optional[list] = None, hours_since_event: float = 0) -> dict:
        """text：用户的原话（逐字）。observations：每条 {subject, source_quote, kind?, reporter?, content?, is_interpretation?}。"""
        text = text.strip()
        if not text:
            raise ValueError("原话不能为空")
        drafts = []
        for x in observations:
            kind = x.get("kind") or "behavior"
            if kind not in KINDS:
                raise ValueError(f"kind 只能是 {KINDS}")
            q = x.get("source_quote") or ""
            subj = (x.get("subject") or about or "").strip()  # about 只在没写 subject 时当默认；明确写了别人就是别人，不改成 about
            if not subj:
                raise ValueError("每条观察都要有 subject（或给 about）")
            drafts.append({"kind": kind, "reporter": x.get("reporter") or "我", "subject": subj,
                           "content": x.get("content") or q, "is_interpretation": bool(x.get("is_interpretation", False)),
                           "source_quote": q, "behavior_key": None, "occurred": None})
        ext = {"intent": "record", "reply": None, "clarifying_question": None, "interaction": None, "drafts": drafts}
        self.intake.model = ScriptedModel([ext])
        from . import scenes as SC
        sc = tuple(SC.add_custom(self.store, s) if s not in SC.all_scenes(self.store) else s for s in (scenes or []))
        if about:
            self._find(about)  # 校验：about 必须是已有的人
        r = self.intake.handle(self.CID, text, hours_since_event=max(0.0, float(hours_since_event)), scenes=sc)
        self.store.sync_world(self.w)
        if r.fallback:
            raise ValueError("没能解析：" + (self.intake.last_error or "输出格式不对"))
        got = [d for d in self.pending() if d["id"] in r.draft_ids]
        return {"drafts": got, "dropped": len(drafts) - len(got),
                "note": "原话片段在原话里找不到的会被丢掉；以上草稿需要用户确认后才会写入。"}

    def pending(self) -> list:
        """确认前给用户看的预览：`will_store` 是确认后真正落库的原话片段（程序按偏移从原话里取）；
        `summary` 是 AI 的概括，只作参考，不会被当成证据；`subject` 是程序解析出的人物。"""
        out = []
        w = self.w
        for d in self.store.drafts(status="pending", conversation_id=self.CID):
            p = d["proposed"]
            will = " … ".join(self.store.quote(sp) for sp in d["source_spans"]) if d.get("source_spans") else ""
            sid = p.get("subject_id")
            out.append({"id": d["id"], "kind": p.get("kind") or p.get("target_table"),
                        "will_store": will or p.get("content"), "summary": p.get("content") if will and p.get("content") != will else "",
                        "subject": w.persons[sid].display_name if sid in w.persons else (p.get("subject_name") or ""),
                        "subject_resolved": bool(sid in w.persons), "scenes": p.get("scenes", []),
                        "source_mode": p.get("source_mode", "")})
        return out

    def confirm(self, ids: list) -> dict:
        ok = {d["id"] for d in self.store.drafts(status="pending", conversation_id=self.CID)}
        bad = [i for i in ids if i not in ok]
        if bad:
            raise ValueError(f"这些草稿不在待确认里：{bad}")
        done = [self.intake.confirm(i) for i in ids]
        self.store.sync_world(self.w)
        return {"confirmed": done}

    def reject(self, ids: list) -> dict:
        ok = {d["id"] for d in self.store.drafts(status="pending", conversation_id=self.CID)}
        bad = [i for i in ids if i not in ok]
        if bad:
            raise ValueError(f"这些草稿不在待确认里：{bad}")
        for i in ids:
            self.intake.reject(i)
        self.store.sync_world(self.w)
        return {"rejected": ids}
