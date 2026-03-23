"""Ressist API: resume and cover letter generation."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import experience, profiles, cover_letter, resume, generate, generated_docs, job_postings
from app.weaviate_client import shutdown_weaviate


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    shutdown_weaviate()


app = FastAPI(
    title="Ressist",
    description="Resume Assist: tailored cover letters and resumes from your experience and job postings.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(experience.router)
app.include_router(profiles.router)
app.include_router(cover_letter.router)
app.include_router(resume.router)
app.include_router(generate.router)
app.include_router(generated_docs.router)
app.include_router(job_postings.router)


@app.get("/health")
def health():
    return {"status": "ok"}
