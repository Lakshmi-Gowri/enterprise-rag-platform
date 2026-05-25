# Production-grade Local Enterprise RAG Platform

> **Fully local · Production-grade · Zero paid APIs**
> Built to the standard of a 4+ year Production AI Engineer.

A complete, self-hosted Retrieval-Augmented Generation (RAG) platform using
**Ollama** for local LLM inference, **DeepSeek/Qwen/Mistral** open-source
models, and a production-grade stack built with FastAPI, React, LangGraph,
Qdrant, Redis, PostgreSQL, and full observability.

---
## Output Visuals

<img width="1020" height="651" alt="image" src="https://github.com/user-attachments/assets/e2f57218-617d-4e4d-b86d-363c51ce62a2" />

<img width="1014" height="644" alt="image" src="https://github.com/user-attachments/assets/7114630c-9f0e-4e14-919d-0376405e0195" />

<img width="1013" height="644" alt="image" src="https://github.com/user-attachments/assets/c168f1fe-2125-4743-8549-c4818264b768" />

<img width="1012" height="645" alt="image" src="https://github.com/user-attachments/assets/a0fa08a4-f5c6-42cc-84f2-e08f56f460e2" />

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        Nginx (port 80)                       │
│              Reverse proxy + rate limiting                   │
└────────────────┬─────────────────────┬───────────────────────┘
                 │                     │
         ┌───────▼──────┐     ┌────────▼───────┐
         │  React (3000)│     │ FastAPI (8000) │
         │  Dashboard   │     │  + LangGraph   │
         │  Documents   │     │  + JWT Auth    │
         │  Chat UI     │     │  + Rate Limit  │
         └──────────────┘     └────────┬───────┘
                                       │
              ┌────────────────────────┼────────────────────────┐
              │                        │                        │
     ┌────────▼──────┐    ┌───────────▼──────┐    ┌───────────▼──────┐
     │  PostgreSQL   │    │     Qdrant        │    │      Redis        │
     │  Users, docs, │    │  Vector store     │    │  Cache + Celery   │
     │  query logs   │    │  768-dim HNSW     │    │  task queue       │
     └───────────────┘    └──────────────────┘    └───────────────────┘
                                                           │
                                               ┌───────────▼──────┐
                                               │  Celery Worker    │
                                               │  Async ingestion  │
                                               │  OCR pipeline     │
                                               └───────────────────┘
              ┌────────────────────────────────────────────────────────┐
              │                     Ollama                              │
              │  deepseek-r1:7b (LLM) · nomic-embed-text (embeddings)  │
              └────────────────────────────────────────────────────────┘
              ┌────────────────────────────────────────────────────────┐
              │              Observability & Monitoring                 │
              │  Langfuse (traces) · Prometheus · Grafana dashboards   │
              └────────────────────────────────────────────────────────┘
```

### RAG Pipeline (LangGraph)

```
Query
  │
  ▼ classify_query ── regex/heuristic, no LLM needed
  │
  ▼ check_cache ──── exact hash → semantic cosine (Redis)
  │                  ↓ HIT → return immediately (0 LLM cost)
  ▼ retrieve_docs ── BM25 (rank-bm25) + Vector (Qdrant) → RRF fusion
  │
  ▼ rerank ────────── cross-encoder/ms-marco-MiniLM-L-6-v2 (local)
  │
  ▼ generate ──────── Ollama (deepseek-r1:7b) with structured prompt
  │
  ▼ evaluate ──────── faithfulness, precision, hallucination (local)
  │
  ▼ cache_store ───── store in semantic cache for future queries
  │
  ▼ return response
