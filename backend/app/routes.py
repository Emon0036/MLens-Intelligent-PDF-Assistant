"""Health, grounded answers, and verified document endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response, status

from .answering.provider import (
    ProviderAuthenticationFailure,
    ProviderFailure,
    ProviderRateLimited,
    ProviderTimeout,
)
from .answering.service import (
    AnswerServiceUnavailable,
    UnsupportedCalculation,
)
from .calculation.operations import CalculationError
from .document import PDF_FILENAME, TEXTBOOK_PAGES, DocumentStore
from .ingestion.figure_layout import FIGURE_PAGES
from .schemas import AskRequest, AskResponse, HealthResponse

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
def health(request: Request) -> HealthResponse:
    """Report liveness and startup readiness without a provider request."""
    service = request.app.state.answer_service
    document = request.app.state.document_store
    key = request.app.state.settings.active_answer_key
    configured = (
        getattr(service, "provider_configured", True) if service is not None
        else bool(key and key.get_secret_value().strip())
    )
    provider = "configured_unverified" if configured else "not_configured"
    if request.app.state.provider_authentication_failed:
        provider = "authentication_failed"
    return HealthResponse(
        status="ok",
        ready=service is not None and document is not None and provider == "configured_unverified",
        retrieval_ready=service is not None,
        provider=provider,
        document_ready=document is not None,
        figures_ready=document is not None and len(document.figures or {}) == len(FIGURE_PAGES),
        tables_ready=document is not None and document.tables is not None,
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    responses={
        422: {"description": "Invalid question or calculation inputs."},
        429: {"description": "The answer provider has rate limited the service."},
        500: {"description": "An unexpected internal failure occurred."},
        502: {"description": "The answer provider failed or returned invalid output."},
        503: {"description": "Local textbook, retrieval artifacts, or provider credentials are unavailable."},
        504: {"description": "The answer provider timed out."},
    },
)
def ask(body: AskRequest, request: Request) -> AskResponse:
    """Answer only from verified textbook evidence and server-resolved citations."""
    try:
        service = request.app.state.answer_service
        if service is None:
            raise AnswerServiceUnavailable("The answer pipeline was not initialized.")
        answer = AskResponse.model_validate(service.answer(body.question))
        request.app.state.provider_authentication_failed = False
        return answer
    except AnswerServiceUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Question answering is temporarily unavailable.",
        ) from None
    except ProviderAuthenticationFailure:
        request.app.state.provider_authentication_failed = True
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The answer provider is not available to this service.",
        ) from None
    except ProviderRateLimited as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="The answer provider is rate limited. Try again later.",
            headers={"Retry-After": str(error.retry_after)} if error.retry_after is not None else None,
        ) from None
    except ProviderTimeout:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The answer provider timed out.",
        ) from None
    except ProviderFailure as error:
        logger.warning("Answer generation failed: %s", error.diagnostic)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The answer provider could not produce a verified response.",
        ) from None
    except UnsupportedCalculation:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="That textbook calculation is not supported.",
        ) from None
    except CalculationError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The calculation inputs are invalid or the calculation is undefined.",
        ) from None
    except Exception as error:
        logger.error("Question processing failed (%s).", type(error).__name__)
        raise HTTPException(status_code=500, detail="An internal error occurred.") from None


def _document(request: Request) -> DocumentStore:
    store = request.app.state.document_store
    if store is None:
        raise HTTPException(status_code=503, detail="The reference document is unavailable.")
    return store


PageNumber = Annotated[int, Path(ge=1, le=TEXTBOOK_PAGES, description="One-based physical PDF page.")]
FigureId = Annotated[str, Path(pattern=r"^figure-[0-9]+\.[0-9]+\.[0-9]+$", max_length=32)]
TableId = Annotated[str, Path(pattern=r"^table-(?:[A-Z]|[0-9]+)\.[0-9]+\.[0-9]+$", max_length=32)]
PNG_RESPONSE = {200: {"content": {"image/png": {}}, "description": "Verified document image."}}


@router.get("/document")
def document_metadata(request: Request) -> dict:
    return _document(request).metadata()


@router.get(
    "/document/pdf", response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "Original reference PDF."}},
)
def document_pdf(request: Request) -> Response:
    return Response(
        _document(request).pdf, media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{PDF_FILENAME}"'},
    )


@router.get("/document/pages/{page}", response_class=Response, responses=PNG_RESPONSE)
def document_page(page: PageNumber, request: Request) -> Response:
    store = _document(request)
    try:
        png = store.render_page(page)
    except Exception as error:
        logger.error("PDF page rendering failed (%s).", type(error).__name__)
        raise HTTPException(status_code=500, detail="The requested PDF page could not be rendered.") from None
    return Response(png, media_type="image/png", headers={"X-PDF-Page": str(page)})


@router.get("/document/figures/{figure_id}", response_class=Response, responses=PNG_RESPONSE)
def document_figure(figure_id: FigureId, request: Request) -> Response:
    images = _document(request).figure_images
    if images is None:
        raise HTTPException(status_code=503, detail="Verified figure images are unavailable.")
    if figure_id.removeprefix("figure-") not in FIGURE_PAGES:
        raise HTTPException(status_code=404, detail="Figure not found in the textbook.")
    if figure_id not in images:
        raise HTTPException(status_code=503, detail="The figure has not been reviewed in the local ledger.")
    return Response(images[figure_id], media_type="image/png")


@router.get("/document/tables/{table_id}")
def document_table(table_id: TableId, request: Request) -> dict:
    tables = _document(request).tables
    if tables is None:
        raise HTTPException(status_code=503, detail="Verified tables are unavailable.")
    if table_id not in tables:
        raise HTTPException(status_code=404, detail="Table not found in the textbook.")
    return tables[table_id]
