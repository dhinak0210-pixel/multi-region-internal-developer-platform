#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
DIST_DIR="${SCRIPT_DIR}/dist"
STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "${STAGE_DIR}"' EXIT

mkdir -p "${DIST_DIR}"

docker run --rm \
  --user "$(id -u):$(id -g)" \
  -e HOME=/tmp \
  -v "${SCRIPT_DIR}/requirements-lambda.txt:/tmp/requirements-lambda.txt:ro" \
  -v "${STAGE_DIR}:/build" \
  python:3.12-slim \
  pip install --no-cache-dir --disable-pip-version-check \
    -r /tmp/requirements-lambda.txt -t /build

cp "${REPO_ROOT}/main.py" "${STAGE_DIR}/main.py"
cp "${REPO_ROOT}/lambda_handler.py" "${STAGE_DIR}/lambda_handler.py"

mkdir -p "${STAGE_DIR}/applications/mlops-service" "${STAGE_DIR}/platform/backstage/portal" "${STAGE_DIR}/platform/templates"
cp -R "${REPO_ROOT}/applications/mlops-service/app" "${STAGE_DIR}/applications/mlops-service/app"
cp "${REPO_ROOT}/applications/mlops-service/catalog-info.yaml" "${STAGE_DIR}/applications/mlops-service/catalog-info.yaml"
cp "${REPO_ROOT}/platform/backstage/catalog-entities.yaml" "${STAGE_DIR}/platform/backstage/catalog-entities.yaml"
cp "${REPO_ROOT}/platform/backstage/portal/server.py" "${STAGE_DIR}/platform/backstage/portal/server.py"
cp -R "${REPO_ROOT}/platform/templates/mlops-service" "${STAGE_DIR}/platform/templates/mlops-service"

find "${STAGE_DIR}" -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name "*.dist-info" \) -prune -exec rm -rf {} +
find "${STAGE_DIR}" -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete

# Smoke-test the Lambda handler inside Python 3.12 before zipping
docker run --rm \
  -v "${STAGE_DIR}:/var/task:ro" \
  -e AWS_LAMBDA_FUNCTION_NAME=atlasidp-portal-api \
  -e AWS_REGION=ap-southeast-2 \
  -w /var/task \
  python:3.12-slim \
  python3 -c '
import json
from lambda_handler import handler
res = handler({
  "version": "2.0",
  "routeKey": "$default",
  "rawPath": "/health",
  "rawQueryString": "",
  "headers": {"host": "lambda.ap-southeast-2.on.aws"},
  "requestContext": {
    "http": {"method": "GET", "path": "/health", "protocol": "HTTP/1.1", "sourceIp": "127.0.0.1", "userAgent": "smoke"},
    "requestId": "req-1",
    "stage": "$default",
    "timeEpoch": 1
  },
  "isBase64Encoded": False
}, None)
assert res["statusCode"] == 200, res
print("LAMBDA_CONTAINER_SMOKE_OK", res["body"])
'

rm -f "${DIST_DIR}/atlasidp-lambda.zip"
(cd "${STAGE_DIR}" && python3 - <<'PY' "${DIST_DIR}/atlasidp-lambda.zip"
import pathlib, sys, zipfile
out_zip = pathlib.Path(sys.argv[1])
root = pathlib.Path(".")
with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for path in sorted(root.rglob("*")):
        if path.is_file():
            zf.write(path, path.relative_to(root).as_posix())
print(f"ZIP_BUILT {out_zip} ({out_zip.stat().st_size / (1024*1024):.2f} MiB)")
PY
)
