set dotenv-load
set dotenv-filename := "api/.env"

default:
    @just --list

# Start Postgres and wait until it accepts connections.
db:
    docker compose -f infra/compose.yaml up -d --wait

# Run the API on :8000. One worker: DBOS and settlement assume a single process.
api: db
    cd api && uv run uvicorn app.main:app --reload

# Write openapi.json for the web repo. Commit it after every endpoint change.
openapi:
    cd api && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=1))" > ../openapi.json

test:
    cd api && uv run ruff check . && uv run pytest -q
