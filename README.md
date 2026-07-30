# 🚀 GlitrAI Content Engine

[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688.svg?style=flat&logo=fastapi)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB.svg?style=flat&logo=python)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-4169E1.svg?style=flat&logo=postgresql)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Enabled-2496ED.svg?style=flat&logo=docker)](https://www.docker.com/)
[![ComfyUI](https://img.shields.io/badge/ComfyUI-API--Integration-FF6F00.svg?style=flat)](#-comfyui-integration-guide)

**GlitrAI Content Engine** is an end-to-end AI content generation pipeline. It receives product metadata (product name, description, optional reference image), turns it into an optimized image prompt using **Google Gemini LLM**, generates images via a **deployed ComfyUI instance** (or mock fallback generator), persists jobs in **PostgreSQL**, and provides real-time polling status for frontend applications.

---

## 📌 Features

- 🧠 **LLM-Driven Prompt Optimization:** Uses Gemini 2.5 Flash to automatically expand simple product names & descriptions into high-quality visual prompts.
- 🎨 **ComfyUI API Integration:** Seamlessly triggers complex ComfyUI workflows (Text-to-Image / Image-to-Image) via HTTP API.
- 🛡️ **Mock Generator Fallback:** Generates high-res image placeholders using Pillow when ComfyUI is unavailable or offline.
- ⚡ **Asynchronous Job Pipeline:** FastAPI background tasks maintain job lifecycles (`pending` → `processing` → `completed` / `failed`) without blocking HTTP requests.
- 🗄️ **Persistent Job Store:** PostgreSQL database storing job states, prompts, and output file paths.
- 🧼 **Automatic Maintenance:** Built-in startup & API routines for cleaning up orphaned jobs when result images are deleted from disk.
- 🖥️ **Static Web Dashboard:** Built-in static UI for job submission, reference image upload, and real-time status tracking.

---

## 📁 Project Structure

```
glitrai-content-engine/
├── app/
│   ├── main.py                     # FastAPI application & route handlers
│   ├── database.py                 # SQLAlchemy database session & engine
│   ├── models.py                   # ORM models (Job, JobStatus)
│   ├── schemas.py                  # Pydantic validation schemas
│   ├── comfyui_workflow_api.json   # ComfyUI API workflow graph structure
│   ├── services/
│   │   ├── prompt_gen.py           # Gemini LLM prompt generation service
│   │   ├── image_gen.py            # Pillow fallback mock image generator
│   │   └── comfyui_client.py       # ComfyUI REST API client with polling
│   └── static/                     # Web dashboard assets & outputs
│       ├── index.html              # Interactive web interface
│       ├── uploads/                # User-uploaded reference images
│       └── results/                # Generated output image files
├── Dockerfile                      # Production Docker container definition
├── docker-compose.yml              # Multi-container orchestration (App + Postgres)
├── requirements.txt                # Python dependencies
├── .env.example                    # Sample environment variable template
└── README.md                       # Documentation
```

---
## 🚀 Live Demo

🌐 **Application:** https://img-gen-model.onrender.com/static/index.html

> Try the complete AI content generation workflow directly in your browser.

---
## 📷 Screenshots

### COMFY-1
![COMFY-1](https://github.com/user-attachments/assets/8d785423-fbc3-42f8-8049-9eb84f7d4fac)

### COMFY-2
![COMFY-2](https://github.com/user-attachments/assets/4bbc9af6-2183-4e97-b110-a09f02bfa658)


---

## ⚙️ Environment Variables

Create a `.env` file in the root directory based on the following template:

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `DATABASE_URL` | Yes | `postgresql://postgres:postgres@db:5432/glitrai` | PostgreSQL connection string |
| `GEMINI_API_KEY` | Optional | `""` | Google Gemini API key for prompt generation (uses fallback template if empty) |
| `COMFYUI_BASE_URL` | Optional | `""` | Public tunnel URL for ComfyUI API (e.g. `https://xxxx.ngrok-free.dev`) |
| `COMFYUI_ALLOW_MOCK_FALLBACK` | Optional | `false` | Fallback to mock image generator if ComfyUI fails during execution |

---

## 🚀 Quick Start Guide

### Option 1: Run with Docker Compose (Recommended)

1. **Clone the repository and copy environment variables:**
   ```bash
   cp .env.example .env
   ```

2. **Configure your API keys in `.env`:**
   ```env
   GEMINI_API_KEY=your_gemini_api_key
   COMFYUI_BASE_URL=https://your-comfyui-tunnel-url.ngrok-free.dev
   ```

3. **Start the containers:**
   ```bash
   docker compose --env-file .env up --build
   ```

4. **Access the application:**
   - **Web UI:** http://localhost:8000/static/index.html
   - **Interactive API Docs (Swagger):** http://localhost:8000/docs

---

### Option 2: Run Locally (Without Docker)

> **Prerequisite:** A running PostgreSQL database instance.

1. **Create and activate a Python virtual environment:**
   ```bash
   python -m venv venv
   # On Linux/macOS:
   source venv/bin/activate
   # On Windows:
   .\venv\Scripts\activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set environment variables and launch the server:**
   ```bash
   export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/glitrai
   export GEMINI_API_KEY=your_gemini_api_key
   export COMFYUI_BASE_URL=https://your-comfyui-tunnel-url.ngrok-free.dev

   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

---

## 🔌 API Reference

### Endpoints Overview

| Method | Endpoint | Description | Content-Type |
| :---: | :--- | :--- | :--- |
| `GET` | `/health` | Server health check endpoint | `application/json` |
| `POST` | `/generate` | Submit a new image generation job | `multipart/form-data` |
| `GET` | `/jobs/{job_id}` | Retrieve details and status of a specific job | `application/json` |
| `GET` | `/jobs` | List all historical generation jobs | `application/json` |
| `DELETE` | `/admin/cleanup` | Delete completed jobs whose output files were removed | `application/json` |

---

### Request & Response Examples

#### 1. Submit Job (`POST /generate`)
**Form Parameters:**
- `product_name` *(string, required)*: Name of the product (e.g., `"Cyberpunk Sneakers"`)
- `description` *(string, required)*: Detailed description of visual traits
- `reference_image` *(file, optional)*: Image file used for image-to-image guidance

**Sample Response:**
```json
{
  "id": "e4a5c6d7-8901-2345-6789-abcdef012345",
  "product_name": "Cyberpunk Sneakers",
  "description": "Futuristic neon sneakers on a dark street",
  "generated_prompt": null,
  "status": "pending",
  "reference_image_path": "/static/uploads/a1b2c3d4.png",
  "result_image_path": null,
  "error_message": null,
  "created_at": "2026-07-27T23:00:00Z",
  "updated_at": "2026-07-27T23:00:00Z"
}
```

#### 2. Get Job Status (`GET /jobs/{job_id}`)
**Sample Response:**
```json
{
  "id": "e4a5c6d7-8901-2345-6789-abcdef012345",
  "product_name": "Cyberpunk Sneakers",
  "description": "Futuristic neon sneakers on a dark street",
  "generated_prompt": "High-tech futuristic sneakers with glowing blue neon accents...",
  "status": "completed",
  "reference_image_path": "/static/uploads/a1b2c3d4.png",
  "result_image_path": "/static/results/f9e8d7c6.png",
  "error_message": null,
  "created_at": "2026-07-27T23:00:00Z",
  "updated_at": "2026-07-27T23:00:25Z"
}
```

---

## 🎨 ComfyUI Integration Guide

To connect a live ComfyUI instance:

1. **Export Workflow as API JSON:**
   In ComfyUI UI, navigate to `Setting` → Enable `Dev mode Options`, then click `Save (API Format)` and save as `app/comfyui_workflow_api.json`.

2. **Map Node IDs:**
   Open `app/services/comfyui_client.py` and ensure `NODE_IDS` match your exported JSON keys:
   ```python
   NODE_IDS = {
       "positive_prompt": "2",  # Node ID for CLIPTextEncode (positive prompt)
       "negative_prompt": "3",  # Node ID for CLIPTextEncode (negative prompt)
       "load_image": "1",       # Node ID for LoadImage (reference image)
       "save_image": "5",       # Node ID for SaveImage / PreviewImage
   }
   ```

3. **Expose ComfyUI via Tunnel:**
   Run ngrok or Cloudflare tunnel pointing to your ComfyUI port (default `8188`):
   ```bash
   ngrok http 8188
   ```
   Set `COMFYUI_BASE_URL` in `.env` to the tunnel URL.

---

## 🌐 Public Deployment (Free Hosting)

### Deploying to Render
1. Push repository to GitHub.
2. Create a **PostgreSQL Database** on Render (Free tier) and copy internal `DATABASE_URL`.
3. Create a **Web Service** on Render:
   - Environment: `Docker`
   - Set environment variables: `DATABASE_URL`, `GEMINI_API_KEY`, `COMFYUI_BASE_URL`.
4. Deploy service. App dashboard will be accessible at `https://<your-app>.onrender.com/static/index.html`.

---

## 📄 License

Distributed under the MIT License. See `LICENSE` for details.
