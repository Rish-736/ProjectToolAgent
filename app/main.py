"""The web application. Start it with: python -m app"""

import json
import logging
import tempfile
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlsplit

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import config, hosted, storage
from app.ai.providers import AiError, AiProvider, configured_provider
from app.ai.reviewer import number_pieces, picture_pages, review_documents
from app.analysis.architecture_analyzer import visible_excerpts
from app.analysis.conflict_detector import KEEP_ALL
from app.discovery.engine import discover
from app.execution import test_runner, testing
from app.discovery.web import Web
from app.evaluation.ranking import evaluate
from app.execution.repository_inspector import FolderError
from app.ingestion.document_processor import max_bytes, process_document
from app.ingestion.errors import DocumentError
from app.models.document import DocKind, ParsedDocument
from app.models.project import ProjectAnalysis
from app.models.recommendation import Assistant, Evaluation, Verdict
from app.models.setup import SetupPlan, System
from app.reporting.final_report import REPORT_NAME, build_report
from app.reporting.report_generator import build_setup_guide
from app.setup.plugins import package_names, plugin_cards
from app.setup.planner import is_selected, plan_setup, selection_key

log = logging.getLogger(__name__)

app = FastAPI(title="ProjectToolAgent", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(hosted.HostedStorage)
# Only this computer may use the app, even if a website tries to reach it through the browser.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"] if config.HOSTED else ["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=config.FRONTEND_DIR / "static"), name="static")
templates = Jinja2Templates(directory=config.FRONTEND_DIR / "templates")
templates.env.globals.update(
    KEEP_ALL=KEEP_ALL,
    visible_excerpts=visible_excerpts,
    max_pdf_mb=config.MAX_PDF_MB,
    max_md_mb=config.MAX_MD_MB,
    context_filename=config.CONTEXT_FILENAME,
    config=config,
    repo="https://github.com/Rish-736/ProjectToolAgent",
)

Upload = Annotated[UploadFile | None, File()]
WENT_WRONG = "Something went wrong. " + (
    "Try again in a minute." if config.HOSTED else "The details are in the window where you started the app."
)


class OnlyLocal(Exception):
    """This action needs the user's own computer."""


def only_local() -> None:
    if config.HOSTED:
        raise OnlyLocal


@app.middleware("http")
async def protect(request: Request, call_next):  # noqa: ANN001, ANN201
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"message": "This request came from another website and was blocked."}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if config.HOSTED and request.url.path.startswith("/projects"):
        # The address of a project is its key, so it must not end up in caches or search engines.
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.exception_handler(FileNotFoundError)
def not_found(request: Request, _: FileNotFoundError) -> HTMLResponse:
    return templates.TemplateResponse(request, "not_found.html", status_code=404)


@app.exception_handler(OnlyLocal)
def not_on_website(_: Request, __: OnlyLocal) -> JSONResponse:
    return JSONResponse({"message": "This works only in the version on your own computer."}, 403)


def _read_uploads(
    uploads: dict[DocKind, UploadFile | None], image_dir: Path
) -> tuple[dict[DocKind, ParsedDocument], dict[str, str]]:
    """Return the documents that worked, and a message for each one that did not."""
    documents: dict[DocKind, ParsedDocument] = {}
    errors: dict[str, str] = {}
    for kind, upload in uploads.items():
        if upload is None or not upload.filename:
            continue
        try:
            data = upload.file.read(max_bytes(kind) + 1)
            documents[kind] = process_document(data, upload.filename, kind, image_dir)
        except DocumentError as exc:
            errors[kind.value] = str(exc)
        except Exception:
            log.exception("Unexpected problem while reading the %s", kind.label)
            errors[kind.value] = (
                "This file could not be read. Try saving the file again, or upload another copy."
                + ("" if config.HOSTED else " The details are in the window where you started the app.")
            )
    return documents, errors


def _handle_upload(project_id: str, existing: list[ParsedDocument], uploads: dict[DocKind, UploadFile | None]) -> JSONResponse:
    with tempfile.TemporaryDirectory() as temp:
        images = Path(temp) / "pages"
        new, errors = _read_uploads(uploads, images)
        if errors:
            return JSONResponse({"errors": errors}, 400)
        if not new:
            return JSONResponse({"message": "Choose at least one document first."}, 400)
        documents = [d for d in existing if d.kind not in new] + list(new.values())
        storage.save(project_id, documents, images if DocKind.ARCHITECTURE in new else None)
    return JSONResponse({"redirect": f"/projects/{project_id}", "next": f"/projects/{project_id}/plugins"})


