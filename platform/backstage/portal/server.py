"""Local zero-cost AtlasIDP Self-Service Developer Portal (Backstage-compatible).

Reads Backstage catalog definitions (`platform/backstage/catalog-entities.yaml`,
`applications/mlops-service/catalog-info.yaml`) and software template metadata
(`platform/templates/mlops-service/template.yaml`), exposes a web UI on port 7007,
and scaffolds real MLOps services from `platform/templates/mlops-service/skeleton/`.
"""

from __future__ import annotations

import hmac
import html
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from jinja2 import Environment, FileSystemLoader

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = REPO_ROOT / "platform" / "templates" / "mlops-service"
SKELETON_DIR = TEMPLATE_DIR / "skeleton"
CATALOG_ENTITIES_PATH = REPO_ROOT / "platform" / "backstage" / "catalog-entities.yaml"
REF_COMPONENT_PATH = REPO_ROOT / "applications" / "mlops-service" / "catalog-info.yaml"
DEFAULT_OUTPUT_BASE = REPO_ROOT / "generated-services"
CLOUD_OUTPUT_BASE = Path("/tmp/atlasidp-generated-services")
GITHUB_REPO_URL = "https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform"
GITHUB_PAGES_URL = "https://dhinak0210-pixel.github.io/multi-region-internal-developer-platform/"

