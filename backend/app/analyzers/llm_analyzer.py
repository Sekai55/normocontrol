"""
Семантический анализатор на основе внешней LLM через OpenAI-совместимый API.

Работает с любым провайдером, реализующим интерфейс /chat/completions
(Ollama, GigaChat, YandexGPT, GroqCloud, OpenRouter, Google Gemini через
совместимый эндпоинт и т.д.) — см. README для конкретных base_url/моделей.

Модель обязана вернуть СТРОГИЙ JSON вида:
{"errors": [{"type": "semantic", "severity": "high|medium|low",
             "message": "...", "suggestion": "..."}]}
Ответ валидируется через Pydantic (LLMErrorsResponse). Любая ошибка сети,
авторизации, квоты или невалидного JSON приводит к исключению
LLMAnalysisError, которое перехватывается в pipeline.py для graceful fallback.
"""
import json
import re
import uuid
from typing import List, Optional
from urllib.parse import urlparse

import httpx
from docx import Document
from openai import OpenAI, APIError, APIConnectionError, AuthenticationError, RateLimitError
from pydantic import ValidationError

from app.analyzers.base import BaseSemanticAnalyzer
from app.schemas import SemanticIssue, LLMErrorsResponse
from app import docx_utils

# --- GigaChat (Сбер): особый случай ---------------------------------------
# GigaChat НЕ работает как обычный OpenAI-совместимый провайдер с постоянным
# API-ключом, хотя формат запроса/ответа chat/completions у него такой же:
#   1. В поле "API Key" нужно вставлять не сам ключ доступа, а "Авторизационные
#      данные" (Base64 от client_id:client_secret, копируются целиком из
#      личного кабинета developers.sber.ru — "Сгенерировать новый Client Secret").
#      Их нужно ОБМЕНЯТЬ на короткоживущий access_token через отдельный OAuth-
#      эндпоинт (ngw.devices.sberbank.ru) — обычный Bearer с "Авторизационными
#      данными" напрямую в chat/completions не пройдёт.
#   2. Токен живёт всего 30 минут, поэтому получаем свежий перед каждым запросом,
#      а не кэшируем между вызовами.
#   3. GigaChat использует сертификаты российского Минцифры, которых нет в
#      стандартном хранилище доверенных корневых сертификатов — без отключения
#      проверки TLS запрос падает с ошибкой проверки сертификата. Это
#      компромисс по безопасности: если для вас это неприемлемо, установите
#      корневой сертификат Минцифры в контейнер backend и уберите verify=False
#      ниже (или используйте mTLS-сертификат вместо пароля — GigaChat это тоже
#      поддерживает, но здесь не реализовано).
GIGACHAT_HOSTS = {"gigachat.devices.sberbank.ru", "gigachat-preview.devices.sberbank.ru", "api.giga.chat"}
GIGACHAT_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
# Физлица/ИП — GIGACHAT_API_PERS; для юрлиц смените на GIGACHAT_API_B2B или GIGACHAT_API_CORP
GIGACHAT_SCOPE = "GIGACHAT_API_PERS"


def _is_gigachat_host(base_url: str) -> bool:
    try:
        return (urlparse(base_url).hostname or "").lower() in GIGACHAT_HOSTS
    except Exception:
        return False

SYSTEM_PROMPT = (
    "Ты — эксперт по нормоконтролю и редактированию официальных документов "
    "(курсовые, дипломы, деловая документация). Тебе дан текст документа. "
    "Найди СМЫСЛОВЫЕ и СТИЛИСТИЧЕСКИЕ проблемы: логические противоречия, "
    "неоднозначные формулировки, несогласованность терминологии, повторы, "
    "нарушения делового стиля. НЕ проверяй форматирование (шрифты, отступы, "
    "интервалы) — это делает отдельная система. "
    "Ответь СТРОГО в формате JSON без каких-либо пояснений, markdown-разметки "
    "или текста до/после JSON. Формат:\n"
    '{"errors": [{"type": "semantic", "severity": "high|medium|low", '
    '"message": "описание проблемы", "suggestion": "как исправить"}]}\n'
    "Если проблем не найдено, верни {\"errors\": []}."
)


