import logging

from django.db import DatabaseError, connection
from ninja import NinjaAPI, Schema, Status

logger = logging.getLogger(__name__)

api = NinjaAPI(
    title="MCR People API",
    version="1.0.0",
    urls_namespace="api-v1",
)


class HealthResponse(Schema):
    status: str


class ReadinessResponse(Schema):
    status: str
    database: str


@api.get("/health/live", response=HealthResponse, auth=None)
def health_live(request):
    return HealthResponse(status="ok")


@api.get(
    "/health/ready",
    response={200: ReadinessResponse, 503: ReadinessResponse},
    auth=None,
)
def health_ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("health_ready_database_unavailable")
        return Status(503, ReadinessResponse(status="degraded", database="unavailable"))
    return Status(200, ReadinessResponse(status="ok", database="ok"))
