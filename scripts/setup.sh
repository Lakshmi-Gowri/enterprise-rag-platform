#!/usr/bin/env bash
set -euo pipefail

# ─── Enterprise RAG Platform – First-time Setup Script ───────────────────────

BOLD=$(tput bold)
GREEN=$(tput setaf 2)
YELLOW=$(tput setaf 3)
CYAN=$(tput setaf 6)
RESET=$(tput sgr0)

info()    { echo "${CYAN}→ $*${RESET}"; }
success() { echo "${GREEN}✓ $*${RESET}"; }
warn()    { echo "${YELLOW}⚠ $*${RESET}"; }

echo "${BOLD}Enterprise RAG Platform – Setup${RESET}"
echo "────────────────────────────────"

# ── Check Docker ──────────────────────────────────────────────────────────────
if ! command -v docker &>/dev/null; then
  echo "Docker is not installed. Please install Docker Desktop or Docker Engine."
  exit 1
fi

if ! docker compose version &>/dev/null; then
  echo "Docker Compose v2 not found. Please upgrade Docker."
  exit 1
fi

# ── Copy .env ─────────────────────────────────────────────────────────────────
if [ ! -f .env ]; then
  info "Creating .env from .env.example"
  cp .env.example .env

  # Generate a random SECRET_KEY
  SECRET=$(openssl rand -hex 32)
  sed -i "s/your-super-secret-key-change-in-production/$SECRET/" .env
  success ".env created with generated SECRET_KEY"
else
  warn ".env already exists – skipping"
fi

# ── Create upload directory ───────────────────────────────────────────────────
mkdir -p backend/uploads

# ── Build images ──────────────────────────────────────────────────────────────
info "Building Docker images (first run may take 5-10 minutes)…"
docker compose build

# ── Start infrastructure ──────────────────────────────────────────────────────
info "Starting infrastructure (postgres, redis, qdrant, ollama)…"
docker compose up -d postgres redis qdrant ollama

info "Waiting for services to be healthy…"
sleep 15

# ── Database migrations ───────────────────────────────────────────────────────
info "Running database migrations…"
docker compose run --rm backend alembic upgrade head
success "Migrations complete"

# ── Pull Ollama models ────────────────────────────────────────────────────────
info "Pulling Ollama LLM model: deepseek-r1:7b"
info "(This downloads ~5 GB – may take 10-20 min on first run)"
docker compose exec ollama ollama pull deepseek-r1:7b

info "Pulling Ollama embedding model: nomic-embed-text"
docker compose exec ollama ollama pull nomic-embed-text
success "Models ready"

# ── Start all services ────────────────────────────────────────────────────────
info "Starting all services…"
docker compose up -d

echo ""
echo "${BOLD}${GREEN}Setup complete!${RESET}"
echo ""
echo "  Frontend:   http://localhost:3000"
echo "  API Docs:   http://localhost:8000/docs"
echo "  Grafana:    http://localhost:3001  (admin/admin)"
echo "  Langfuse:   http://localhost:3002"
echo "  Flower:     http://localhost:5555  (admin/admin)"
echo "  Prometheus: http://localhost:9090"
echo ""
echo "Run '${CYAN}make logs${RESET}' to follow all service logs."
echo "Run '${CYAN}make down${RESET}' to stop everything."