@app.get("/")
def home(request: Request) -> HTMLResponse:
    prompt = config.PROMPT_FILE.read_text(encoding="utf-8")
    return templates.TemplateResponse(request, "home.html", {"prompt": prompt, "projects": storage.list_projects()})


@app.post("/projects/{project_id}/delete")
def delete_project(project_id: str) -> RedirectResponse:
    storage.load_rules_only(project_id)  # stop here if there is no such project
    if job := test_runner.current(project_id):
        job.stop()
        job.thread.join(30)
    storage.delete_project(project_id)
    return RedirectResponse("/", 303)


@app.post("/projects")
def create_project(
    request: Request, architecture: Upload = None, testing: Upload = None, context: Upload = None
) -> JSONResponse:
    uploads = {DocKind.ARCHITECTURE: architecture, DocKind.TESTING: testing, DocKind.CONTEXT: context}
    project_id = storage.new_id()
    response = _handle_upload(project_id, [], uploads)
    if config.HOSTED and response.status_code == 200:
        # The website runs on Linux, so ask the browser which commands the visitor needs.
        system = System.WINDOWS if "Windows" in request.headers.get("user-agent", "") else System.UNIX
        storage.save_setup_choices(project_id, storage.SetupChoices(system=system))
    return response


@app.get("/cleanup")
async def clean_up() -> JSONResponse:
    """Vercel opens this once a day. It can only delete what has expired, so anyone may call it."""
    if not config.HOSTED:
        raise FileNotFoundError("cleanup")
    return JSONResponse({"deleted": await hosted.remove_old()})


@app.post("/projects/{project_id}/documents")
def add_documents(
    project_id: str, architecture: Upload = None, testing: Upload = None, context: Upload = None
) -> JSONResponse:
    uploads = {DocKind.ARCHITECTURE: architecture, DocKind.TESTING: testing, DocKind.CONTEXT: context}
    return _handle_upload(project_id, storage.load_documents(project_id), uploads)


@app.get("/projects/{project_id}")
def show_project(request: Request, project_id: str) -> HTMLResponse:
    analysis = storage.load(project_id)
    documents = storage.load_documents(project_id)
    provider, problem = _provider()
    values = {
        "a": analysis,
        "provider": provider,
        "ai_problem": problem,
        # Four characters for each token is the usual rough estimate for English.
        "tokens": len(number_pieces(documents)[1]) // 4,
        "pictures": len(picture_pages(documents)),
    }
    return templates.TemplateResponse(request, "project.html", values)


@app.get("/projects/{project_id}/plugins")
def show_plugins(request: Request, project_id: str) -> HTMLResponse:
    """The page that opens after an upload: only the plugins and how to install them."""
    analysis, evaluation = storage.load(project_id), _evaluation(project_id)
    system = storage.load_setup_choices(project_id).system
    values = {
        "a": analysis,
        "cards": plugin_cards(analysis, evaluation, system) if evaluation else None,
        "packages": package_names(evaluation) if evaluation else [],
        "outdated": storage.load_discovery(project_id)[1],
        "open": [c for c in analysis.open_conflicts if c.subject in ("technology", "use", "version")],
        "all_assistants": list(Assistant),
        "assistants": storage.load_assistants(project_id),
    }
    return templates.TemplateResponse(request, "plugins.html", values)


def _provider() -> tuple[AiProvider | None, str]:
    if config.HOSTED:
        return None, ""  # strangers must not spend the owner's AI credit
    try:
        return configured_provider(), ""
    except AiError as exc:
        return None, str(exc)


@app.post("/projects/{project_id}/ai")
def run_ai(
    project_id: str, agree: Annotated[str, Form()] = "", pictures: Annotated[str, Form()] = ""
) -> JSONResponse:
    analysis, documents = storage.load_rules_only(project_id), storage.load_documents(project_id)
    provider, problem = _provider()
    if provider is None:
        return JSONResponse({"message": problem or "AI is not set up yet."}, 400)
    if agree != "yes":
        return JSONResponse({"message": "Tick the first box to agree before anything is sent."}, 400)
    try:
        review = review_documents(documents, analysis, provider, storage.pages_folder(project_id) if pictures == "yes" else None)
    except AiError as exc:
        return JSONResponse({"message": str(exc)}, 502)
    except Exception:
        log.exception("Unexpected problem during the AI analysis")
        return JSONResponse({"message": WENT_WRONG}, 500)
    storage.save_review(project_id, review)
    return JSONResponse({"redirect": f"/projects/{project_id}#ai"})


@app.post("/projects/{project_id}/ai/remove")
def remove_ai(project_id: str) -> RedirectResponse:
    storage.delete_review(project_id)
    return RedirectResponse(f"/projects/{project_id}#ai", 303)


