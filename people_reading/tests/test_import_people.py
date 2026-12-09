import json
import pathlib

from people_reading.import_people import import_people
from people_reading.profile import build_profile
from people_reading.store import Store
from people_reading.world import SELF

SEED = pathlib.Path(__file__).parent.parent / "seed" / "stakeholders.json"


def test_seed_imports_three_people_with_layers_kept_apart_and_is_idempotent(tmp_path):
    p = str(tmp_path / "i.db")
    st = Store(p, "correct horse battery")
    w, _ = st.load_world()
    items = json.loads(SEED.read_text(encoding="utf-8"))
    r = import_people(st, w, items)
    assert r == {"created": ["JZ", "SY", "G"], "positions": 2, "relations": 1}
    assert import_people(st, w, items) == {"created": [], "positions": 0, "relations": 0}  # 重复运行不重复建
    st.close()
    w2, _ = Store(p, "correct horse battery").load_world()  # 重开后仍在
    by = {x.display_name: x for x in w2.persons.values() if not x.is_self}
    assert set(by) == {"JZ", "SY", "G"}
    pf = {n: build_profile(w2, x.id) for n, x in by.items()}
    assert [(q["title"], q["unit"], q["grade"]) for q in pf["SY"]["positions"]] == [("CFO", "（未注明）", 0)]
    assert [q["title"] for q in pf["G"]["positions"]] == ["CEO"]
    assert [e["type"] for e in pf["JZ"]["relation"]["structural"]] == ["直属汇报"] and not pf["JZ"]["positions"]  # 关系不推出职务
    assert not pf["SY"]["relation"]["structural"] and not pf["G"]["relation"]["structural"]  # 职务不推出关系
    assert not w2.observations and not w2.matters  # 没有编造观察或议题角色
