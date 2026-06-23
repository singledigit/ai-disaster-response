# DF-Rescue — Reference Doc (Rebuild of "Disaster Support")

This document captures everything about the existing **Disaster Support MCP Server**
project so we can rebuild it cleanly here in `~/Sites/df-rescue`.

> **Source / original project:** `~/Sites/disaster-support`
> Read that directory for the full working implementation, git history, and any
> details not captured here. (The original git branch is `main`; the `agent/`
> directory there is untracked work-in-progress.)

---

## 1. What it is (primary intention)

A **serverless MCP (Model Context Protocol) server for disaster recovery support**,
plus a Python AI agent that consumes it.

The goal is to let AI assistants programmatically discover and call standardized
tools to look up disaster-response information. The "disaster support" domain is the
concrete use case, but the real intent is a **reference architecture** for building
and consuming a production-style MCP server on AWS serverless (API Gateway → Lambda →
Step Functions → DynamoDB), driven by an LLM agent.

---

## 2. The two MCP tools

### `get-requirements`
- **Param:** `type` (string) — disaster type (flood, fire, hurricane, tornado, earthquake, tsunami, drought, blizzard)
- **Behavior:** Looks up the list of required resources for that disaster type, then
  looks up the staffing/supply **ratio** for each resource, and returns them combined.
- **Implementation:** Lambda tool invokes an **Express Step Functions** state machine
  synchronously (`StartSyncExecutionCommand`), which reads from DynamoDB.
- **Example response (resource = ratio):**
  ```
  requirements: { Admin = 1 unit per 1000 victims, Food = 1 unit per 50 victims, ... }
  ```

### `get-weather`
- **Param:** `state` (string, exactly 2 chars) — two-letter US state code (CA, NY…)
- **Behavior:** Fetches active alerts from the **National Weather Service API**
  (`https://api.weather.gov/alerts?area=XX`), formats up to 20 alerts (event, area,
  severity, status, headline).
- **Implementation:** Pure Lambda — direct `fetch`, no DynamoDB/Step Functions.

---

## 3. Architecture

```
Client / LLM Agent ──▶ API Gateway (POST /mcp) ──▶ Lambda (MCP server)
                                                      │
                              get-requirements ───────┤
                                                      ▼
                                          Step Functions (EXPRESS, sync)
                                                      │
                                                      ▼
                                              DynamoDB (RequirementsTable)
                              get-weather ──▶ NWS API (external HTTP)
```

- **AWS Lambda** (Node.js 22.x, arm64) hosts the MCP server.
- **API Gateway** exposes `POST /mcp` (JSON-RPC 2.0). GET/DELETE return 405.
- **DynamoDB** `SimpleTable`, primary key `type` (String). Holds BOTH the
  disaster→requirements records and the resource→ratio records (same table, keyed by `type`).
- **Step Functions** EXPRESS state machine orchestrates the requirements lookup
  (get disaster item → map over its requirements → get each ratio → format).
- Built/deployed with **AWS SAM** (`template.yaml`, `samconfig.yaml`).

---

## 4. Original repo structure

```
disaster-support/
├── template.yaml              # SAM template (infra)
├── samconfig.yaml             # SAM deploy config
├── test.http                  # Manual HTTP test requests
├── readme.md
├── server/                    # MCP server (Node.js Lambda)
│   ├── index.js               # Entry: McpServer init + tool registration + handler
│   ├── package.json
│   ├── tools/
│   │   ├── requirements.js     # get-requirements (calls Step Functions)
│   │   └── weather.js          # get-weather (calls NWS API)
│   └── transports/
│       ├── http.js             # Streamable HTTP transport over Express
│       └── stdio.js            # stdio transport
├── state-machines/
│   └── tools.asl.json          # Step Functions definition (JSONata query language)
├── seed/                      # DynamoDB seeding
│   ├── seed-db.js
│   ├── disaster-seed-data.json # disaster type → [requirements]
│   ├── resource-seed-data.json # resource → ratio
│   └── package.json
├── client/                    # JS client + tests
│   └── client.test.js
├── agent/                     # Python agent (UNTRACKED in git — WIP)
│   ├── agent.py
│   ├── pyproject.toml
│   └── README.md
└── .kiro/                     # Kiro IDE config
```

---

## 5. Key implementation notes / tech stack