```

---

## Technology Stack

| Layer | Technology |
|---|---|
| **LLM Inference** | Ollama – DeepSeek-R1 7B / Qwen2.5 7B / Mistral 7B |
| **Embeddings** | nomic-embed-text (via Ollama) |
| **Vector DB** | Qdrant v1.9 (HNSW index) |
| **Keyword Search** | rank-bm25 (BM25Okapi) |
| **Reranker** | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| **Orchestration** | LangGraph (stateful RAG graph) |
| **Backend** | FastAPI + SQLAlchemy 2.0 + Alembic |
| **Async Tasks** | Celery 5 + Redis broker |
| **Auth** | JWT (HS256, access + refresh tokens) |
| **Cache** | Redis – exact + semantic vector cache |
| **OCR** | Tesseract + pdf2image |
| **Frontend** | React 18 + Vite + TypeScript + Tailwind CSS |
| **Database** | PostgreSQL 16 |
| **Observability** | Langfuse (traces) + Prometheus + Grafana |
| **Rate Limiting** | slowapi (per-IP, Redis-backed) |
| **Logging** | structlog (JSON structured logs) |
| **Container** | Docker Compose + Kubernetes |
| **CI/CD** | GitHub Actions |

---

## Prerequisites

| Requirement | Min Version | Notes |
|---|---|---|
| Docker | 24+ | `docker compose` v2 |
| 16 GB RAM | — | For 7B model; 32 GB recommended |
| 20 GB disk | — | For model weights + volumes |
| GPU (optional) | NVIDIA | Uncomment GPU section in compose |

---

## Local Setup (Step-by-Step)

### 1. Clone the repository

```bash
git clone https://github.com/your-org/enterprise-rag-platform.git
cd enterprise-rag-platform
```

### 2. Copy and configure `.env`

```bash
cp .env.example .env
```

Edit `.env` and set:
- `SECRET_KEY` – generate with `openssl rand -hex 32`
- `POSTGRES_PASSWORD` – any strong password
- `REDIS_PASSWORD` – any strong password

### 3. Run the automated setup

```bash
make setup
```

This will:
1. Build all Docker images
2. Start PostgreSQL, Redis, Qdrant, Ollama
3. Run database migrations
4. Pull Ollama models (deepseek-r1:7b + nomic-embed-text)
   *(This step downloads ~8 GB of model weights – takes 10-20 min on first run)*

### 4. Start all services

```bash
make up
```

### 5. Access the platform

| Service | URL | Credentials |
|---|---|---|
| **Frontend** | http://localhost:3000 | Register at /login |
| **API Docs** | http://localhost:8000/docs | — |
| **Grafana** | http://localhost:3001 | admin / admin |
| **Langfuse** | http://localhost:3002 | Register on first visit |
| **Flower (Celery)** | http://localhost:5555 | admin / admin |
| **Prometheus** | http://localhost:9090 | — |

### 6. Register and start using

1. Open http://localhost:3000 → click **Register**
2. Upload a PDF/DOCX/TXT on the **Documents** page
3. Wait for status to change to **completed** (background processing)
4. Go to **Chat** and ask questions about your document

---

## Alternative LLM Models

```bash
# Qwen 2.5 7B (good multilingual support)
make pull-qwen

# Mistral 7B (fast, good instruction following)
make pull-mistral
```

Then update `.env`:
```
OLLAMA_LLM_MODEL=qwen2.5:7b
```

Restart backend: `docker compose restart backend`

---

## GPU Acceleration (NVIDIA)

Uncomment the GPU section in `docker-compose.yml` under the `ollama` service:

```yaml
deploy:
  resources:
    reservations:
      devices:
        - driver: nvidia
          count: 1
          capabilities: [gpu]
```

Requires `nvidia-container-toolkit` installed on host.

---

## Running Tests

```bash
# All tests
make test

# Unit tests only (no services needed)
make test-unit

# With coverage report
make test-cov
```

---

## Public Deployment

### Option 1: Docker Compose on VPS (cheapest, recommended)

```bash
# On a Hetzner/DigitalOcean/Linode VPS with 32 GB RAM:
git clone ... && cd enterprise-rag-platform
cp .env.example .env
# Edit .env with production secrets
make setup
make up

