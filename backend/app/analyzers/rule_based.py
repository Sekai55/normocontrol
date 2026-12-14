"""
Rule-based анализатор: формальные проверки шрифта, отступов, интервалов,
выравнивания и полей страницы. Всегда выполняется в пайплайне независимо
от того, включён ли ИИ-анализ — это базовый, бесплатный уровень нормоконтроля.

В отличие от семантических анализаторов (BaseSemanticAnalyzer), этот класс
возвращает FormalIssue, поэтому не наследует общий интерфейс, а используется
pipeline.py напрямую.
"""
from typing import List

from docx import Document

from app.models import Profile
from app.schemas import FormalIssue
from app import docx_utils


class RuleBasedAnalyzer:
    """Обёртка над формальными проверками python-docx для использования в пайплайне."""

    name = "rule_based"

    def analyze(self, doc: Document, profile: Profile) -> List[FormalIssue]:
        try:
            return docx_utils.check_formal_rules(doc, profile)
        except Exception as exc:  # pragma: no cover - защитный барьер
            # Формальные проверки не должны "ронять" весь запрос — если
            # структура документа неожиданная, возвращаем пустой список,
            # а вызывающий код (pipeline) добавит предупреждение.
            raise RuleBasedAnalysisError(str(exc)) from exc


class RuleBasedAnalysisError(Exception):
    """Ошибка выполнения формальных проверок (напр. повреждённый .docx)."""
    pass