**Server (Node.js, ESM):**
- `@modelcontextprotocol/sdk` — `McpServer`, `StreamableHTTPServerTransport`
- `@codegenie/serverless-express` — adapts Express app to Lambda handler
- `express` — HTTP layer
- `zod` — tool parameter schemas
- `@aws-lambda-powertools/logger` — structured logging
- `@aws-sdk/client-sfn` — Step Functions client
- Tool module shape (every tool exports this object):
  ```js
  export default { toolName, toolDescription, toolParamsSchema, toolCallback }
  ```
- HTTP transport: `sessionIdGenerator: undefined`, `enableJsonResponse: true`,
  only POST `/mcp` allowed.

**State machine (`tools.asl.json`):**
- Uses `QueryLanguage: "JSONata"`.
- `GetRequirements` (DynamoDB GetItem) → `CheckResponse` (Choice: item exists?) →
  `Map` over `requirements` → `GetRatios` (GetItem per resource) → `FormatResponse`
  (Pass, builds `{requirements: [...]}` text) ; `HandleError` on miss/error.
- ⚠️ **Hardcoded table name** in the ASL: `disaster-services-RequirementsTable-1M46MEEXU2ZI0`.
  This should be parameterized on rebuild (SAM substitution / definition substitutions).
- Note the DynamoDB string-set attribute appears as `Ss` in the ASL (a prior fix
  changed `SS` → `Ss`); watch attribute typing carefully on rebuild.

**SAM template (`template.yaml`):**
- Globals: Timeout 30s, MemorySize 512, nodejs22.x, arm64, CORS `*`.
- Resources: `RequirementsTable` (SimpleTable, key `type`), `RequirementsStateMachine`
  (EXPRESS, full logging to a 7-day CloudWatch log group), `DisasterSupportMcpServerFunction`
  (Api event `ANY /mcp`).
- Function env vars: `REQUIREMENTS_TABLE_NAME`, `REQUIREMENTS_STATE_MACHINE_ARN`,
  `POWERTOOLS_SERVICE_NAME`, `POWERTOOLS_LOG_LEVEL=DEBUG`, `POWERTOOLS_LOGGER_SAMPLE_RATE=0.1`.
- IAM: function gets `DynamoDBReadPolicy` + `states:StartSyncExecution`; state machine
  gets `DynamoDBReadPolicy` + logs delivery permissions.
- Output: API Gateway URL `https://${ServerlessRestApi}.execute-api.${AWS::Region}.amazonaws.com/Prod/mcp`.

**Agent (Python, WIP — untracked):**
- Built on the **Strands Agents** SDK (`strands`) + `mcp` streamable-http client.
- Connects to a deployed endpoint (was hardcoded:
  `https://e2r72lo4s9.execute-api.us-west-2.amazonaws.com/Prod/mcp`).
- Interactive chat loop; LLM routes to tools, with a regex/keyword fallback that maps
  disaster keywords and US state names → state codes if the agent fails.
- Tooling: `uv`, `pytest`, `black`, `isort`.

---

## 6. Seed data (reference values)

**Disaster → requirements** (`disaster-seed-data.json`): flood, fire, hurricane,
tornado, earthquake, tsunami, drought, blizzard — each maps to a list of resource names.

**Resource → ratio** (`resource-seed-data.json`):
| Resource | Ratio |
|----------|-------|
| Admin | 1 unit per 1000 victims |
| Dump | 1 unit per 30 victims |
| Food | 1 unit per 50 victims |
| Laundry | 1 unit per 18 victims |
| Loader | 1 unit per 85 victims |
| Security | 1 unit per 20 victims |
| Sleeper | 1 unit per 8 workers |
| Ashout | 1 unit per 40 victims |
| Medical | 1 unit per 75 victims |
| Water | 1 unit per 15 victims |
| Rescue | 1 unit per 60 victims |
| Heater | 1 unit per 25 victims |

Seeding uses `@aws-sdk/client-dynamodb` + `@aws-sdk/lib-dynamodb` via `seed/seed-db.js`.

---

## 7. Things to reconsider / fix in the rebuild

- **Parameterize the hardcoded table name** in `tools.asl.json` (currently a
  deployment-specific physical name).
- **Don't hardcode the API endpoint** in the agent — make it configurable (env var).
- Decide whether requirements lookup actually needs Step Functions, or whether a
  direct DynamoDB query from Lambda is simpler (the Step Functions approach is partly
  a demonstration of orchestration).
- Consider consolidating the two record kinds (disaster types vs. resource ratios)
  more clearly — they currently share one table keyed by `type`.
- License of original: Apache-2.0.

---

*Generated as a rebuild reference. For anything ambiguous, consult the original at
`~/Sites/disaster-support`.*
