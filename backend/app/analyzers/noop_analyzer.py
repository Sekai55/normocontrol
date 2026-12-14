"""
NoOp-анализатор: используется, когда ИИ-анализ выключен (ENABLE_LLM_ANALYSIS=false,
значение по умолчанию). Всегда возвращает пустой список семантических замечаний,
позволяя приложению полностью работать без каких-либо внешних API.
"""
from typing import List

from docx import Document

from app.analyzers.base import BaseSemanticAnalyzer
from app.schemas import SemanticIssue


class NoOpAnalyzer(BaseSemanticAnalyzer):
    name = "noop"

    def analyze(self, doc: Document) -> List[SemanticIssue]:
        return []