@app.get("/projects/{project_id}/tools")
def show_tools(request: Request, project_id: str) -> HTMLResponse:
    analysis = storage.load(project_id)
    discovery, outdated = storage.load_discovery(project_id)
    values = {
        "a": analysis,
        "d": discovery,
        "outdated": outdated,
        "e": _evaluation(project_id),
        "V": Verdict,
        "all_assistants": list(Assistant),
        "assistants": storage.load_assistants(project_id),
    }
    return templates.TemplateResponse(request, "tools.html", values)


def _evaluation(project_id: str) -> Evaluation | None:
    """None before the first search. Made fresh each time, so it always fits the latest answers."""
    discovery, _ = storage.load_discovery(project_id)
    if discovery is None:
        return None
    return evaluate(storage.load(project_id), discovery, storage.load_assistants(project_id))


@app.post("/projects/{project_id}/assistants")
def choose_assistants(
    project_id: str, assistant: Annotated[list[Assistant] | None, Form()] = None, page: Annotated[str, Form()] = ""
) -> RedirectResponse:
    storage.load_rules_only(project_id)  # stop here if there is no such project
    storage.save_assistants(project_id, assistant or [])
    return RedirectResponse(f"/projects/{project_id}/{'plugins' if page == 'plugins' else 'tools'}", 303)


@app.post("/projects/{project_id}/tools")
def find_tools(project_id: str) -> JSONResponse:
    analysis = storage.load(project_id)
    web = Web()
    try:
        storage.save_discovery(project_id, discover(analysis, web))
    except Exception:
        log.exception("Unexpected problem during tool discovery")
        return JSONResponse({"message": WENT_WRONG}, 500)
    finally:
        web.close()
    return JSONResponse({"redirect": f"/projects/{project_id}/tools"})


@app.get("/projects/{project_id}/tools/json")
def download_tools(project_id: str) -> Response:
    discovery, _ = storage.load_discovery(project_id)
    evaluation = _evaluation(project_id)
    if discovery is None or evaluation is None:
        raise FileNotFoundError("discovery.json")
    result = {
        "searched": discovery.created.isoformat(),
        "evaluation": evaluation.model_dump(mode="json"),
        "not_looked_up": [x.model_dump() for x in discovery.left_out],
    }
    return _download(json.dumps(result, indent=2, ensure_ascii=False), "tool_recommendations.json", "application/json")


def _setup(project_id: str) -> SetupPlan | None:
    evaluation = _evaluation(project_id)
    if evaluation is None:
        return None
    choices = storage.load_setup_choices(project_id)
    return plan_setup(storage.load(project_id), evaluation, choices.tools, choices.system)


@app.get("/projects/{project_id}/setup")
def show_setup(request: Request, project_id: str) -> HTMLResponse:
    analysis, evaluation = storage.load(project_id), _evaluation(project_id)
    choices = storage.load_setup_choices(project_id)
    offered = evaluation.pick(Verdict.ESSENTIAL, Verdict.RECOMMENDED, Verdict.OPTIONAL, planned=False) if evaluation else []
    values = {
        "a": analysis,
        "plan": _setup(project_id),
        "outdated": storage.load_discovery(project_id)[1],
        "offered": [(selection_key(r.candidate), r, is_selected(r, choices.tools)) for r in offered],
        "systems": list(System),
    }
    return templates.TemplateResponse(request, "setup.html", values)


@app.post("/projects/{project_id}/setup")
def choose_setup(
    project_id: str, system: Annotated[System, Form()], tool: Annotated[list[str] | None, Form()] = None
) -> RedirectResponse:
    evaluation = _evaluation(project_id)
    if evaluation is not None:
        keys = [selection_key(r.candidate) for r in evaluation.items if not r.planned]
        tools = {key: key in (tool or []) for key in keys}
        storage.save_setup_choices(project_id, storage.SetupChoices(system=system, tools=tools))
    return RedirectResponse(f"/projects/{project_id}/setup", 303)


@app.get("/projects/{project_id}/setup/guide")
def download_guide(project_id: str) -> Response:
    plan = _setup(project_id)
    if plan is None:
        raise FileNotFoundError("setup")
    return _download(build_setup_guide(storage.load(project_id).name, plan), "SETUP_GUIDE.md", "text/markdown; charset=utf-8")


@app.get("/projects/{project_id}/setup/files/{number}")
def download_setup_file(project_id: str, number: int) -> Response:
    plan = _setup(project_id)
    files = list(plan.files.items()) if plan else []
    if not 0 <= number < len(files):
        raise FileNotFoundError(str(number))
    name, content = files[number]
    return _download(content, name.rsplit("/", 1)[-1], "text/plain; charset=utf-8")


