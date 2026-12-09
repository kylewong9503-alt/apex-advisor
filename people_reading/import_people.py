"""把一份人物清单导入加密库（建人物，可选带职务与“直属上级”关系）。

    python -m people_reading.import_people --db my.db people_reading/seed/stakeholders.json

清单每项：{"name": 名字, "aliases": [别名], "title": 职务（可选）, "relation": "line_manager"（可选，表示他是你的直属上级）}。
三层互不推导（R8）：title 只写“职务”；relation 只写“和我的关系”；两者互不影响，也不会替你填议题角色。
职务的部门与职级你没说，就记为“（未注明）”与 0，不编造。重复运行不会重复建（按名字、职务、关系去重）。
口令用 getpass 输入（或环境变量 KAGAMI_PASSPHRASE）；同一个库同一时间只能有一个写者，先关掉网页服务再运行。
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from .agent_api import acquire_db_lock
from .intake import Intake
from .llm import ScriptedModel
from .privacy import AppLock
from .world import SELF, Person

UNIT_ID, UNIT_NAME = "U-unspecified", "（未注明）"


def import_people(store, world, items: list) -> dict:
    it = Intake(store, world, ScriptedModel([]))
    it.adopt_world()
    made, pos_n, rel_n = [], 0, 0
    for x in items:
        name = (x.get("name") or "").strip()[:40]
        if not name:
            raise ValueError("每项都需要 name")
        p = next((p for p in world.persons.values() if p.display_name == name and not p.merged_into_id and not p.is_self), None)
        if p is None:
            pid = world._nid("P", world.persons)
            while pid in world.persons:
                pid += "x"
            p = Person(pid, name, code=name)
            it.register_person(p, aliases=tuple({name, *x.get("aliases", [])}))
            made.append(name)
        title = (x.get("title") or "").strip()
        if title and not any(po.person_id == p.id and po.title == title and po.valid_to is None for po in world.positions.values()):
            if UNIT_ID not in world.units:
                world.add_unit(UNIT_ID, UNIT_NAME)
            world.add_position(p.id, title, UNIT_ID, 0, source="user_stated")
            pos_n += 1
        if x.get("relation") == "line_manager" and not any(
                e.from_person_id == SELF and e.to_person_id == p.id and e.type == "direct_report" for e in world.edges.values()):
            world.add_edge(SELF, p.id, "structural", "direct_report", proposed_by="user")
            rel_n += 1
    store.sync_world(world)
    return {"created": made, "positions": pos_n, "relations": rel_n}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("file")
    a = ap.parse_args(argv)
    if not os.path.exists(a.db):
        raise SystemExit("库不存在。先运行：python -m people_reading.server --db %s --init" % a.db)
    items = json.load(open(a.file, encoding="utf-8"))
    try:
        _wl = acquire_db_lock(a.db)
    except RuntimeError as e:
        raise SystemExit(str(e))
    pw = os.environ.get("KAGAMI_PASSPHRASE") or getpass.getpass("口令：")
    lock = AppLock(a.db, idle_seconds=10 ** 9)
    lock.unlock(pw)
    w, _ = lock.store.load_world()
    print(import_people(lock.store, w, items))


if __name__ == "__main__":
    main(sys.argv[1:])