VALID_ENVIRONMENTS = {"dev", "staging", "production"}
VALID_AWS_REGIONS = {"ap-south-1", "ap-southeast-2"}
VALID_APP_TYPES = {"inference-api", "batch-scoring"}
VALID_STRATEGIES = {"canary", "rolling"}
VALID_IAM_PROFILES = {"read-only-artifacts", "read-write-artifacts", "minimal-metrics"}
MAX_CLOUD_SCAFFOLD_DIRS = 50

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _is_cloud_runtime() -> bool:
    """Return True when running in a stateless PaaS container/serverless environment."""
    return bool(os.getenv("VERCEL") or os.getenv("RENDER") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def _portal_environment() -> str:
    """Resolve runtime portal environment label instead of hardcoding `atlasidp-local`."""
    override = os.getenv("PORTAL_ENV")
    if override:
        return override
    if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return "aws-lambda"
    if os.getenv("VERCEL"):
        return "vercel"
    if os.getenv("RENDER"):
        return "render"
    return "atlasidp-local"


def _get_output_base() -> Path:
    """Resolve a writable directory for scaffolded service previews."""
    override = os.getenv("ATLASIDP_OUTPUT_BASE")
    if override:
        return Path(override)
    if _is_cloud_runtime():
        return CLOUD_OUTPUT_BASE
    return DEFAULT_OUTPUT_BASE


def _parse_bool(value: str | bool, field_name: str) -> bool:
    """Parse boolean form strings strictly, rejecting arbitrary values."""
    if isinstance(value, bool):
        return value
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    raise HTTPException(
        status_code=400,
        detail=f"Invalid boolean value for {field_name}: {value!r}",
    )


def _rate_limit_per_min() -> int:
    try:
        return max(1, int(os.getenv("ATLASIDP_RATE_LIMIT_PER_MIN", "60")))
    except ValueError:
        return 60


def _reset_rate_limiter() -> None:
    """Clear in-memory sliding-window buckets (used in unit tests)."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(request: Request) -> None:
    """Apply sliding-window per-IP rate limiting cleanly using stdlib structures."""
    limit = _rate_limit_per_min()
    now = time.monotonic()
    cutoff = now - 60.0
    key = f"{_client_ip(request)}:{request.url.path}"
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({limit} requests/min). Retry shortly.",
                headers={"Retry-After": "60"},
            )
        bucket.append(now)


def _load_rbac_tokens() -> dict[str, dict[str, Any]]:
    """Load configured Bearer/API-key principals and roles from env vars."""
    tokens: dict[str, dict[str, Any]] = {}
    single_token = os.getenv("ATLASIDP_API_TOKEN", "").strip()
    if single_token:
        roles = [r.strip() for r in os.getenv("ATLASIDP_API_ROLES", "developer,platform-admin").split(",") if r.strip()]
        tokens[single_token] = {"subject": "api-token-user", "roles": set(roles)}
    raw_json = os.getenv("ATLASIDP_RBAC_TOKENS_JSON", "").strip()
    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                for tok, meta in parsed.items():
                    if isinstance(meta, dict):
                        roles = set(meta.get("roles", ["developer"]))
                        tokens[str(tok)] = {"subject": str(meta.get("subject", "token-user")), "roles": roles}
        except json.JSONDecodeError:
            pass
    return tokens


def _auth_mode() -> str:
    configured = bool(_load_rbac_tokens())
    explicit = os.getenv("ATLASIDP_AUTH_MODE", "").strip().lower()
    if configured or explicit == "enforced":
        return "enforced"
    return "demo-open"


def _extract_token(request: Request) -> str:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return request.headers.get("x-api-key", "").strip()


def _authenticate(request: Request, *, enforce: bool) -> dict[str, Any]:
    tokens = _load_rbac_tokens()
    if not tokens:
        if os.getenv("ATLASIDP_AUTH_MODE", "").strip().lower() == "enforced" and enforce:
            raise HTTPException(
                status_code=503,
                detail="Authentication is enforced but no ATLASIDP_API_TOKEN or ATLASIDP_RBAC_TOKENS_JSON is configured.",
            )
        return {"subject": "anonymous-demo", "roles": {"developer", "platform-admin"}, "authenticated": False}

    presented = _extract_token(request)
    if not presented:
        raise HTTPException(
            status_code=401,
            detail="Missing credentials. Supply 'Authorization: Bearer <token>' or 'X-API-Key'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    for expected, principal in tokens.items():
        if hmac.compare_digest(presented, expected):
            return {"subject": principal["subject"], "roles": principal["roles"], "authenticated": True}

    raise HTTPException(
        status_code=401,
        detail="Invalid API token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_scaffold_access(request: Request) -> dict[str, Any]:
    """Authenticate /api/scaffold callers when token auth or enforced mode is enabled."""
    return _authenticate(request, enforce=True)


def require_predict_access(request: Request) -> dict[str, Any]:
    """Authenticate /predict callers when explicit predict auth or enforced mode is enabled."""
    require_predict = _parse_bool(os.getenv("ATLASIDP_REQUIRE_AUTH_PREDICT", "false"), "ATLASIDP_REQUIRE_AUTH_PREDICT")
    if require_predict or _load_rbac_tokens():
        return _authenticate(request, enforce=True)
    return {"subject": "anonymous-demo", "roles": {"developer"}, "authenticated": False}


app = FastAPI(title="AtlasIDP Developer Portal", version="1.0.0")


def _load_catalog() -> list[dict[str, Any]]:
    entities: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    def _append_doc(doc: Any) -> None:
        if not isinstance(doc, dict):
            return
        name = str(doc.get("metadata", {}).get("name", ""))
        key = f"{doc.get('kind', '')}:{name}"
        if key in seen_names:
            return
        seen_names.add(key)
        entities.append(doc)

    if CATALOG_ENTITIES_PATH.exists():
        with CATALOG_ENTITIES_PATH.open("r", encoding="utf-8") as fh:
            for doc in yaml.safe_load_all(fh):
                _append_doc(doc)
    if REF_COMPONENT_PATH.exists():
        with REF_COMPONENT_PATH.open("r", encoding="utf-8") as fh:
            _append_doc(yaml.safe_load(fh))

    search_roots = [DEFAULT_OUTPUT_BASE]
    runtime_base = _get_output_base()
    if runtime_base != DEFAULT_OUTPUT_BASE:
        search_roots.append(runtime_base)
    for base in search_roots:
        if not base.exists():
            continue
        for cat_file in sorted(base.glob("*/catalog-info.yaml")):
            with cat_file.open("r", encoding="utf-8") as fh:
                _append_doc(yaml.safe_load(fh))
    return entities


SKIP_PARTS = {"__pycache__", ".pytest_cache", ".git", ".venv"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def _enforce_cloud_storage_budget(output_base: Path, target_dir: Path) -> None:
    """Prevent `/tmp` exhaustion in stateless cloud previews by bounding stored scaffolds."""
    if not _is_cloud_runtime() or not output_base.exists() or target_dir.exists():
        return
    existing = [p for p in output_base.iterdir() if p.is_dir()]
    if len(existing) >= MAX_CLOUD_SCAFFOLD_DIRS:
        oldest = min(existing, key=lambda p: p.stat().st_mtime)
        shutil.rmtree(oldest, ignore_errors=True)


def _render_skeleton(values: dict[str, Any], output_dir: Path) -> list[str]:
    terraform_enabled = bool(
        values.get("enable_s3_bucket")
        or values.get("enable_ecr_repository")
        or values.get("enable_iam_role")
    )
    if not terraform_enabled and (output_dir / "terraform").exists():
        shutil.rmtree(output_dir / "terraform")

    env = Environment(
        loader=FileSystemLoader(str(SKELETON_DIR)),
        variable_start_string="${{",
        variable_end_string="}}",
        block_start_string="{%",
        block_end_string="%}",
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    created_files: list[str] = []
    for src in sorted(SKELETON_DIR.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(SKELETON_DIR)
        if any(part in SKIP_PARTS for part in rel.parts) or src.suffix in SKIP_SUFFIXES:
            continue
        if rel.parts[0] == "terraform" and not terraform_enabled:
            continue
        rel_posix = rel.as_posix()
        dst = output_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        template = env.get_template(rel_posix)
        rendered = template.render(values=values)
        dst.write_text(rendered, encoding="utf-8")
        created_files.append(rel_posix)
    return created_files


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Return empty 204 for favicon requests."""
    return Response(status_code=204)


@app.get("/healthcheck")
def healthcheck() -> dict[str, str]:
    """Portal liveness endpoint."""
    env_name = _portal_environment()
    return {"status": "ok", "portal": env_name, "environment": env_name, "auth_mode": _auth_mode()}


@app.get("/api/catalog")
def get_catalog() -> JSONResponse:
    """Return all registered catalog entities."""
    entities = _load_catalog()
    return JSONResponse({"count": len(entities), "entities": entities})


@app.post("/api/scaffold")
def scaffold_service(
    request: Request,
    service_name: str = Form(...),
    team_name: str = Form("mlops"),
    environment: str = Form("dev"),
    aws_region: str = Form("ap-south-1"),
    application_type: str = Form("inference-api"),
    cpu_limit: str = Form("500m"),
    memory_limit: str = Form("512Mi"),
    deployment_strategy: str = Form("canary"),
    enable_s3_bucket: str = Form("true"),
    s3_noncurrent_expiration_days: int = Form(90),
    enable_ecr_repository: str = Form("true"),
    enable_iam_role: str = Form("true"),
    iam_permission_profile: str = Form("read-only-artifacts"),
    aws_account_id: str = Form(""),
    owner_email: str = Form("mlops@atlasidp.internal"),
    cost_center: str = Form("CC-MLOPS-001"),
    overwrite: str = Form("false"),
    init_git: str = Form("true"),
) -> JSONResponse:
    """Render the MLOps service skeleton (and optional Terraform module config) into a repository directory."""
    principal = require_scaffold_access(request)
    _enforce_rate_limit(request)

    if not re.fullmatch(r"[a-z0-9-]+", service_name) or len(service_name) > 40:
        raise HTTPException(
            status_code=400,
            detail="service_name must match ^[a-z0-9-]+$ and be at most 40 characters",
        )
    if not re.fullmatch(r"[a-z0-9-]+", team_name) or len(team_name) > 40:
        raise HTTPException(
            status_code=400,
            detail="team_name must match ^[a-z0-9-]+$ and be at most 40 characters",
        )
    if environment not in VALID_ENVIRONMENTS:
        raise HTTPException(
            status_code=400,
            detail="Invalid environment: allowed values are dev, staging, production",
        )
    if environment == "production" and principal.get("authenticated") and "platform-admin" not in principal.get("roles", set()):
        raise HTTPException(
            status_code=403,
            detail="RBAC denied: 'platform-admin' role required to scaffold production services.",
        )
    if aws_region not in VALID_AWS_REGIONS:
        raise HTTPException(
            status_code=400,
            detail="Invalid aws_region: allowed regions are ap-south-1, ap-southeast-2",
        )
    if application_type not in VALID_APP_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Invalid application_type: allowed values are inference-api, batch-scoring",
        )
    if deployment_strategy not in VALID_STRATEGIES:
        raise HTTPException(
            status_code=400,
            detail="Invalid deployment_strategy: allowed values are canary, rolling",
        )
    if iam_permission_profile not in VALID_IAM_PROFILES:
        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid iam_permission_profile: allowed values are "
                "read-only-artifacts, read-write-artifacts, minimal-metrics "
                "(privileged/wildcard policies are disallowed)"
            ),
        )
    cleaned_account_id = aws_account_id.strip()
    if cleaned_account_id and not re.fullmatch(r"\d{12}", cleaned_account_id):
        raise HTTPException(
            status_code=400,
            detail="aws_account_id must be a 12-digit AWS account ID or blank",
        )
    if s3_noncurrent_expiration_days < 7 or s3_noncurrent_expiration_days > 3650:
        raise HTTPException(
            status_code=400,
            detail="s3_noncurrent_expiration_days must be between 7 and 3650",
        )

    s3_enabled = _parse_bool(enable_s3_bucket, "enable_s3_bucket")
    ecr_enabled = _parse_bool(enable_ecr_repository, "enable_ecr_repository")
    iam_enabled = _parse_bool(enable_iam_role, "enable_iam_role")
    overwrite_enabled = _parse_bool(overwrite, "overwrite")
    git_enabled = _parse_bool(init_git, "init_git")
    terraform_enabled = s3_enabled or ecr_enabled or iam_enabled

    output_base = _get_output_base()
    output_dir = output_base / service_name
    if output_dir.exists() and not overwrite_enabled:
        raise HTTPException(
            status_code=409,
            detail=f"Service '{service_name}' already exists. Pass overwrite=true to overwrite existing scaffold.",
        )

    _enforce_cloud_storage_budget(output_base, output_dir)

    values: dict[str, Any] = {
        "service_name": service_name,
        "team_name": team_name,
        "environment": environment,
        "aws_region": aws_region,
        "application_type": application_type,
        "cpu_limit": cpu_limit,
        "memory_limit": memory_limit,
        "deployment_strategy": deployment_strategy,
        "enable_s3_bucket": s3_enabled,
        "s3_noncurrent_expiration_days": s3_noncurrent_expiration_days,
        "enable_ecr_repository": ecr_enabled,
        "enable_iam_role": iam_enabled,
        "iam_permission_profile": iam_permission_profile,
        "aws_account_id": cleaned_account_id,
        "owner_email": owner_email.strip() or "mlops@atlasidp.internal",
        "cost_center": cost_center.strip() or "CC-MLOPS-001",
    }
    created_files = _render_skeleton(values, output_dir)

    git_commit: str | None = None
    output_mode = "local-git"
    if git_enabled and not _is_cloud_runtime() and shutil.which("git") is not None:
        try:
            if not (output_dir / ".git").exists():
                subprocess.run(["git", "init", "-b", "main"], cwd=output_dir, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=output_dir, check=True, capture_output=True)
            status = subprocess.run(["git", "status", "--porcelain"], cwd=output_dir, check=True, capture_output=True, text=True)
            if status.stdout.strip():
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=AtlasIDP Scaffolder",
                        "-c",
                        "user.email=scaffolder@atlasidp.internal",
                        "commit",
                        "-m",
                        f"chore: scaffold {service_name} via AtlasIDP",
                    ],
                    cwd=output_dir,
                    check=True,
                    capture_output=True,
                )
            head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=output_dir, check=True, capture_output=True, text=True)
            git_commit = head.stdout.strip()
        except subprocess.CalledProcessError:
            output_mode = "local-no-git"
            git_commit = None
    elif git_enabled:
        output_mode = "cloud-ephemeral" if _is_cloud_runtime() else "local-no-git"
        git_commit = "cloud-ephemeral-preview" if _is_cloud_runtime() else None
    else:
        output_mode = "local-no-git"

    return JSONResponse(
        {
            "status": "created",
            "service_name": service_name,
            "output_dir": str(output_dir),
            "output_mode": output_mode,
            "files_created": len(created_files),
            "generated_files": created_files,
            "terraform_enabled": terraform_enabled,
            "requested_resources": {
                "s3_bucket": s3_enabled,
                "ecr_repository": ecr_enabled,
                "iam_role": iam_enabled,
                "iam_permission_profile": iam_permission_profile if iam_enabled else None,
            },
            "download_url": f"/api/scaffold/download/{service_name}.zip",
            "note": "Scaffold files generated without executing terraform apply. Review and approve Terraform plan separately.",
            "git_commit": git_commit,
            "catalog_entity": f"component:default/{service_name}",
            "actor": principal.get("subject"),
        }
    )


