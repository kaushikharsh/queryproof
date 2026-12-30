"""The website: python -m queryproof.web, then open http://localhost:8000. For this computer only: it has no sign-in."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import partial
from pathlib import Path
from threading import Lock

import psycopg
import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from queryproof import demo as demo_mode
from queryproof.agent import Agent, Run
from queryproof.db import WEB_SHOP, apply_index, copy_shop, open_saved_runs
from queryproof.guard import UnsafeSQL, check_query
from queryproof.inspector import Inspector
from queryproof.library import Library
from queryproof.model import load_embedder, load_model
from queryproof.prover import Prover

BUILT = Path(__file__).parent.parent / "web" / "dist"
WORKERS = 2
MAX_ACTIVE = 5
HEADERS = {"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                      "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


class NewRun(BaseModel):
    query: str = Field(min_length=1, max_length=20_000)


class Decision(BaseModel):
    approved: bool
    fix_hash: str


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


class _Runner:
    """Works on runs in the background, so a page can show each step as it happens."""

    def __init__(self, agent: Agent):
        self._agent = agent
        self._pool = ThreadPoolExecutor(WORKERS)
        self._lock = Lock()
        self._active: set[str] = set()
        self._broken: dict[str, str] = {}

    def begin(self, query: str) -> Run:
        with self._lock:
            if len(self._active) >= MAX_ACTIVE:
                raise Problem(429, "busy", f"{MAX_ACTIVE} queries are already being worked on. Try again when one finishes.")
            run = self._agent.begin(query)
            self._work_on(run.id)
        return run

    def get(self, run_id: str) -> dict:
        try:
            run = self._agent.get(run_id)
        except KeyError as error:
            raise Problem(404, "not_found", "There is no such run. Start a new one.") from error
        if run.status in ("running", "applying"):
            with self._lock:
                if run_id in self._broken:
                    return asdict(run) | {"status": "failed", "reason": self._broken[run_id]}
                if run_id not in self._active:  # the server restarted halfway
                    self._work_on(run_id)
        return asdict(run)

    def decide(self, run_id: str, approved: bool, fix_hash: str) -> dict:
        self.get(run_id)
        with self._lock:  # two quick clicks must not both count
            try:
                return asdict(self._agent.decide(run_id, approved, fix_hash))
            except ValueError as error:
                raise Problem(409, "cannot_decide", str(error)) from error
            except psycopg.Error as error:
                self._broken[run_id] = "You approved the fix, but the database could not apply it. Start a new run to try again."
                raise Problem(500, "not_applied", self._broken[run_id]) from error

    def _work_on(self, run_id: str) -> None:
        self._active.add(run_id)
        self._pool.submit(self._finish, run_id)

    def _finish(self, run_id: str) -> None:
        try:
            self._agent.resume(run_id)
        except Exception as error:  # the page must hear about any fault; its text may hold data, so only its type is shown
            self._broken[run_id] = f"The run stopped because of a fault ({type(error).__name__}). Check that the database is running."
        finally:
            with self._lock:
                self._active.discard(run_id)


def create_app(agent: Agent, model_name: str, *, demo: bool) -> FastAPI:
    app = FastAPI(title="QueryProof", docs_url=None, redoc_url=None, openapi_url=None)
    # Refusing other host names stops a hostile web page from reaching this server under its own name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    runner = _Runner(agent)

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(Problem)
    async def problem(request: Request, error: Problem):
        return _error(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        return _error(422, "invalid", "Enter one SELECT query of at most 20,000 characters.")

    @app.get("/api/settings")
    def settings() -> dict:
        return {"model": model_name, "demo": demo}

    @app.get("/api/samples")
    def samples() -> list[dict]:
        return [{"title": s.title, "about": s.about, "query": s.query, "ends": s.ends,
                 "tests": sum(name == "propose_fix" for name, _ in s.script)} for s in demo_mode.SAMPLES]

    @app.post("/api/runs", status_code=201)
    def begin(new: NewRun) -> dict:
        try:
            query = check_query(new.query)
        except UnsafeSQL as error:
            raise Problem(422, "refused", str(error)) from error
        if demo and not demo_mode.knows(query):
            raise Problem(422, "demo_only", "Demo mode only has suggestions for the sample queries. Pick one, or add an AI key to use your own.")
        return asdict(runner.begin(query))

    @app.get("/api/runs/{run_id}")
    def get(run_id: str) -> dict:
        return runner.get(run_id)

    @app.post("/api/runs/{run_id}/decision")
    def decide(run_id: str, decision: Decision) -> dict:
        return runner.decide(run_id, decision.approved, decision.fix_hash)

    if BUILT.exists():
        app.mount("/assets", StaticFiles(directory=BUILT / "assets"))

        @app.get("/")
        @app.get("/docs")
        def page() -> FileResponse:
            return FileResponse(BUILT / "index.html")

    return app


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers=HEADERS)


def main() -> None:
    model, price = load_model()
    demo = isinstance(model, demo_mode.DemoModel)
    embedder = (demo_mode.NoEmbedder(), "none") if demo else load_embedder()
    library = Library(*embedder, origin="demo" if demo else "approved")
    copy_shop(WEB_SHOP)
    if not BUILT.exists():
        print("The pages are not built yet. Run: npm --prefix web install && npm --prefix web run build")
    with open_saved_runs() as saved:
        agent = Agent(model, price, Prover(database=WEB_SHOP), Inspector(database=WEB_SHOP),
                      partial(apply_index, database=WEB_SHOP), PostgresSaver(saved), library)
        uvicorn.run(create_app(agent, price.name, demo=demo), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
