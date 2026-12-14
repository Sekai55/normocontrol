"""
Базовый интерфейс семантического анализатора.

Формальные (структурные) проверки выполняются отдельно в docx_utils —
через BaseSemanticAnalyzer реализуются только смысловые/содержательные
проверки (согласованность терминов, стиль изложения, логика и т.п.),
которые нельзя выразить простыми правилами python-docx.
"""
from abc import ABC, abstractmethod
from typing import List

from docx import Document

from app.schemas import SemanticIssue


class BaseSemanticAnalyzer(ABC):
    """Общий контракт для всех семантических анализаторов документа."""

    name: str = "base"

    @abstractmethod
    def analyze(self, doc: Document) -> List[SemanticIssue]:
        """
        Возвращает список семантических замечаний по документу.
        Не должен бросать исключения наружу — ошибки должны обрабатываться
        внутри реализации и приводить к возврату пустого списка + логированию,
        либо перехватываться в pipeline.py (для сетевых/внешних ошибок LLM).
        """
        raise NotImplementedError
