import os
import shutil
import uuid
import time
import logging
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("glitrai")

from .database import Base, engine, get_db
from .models import Job, JobStatus
from .schemas import JobOut
from .services.prompt_gen import generate_image_prompt
from .services.image_gen import generate_image as generate_image_mock

try:
    from .services.comfyui_client import generate_image as generate_image_comfyui
except Exception:
    generate_image_comfyui = None


def generate_image(prompt: str, reference_image_path: str | None = None) -> str:
    """Uses the real ComfyUI instance if COMFYUI_BASE_URL is configured,
    otherwise falls back to the mock placeholder generator."""
    comfyui_url = os.getenv("COMFYUI_BASE_URL", "").strip()
    if comfyui_url and generate_image_comfyui:
        logger.info(f"[ImageGen] Using ComfyUI at: {comfyui_url}")
        logger.info(f"[ImageGen] Prompt (first 100 chars): {prompt[:100]}...")
        logger.info(f"[ImageGen] Reference image: {reference_image_path or 'None'}")
        try:
            start = time.time()
            result = generate_image_comfyui(prompt, reference_image_path)
            elapsed = time.time() - start
            logger.info(f"[ImageGen] ✅ ComfyUI succeeded in {elapsed:.1f}s → {result}")
            return result
        except Exception as e:
            logger.error(f"[ImageGen] ❌ ComfyUI FAILED: {type(e).__name__}: {e}")
            if os.getenv("COMFYUI_ALLOW_MOCK_FALLBACK", "").lower() == "true":
                logger.info(f"[ImageGen] COMFYUI_ALLOW_MOCK_FALLBACK is true → falling back to mock generator...")
                result = generate_image_mock(prompt, reference_image_path)
                return result
            raise
    else:
        if not comfyui_url:
            logger.info(f"[ImageGen] COMFYUI_BASE_URL is empty/unset → using mock generator")
        elif not generate_image_comfyui:
            logger.warning(f"[ImageGen] comfyui_client failed to import → using mock generator")
        result = generate_image_mock(prompt, reference_image_path)
        logger.info(f"[ImageGen] Mock generated → {result}")
        return result


Base.metadata.create_all(bind=engine)

