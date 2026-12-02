# Production Deployment Guide

This guide provides instructions for containerizing and deploying the Disaster Evacuation Routing & Simulation Platform to production environments, including cloud VMs (AWS EC2, GCP Compute Engine, Azure VM) and managed container platforms (Render, Railway).

---

## 1. Container Architecture

The system is delivered with multi-stage production Docker configurations:
- **FastAPI / Uvicorn Backend**: Async routing server, D* Lite replanner, simulation engine, live sensor ingestion background workers.
- **Interactive UI**: Embedded responsive HTML5 / Leaflet dashboard with WebSocket / polling updates.

### Key Ports and Endpoints
- Web Service Port: `8000`
- Health Probes: `/health` (Liveness) and `/healthz` (Readiness)
- API Documentation: `/docs` (OpenAPI Swagger UI)
- Interactive Dashboard: `/`

---

## 2. Environment Configuration

Create a `.env` file based on `.env.example`:

```env
APP_ENV=production
DEBUG=false
HOST=0.0.0.0
PORT=8000
API_RATE_LIMIT=120
SECRET_KEY=production-secure-random-token-change-in-prod
ADMIN_API_KEY=admin-secret-disaster-mgmt-2026
VIEWER_API_KEY=viewer-guest-access-chennai
LOG_LEVEL=INFO
LOG_FORMAT=json
INGESTION_INTERVAL_SECONDS=15
```

---

## 3. Local Docker Compose Deployment

To build and spin up the complete stack locally or on an on-premise workstation:

```bash
# Build the Docker image
docker-compose build

# Run in background daemon mode
docker-compose up -d

# Verify container status
docker-compose ps

# Stream structured logs
docker-compose logs -f app
```

---

## 4. Cloud VM Deployment (AWS EC2 / GCP / Ubuntu 22.04 LTS)

### Step 1: Provision VM & Install Docker
```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose git curl
sudo systemctl enable --now docker
sudo usermod -aG docker $USER
```

### Step 2: Clone & Deploy
```bash
git clone https://github.com/organization/disaster-management.git
cd disaster-management
cp .env.example .env
# Edit .env with your chosen API keys
nano .env

docker-compose up -d --build
```

### Step 3: Nginx Reverse Proxy with SSL (Certbot)
```nginx
server {
    server_name evacuation.yourdomain.org;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d evacuation.yourdomain.org
```

---

## 5. Render / Railway Managed Container Deployment

### Deploying to Railway
1. Fork or push the repository to GitHub.
2. Sign in to [Railway.app](https://railway.app).
3. Click **New Project** -> **Deploy from GitHub repo**.
4. Railway automatically detects `Dockerfile`.
5. Under **Variables**, add:
   - `PORT`: `8000`
   - `ADMIN_API_KEY`: `<secure-admin-token>`
   - `VIEWER_API_KEY`: `<secure-viewer-token>`
6. Railway provisions an HTTPS endpoint (e.g., `https://disaster-management-production.up.railway.app`).

### Deploying to Render
1. Sign in to [Render.com](https://render.com).
2. Create **New Web Service** -> Connect GitHub Repository.
3. Select Environment: **Docker**.
4. Set Health Check Path to `/health`.
5. Add Environment Variables (`ADMIN_API_KEY`, `VIEWER_API_KEY`).
6. Deploy.

---

## 6. Health Checks & Verification

Verify service readiness via curl:

```bash
# Liveness Check
curl -I http://localhost:8000/health
# Response: HTTP/1.0 200 OK

# Authenticated Route Request
curl -X POST http://localhost:8000/api/v1/routing/plan \
  -H "X-API-Key: admin-secret-disaster-mgmt-2026" \
  -H "Content-Type: application/json" \
  -d '{"origin": "N_ADYAR_01", "destination": "SHELTER_SAIDAPET", "algorithm": "d_star_lite"}'
```