@app.get("/api/scaffold/download/{service_name}.zip")
def download_scaffold(
    service_name: str,
    request: Request,
) -> Response:
    """Download a scaffolded MLOps service directory as a portable ZIP archive."""
    require_scaffold_access(request)
    if not re.fullmatch(r"[a-z0-9-]+", service_name) or len(service_name) > 40:
        raise HTTPException(status_code=400, detail="Invalid service_name")

    service_dir = _get_output_base() / service_name
    if not service_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Scaffolded service '{service_name}' not found")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(service_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(service_dir)
            if ".git" in rel.parts:
                continue
            zf.write(file_path, arcname=f"{service_name}/{rel.as_posix()}")

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{service_name}-scaffold.zip"',
        },
    )


@app.get("/", response_class=HTMLResponse)
def portal_home(request: Request) -> str:
    """Render the AtlasIDP Self-Service Developer Portal UI."""
    is_local_host = (request.url.hostname or "") in {"127.0.0.1", "localhost"} and not _is_cloud_runtime()
    if is_local_host:
        nav_links = (
            '<a href="http://127.0.0.1:3000" target="_blank">Grafana SLO Dashboard</a>'
            '<a href="http://127.0.0.1:9090" target="_blank">Prometheus</a>'
            f'<a href="{GITHUB_PAGES_URL}" target="_blank">Architecture Site</a>'
        )
    else:
        nav_links = (
            f'<a href="{GITHUB_PAGES_URL}" target="_blank">Architecture Site</a>'
            '<a href="/docs" target="_blank">API Docs</a>'
            '<a href="/health" target="_blank">Health</a>'
            '<a href="/metrics" target="_blank">Metrics</a>'
            f'<a href="{GITHUB_REPO_URL}" target="_blank">GitHub Repo</a>'
        )
    entities = _load_catalog()
    rows = []
    for ent in entities:
        meta = ent.get("metadata", {})
        spec = ent.get("spec", {})
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(ent.get('kind', '')))}</td>"
            f"<td><strong>{html.escape(str(meta.get('name', '')))}</strong></td>"
            f"<td>{html.escape(str(spec.get('type', '-')))}</td>"
            f"<td>{html.escape(str(spec.get('owner', '-')))}</td>"
            f"<td>{html.escape(str(meta.get('description', '')))}</td>"
            "</tr>"
        )
    table_rows = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AtlasIDP Developer Portal</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 2rem; }}
    .container {{ max-width: 1100px; margin: 0 auto; }}
    header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; padding-bottom: 1rem; margin-bottom: 2rem; }}
    h1 {{ margin: 0; color: #38bdf8; }}
    .nav-links {{ display: flex; flex-wrap: wrap; gap: 0.75rem; }}
    .nav-links a {{ color: #93c5fd; text-decoration: none; }}
    .grid {{ display: grid; grid-template-columns: 1fr 1.2fr; gap: 2rem; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 1.5rem; min-width: 0; }}
    .table-wrap {{ overflow-x: auto; }}
    label {{ display: block; margin-top: 0.75rem; font-size: 0.9rem; color: #cbd5e1; }}
    input, select {{ width: 100%; padding: 0.5rem; margin-top: 0.25rem; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; box-sizing: border-box; }}
    button {{ margin-top: 1.25rem; width: 100%; padding: 0.75rem; background: #0284c7; color: #fff; font-weight: 600; border: none; border-radius: 6px; cursor: pointer; }}
    button:hover {{ background: #0369a1; }}
    .download-btn {{ display: inline-block; margin-bottom: 0.5rem; color: #38bdf8; font-weight: 600; text-decoration: none; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
    th, td {{ text-align: left; padding: 0.5rem; border-bottom: 1px solid #334155; }}
    th {{ color: #38bdf8; }}
    pre {{ background: #020617; padding: 1rem; border-radius: 6px; overflow-x: auto; font-size: 0.85rem; }}
    fieldset {{ border: 1px solid #334155; border-radius: 8px; margin-top: 1rem; padding: 0.75rem 1rem; }}
    legend {{ color: #38bdf8; font-size: 0.85rem; padding: 0 0.4rem; }}
    @media (max-width: 768px) {{
      body {{ padding: 1rem; }}
      header {{ flex-direction: column; align-items: flex-start; gap: 0.75rem; }}
      .grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>AtlasIDP Developer Portal</h1>
        <small>Build once. Deploy anywhere. Recover automatically.</small>
      </div>
      <div class="nav-links">
        {nav_links}
      </div>
    </header>
    <div class="grid">
      <section class="card">
        <h2>Create MLOps Service</h2>
        <form id="scaffold-form">
          <label for="service_name">Service Name</label>
          <input id="service_name" name="service_name" type="text" required pattern="[a-z0-9\\-]+" maxlength="40" placeholder="fraud-scoring-api" />
          <label for="team_name">Team Name</label>
          <select id="team_name" name="team_name">
            <option value="mlops">mlops</option>
            <option value="platform-engineering">platform-engineering</option>
            <option value="data-engineering">data-engineering</option>
            <option value="ml-research">ml-research</option>
          </select>
          <label for="environment">Environment</label>
          <select id="environment" name="environment">
            <option value="dev">dev</option>
            <option value="staging">staging</option>
            <option value="production">production</option>
          </select>
          <label for="aws_region">Primary AWS Region</label>
          <select id="aws_region" name="aws_region">
            <option value="ap-south-1">ap-south-1 (Mumbai)</option>
            <option value="ap-southeast-2">ap-southeast-2 (Sydney)</option>
          </select>
          <label for="application_type">Application Type</label>
          <select id="application_type" name="application_type">
            <option value="inference-api">inference-api</option>
            <option value="batch-scoring">batch-scoring</option>
          </select>
          <label for="cpu_limit">CPU Limit</label>
          <input id="cpu_limit" name="cpu_limit" type="text" value="500m" />
          <label for="memory_limit">Memory Limit</label>
          <input id="memory_limit" name="memory_limit" type="text" value="512Mi" />
          <label for="deployment_strategy">Deployment Strategy</label>
          <select id="deployment_strategy" name="deployment_strategy">
            <option value="canary">canary</option>
            <option value="rolling">rolling</option>
          </select>
          <fieldset>
            <legend>AWS Terraform Resource Requests (Plan Only)</legend>
            <label for="enable_s3_bucket">Model Artifacts S3 Bucket (KMS)</label>
            <select id="enable_s3_bucket" name="enable_s3_bucket">
              <option value="true" selected>true (Create encrypted S3 bucket)</option>
              <option value="false">false (Skip S3 bucket)</option>
            </select>
            <label for="enable_ecr_repository">Private ECR Repository</label>
            <select id="enable_ecr_repository" name="enable_ecr_repository">
              <option value="true" selected>true (Create private ECR repo)</option>
              <option value="false">false (Skip ECR repo)</option>
            </select>
            <label for="enable_iam_role">Workload IAM Role (IRSA / Pod Identity)</label>
            <select id="enable_iam_role" name="enable_iam_role">
              <option value="true" selected>true (Create least-privilege role)</option>
              <option value="false">false (Skip IAM role)</option>
            </select>
            <label for="iam_permission_profile">IAM Permission Profile</label>
            <select id="iam_permission_profile" name="iam_permission_profile">
              <option value="read-only-artifacts" selected>read-only-artifacts</option>
              <option value="read-write-artifacts">read-write-artifacts</option>
              <option value="minimal-metrics">minimal-metrics</option>
            </select>
            <label for="owner_email">Owner Email Tag</label>
            <input id="owner_email" name="owner_email" type="text" value="mlops@atlasidp.internal" />
            <label for="cost_center">Cost Center Tag</label>
            <input id="cost_center" name="cost_center" type="text" value="CC-MLOPS-001" />
            <label for="overwrite">Overwrite Existing Scaffold</label>
            <select id="overwrite" name="overwrite">
              <option value="false" selected>false (Reject duplicate with 409)</option>
              <option value="true">true (Replace existing files)</option>
            </select>
          </fieldset>
          <label for="api_token">API Bearer / Key (Required When Auth Enforced)</label>
          <input id="api_token" type="password" placeholder="Optional unless auth is enforced" autocomplete="off" />
          <button type="submit">Create Service</button>
        </form>
        <div id="result-box" style="margin-top: 1rem;"></div>
      </section>
      <section class="card">
        <h2>Software Catalog ({len(entities)} Entities)</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Kind</th><th>Name</th><th>Type</th><th>Owner</th><th>Description</th></tr></thead>
            <tbody id="catalog-body">{table_rows}</tbody>
          </table>
        </div>
      </section>
    </div>
    <div class="card" style="margin-top: 2rem;">
      <h2>Live MLOps Inference API Tester (<code>POST /predict</code>)</h2>
      <p style="color: #94a3b8; font-size: 0.9rem;">Test real-time model scoring and Prometheus metric instrumentation directly against this deployment.</p>
      <div style="display: flex; gap: 0.75rem; flex-wrap: wrap; align-items: end;">
        <div style="flex: 1; min-width: 240px;">
          <label for="predict-features">Feature Vector (JSON array)</label>
          <input id="predict-features" type="text" value="[0.8, 0.5, 0.2]" />
        </div>
        <button id="predict-btn" type="button" style="width: auto; margin-top: 0; padding: 0.6rem 1.25rem;">Run /predict</button>
      </div>
      <div id="predict-box" style="margin-top: 1rem;"></div>
    </div>
  </div>
  <script>
    function authHeaders(extra = {{}}) {{
      const token = (document.getElementById("api_token")?.value || "").trim();
      return token ? Object.assign({{}}, extra, {{ "Authorization": `Bearer ${{token}}` }}) : extra;
    }}
    const form = document.getElementById("scaffold-form");
    form.addEventListener("submit", async (e) => {{
      e.preventDefault();
      const body = new URLSearchParams(new FormData(form));
      const res = await fetch("/api/scaffold", {{ method: "POST", headers: authHeaders(), body }});
      const data = await res.json();
      const box = document.getElementById("result-box");
      if (res.ok) {{
        const dlLink = data.download_url ? `<a class="download-btn" id="dl-archive-link" href="${{data.download_url}}">Download Scaffold Archive (.zip)</a>` : "";
        box.innerHTML = `${{dlLink}}<pre id="scaffold-result">${{JSON.stringify(data, null, 2)}}</pre>`;
        const dlEl = document.getElementById("dl-archive-link");
        if (dlEl) {{
          dlEl.addEventListener("click", async (ev) => {{
            const tok = (document.getElementById("api_token")?.value || "").trim();
            if (!tok) return;
            ev.preventDefault();
            const zipRes = await fetch(data.download_url, {{ headers: authHeaders() }});
            if (!zipRes.ok) return;
            const blob = await zipRes.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = `${{data.service_name}}-scaffold.zip`;
            a.click();
            URL.revokeObjectURL(url);
          }});
        }}
        const catRes = await fetch("/api/catalog");
        const catData = await catRes.json();
        document.querySelector("section:nth-child(2) h2").textContent = `Software Catalog (${{catData.count}} Entities)`;
      }} else {{
        box.innerHTML = `<pre id="scaffold-error">${{JSON.stringify(data, null, 2)}}</pre>`;
      }}
    }});
    const predictBtn = document.getElementById("predict-btn");
    if (predictBtn) {{
      predictBtn.addEventListener("click", async () => {{
        const pBox = document.getElementById("predict-box");
        try {{
          const features = JSON.parse(document.getElementById("predict-features").value);
          const res = await fetch("/predict", {{
            method: "POST",
            headers: authHeaders({{ "Content-Type": "application/json" }}),
            body: JSON.stringify({{ features }}),
          }});
          const data = await res.json();
          pBox.innerHTML = `<pre>${{JSON.stringify(data, null, 2)}}</pre>`;
        }} catch (err) {{
          pBox.innerHTML = `<pre>${{String(err)}}</pre>`;
        }}
      }});
    }}
  </script>
</body>
</html>"""


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "7007"))
    uvicorn.run(app, host="127.0.0.1", port=port)