class LLMAnalysisError(Exception):
    """Любая ошибка при обращении к LLM: сеть, авторизация, квота, невалидный ответ."""
    pass


class LLMAnalyzer(BaseSemanticAnalyzer):
    name = "llm"

    def __init__(self, base_url: str, api_key: str, model_name: str, timeout: int = 30):
        # Частые ошибки при заполнении настроек — не забытая "https://",
        # случайный пробел или лишний слэш на конце — раньше приводили не к
        # понятному сообщению, а к голой 500-й ошибке (конструктор клиента
        # вызывался вне обработчика LLMAnalysisError в main.py). Проверяем
        # и нормализуем здесь, чтобы ошибка была видна сразу и по существу.
        base_url = (base_url or "").strip().rstrip("/")
        if not base_url:
            raise LLMAnalysisError("Не указан Base URL провайдера LLM")
        if not re.match(r"^https?://", base_url, re.IGNORECASE):
            raise LLMAnalysisError(
                f'Base URL должен начинаться с "http://" или "https://" (получено: "{base_url}")'
            )
        if not (model_name or "").strip():
            raise LLMAnalysisError("Не указано название модели")

        self.base_url = base_url
        self.api_key = api_key
        self.model_name = model_name.strip()
        self.timeout = timeout
        self.is_gigachat = _is_gigachat_host(base_url)

        if self.is_gigachat:
            # Клиент строится лениво в _client_for_request(): каждому запросу
            # нужен свежий access_token (см. пояснение выше), поэтому здесь
            # только проверяем, что "Авторизационные данные" вообще заданы.
            if not (api_key or "").strip():
                raise LLMAnalysisError(
                    'Для GigaChat в поле "API Key" нужно вставить "Авторизационные данные" '
                    "(Base64 client_id:client_secret) из личного кабинета developers.sber.ru, "
                    "а не оставлять поле пустым"
                )
            self._client = None
            return

        try:
            self._client = self._build_openai_client(api_key or "not-needed")
        except TypeError as exc:
            if "proxies" in str(exc):
                # Известная несовместимость версий: openai==1.35.7 передаёт в
                # httpx.Client(...) аргумент "proxies", убранный в httpx 0.28+.
                # См. requirements.txt (httpx закреплён на 0.27.2) — если это
                # всплыло, значит образ собран со старым requirements.txt.
                raise LLMAnalysisError(
                    "Несовместимые версии библиотек openai/httpx (параметр 'proxies' "
                    "убран в httpx 0.28+). Обновите backend/requirements.txt (нужен "
                    "httpx==0.27.2) и пересоберите образ: docker-compose up --build"
                ) from exc
            raise LLMAnalysisError(f"Не удалось создать клиент для {base_url}: {exc}") from exc
        except Exception as exc:
            raise LLMAnalysisError(f"Не удалось создать клиент для {base_url}: {exc}") from exc

    def _build_openai_client(self, bearer_token: str, insecure: bool = False) -> OpenAI:
        http_client = httpx.Client(verify=False, timeout=self.timeout) if insecure else None
        return OpenAI(base_url=self.base_url, api_key=bearer_token, timeout=self.timeout, http_client=http_client)

    def _fetch_gigachat_token(self) -> str:
        """Обменивает 'Авторизационные данные' на короткоживущий access_token (30 мин)."""
        try:
            resp = httpx.post(
                GIGACHAT_OAUTH_URL,
                headers={
                    "Authorization": f"Basic {self.api_key}",
                    "RqUID": str(uuid.uuid4()),
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={"scope": GIGACHAT_SCOPE},
                verify=False,  # см. пояснение про сертификаты Минцифры выше
                timeout=self.timeout,
            )
        except Exception as exc:
            raise LLMAnalysisError(f"Не удалось подключиться к серверу авторизации GigaChat: {exc}") from exc

        if resp.status_code == 401:
            raise LLMAnalysisError(
                'GigaChat отклонил ключ (401). Проверьте, что в поле "API Key" вставлены '
                'полностью "Авторизационные данные" (Base64 client_id:client_secret) из '
                "личного кабинета developers.sber.ru, а не Client ID/Client Secret по отдельности"
            )
        if resp.status_code != 200:
            raise LLMAnalysisError(f"GigaChat вернул ошибку авторизации (HTTP {resp.status_code}): {resp.text[:300]}")

        try:
            token = resp.json()["access_token"]
        except Exception as exc:
            raise LLMAnalysisError(f"Не удалось разобрать ответ сервера авторизации GigaChat: {exc}") from exc
        return token

    def _client_for_request(self) -> OpenAI:
        if not self.is_gigachat:
            return self._client
        token = self._fetch_gigachat_token()
        return self._build_openai_client(token, insecure=True)

    def _extract_json(self, raw_text: str) -> dict:
        """Извлекает JSON из ответа модели, даже если она обернула его в ```json ... ```."""
        cleaned = raw_text.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        # На случай, если модель добавила текст вокруг JSON — вырезаем первую { ... последнюю }
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1:
            raise LLMAnalysisError("Модель вернула ответ без JSON-объекта")
        return json.loads(cleaned[start:end + 1])

    def analyze(self, doc: Document) -> List[SemanticIssue]:
        text = docx_utils.extract_full_text(doc)
        if not text.strip():
            return []

        try:
            client = self._client_for_request()
            response = client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Текст документа:\n\n{text}"},
                ],
                temperature=0.2,
            )
        except LLMAnalysisError:
            raise
        except AuthenticationError as exc:
            raise LLMAnalysisError(f"Ошибка авторизации у провайдера LLM: {exc}") from exc
        except RateLimitError as exc:
            raise LLMAnalysisError(f"Превышена квота/лимит запросов провайдера LLM: {exc}") from exc
        except APIConnectionError as exc:
            raise LLMAnalysisError(f"Не удалось подключиться к LLM ({self.base_url}): {exc}") from exc
        except APIError as exc:
            raise LLMAnalysisError(f"Ошибка API провайдера LLM: {exc}") from exc
        except Exception as exc:  # pragma: no cover - непредвиденные ошибки SDK
            raise LLMAnalysisError(f"Непредвиденная ошибка при обращении к LLM: {exc}") from exc

        if not response.choices:
            raise LLMAnalysisError("LLM вернула пустой ответ")

        raw_content = response.choices[0].message.content or ""

        try:
            parsed_json = self._extract_json(raw_content)
            validated = LLMErrorsResponse.model_validate(parsed_json)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMAnalysisError(f"Ответ модели не прошёл валидацию JSON-схемы: {exc}") from exc

        return [
            SemanticIssue(
                type=item.type,
                severity=item.severity,
                message=item.message,
                suggestion=item.suggestion,
            )
            for item in validated.errors
        ]

    def test_connection(self) -> None:
        """Лёгкий запрос для проверки соединения (используется /api/llm/test)."""
        try:
            client = self._client_for_request()
            client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=5,
            )
        except LLMAnalysisError:
            raise
        except AuthenticationError as exc:
            raise LLMAnalysisError(f"Ошибка авторизации: {exc}") from exc
        except RateLimitError as exc:
            raise LLMAnalysisError(f"Превышен лимит запросов: {exc}") from exc
        except APIConnectionError as exc:
            raise LLMAnalysisError(f"Нет соединения с {self.base_url}: {exc}") from exc
        except APIError as exc:
            raise LLMAnalysisError(f"Ошибка API: {exc}") from exc
        except Exception as exc:  # pragma: no cover
            raise LLMAnalysisError(f"Непредвиденная ошибка: {exc}") from exc