app = FastAPI(title="GlitrAI Mini Content Engine")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
UPLOADS_DIR = os.path.join(STATIC_DIR, "uploads")
RESULTS_DIR = os.path.join(STATIC_DIR, "results")
os.makedirs(UPLOADS_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _result_image_exists(result_image_path: str | None) -> bool:
    """Check whether a result image file actually exists on disk."""
    if not result_image_path:
        return False
    # result_image_path is e.g. "/static/results/abc123.png"
    relative = result_image_path.lstrip("/").replace("static/", "", 1)
    full_path = os.path.join(STATIC_DIR, relative)
    return os.path.isfile(full_path)


def _cleanup_stale_jobs(db: Session) -> int:
    """Delete completed jobs whose result image file no longer exists on disk.
    Returns the number of deleted jobs."""
    stale_jobs = (
        db.query(Job)
        .filter(Job.status == JobStatus.completed)
        .filter(Job.result_image_path.isnot(None))
        .all()
    )
    deleted = 0
    for job in stale_jobs:
        if not _result_image_exists(job.result_image_path):
            db.delete(job)
            deleted += 1
    if deleted:
        db.commit()
    return deleted


def process_job(job_id: str, db_session_factory):
    """Runs in the background: prompt generation -> image generation -> save."""
    logger.info(f"[Job {job_id[:8]}] ▶ Starting job processing")
    job_start = time.time()
    db: Session = db_session_factory()
    try:
        job = db.query(Job).filter(Job.id == uuid.UUID(job_id)).first()
        if not job:
            logger.error(f"[Job {job_id[:8]}] Job not found in database!")
            return

        logger.info(f"[Job {job_id[:8]}] Product: '{job.product_name}'")
        logger.info(f"[Job {job_id[:8]}] Description: '{job.description[:80]}...'")
        logger.info(f"[Job {job_id[:8]}] Reference image: {job.reference_image_path or 'None'}")

        job.status = JobStatus.processing
        db.commit()

        # Step 1: Generate prompt via Gemini
        logger.info(f"[Job {job_id[:8]}] Step 1/2: Generating prompt via Gemini...")
        prompt_start = time.time()
        prompt = generate_image_prompt(job.product_name, job.description)
        logger.info(f"[Job {job_id[:8]}] Prompt generated in {time.time()-prompt_start:.1f}s")
        logger.info(f"[Job {job_id[:8]}] Generated prompt: '{prompt[:120]}...'")
        job.generated_prompt = prompt
        db.commit()

        # Step 2: Generate image
        logger.info(f"[Job {job_id[:8]}] Step 2/2: Generating image...")
        img_start = time.time()
        result_path = generate_image(prompt, job.reference_image_path)
        logger.info(f"[Job {job_id[:8]}] Image generated in {time.time()-img_start:.1f}s")

        # Verify the file actually exists
        if _result_image_exists(result_path):
            logger.info(f"[Job {job_id[:8]}] ✅ Result file verified on disk: {result_path}")
        else:
            logger.error(f"[Job {job_id[:8]}] ⚠️ Result path returned but file NOT found on disk: {result_path}")

        job.result_image_path = result_path
        job.status = JobStatus.completed
        db.commit()

        total = time.time() - job_start
        logger.info(f"[Job {job_id[:8]}] ✅ COMPLETED in {total:.1f}s → {result_path}")
    except Exception as e:
        logger.error(f"[Job {job_id[:8]}] ❌ FAILED: {type(e).__name__}: {e}", exc_info=True)
        job = db.query(Job).filter(Job.id == uuid.UUID(job_id)).first()
        if job:
            job.status = JobStatus.failed
            job.error_message = str(e)
            db.commit()
    finally:
        db.close()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/generate", response_model=JobOut)
def create_job(
    background_tasks: BackgroundTasks,
    product_name: str = Form(...),
    description: str = Form(...),
    reference_image: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    reference_image_path = None
    if reference_image is not None:
        ext = os.path.splitext(reference_image.filename)[1] or ".png"
        fname = f"{uuid.uuid4().hex}{ext}"
        dest = os.path.join(UPLOADS_DIR, fname)
        with open(dest, "wb") as f:
            shutil.copyfileobj(reference_image.file, f)
        reference_image_path = f"/static/uploads/{fname}"

    job = Job(
        product_name=product_name,
        description=description,
        reference_image_path=reference_image_path,
        status=JobStatus.pending,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    from .database import SessionLocal
    background_tasks.add_task(process_job, str(job.id), SessionLocal)

    return job


@app.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db)):
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid job id")
    job = db.query(Job).filter(Job.id == job_uuid).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/jobs", response_model=list[JobOut])
def list_jobs(db: Session = Depends(get_db)):
    return db.query(Job).order_by(Job.created_at.desc()).all()


@app.delete("/admin/cleanup")
def cleanup_stale_jobs(db: Session = Depends(get_db)):
    """Remove completed jobs whose result images no longer exist on disk."""
    deleted = _cleanup_stale_jobs(db)
    return {"deleted": deleted}


@app.on_event("startup")
def startup_cleanup():
    """Auto-clean orphaned jobs on every server start and log config."""
    # Log configuration so you can verify env vars reached the container
    comfyui_url = os.getenv("COMFYUI_BASE_URL", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    logger.info("=" * 60)
    logger.info("GlitrAI Content Engine — Startup")
    logger.info("=" * 60)
    logger.info(f"  COMFYUI_BASE_URL : {comfyui_url or '(not set — will use mock generator)'}")
    logger.info(f"  GEMINI_API_KEY   : {'***' + gemini_key[-4:] if len(gemini_key) > 4 else '(not set — will use fallback prompts)'}")
    logger.info(f"  ComfyUI client   : {'loaded ✅' if generate_image_comfyui else 'NOT loaded ❌ (import failed)'}")
    logger.info(f"  Results dir      : {RESULTS_DIR}")
    logger.info(f"  Results on disk  : {len([f for f in os.listdir(RESULTS_DIR) if not f.startswith('.')])} file(s)")
    logger.info("=" * 60)

    from .database import SessionLocal
    db = SessionLocal()
    try:
        deleted = _cleanup_stale_jobs(db)
        if deleted:
            logger.info(f"[Startup] Cleaned {deleted} stale job(s) with missing result images.")
        else:
            logger.info("[Startup] No stale jobs found — all clean.")
    finally:
        db.close()
