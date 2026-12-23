from fastapi import APIRouter, status

from app.schemas.report import ChatRequest, ChatResponse
from app.services.rag_service import answer_question

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post(
    "/ask",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask a grounded question about uploaded annual reports",
)
def ask_question(request: ChatRequest) -> ChatResponse:
    """Answer a question using retrieved ChromaDB context and Gemini (stateless RAG)."""
    return answer_question(
        question=request.question,
        report_id=request.report_id,
        top_k=request.top_k,
    )
