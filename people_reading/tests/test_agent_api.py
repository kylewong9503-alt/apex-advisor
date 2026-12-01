"""AI 客户端（MCP）入口：解析由客户端做，程序负责把关——原话片段必须逐字在原话里、草稿要确认才写入。"""
import pytest

from people_reading.agent_api import Kagami
from people_reading.store import Store

PW = "correct horse battery"
TEXT = "今天评审会上 老王 连问了三次预算，小李 一直没说话"


@pytest.fixture
def k(tmp_path):
    p = str(tmp_path / "k.db")
    Store(p, PW).close()
    return Kagami(p, PW), p


def test_record_makes_drafts_only_and_confirm_writes_verbatim_quote(k):
    k, _ = k
    assert k.add_person("老王")["created"] and not k.add_person("老王")["created"]
    r = k.record(TEXT, [{"subject": "老王", "source_quote": "老王 连问了三次预算"}], scenes=["评审"])
    assert len(r["drafts"]) == 1 and not k.w.observations  # 只是草稿，没写入
    k.confirm([r["drafts"][0]["id"]])
    o = next(iter(k.w.observations.values()))
    assert o.content == "老王 连问了三次预算" and o.content in TEXT  # 内容取自原话
    assert k.w.interactions[o.interaction_id]["scenes"] == ["评审"]
    assert k.search("预算", "老王")[0]["content"] == "老王 连问了三次预算"
    assert k.people()[0]["observations"] == 1


def test_quote_not_in_the_original_words_is_dropped(k):
    k, _ = k
    k.add_person("老王")
    r = k.record(TEXT, [{"subject": "老王", "source_quote": "老王 当场拍了桌子"}])  # 原话里没有：不信 AI 的转述
    assert r["drafts"] == [] and r["dropped"] == 1 and k.pending() == []


def test_confirm_rejects_unknown_ids_and_reject_discards(k):
    k, _ = k
    k.add_person("老王")
    d = k.record(TEXT, [{"subject": "老王", "source_quote": "老王 连问了三次预算"}])["drafts"][0]["id"]
    with pytest.raises(ValueError):
        k.confirm(["D999"])
    k.reject([d])
    assert k.pending() == [] and not k.w.observations
    with pytest.raises(ValueError):
        k.confirm([d])  # 已处理的不能再确认


def test_state_survives_reopen_and_profile_shows_timeline(k):
    k, p = k
    k.add_person("老王")
    d = k.record(TEXT, [{"subject": "老王", "source_quote": "老王 连问了三次预算"}])["drafts"][0]["id"]
    k.confirm([d])
    k2 = Kagami(p, PW)
    assert k2.people()[0]["name"] == "老王" and k2.search("预算")
    assert "连问了三次预算" in str(k2.profile("老王")["timeline"])


def test_wrong_kind_and_unknown_person(k):
    k, _ = k
    with pytest.raises(ValueError):
        k.record(TEXT, [{"subject": "老王", "source_quote": "老王", "kind": "guess"}])
    with pytest.raises(ValueError):
        k.profile("不存在的人")


def test_mcp_server_lists_tools_over_stdio(tmp_path):
    pytest.importorskip("mcp")
    import asyncio, os, sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    p = str(tmp_path / "m.db")
    Store(p, PW).close()

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "people_reading.mcp_server", "--db", p],
                                       env={**os.environ, "KAGAMI_PASSPHRASE": PW})
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                await s.call_tool("add_person", {"name": "老王"})
                res = await s.call_tool("record", {"text": TEXT, "observations": [{"subject": "老王", "source_quote": "老王 连问了三次预算"}]})
                return names, res
    names, res = asyncio.run(go())
    assert {"record", "confirm_drafts", "person_profile", "list_people", "search_records"} <= names
    assert "连问了三次预算" in str(res)