# Set up Nginx with Let's Encrypt (optional TLS)
# Point your domain's DNS A record to the VPS IP
```

**Minimum VPS spec:** 8 vCPU, 32 GB RAM, 100 GB SSD
**Recommended provider:** Hetzner CPX51 (~€30/month)

### Option 2: Kubernetes (k3s on VPS)

```bash
# Install k3s
curl -sfL https://get.k3s.io | sh -

# Apply manifests
kubectl apply -f infrastructure/k8s/namespace.yaml
kubectl apply -f infrastructure/k8s/backend/configmap.yaml
kubectl apply -f infrastructure/k8s/databases/statefulsets.yaml
kubectl apply -f infrastructure/k8s/backend/deployment.yaml
kubectl apply -f infrastructure/k8s/frontend/deployment.yaml

# Update ingress.yaml with your domain, then:
kubectl apply -f infrastructure/k8s/ingress.yaml
```

### Option 3: Fly.io (serverless Docker)

```bash
# Install flyctl
curl -L https://fly.io/install.sh | sh

# Deploy backend
cd backend && fly launch --name rag-backend
fly secrets set SECRET_KEY=$(openssl rand -hex 32)

# Note: Ollama requires a machine with enough RAM
# Use fly.io machines with 8+ GB RAM
```

### Option 4: Render.com

1. Push to GitHub
2. Connect repo to Render
3. Create a new **Docker** service pointing to `backend/Dockerfile`
4. Add environment variables from `.env.example`
5. Add Render PostgreSQL and Redis add-ons

---

## Production Checklist

- [ ] Change all default passwords in `.env`
- [ ] Set a strong `SECRET_KEY`
- [ ] Enable TLS/HTTPS (Nginx + Let's Encrypt or Cloudflare)
- [ ] Restrict `ALLOWED_ORIGINS` to your domain
- [ ] Set up regular PostgreSQL backups
- [ ] Configure Grafana alerting (PagerDuty/Slack webhook)
- [ ] Enable Langfuse for LLM trace monitoring
- [ ] Review and tighten Kubernetes RBAC if using k8s

---

## Project Structure

```
enterprise-rag-platform/
├── backend/
│   ├── app/
│   │   ├── api/v1/        # FastAPI route handlers
│   │   ├── core/          # Config, security, logging, metrics
│   │   ├── db/            # SQLAlchemy models + session
│   │   ├── rag/           # LangGraph pipeline, retrieval, reranker
│   │   ├── services/      # Embedding, LLM, OCR, cache, evaluation
│   │   └── tasks/         # Celery async ingestion tasks
│   ├── tests/
│   │   ├── unit/          # Classifier, reranker, evaluation tests
│   │   └── integration/   # API endpoint tests
│   ├── alembic/           # Database migrations
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/         # Dashboard, Documents, Chat, Login
│   │   ├── components/    # Layout
│   │   ├── services/      # API client (axios)
│   │   ├── store/         # Zustand auth store
│   │   └── types/         # TypeScript interfaces
│   └── Dockerfile
├── infrastructure/
│   ├── nginx/             # Reverse proxy config
│   ├── prometheus/        # Scrape config + alert rules
│   ├── grafana/           # Dashboards + provisioning
│   └── k8s/               # Kubernetes manifests
├── .github/workflows/     # CI (lint+test) + CD (build+deploy)
├── docker-compose.yml
├── Makefile
└── README.md
```

---

## When NOT to Use the LLM

This platform implements smart query routing to save compute:

| Query Type | Handler | Why |
|---|---|---|
| `"What is X?"` | Regex + context extraction | Simple factual lookup, no reasoning needed |
| `"List all Y"` | BM25 + NER extraction | Entity extraction, regex suffices |
| `"How many Z?"` | Numeric pattern matching | Count queries don't need LLM synthesis |
| `"Why did X happen?"` | Full LLM pipeline | Requires causal reasoning |
| `"Compare A and B"` | Full LLM pipeline | Requires synthesis across multiple chunks |
| `"Summarize section 3"` | Full LLM pipeline | Abstractive summarization |

---

## License

MIT – see LICENSE file.
