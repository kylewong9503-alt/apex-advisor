"""Kagami 的 MCP 服务（stdio）：让支持 MCP 的 AI 客户端（Claude Desktop、Claude Code 等）直接往库里写、查，不用改代码。

用法（口令走环境变量，不进命令行历史）：
    KAGAMI_PASSPHRASE=... python -m people_reading.mcp_server --db my.db
库要先用  python -m people_reading.server --db my.db --init  建好。
注意：同一个库同一时间只允许一个写者（网页版或一个 MCP 服务）：用文件锁保证，第二个会拒绝启动。
需要额外安装：pip install "mcp>=1.2,<3"
"""
from __future__ import annotations

import argparse
import os
import sys

from .agent_api import Kagami

INSTRUCTIONS = """这是用户的“识人系统”。用户会用自然语言告诉你他今天遇到的人和事。
记录时：把用户的话原样放进 text（逐字，不要改写、不要补充），再把它拆成几条观察放进 observations，
每条的 source_quote 必须是 text 里逐字出现的一段（程序会核对，找不到的会被丢弃）。
不要把你自己的推测、解释当作观察写进去（那不是用户说的）。record 只生成草稿；
把草稿念给用户听，用户同意后再调 confirm。不确定说的是谁，先问用户，或用 list_people 对照。"""


def build(k: Kagami):
    try:
        from mcp.server.mcpserver import MCPServer  # mcp 2.x
    except ImportError:
        from mcp.server.fastmcp import FastMCP as MCPServer  # mcp 1.x
    srv = MCPServer("kagami", instructions=INSTRUCTIONS)

    @srv.tool()
    def list_people() -> list:
        """列出已记录的人物及各自的观察条数。"""
        return k.people()

    @srv.tool()
    def add_person(name: str) -> dict:
        """新增一个人物（同名已存在就返回已有的）。"""
        return k.add_person(name)

    @srv.tool()
    def record(text: str, observations: list[dict], about: str = "", scenes: list[str] | None = None, hours_since_event: float = 0) -> dict:
        """记一件事（只生成草稿）。text=用户原话（逐字）；observations=每条含 subject（人物名）、source_quote（text 里逐字的一段），
        可选 kind（behavior/quote/hearsay）、reporter（默认“我”）、is_interpretation（用户自己的看法设 true）。
        about=这句话主要说的是谁（人物名）；scenes=场合标签，如 ["开会","一对一"]。
        hours_since_event=事情发生距现在多少小时：用户说的是过去的事（“三天前”）就填 72，程序据此标为事后回忆、不进规则比较。"""
        return k.record(text, observations, about, scenes, hours_since_event)

    @srv.tool()
    def pending_drafts() -> list:
        """还在等用户确认的草稿。"""
        return k.pending()

    @srv.tool()
    def confirm_drafts(ids: list[str]) -> dict:
        """用户同意后，把这些草稿写入记录。"""
        return k.confirm(ids)

    @srv.tool()
    def reject_drafts(ids: list[str]) -> dict:
        """用户不同意的草稿，丢弃。"""
        return k.reject(ids)

    @srv.tool()
    def person_profile(name: str) -> dict:
        """某个人的档案：职务、关系、互动时间线（含原话）、判断卡、待核实事项。"""
        return k.profile(name)

    @srv.tool()
    def search_records(query: str, person: str = "") -> list:
        """按关键词查已确认的观察，可限定某个人。"""
        return k.search(query, person)

    return srv


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    a = ap.parse_args(argv)
    if not os.path.exists(a.db):
        raise SystemExit("库不存在。先运行：python -m people_reading.server --db %s --init" % a.db)
    if os.environ.get("PR_ALLOW_EXTERNAL") != "1":  # 与网页版外部模型同一道开关：这个入口会把真实姓名和原话交给你接入的 AI 客户端
        raise SystemExit("这个入口会把真实人物的姓名和原话交给你接入的 AI 客户端。确认接受后，在配置的 env 里加 PR_ALLOW_EXTERNAL=1 再启动。")
    try:
        import mcp  # noqa: F401
    except ImportError:
        raise SystemExit("需要安装 MCP：pip install \"mcp>=1.2,<3\"")
    pw = os.environ.get("KAGAMI_PASSPHRASE")
    if not pw:
        raise SystemExit("请用环境变量 KAGAMI_PASSPHRASE 提供口令（不要写在命令行里）")
    build(Kagami(a.db, pw)).run("stdio")


if __name__ == "__main__":
    main(sys.argv[1:])
