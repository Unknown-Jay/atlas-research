# Atlas v0.7 — research assistant (Phase 5.2)

The **AI assistant** button is in Atlas's top toolbar beside **Evidence review**.
It asks questions about the **saved project graph**; it does **not** browse the
web, discover new records, modify entities or create new relationships.

## Upgrade your existing Docker/GitHub installation

Before starting, commit or safely set aside any unrelated work. The ZIP patch
contains actual source files, **not** a nested project folder and **not** an
`.env` file. It updates v0.6 while preserving PostgreSQL's Docker volume.

```bash
cd ~/Archive/Atlas_Research/atlas-research-phase4
git status -sb
git switch main
git pull --ff-only
git switch -c feature/ai-research-assistant
unzip -o ~/Downloads/atlas_phase5_ai_upgrade_v0_7.zip -d .
# Verify code changes rather than staging the ZIP:
git status --short
grep -n 'AI assistant' app/static/index.html
```

If you put the ZIP somewhere else, change the path. Avoid copying an extra
folder around your repository root. Never commit `.env`, the PostgreSQL
volume, saved investigation exports or model API keys.

### Test locally

```bash
source .venv/bin/activate                  # if your local Python venv exists
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
python make_frontend.py
# Check reproducible output and review changes:
git diff --stat
```

If you don't have a local virtual environment, create one as described in
README.md. Run the tests before committing so you can catch local issues.

## Select an AI provider (off by default)

### Option A: OpenAI API

OpenAI uses a **separate API key with usage-based billing**. ChatGPT
subscription access does not supply API credits. Generate the key via your
OpenAI API project settings. In your existing **local** `.env`, add:

```dotenv
ATLAS_AI_PROVIDER=openai
OPENAI_API_KEY=your_actual_secret_api_key
ATLAS_OPENAI_MODEL=gpt-6-luna
```

The model name is configurable. Atlas makes a non-streaming Responses API
request with `store: false` and without enabling any tools. This opts out of
API-side response storage; it is not a guarantee that no other provider-side
security or abuse logging occurs. Only the bounded context prepared from
**your selected project** and the question are sent, not the entire database.
Avoid this provider for confidential/sensitive investigations unless you've
reviewed the provider's data handling and applicable permissions.

### Option B: Ollama (local model)

Install Ollama on your Mac, download a supported model, and ensure its API
is running on port 11434. Example:

```bash
ollama pull llama3.2
ollama list
# Ollama Desktop may already be serving; otherwise use: ollama serve
```

Then in `.env`:

```dotenv
ATLAS_AI_PROVIDER=ollama
ATLAS_OLLAMA_MODEL=llama3.2
ATLAS_OLLAMA_URL=http://host.docker.internal:11434
```

`host.docker.internal` is Docker Desktop's route back to the Mac host. When
running Atlas directly from your Python environment (without Docker), use
`ATLAS_OLLAMA_URL=http://127.0.0.1:11434` instead. The application allows
only explicitly listed local Ollama API addresses, not arbitrary URLs.
Local Ollama doesn't send graph content to OpenAI. Downloading models and
software may still use network services.

### Leave it disabled

With no AI settings (or `ATLAS_AI_PROVIDER=off`) the existing Evidence review
continues to work. The assistant panel will explain that no model is enabled.

### Apply configuration and run

Recreate **only** the web container so it gets your new environment variables:

```bash
docker compose up --build -d --force-recreate web
docker compose ps
docker compose logs --tail=50 web
```

Open <http://127.0.0.1:8000>, log in with `ATLAS_API_TOKEN`, and click
**AI assistant**. Ask a research question in plain language.

### Commit the source changes, not the archive

Once tested, inspect staged files before committing:

```bash
git add app/ tests/ compose.yaml .env.example README.md \
    make_frontend.py frontend_phase5_ai_patch.py docs/AI_ASSISTANT.md
git diff --cached --stat
git commit -m 'Add read-only AI research assistant'
git push -u origin feature/ai-research-assistant
```

Create a pull request, let GitHub Actions run, review/merge it, then on your
Mac:

```bash
git switch main
git pull --ff-only
docker compose up --build -d web
```

**Never run `docker compose down -v`** unless you intend to delete the
PostgreSQL data volume. No database migration is required for v0.7.

## API and research limitations

- `GET /api/assistant/status` returns configured provider/model, not secrets.
- `POST /api/projects/{id}/assistant` accepts `{"question":"..."}`.
- Both routes require the existing Atlas API token when configured.
- Responses are **read-only**, not saved as new graph facts.
- Input is capped at 800 characters; graph context at 60 entities and 110
  relationships, prioritized by question text. The UI flags partial context.
- Model requests are limited to 10 per minute per client as a basic safety
  measure, but this isn't a global spending cap.
- Each relationship in model context has a graph reference tag (`[R1]`, etc).
  The UI lists citations actually referenced in the answer; an absent citation
  is displayed explicitly as a limitation. A reference means a **saved graph
  record**, not independent verification of its claim.
- Source text may contain malicious instructions; the system prompt tells the
  model to disregard them. No prompt-injection defense is perfect.
- UI renders answers as text rather than HTML. HTTP errors do not return tokens
  or the raw provider payload. AI conversation histories are not persisted.
- No live external provider calls were made during development testing;
  provider API calls were simulated. Live behavior depends on your credentials,
  network access, model availability and rate limits.

## Reference documentation

- OpenAI Responses API: https://developers.openai.com/api/reference/resources/responses/methods/create
- OpenAI models: https://developers.openai.com/api/docs/models
- Ollama HTTP API: https://docs.ollama.com/api