def _tested(project_id: str) -> ProjectAnalysis:
    """The analysis with the real status of each test, as far as a project folder is connected."""
    return testing.view(project_id).analysis


@app.get("/projects/{project_id}/testing")
def show_testing(request: Request, project_id: str, error: str = "") -> HTMLResponse:
    view = testing.view(project_id)
    messages = {"changed": "The command has changed since the page was opened. Look at it again.", "busy": "Tests are already running."}
    return templates.TemplateResponse(request, "testing.html", {"a": view.analysis, "v": view, "error": messages.get(error, "")})


@app.post("/projects/{project_id}/testing/folder", dependencies=[Depends(only_local)])
def connect_folder(
    request: Request, project_id: str, folder: Annotated[str, Form()] = "", trust: Annotated[str, Form()] = ""
) -> Response:
    try:
        testing.connect(project_id, folder, trust == "yes")
    except FolderError as exc:
        view = testing.view(project_id)
        values = {"a": view.analysis, "v": view, "folder_error": str(exc), "typed": folder}
        return templates.TemplateResponse(request, "testing.html", values, status_code=400)
    return _to_testing(project_id)


@app.post("/projects/{project_id}/testing/run", dependencies=[Depends(only_local)])
def run_tests(project_id: str, approved: Annotated[list[str] | None, Form()] = None) -> RedirectResponse:
    problem = testing.run(project_id, approved or [])
    return _to_testing(project_id, f"?error={problem}" if problem else "")


@app.post("/projects/{project_id}/testing/stop", dependencies=[Depends(only_local)])
def stop_tests(project_id: str) -> RedirectResponse:
    testing.stop(project_id)
    return _to_testing(project_id)


@app.get("/projects/{project_id}/testing/status")
def testing_status(project_id: str) -> JSONResponse:
    storage.folder(project_id)
    return JSONResponse(testing.progress(project_id))


@app.post("/projects/{project_id}/testing/link", dependencies=[Depends(only_local)])
def link_test(
    project_id: str, test: Annotated[str, Form()], result: Annotated[str, Form()] = "", keep: Annotated[str, Form()] = "yes"
) -> RedirectResponse:
    testing.link(project_id, test, result, keep == "yes")
    return _to_testing(project_id, "#documented")


@app.post("/projects/{project_id}/testing/manual")
def record_manual(
    project_id: str, test: Annotated[str, Form()], outcome: Annotated[str, Form()], note: Annotated[str, Form()] = ""
) -> RedirectResponse:
    testing.record_manual(project_id, test, outcome, note)
    return _to_testing(project_id, "#documented")


@app.get("/projects/{project_id}/testing/plan")
def download_test_plan(project_id: str) -> Response:
    plan = json.dumps(testing.test_plan(project_id), indent=2, ensure_ascii=False)
    return _download(plan, "test_plan.json", "application/json")


def _to_testing(project_id: str, rest: str = "") -> RedirectResponse:
    return RedirectResponse(f"/projects/{project_id}/testing{rest}", 303)


@app.post("/projects/{project_id}/answers")
def answer_conflict(
    project_id: str, key: Annotated[str, Form()], answer: Annotated[str, Form()] = ""
) -> RedirectResponse:
    conflict = next((c for c in storage.load(project_id).conflicts if c.key == key), None)
    if conflict and (not answer or answer == KEEP_ALL or answer in [o.label for o in conflict.options]):
        storage.save_answer(project_id, key, answer or None)
    return RedirectResponse(f"/projects/{project_id}#disagreements", 303)


def _download(content: str, filename: str, media_type: str) -> Response:
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    return Response(content, media_type=media_type, headers=headers)


@app.get("/projects/{project_id}/report")
def download_report(project_id: str) -> Response:
    discovery, _ = storage.load_discovery(project_id)
    report = build_report(testing.view(project_id), discovery, _evaluation(project_id), _setup(project_id))
    return _download(report, REPORT_NAME, "text/markdown; charset=utf-8")


@app.get("/projects/{project_id}/json")
def download_json(project_id: str) -> Response:
    return _download(
        _tested(project_id).model_dump_json(indent=2), "project_analysis.json", "application/json"
    )


@app.get("/projects/{project_id}/pages/{number}")
def page_image(project_id: str, number: int) -> FileResponse:
    path = storage.folder(project_id) / "pages" / f"page-{number}.png"
    if not path.is_file():
        raise FileNotFoundError(path)
    return FileResponse(path, media_type="image/png")
