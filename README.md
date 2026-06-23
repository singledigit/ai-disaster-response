# DF-Rescue

Multi-agent disaster response planner powered by **AWS Lambda Durable Functions**. Submit a free-text incident report — *"Flood in Lyons, CO"* — and a durable orchestrator coordinates six LLM agents and four deterministic data tools into a real-time, costed action plan.

The **hero is the durable function**: a single Lambda that checkpoints every step and parallel branch, surviving timeouts and replays without a state machine file or Step Functions.

---

## Architecture

```mermaid
graph LR
    User(["👤 User\nBrowser"])
    APIGW["API Gateway\ndirect async integration"]
    AppSync["AppSync Events\nWebSocket pub/sub"]
    Results[("DynamoDB\nHistorical record")]
    Reference[("DynamoDB\nReferenceTable")]

    Orch["Orchestrator λ\n@durable_execution"]

    Triage["Triage Agent\nNova Pro"]
    History["History Agent\nNova Pro"]
    Damage["Damage Estimator\nNova Pro"]
    Planner["Planner Agent\nClaude Sonnet"]
    Logistics["Logistics Agent\nClaude Sonnet"]
    Comms["Communications Agent\nClaude Sonnet"]
    Geocode["Geocode λ\nCensus + Nominatim"]
    Weather["Weather λ\nNWS api.weather.gov"]
    Population["Population λ\nCensus ACS 5-year"]
    Resources["Resources λ\nDynamoDB ratios"]

    classDef nova fill:#0e7490,stroke:#0e7490,color:#fff
    classDef sonnet fill:#1a56db,stroke:#1a56db,color:#fff
    classDef tool fill:#16a34a,stroke:#16a34a,color:#fff
    classDef db fill:#ca8a04,stroke:#ca8a04,color:#fff
    classDef orch fill:#ea580c,stroke:#ea580c,color:#fff
    classDef infra fill:#7c3aed,stroke:#7c3aed,color:#fff

    class Triage,History,Damage nova
    class Planner,Logistics,Comms sonnet
    class Geocode,Weather,Population,Resources tool
    class Results,Reference db
    class Orch orch
    class APIGW,AppSync infra

    User --> APIGW
    User --> AppSync
    APIGW --> Orch
    Orch --> AppSync
    AppSync --> User
    Orch --> Results
    Orch --> Triage
    Orch --> Geocode
    Orch --> Weather
    Orch --> Population
    Orch --> History
    Orch --> Resources
    Orch --> Damage
    Orch --> Planner
    Orch --> Logistics
    Orch --> Comms
    Resources --> Reference
```

---

## Workflow

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Incident Report                             │
└─────────────────────────────┬───────────────────────────────────────┘
                              │
                    ┌─────────▼──────────┐
                    │  Triage  [agent]   │  Nova Pro
                    └─────────┬──────────┘
                              │
                    ┌─────────▼──────────┐
                    │  Clarify? [wait]   │  optional — suspends up to 10 min
                    └─────────┬──────────┘
                              │
                    ┌─────────▼──────────┐
                    │  Geocode  [tool]   │  Census + Nominatim
                    └─────────┬──────────┘
                              │
          ┌───────────────────┼───────────────────┐
          │                   │                   │
┌─────────▼──────────┐ ┌──────▼───────┐ ┌────────▼────────┐
│  Weather  [tool]   │ │ Population   │ │ History [agent] │
│  NWS alerts        │ │ [tool]       │ │ Nova Pro        │
│                    │ │ Census ACS   │ │                 │
└─────────┬──────────┘ └──────┬───────┘ └────────┬────────┘
          └───────────────────┼───────────────────┘
                              │  ◀ parallel, merged here
          ┌───────────────────┼───────────────────┐
          │                                       │
