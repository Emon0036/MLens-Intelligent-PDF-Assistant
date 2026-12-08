"""Assemble the FastAPI application."""

import logging
from contextlib import asynccontextmanager
from typing import Protocol

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .answering.service import AnswerServiceUnavailable, create_answer_service
from .config import Settings
from .document import DocumentUnavailable, load_document
from .routes import router

logger = logging.getLogger(__name__)


class AppAnswerService(Protocol):
    def answer(self, question: str) -> dict: ...

    def close(self) -> None: ...


def create_app(settings: Settings | None = None, *, answer_service: AppAnswerService | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            app.state.document_store = await run_in_threadpool(load_document, settings)
        except DocumentUnavailable:
            logger.warning("Reference document unavailable at startup.")
        except Exception as error:
            logger.error("Document startup failed (%s).", type(error).__name__)
        if answer_service is None:
            try:
                app.state.answer_service = await run_in_threadpool(create_answer_service, settings)
            except AnswerServiceUnavailable:
                logger.warning("Local retrieval unavailable at startup.")
            except Exception as error:
                logger.error("Answer service startup failed (%s).", type(error).__name__)
        try:
            yield
        finally:
            close = getattr(app.state.answer_service, "close", None)
            if callable(close):
                try:
                    await run_in_threadpool(close)
                except Exception as error:
                    logger.error("Answer service shutdown failed (%s).", type(error).__name__)

    app = FastAPI(title="MLens API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.answer_service = answer_service
    app.state.document_store = None
    app.state.provider_authentication_failed = False

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        # FastAPI's defaults include rejected values; they are not needed
        # to identify an invalid field and may contain private input.
        detail = [
            {key: item[key] for key in ("loc", "msg", "type")}
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)
    return app


app = create_app()
