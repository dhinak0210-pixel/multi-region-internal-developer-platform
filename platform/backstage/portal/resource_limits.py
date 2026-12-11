"""Strict Kubernetes resource quantity validation and request/limit resolution for AtlasIDP.

Supported formats (enforced deterministically using decimal arithmetic, zero shell/eval risk):
- CPU: Kubernetes millicores (`100m`, `250m`, `500m`, `1000m`, ...) or decimal/whole cores
  (`1`, `2`, `4`, `0.5`, `1.5`), strictly positive, within configurable bounds
  (`ATLASIDP_MIN_CPU_MILLICORES` = 100m .. `ATLASIDP_MAX_CPU_MILLICORES` = 4000m).
- Memory: Kubernetes binary units `Mi` or `Gi` (`128Mi`, `512Mi`, `1Gi`, `8Gi`, ...),
  strictly positive integer MiB, within configurable bounds
  (`ATLASIDP_MIN_MEMORY_MIB` = 128Mi .. `ATLASIDP_MAX_MEMORY_MIB` = 8192Mi).
"""

from __future__ import annotations

import os
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

DEFAULT_CPU_LIMIT = "500m"
DEFAULT_MEMORY_LIMIT = "512Mi"


def _int_env(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def cpu_bounds_millicores() -> tuple[int, int]:
    """Return configurable (min_millicores, max_millicores) bounds for CPU quantities."""
    min_cpu = _int_env("ATLASIDP_MIN_CPU_MILLICORES", 100, minimum=1)
    max_cpu = _int_env("ATLASIDP_MAX_CPU_MILLICORES", 4000, minimum=min_cpu)
    return min_cpu, max_cpu


def memory_bounds_mib() -> tuple[int, int]:
    """Return configurable (min_mib, max_mib) bounds for memory quantities."""
    min_mem = _int_env("ATLASIDP_MIN_MEMORY_MIB", 128, minimum=1)
    max_mem = _int_env("ATLASIDP_MAX_MEMORY_MIB", 8192, minimum=min_mem)
    return min_mem, max_mem


def _reject_400(detail: str) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


def _has_disallowed_chars(raw: str, *, allowed_alpha: set[str]) -> bool:
    for ch in raw:
        if ch.isdigit() or ch in {".", "+", "-", "_"}:
            continue
        if ch in allowed_alpha:
            continue
        return True
    return False


def _parse_decimal_strict(num_str: str, *, field_name: str, raw: str) -> Decimal:
    if not num_str or num_str.startswith(".") or num_str.endswith(".") or "_" in num_str or "+" in num_str:
        raise _reject_400(f"Invalid {field_name} quantity {raw!r}: malformed numeric syntax.")
    try:
        val = Decimal(num_str)
    except InvalidOperation as exc:
        raise _reject_400(f"Invalid {field_name} quantity {raw!r}: malformed number.") from exc
    if not val.is_finite():
        raise _reject_400(f"Invalid {field_name} quantity {raw!r}: non-finite value.")
    return val


def parse_cpu_quantity(raw: str, *, field_name: str = "cpu_limit") -> tuple[str, int]:
    """Validate a Kubernetes CPU quantity and return `(original_string, millicores)`."""
    if not isinstance(raw, str) or not raw:
        raise _reject_400(f"Invalid {field_name}: value cannot be empty. Use e.g. '250m', '500m', '1', or '2'.")
    if raw != raw.strip() or any(ch.isspace() for ch in raw):
        raise _reject_400(f"Invalid {field_name} {raw!r}: whitespace is not allowed in Kubernetes CPU quantities.")
    if raw.startswith("-"):
        raise _reject_400(f"Invalid {field_name} {raw!r}: CPU quantity must be greater than 0.")
    if _has_disallowed_chars(raw, allowed_alpha={"m"}):
        raise _reject_400(
            f"Invalid {field_name} {raw!r}: unsupported characters or unit. "
            "Supported CPU formats are millicores ('100m'-'4000m') or whole/decimal cores ('1', '2', '4')."
        )

    if raw.endswith("m"):
        num_str = raw[:-1]
        dec = _parse_decimal_strict(num_str, field_name=field_name, raw=raw)
        if dec != dec.to_integral_value():
            raise _reject_400(f"Invalid {field_name} {raw!r}: fractional millicores below 1m are not supported.")
        millicores_dec = dec
    else:
        dec = _parse_decimal_strict(raw, field_name=field_name, raw=raw)
        millicores_dec = dec * Decimal(1000)
        if millicores_dec != millicores_dec.to_integral_value():
            raise _reject_400(f"Invalid {field_name} {raw!r}: precision finer than 1m (0.001 CPU) is unsupported.")

    millicores = int(millicores_dec)
    if millicores <= 0:
        raise _reject_400(f"Invalid {field_name} {raw!r}: CPU quantity must be greater than 0.")

    min_cpu, max_cpu = cpu_bounds_millicores()
    if millicores < min_cpu or millicores > max_cpu:
        raise _reject_400(
            f"Invalid {field_name} {raw!r}: parsed {millicores}m is outside allowed project limits "
            f"({min_cpu}m to {max_cpu}m)."
        )
    return raw, millicores


def parse_memory_quantity(raw: str, *, field_name: str = "memory_limit") -> tuple[str, int]:
    """Validate a Kubernetes memory quantity (`Mi` or `Gi`) and return `(original_string, mib)`."""
    if not isinstance(raw, str) or not raw:
        raise _reject_400(f"Invalid {field_name}: value cannot be empty. Use binary units 'Mi' or 'Gi' (e.g., '512Mi', '2Gi').")
    if raw != raw.strip() or any(ch.isspace() for ch in raw):
        raise _reject_400(f"Invalid {field_name} {raw!r}: whitespace is not allowed in Kubernetes memory quantities.")
    if raw.startswith("-"):
        raise _reject_400(f"Invalid {field_name} {raw!r}: memory quantity must be greater than 0.")
    if _has_disallowed_chars(raw, allowed_alpha={"M", "G", "i"}):
        raise _reject_400(
            f"Invalid {field_name} {raw!r}: unsupported characters or unit. "
            "Supported memory units are Kubernetes binary suffixes 'Mi' and 'Gi' (e.g., '128Mi', '512Mi', '2Gi')."
        )

    if raw.endswith("Mi"):
        multiplier = 1
        num_str = raw[:-2]
    elif raw.endswith("Gi"):
        multiplier = 1024
        num_str = raw[:-2]
    else:
        raise _reject_400(
            f"Invalid {field_name} {raw!r}: missing or unsupported memory unit. "
            "Explicitly use Kubernetes binary units 'Mi' or 'Gi' (e.g., '128Mi', '512Mi', '2Gi')."
        )

    dec = _parse_decimal_strict(num_str, field_name=field_name, raw=raw)
    mib_dec = dec * Decimal(multiplier)
    if mib_dec != mib_dec.to_integral_value():
        raise _reject_400(f"Invalid {field_name} {raw!r}: memory value must resolve cleanly to whole MiB.")

    mib = int(mib_dec)
    if mib <= 0:
        raise _reject_400(f"Invalid {field_name} {raw!r}: memory quantity must be greater than 0.")

    min_mem, max_mem = memory_bounds_mib()
    if mib < min_mem or mib > max_mem:
        raise _reject_400(
            f"Invalid {field_name} {raw!r}: parsed {mib}Mi is outside allowed project limits "
            f"({min_mem}Mi to {max_mem}Mi)."
        )
    return raw, mib


def resolve_compute_resources(
    *,
    cpu_limit: str,
    memory_limit: str,
    cpu_request: str | None = None,
    memory_request: str | None = None,
    environment: str = "dev",
) -> dict[str, str]:
    """Validate requested limits/requests and derive safe Burstable defaults & ResourceQuota ceilings.

    Default request semantics preserve Burstable QoS (50% of limit, floored at project minimums and capped
    at the validated limit) unless the developer explicitly supplies `cpu_request` / `memory_request`.
    User-provided limit/request strings are preserved verbatim without silent normalization.
    """
    validated_cpu_limit, cpu_limit_m = parse_cpu_quantity(cpu_limit, field_name="cpu_limit")
    validated_mem_limit, mem_limit_mib = parse_memory_quantity(memory_limit, field_name="memory_limit")

    min_cpu_m, _ = cpu_bounds_millicores()
    min_mem_mib, _ = memory_bounds_mib()

    if cpu_request is not None:
        validated_cpu_req, cpu_req_m = parse_cpu_quantity(cpu_request, field_name="cpu_request")
        if cpu_req_m > cpu_limit_m:
            raise _reject_400(
                f"Invalid cpu_request {cpu_request!r}: request ({cpu_req_m}m) cannot exceed cpu_limit ({cpu_limit_m}m)."
            )
    else:
        cpu_req_m = min(cpu_limit_m, max(min_cpu_m, cpu_limit_m // 2))
        validated_cpu_req = f"{cpu_req_m}m"

    if memory_request is not None:
        validated_mem_req, mem_req_mib = parse_memory_quantity(memory_request, field_name="memory_request")
        if mem_req_mib > mem_limit_mib:
            raise _reject_400(
                f"Invalid memory_request {memory_request!r}: request ({mem_req_mib}Mi) cannot exceed memory_limit ({mem_limit_mib}Mi)."
            )
    else:
        mem_req_mib = min(mem_limit_mib, max(min_mem_mib, mem_limit_mib // 2))
        validated_mem_req = f"{mem_req_mib}Mi"

    # Compute namespace ResourceQuota sufficient for environment replica count + 1 rolling Surge pod
    replicas = 3 if environment == "production" else (2 if environment == "staging" else 1)
    surge_pods = replicas + 1
    base_req_cpu_m = 4000 if environment == "production" else 2000
    base_lim_cpu_m = 8000 if environment == "production" else 4000
    base_req_mem_mib = 4096 if environment == "production" else 2048
    base_lim_mem_mib = 8192 if environment == "production" else 4096

    quota_req_cpu_m = max(base_req_cpu_m, surge_pods * cpu_req_m)
    quota_lim_cpu_m = max(base_lim_cpu_m, surge_pods * cpu_limit_m)
    quota_req_mem_mib = max(base_req_mem_mib, surge_pods * mem_req_mib)
    quota_lim_mem_mib = max(base_lim_mem_mib, surge_pods * mem_limit_mib)

    return {
        "cpu_limit": validated_cpu_limit,
        "memory_limit": validated_mem_limit,
        "cpu_request": validated_cpu_req,
        "memory_request": validated_mem_req,
        "quota_requests_cpu": f"{quota_req_cpu_m}m",
        "quota_limits_cpu": f"{quota_lim_cpu_m}m",
        "quota_requests_memory": f"{quota_req_mem_mib}Mi",
        "quota_limits_memory": f"{quota_lim_mem_mib}Mi",
    }
