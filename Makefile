.PHONY: help backend frontend dev test build docker

help:
	@echo "DrugAgent commands:"
	@echo "  make backend   - Start FastAPI + RDKit API on http://localhost:8000"
	@echo "  make frontend  - Start React + Ketcher UI on http://localhost:5173"
	@echo "  make dev       - Run backend and frontend together"
	@echo "  make test      - Run backend pytest suite"
	@echo "  make build     - Type-check and build frontend bundle"
	@echo "  make docker    - Launch full stack via docker compose"

backend:
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	cd frontend && npm run dev

dev:
	@echo "Starting DrugAgent backend (:8000) and frontend (:5173)..."
	@trap 'kill 0' EXIT; \
	(cd backend && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000) & \
	(cd frontend && npm run dev) & \
	wait

test:
	cd backend && pytest -v

build:
	cd frontend && npm run build

docker:
	docker compose up --build