┌─────────▼──────────┐             ┌──────────────▼──────────┐
│  Resources [tool]  │             │  Damage Estimator       │
│  DynamoDB ratios   │             │  [agent]  Nova Pro      │
└─────────┬──────────┘             └──────────────┬──────────┘
          └───────────────────┬───────────────────┘
                              │  ◀ parallel, merged here
                    ┌─────────▼──────────┐
                    │  Planner  [agent]  │  Claude Sonnet 4.6
                    └─────────┬──────────┘
                              │
          ┌───────────────────┼───────────────────┐
          │                                       │
┌─────────▼──────────┐             ┌──────────────▼──────────┐
│ Logistics [agent]  │             │ Communications [agent]  │
│ Claude Sonnet 4.6  │             │ Claude Sonnet 4.6       │
└─────────┬──────────┘             └──────────────┬──────────┘
          └───────────────────┬───────────────────┘
                              │  ◀ parallel, merged here
                    ┌─────────▼──────────┐
                    │      Complete      │
                    └────────────────────┘
```

## Pipeline

Six stages, three parallel groups:

```
Triage → Geocode → [Weather + Population + History] → [Resources + Damage] → Planner → [Logistics + Comms]
```

| Stage | Type | Model | Description |
|---|---|---|---|
| Triage | Agent | Amazon Nova Pro | Parse free-text report → structured incident |
| Geocode | Tool | — | Census Geocoder + Nominatim fallback → FIPS codes |
| Weather | Tool | — | NWS active alerts for the affected area |
| Population | Tool | — | Census ACS 5-year affected population estimate |
| History | Agent | Amazon Nova Pro | FEMA disaster history + risk narrative |
| Resources | Tool | — | DynamoDB resource ratios → requirements + cost |
| Damage Estimator | Agent | Amazon Nova Pro | Structures at risk, dollar damage range |
| Planner | Agent | Claude Sonnet 4.6 | Synthesize all intel → phased action plan |
| Logistics | Agent | Claude Sonnet 4.6 | Staging areas, routes, coordination sequence |
| Communications | Agent | Claude Sonnet 4.6 | Evacuation orders, press release, social media |

Nova Pro handles structured extraction and summarization (lower cost). Sonnet handles complex reasoning and writing quality where it matters.

---

## Data Sources

| Component | Source | Real? |
|---|---|---|
| Geocoding | US Census Geocoder + Nominatim/OSM fallback | ✅ Real |
| Weather alerts | NWS `api.weather.gov` | ✅ Real |
| Population | US Census ACS 5-year (B01003_001E) | ✅ Real |
| Disaster history | OpenFEMA DisasterDeclarationsSummaries | ✅ Real |
| Resource ratios | `src/seed/reference-data.json` | ⚠️ Seeded |
| Inventory & unit costs | `src/seed/reference-data.json` | ⚠️ Seeded |
| LLM inference | Amazon Bedrock (Nova Pro + Claude Sonnet) | 🤖 LLM |

---

## Project Structure

```
df-rescue/
├── template.yaml               # SAM — all infrastructure as code
├── samconfig.yaml              # SAM deploy config — gitignored (contains secrets)
├── samconfig.example.yaml      # Template for your own samconfig.yaml
│
├── src/
│   ├── orchestrator/           # THE HERO — Lambda Durable Function
│   ├── agents/
│   │   ├── triage/             # Nova Pro: parse report → structured triage
│   │   ├── history/            # Nova Pro: FEMA history + risk narrative
│   │   ├── damage_estimator/   # Nova Pro: structures at risk + dollar range
│   │   ├── planner/            # Sonnet: synthesize all intel → action plan
│   │   ├── logistics/          # Sonnet: staging areas, routes, coordination
│   │   └── communications/     # Sonnet: evacuation orders, press release, social
│   ├── tools/
│   │   ├── geocode/            # Census Geocoder + Nominatim fallback
│   │   ├── weather/            # NWS active alerts
│   │   ├── population/         # Census ACS population estimate
│   │   └── resources/          # DynamoDB resource ratios + cost math
│   ├── api/
│   │   └── respond/            # Resumes durable workflow after clarification
│   ├── layers/strands/         # Lambda layer: Strands SDK + Durable SDK
│   └── seed/                   # Reference data (resource ratios, unit costs)
│
└── frontend/                   # Vue 3 + Vite SPA
    └── src/
        ├── App.vue             # Auth gate + incident submission + live updates
        ├── appsync.js          # Raw WebSocket AppSync client (no Amplify)
        ├── auth.js             # Cognito sign-in (no Amplify, raw fetch)
        ├── config.js           # VITE_ env vars
        └── components/
            ├── LoginForm.vue
            ├── Timeline.vue            # Live orchestration pipeline tracker
            ├── IntelGrid.vue           # Intel cards (triage, geo, weather, damage…)
            ├── ActionPlan.vue          # Phased plan + cost summary
            ├── LogisticsPlan.vue       # Staging areas, routes, shelters
            └── CommunicationsDraft.vue # Tabbed comms drafts
