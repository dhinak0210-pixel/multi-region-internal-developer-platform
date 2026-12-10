"""AWS Lambda ASGI handler for AtlasIDP live portal and MLOps API."""

from __future__ import annotations

from mangum import Mangum

from main import app

handler = Mangum(app, lifespan="off")
