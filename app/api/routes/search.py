from fastapi import APIRouter, status

from app.schemas.report import SearchRequest, SearchResponse
from app.services.vector_database_service import semantic_search

router = APIRouter(tags=["Search"])


@router.post(
    "/search",
    response_model=SearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Semantic similarity search across indexed annual reports",
)
def search_reports(request: SearchRequest) -> SearchResponse:
    """Retrieve the most semantically relevant chunks using vector similarity."""
    return semantic_search(
        query=request.query,
        report_id=request.report_id,
        top_k=request.top_k,
    )
