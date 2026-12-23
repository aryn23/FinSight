from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.chat import router as chat_router
from app.api.routes.reports import router as reports_router
from app.api.routes.search import router as search_router
from app.core.config import settings
from app.schemas.report import HealthResponse


def create_app() -> FastAPI:
    """Create and configure the FinSight FastAPI application."""
    application = FastAPI(
        title=settings.app_name,
        description=settings.app_description,
    )

    # Tightened CORS: no credentials/cookies are used, explicit methods & headers
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    def health_check() -> HealthResponse:
        """Return a simple health check payload confirming the API is running."""
        return HealthResponse(status="healthy", app=settings.app_name)

    application.include_router(reports_router, prefix=settings.api_v1_prefix)
    application.include_router(search_router, prefix=settings.api_v1_prefix)
    application.include_router(chat_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
