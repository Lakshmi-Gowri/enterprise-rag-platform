.DEFAULT_GOAL := help
SHELL := /bin/bash

# ─── Colors ───────────────────────────────────────────────────────────────────
BOLD   := $(shell tput bold)
RESET  := $(shell tput sgr0)
GREEN  := $(shell tput setaf 2)
YELLOW := $(shell tput setaf 3)
CYAN   := $(shell tput setaf 6)

# ─── Variables ────────────────────────────────────────────────────────────────
COMPOSE        := docker compose
COMPOSE_FILE   := docker-compose.yml
COMPOSE_PROD   := docker-compose.prod.yml
BACKEND_DIR    := backend
FRONTEND_DIR   := frontend

.PHONY: help setup up down restart build logs ps clean \
        pull-models migrate seed test lint format \
        backend-shell celery-logs flower

help: ## Show this help
	@echo "$(BOLD)$(CYAN)Enterprise RAG Platform – Available Commands$(RESET)"
	@echo ""
	@awk 'BEGIN{FS=":.*##"} /^[a-zA-Z_-]+:.*##/ {printf "  $(GREEN)%-22s$(RESET) %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""

# ─── Setup ────────────────────────────────────────────────────────────────────
setup: ## First-time setup: copy .env, build, pull models
	@echo "$(YELLOW)→ Copying .env.example to .env$(RESET)"
	@[ -f .env ] || cp .env.example .env
	@echo "$(YELLOW)→ Building containers$(RESET)"
	$(COMPOSE) -f $(COMPOSE_FILE) build
	@echo "$(YELLOW)→ Starting infrastructure services$(RESET)"
	$(COMPOSE) -f $(COMPOSE_FILE) up -d postgres redis qdrant ollama
	@echo "$(YELLOW)→ Waiting for Postgres to be ready...$(RESET)"
	@sleep 5
	@echo "$(YELLOW)→ Running database migrations$(RESET)"
	$(MAKE) migrate
	@echo "$(YELLOW)→ Pulling Ollama models (this may take a while)$(RESET)"
	$(MAKE) pull-models
	@echo "$(GREEN)✓ Setup complete! Run 'make up' to start everything.$(RESET)"

# ─── Docker Compose ───────────────────────────────────────────────────────────
up: ## Start all services
	$(COMPOSE) -f $(COMPOSE_FILE) up -d
	@echo "$(GREEN)✓ All services running. Frontend: http://localhost:3000 | API: http://localhost:8000/docs$(RESET)"

down: ## Stop all services
	$(COMPOSE) -f $(COMPOSE_FILE) down

restart: ## Restart all services
	$(COMPOSE) -f $(COMPOSE_FILE) restart

build: ## Rebuild all images
	$(COMPOSE) -f $(COMPOSE_FILE) build --no-cache

logs: ## Follow logs for all services
	$(COMPOSE) -f $(COMPOSE_FILE) logs -f

logs-backend: ## Follow backend logs
	$(COMPOSE) -f $(COMPOSE_FILE) logs -f backend

ps: ## Show running containers
	$(COMPOSE) -f $(COMPOSE_FILE) ps

clean: ## Remove containers, volumes, and images
	@echo "$(YELLOW)Warning: This will delete all data volumes!$(RESET)"
	@read -p "Are you sure? [y/N] " ans && [ "$$ans" = "y" ] && $(COMPOSE) -f $(COMPOSE_FILE) down -v --rmi local || echo "Aborted."

# ─── Ollama Models ────────────────────────────────────────────────────────────
pull-models: ## Pull required Ollama models
	@echo "$(YELLOW)→ Pulling deepseek-r1:7b (LLM)$(RESET)"
	$(COMPOSE) -f $(COMPOSE_FILE) exec ollama ollama pull deepseek-r1:7b
	@echo "$(YELLOW)→ Pulling nomic-embed-text (embeddings)$(RESET)"
	$(COMPOSE) -f $(COMPOSE_FILE) exec ollama ollama pull nomic-embed-text

pull-qwen: ## Pull Qwen2.5 7B as alternative LLM
	$(COMPOSE) -f $(COMPOSE_FILE) exec ollama ollama pull qwen2.5:7b

pull-mistral: ## Pull Mistral 7B as alternative LLM
	$(COMPOSE) -f $(COMPOSE_FILE) exec ollama ollama pull mistral:7b

# ─── Database ────────────────────────────────────────────────────────────────
migrate: ## Run Alembic migrations
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm backend alembic upgrade head

migrate-down: ## Rollback last migration
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm backend alembic downgrade -1

migrate-new: ## Create new migration (MSG=your_migration_name)
	$(COMPOSE) -f $(COMPOSE_FILE) run --rm backend alembic revision --autogenerate -m "$(MSG)"

seed: ## Seed demo data
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend python scripts/seed_data.py

# ─── Testing ─────────────────────────────────────────────────────────────────
test: ## Run all tests
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend pytest tests/ -v --tb=short

test-unit: ## Run unit tests only
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend pytest tests/unit/ -v

test-integration: ## Run integration tests only
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend pytest tests/integration/ -v

test-cov: ## Run tests with coverage report
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend pytest tests/ --cov=app --cov-report=html --cov-report=term-missing

# ─── Code Quality ────────────────────────────────────────────────────────────
lint: ## Run ruff linter
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend ruff check app/ tests/

format: ## Format with ruff + black
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend ruff format app/ tests/
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend black app/ tests/

typecheck: ## Run mypy type checks
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend mypy app/

# ─── Dev Utilities ────────────────────────────────────────────────────────────
backend-shell: ## Open shell inside backend container
	$(COMPOSE) -f $(COMPOSE_FILE) exec backend bash

celery-logs: ## Follow Celery worker logs
	$(COMPOSE) -f $(COMPOSE_FILE) logs -f celery-worker

flower: ## Open Celery Flower monitoring UI
	@echo "$(CYAN)Flower UI: http://localhost:5555$(RESET)"

grafana: ## Open Grafana dashboard
	@echo "$(CYAN)Grafana: http://localhost:3001 (admin/admin)$(RESET)"

langfuse: ## Open Langfuse observability UI
	@echo "$(CYAN)Langfuse: http://localhost:3002$(RESET)"

# ─── Production ──────────────────────────────────────────────────────────────
prod-up: ## Start production deployment
	$(COMPOSE) -f $(COMPOSE_FILE) -f $(COMPOSE_PROD) up -d

prod-build: ## Build production images
	$(COMPOSE) -f $(COMPOSE_FILE) -f $(COMPOSE_PROD) build

# ─── Kubernetes ──────────────────────────────────────────────────────────────
k8s-apply: ## Apply all Kubernetes manifests
	kubectl apply -f infrastructure/k8s/

k8s-delete: ## Delete Kubernetes resources
	kubectl delete -f infrastructure/k8s/

k8s-status: ## Show Kubernetes pod status
	kubectl get pods -n rag-platform
