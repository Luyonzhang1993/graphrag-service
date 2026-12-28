PYTHON := .venv/bin/python
UVICORN := .venv/bin/uvicorn
RUFF := .venv/bin/ruff
PYTEST := .venv/bin/pytest
AGE_DSN ?= postgresql://rag:rag_password@127.0.0.1:5433/rag

.PHONY: install run dev test lint format clean age-up age-down age-check age-demo age-test pgvector-up pgvector-down pgvector-check minio-up minio-down minio-check minio-test minio-migrate embedding-check web-install web-dev web-build web-lint

install:
	$(PYTHON) -m pip install -r requirements-dev.txt

run:
	$(PYTHON) main.py

dev:
	$(UVICORN) app.main:app --reload --host 127.0.0.1 --port 8000

test:
	$(PYTEST)

lint:
	$(RUFF) check app tests main.py

format:
	$(RUFF) format app tests main.py
	$(RUFF) check --fix app tests main.py

clean:
	rm -rf .pytest_cache .ruff_cache
	find app tests -name __pycache__ -type d -prune -exec rm -rf {} +

age-up:
	docker compose -f docker-compose.age.yml up -d

age-down:
	docker compose -f docker-compose.age.yml down

age-check:
	docker exec graphrag-age psql -U rag -d rag -tAc "SELECT extversion FROM pg_extension WHERE extname='age'"

age-demo:
	$(PYTHON) -m scripts.age_demo

age-test:
	RAG_AGE_TEST_DSN=$(AGE_DSN) $(PYTEST) tests/test_age_graph.py

pgvector-up:
	docker compose -f docker-compose.pgvector.yml up -d

pgvector-down:
	docker compose -f docker-compose.pgvector.yml down

pgvector-check:
	docker exec graphrag-pgvector psql -U rag -d rag_vectors -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'"

minio-up:
	docker compose -f docker-compose.minio.yml up -d

minio-down:
	docker compose -f docker-compose.minio.yml down

minio-check:
	docker exec graphrag-minio mc ready local

minio-test:
	RAG_MINIO_TEST_ENDPOINT=127.0.0.1:9100 $(PYTEST) tests/test_minio_storage.py

minio-migrate:
	$(PYTHON) -m scripts.migrate_documents_to_minio

embedding-check:
	$(PYTHON) -m scripts.check_embedding

web-install:
	cd frontend && npm install

web-dev:
	cd frontend && npm run dev

web-build:
	cd frontend && npm run build

web-lint:
	cd frontend && npm run lint
