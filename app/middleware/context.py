"""Request context, security headers and Prometheus instrumentation."""

from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings
from app.core.logging import (
    configure_logging,
    get_logger,
    new_request_id,
    request_id_var,
    trace_id_var,
)
from app.core.metrics import ERROR_COUNT, REQUEST_COUNT, REQUEST_DURATION

ACCESS_LOG_EXCLUDED = {"/metrics", "/health", "/ready"}


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id")
        request_id = incoming if incoming and len(incoming) <= 64 else new_request_id()
        request_id_var.set(request_id)

        traceparent = request.headers.get("traceparent", "")
        if traceparent:
            parts = traceparent.split("-")
            if len(parts) >= 3 and len(parts[1]) == 32:
                trace_id_var.set(parts[1])

        started = time.perf_counter()
        response: Response | None = None
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - started
            route = request.scope.get("route")
            route_path = getattr(route, "path", request.url.path)
            REQUEST_COUNT.labels(
                method=request.method, route=route_path, status=str(status_code)
            ).inc()
            REQUEST_DURATION.labels(method=request.method, route=route_path).observe(elapsed)
            if status_code >= 400:
                ERROR_COUNT.labels(
                    method=request.method, route=route_path, status=str(status_code)
                ).inc()

            if request.url.path not in ACCESS_LOG_EXCLUDED:
                get_logger("nexus.access").info(
                    "http_request",
                    method=request.method,
                    path=request.url.path,
                    route=route_path,
                    status=status_code,
                    duration_ms=round(elapsed * 1000, 2),
                    client_ip=request.client.host if request.client else None,
                )

            if response is not None:
                response.headers["X-Request-ID"] = request_id
                response.headers["X-Content-Type-Options"] = "nosniff"
                response.headers["X-Frame-Options"] = "DENY"
                response.headers["Referrer-Policy"] = "no-referrer"
                response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
                response.headers["Cache-Control"] = response.headers.get(
                    "Cache-Control", "no-store"
                )
                if settings.is_production:
                    response.headers["Strict-Transport-Security"] = (
                        "max-age=31536000; includeSubDomains"
                    )
                response.headers["Content-Security-Policy"] = (
                    "default-src 'self'; img-src 'self' data:; "
                    "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
                )


def configure_observability() -> None:
    configure_logging()
    if settings.TRACING_ENABLED and settings.OTEL_EXPORTER_OTLP_ENDPOINT:
        _configure_tracing()


def _configure_tracing() -> None:  # pragma: no cover - exercised only with a collector
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(
        resource=Resource.create(
            {
                "service.name": settings.OTEL_SERVICE_NAME,
                "deployment.environment": settings.ENVIRONMENT,
            }
        )
    )
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=f"{settings.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
        )
    )
    trace.set_tracer_provider(provider)


def new_trace_id() -> str:
    return uuid.uuid4().hex