```

---

## Deployment

**Prerequisites:** AWS CLI, SAM CLI 1.153+, Node.js 20+, an AWS account with Bedrock model access enabled for `us.amazon.nova-pro-v1:0` and `us.anthropic.claude-sonnet-4-6`.

**1. Configure SAM**

Copy the example config and fill in your values:

```bash
cp samconfig.example.yaml samconfig.yaml
# edit samconfig.yaml — set stack_name, region, profile, CensusApiKey
```

**2. Build and deploy the backend**

```bash
# If Python 3.14 is not available locally, use a container (requires Finch or Docker):
# sam build --use-container

sam build
sam deploy
```

**3. Configure and run the frontend locally**

```bash
cp frontend/.env.local.example frontend/.env.local
# fill in values from the SAM stack outputs (aws cloudformation describe-stacks --stack-name df-rescue)

cd frontend
npm install
npm run dev
```

**4. Create a user** (no self-signup — admin only)

```bash
aws cognito-idp admin-create-user \
  --user-pool-id <UserPoolId from stack outputs> \
  --username user@example.com \
  --temporary-password 'TempPass1!xyz' \
  --user-attributes Name=email,Value=user@example.com Name=email_verified,Value=true

aws cognito-idp admin-set-user-password \
  --user-pool-id <UserPoolId> \
  --username user@example.com \
  --password 'YourPermanentPass1!' \
  --permanent
```

**Iterating on Lambda code** (faster than full deploy):

```bash
sam sync --stack-name df-rescue --watch
```

---

## Key Design Points

**Why Lambda Durable Functions, not Step Functions?**
Orchestration logic lives in plain Python — branches, loops, error handling, all readable code. The durable SDK checkpoints every `context.step()` and `context.parallel()` call transparently. No ASL JSON, no visual designer.

**Why two model tiers?**
Triage, History, and Damage Estimator are primarily extraction and summarization — Amazon Nova Pro handles these well at ~4× lower cost than Sonnet. Planner, Logistics, and Communications require deeper reasoning and higher-quality prose, so they stay on Claude Sonnet.

**Why parallel branches?**
Weather, Population, and History are fully independent — running them concurrently cuts wall-clock time by ~⅔. Resources and Damage Estimator run in a second parallel group. Each parallel branch is a first-class durable checkpoint; if one fails, only that branch replays.

**Why two geocoding strategies?**
The Census Geocoder requires a street address. Neighborhood names and informal place names ("the Tenderloin", "downtown") need Nominatim/OSM to resolve to lat/lon first, then the Census coordinates endpoint converts to authoritative FIPS codes for ACS and FEMA lookups.

**Why does the client generate the incidentId?**
The SPA subscribes to the AppSync channel for that ID *before* POSTing — so the first real-time update from the Lambda is never missed. The UUID is sent as a custom header (`x-incident-id`) which API Gateway forwards as the durable execution name.
