from contextlib import asynccontextmanager
import logging
from pathlib import Path
import sqlite3

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ai_writing import router as ai_router
from database import initialize_database
from manage_posts import router as manage_router
from uploads import LIMIT
from uploads import router as uploads_router
from linkedin_auth import CALLBACK_PATH
from linkedin_auth import router as linkedin_router
from posts import router as posts_router
from scheduler import start_scheduler


logger = logging.getLogger(__name__)


def skip_oauth_callback_access_log(record: logging.LogRecord) -> bool:
    return CALLBACK_PATH not in record.getMessage()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("apscheduler.executors").setLevel(logging.WARNING)
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.addFilter(skip_oauth_callback_access_log)
    try:
        try:
            await run_in_threadpool(initialize_database)
        except sqlite3.Error:
            logger.error("Could not initialize SQLite. Application startup stopped.")
            raise RuntimeError("Could not initialize the database.") from None

        scheduler = start_scheduler()
        try:
            yield
        finally:
            await run_in_threadpool(scheduler.shutdown, wait=True)
    finally:
        access_logger.removeFilter(skip_oauth_callback_access_log)


app = FastAPI(title="LinkedIn Post Scheduler", lifespan=lifespan)
app.include_router(linkedin_router)
app.include_router(posts_router)
app.include_router(manage_router)
app.include_router(uploads_router)
app.include_router(ai_router)

FRONTEND_PATH = Path(__file__).with_name("frontend")
app.mount("/assets", StaticFiles(directory=FRONTEND_PATH / "assets"), name="assets")


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(FRONTEND_PATH / "index.html")


@app.middleware("http")
async def limit_upload_request(request: Request, call_next):
    if request.method == "POST" and request.url.path.endswith("/attachments"):
        size = request.headers.get("content-length", "")
        if not size.isascii() or not size.isdigit() or len(size) > 10 or int(size) > LIMIT + 65536:
            return JSONResponse({"detail": "Each upload must be 25 MB or smaller."}, status_code=413)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def handle_invalid_request(request: Request, exc: RequestValidationError):
    if request.method == "POST" and request.url.path == "/posts":
        logger.warning("Rejected post submission with invalid input.")
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(sqlite3.Error)
async def handle_database_error(request: Request, exc: sqlite3.Error):
    logger.error("A database operation failed while handling an API request.")
    return JSONResponse(
        {"detail": "Database operation failed. Try again later."},
        status_code=503,
    )


@app.get("/")
def health_check():
    return {"status": "ok"}
