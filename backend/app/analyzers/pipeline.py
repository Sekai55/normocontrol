"""
Пайплайн анализа документа.

Всегда выполняет формальные (rule-based) проверки. Семантический анализ
через LLM подключается опционально, в зависимости от текущих настроек
(из БД, см. crud.get_llm_settings). При любой ошибке LLM (сеть, ключ,
квота, невалидный ответ) пайплайн НЕ падает — возвращает только формальные
проверки и добавляет предупреждение в warnings.
"""
from typing import List, Optional

from docx import Document
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Profile
from app.schemas import AnalyzeResult, ReferencesReport, SemanticIssue, StructuralIssue
from app.analyzers.rule_based import RuleBasedAnalyzer, RuleBasedAnalysisError
from app.analyzers.structural_rules import StructuralRulesAnalyzer
from app.analyzers.references_checker import ReferencesChecker
from app.analyzers.llm_analyzer import LLMAnalyzer, LLMAnalysisError
from app.analyzers.noop_analyzer import NoOpAnalyzer
from app import crud


def run_pipeline(db: Session, doc: Document, profile: Profile, rules_only: bool = False) -> AnalyzeResult:
    """
    Запускает полный пайплайн анализа документа.

    rules_only=True принудительно отключает семантический анализ (используется
    эндпоинтом /api/analyze/rules-only), даже если ИИ включён в настройках.
    """
    warnings: List[str] = []

    # --- 1. Формальные проверки (всегда) ---
    rule_analyzer = RuleBasedAnalyzer()
    try:
        formal_issues = rule_analyzer.analyze(doc, profile)
    except RuleBasedAnalysisError as exc:
        formal_issues = []
        warnings.append(f"Не удалось выполнить формальные проверки: {exc}")

    # --- 2. Структурные требования расширенного профиля (если заданы) ---
    # Это тоже детерминированные, "бесплатные" проверки (без ИИ), поэтому
    # выполняются всегда, в том числе в режиме rules_only.
    structural_issues: List[StructuralIssue] = []
    if profile.extended_rules:
        try:
            structural_analyzer = StructuralRulesAnalyzer()
            structural_issues = structural_analyzer.analyze(doc, profile.extended_rules)
        except Exception as exc:  # pragma: no cover - защитный барьер
            warnings.append(f"Не удалось выполнить проверку структурных требований: {exc}")

    # --- 3. Список использованных источников: отдельная проверка каждой записи ---
    # Тоже детерминированная (без ИИ), поэтому выполняется всегда, в т.ч. в rules_only.
    references: Optional[ReferencesReport] = None
    if profile.extended_rules:
        try:
            references = ReferencesChecker().analyze(doc, profile.extended_rules)
        except Exception as exc:  # pragma: no cover - защитный барьер
            warnings.append(f"Не удалось проверить список источников: {type(exc).__name__}: {exc}")

    # --- 4. Семантический анализ (опционально) ---
    semantic_issues: List[SemanticIssue] = []

    if rules_only:
        return AnalyzeResult(
            formal_issues=formal_issues,
            structural_issues=structural_issues,
            references=references,
            semantic_issues=[],
            warnings=warnings,
        )

    llm_settings = crud.get_llm_settings(db)

    if not llm_settings.enabled:
        analyzer = NoOpAnalyzer()
        semantic_issues = analyzer.analyze(doc)
    else:
        try:
            analyzer = LLMAnalyzer(
                base_url=llm_settings.base_url,
                api_key=llm_settings.api_key,
                model_name=llm_settings.model_name,
                # Таймаут из .env (LLM_TIMEOUT). Раньше он не передавался и
                # молча действовало значение по умолчанию 30 с — на длинных
                # документах модель не успевала ответить.
                timeout=get_settings().llm_timeout,
            )
            semantic_issues = analyzer.analyze(doc)
        except LLMAnalysisError as exc:
            # Graceful fallback: продолжаем с одними формальными проверками
            semantic_issues = []
            warnings.append(f"ИИ-анализ недоступен: {exc}")
        except Exception as exc:  # pragma: no cover - страховка от непредвиденных ошибок SDK
            # Конструктор клиента или сама библиотека может кинуть исключение,
            # не являющееся LLMAnalysisError (см. llm_analyzer.py) — не даём
            # этому уронить весь запрос /api/analyze.
            semantic_issues = []
            warnings.append(f"ИИ-анализ недоступен: {type(exc).__name__}: {exc}")

    return AnalyzeResult(
        formal_issues=formal_issues,
        structural_issues=structural_issues,
        references=references,
        semantic_issues=semantic_issues,
        warnings=warnings,
    )
