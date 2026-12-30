# bridgebot-db-api

Home of **bridgebot-kb-api**, the knowledge base API for BridgeBot: a read-only REST API that lets other agents and
integrations search and read a BridgeBot workspace's knowledge base, with each workspace kept separate. Keys are issued
per workspace in BridgeBot.

BridgeBot itself is the separate repo `ican-group/discord-pro`. Its `docker-compose.yml` builds and runs this API from a
sibling checkout, so clone both side by side:

```
projects/
  discord-pro/          BridgeBot
  bridgebot-db-api/     this repo
```

| Folder | What it is |
|---|---|
| `bridgebot-kb-api/` | **The API.** Start with its [README](bridgebot-kb-api/README.md). |
| `backend/` | Preview host: mounts the API under `/api` for a hosted preview URL. Not used in production. |
| `frontend/`, `mobile/` | Scaffolding from the preview environment. Not part of the API. |
| `memory/`, `test_reports/` | History from the API's original build (requirements, test reports). |
