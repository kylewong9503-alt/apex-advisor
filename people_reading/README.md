
## 用 AI 客户端直接记（MCP）
支持 MCP 的客户端（Claude Desktop、Claude Code 等）可以直接和库对话，不用改代码、不用开网页：

```
pip install "mcp>=1.2,<3"
python -m people_reading.server --db my.db --init          # 先建库（一次）
```
客户端配置（Claude Desktop 的 `claude_desktop_config.json` 例）：
```json
{"mcpServers": {"kagami": {"command": "python", "args": ["-m", "people_reading.mcp_server", "--db", "/绝对路径/my.db"],
                           "env": {"KAGAMI_PASSPHRASE": "你的口令", "PR_ALLOW_EXTERNAL": "1"}}}}
```
工具：`list_people`、`add_person`、`record`（只生成草稿）、`pending_drafts`、`confirm_drafts`、`reject_drafts`、`person_profile`、`search_records`。
分工：客户端 AI 负责把你的话拆成观察；程序核对“原话片段必须逐字在原话里”，不在的丢弃，草稿确认后才写入。
真实姓名与原话会进入你接入的那个 AI。所以与网页版外部模型同一道开关：必须在配置里写 `PR_ALLOW_EXTERNAL=1`（表示你接受），否则服务拒绝启动。
同一个库同一时间只允许一个写者（网页版或一个 MCP 服务），用文件锁保证，第二个会拒绝启动。

## 批量导入人物
```
python -m people_reading.import_people --db my.db people_reading/seed/stakeholders.json
```
清单项：`name`、`aliases`、`title`（职务，可选）、`relation: "line_manager"`（他是你的直属上级，可选）。职务和关系分开记、互不推导；部门和职级没说就记“（未注明）”与 0；重复运行不会重复建。口令用 getpass 输入；先关掉网页服务（同一个库只允许一个写者）。
