.PHONY: install dev test lint typecheck run up down init-schema

install:
	pip install -r requirements.txt

dev:
	pip install -r requirements-dev.txt

test:
	cd "$(CURDIR)" && python -m pytest tests/ -v --tb=short

lint:
	ruff check .

typecheck:
	mypy core/ db/ llm/ graph/ app/

run:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

up:
	docker compose up --build -d

down:
	docker compose down

init-schema:
	python -m db.init_schema --sample-data
