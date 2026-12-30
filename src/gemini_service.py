from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from google import genai
from google.genai import types

from src.schemas import Flashcard, FlashcardDeckResponse

logger = logging.getLogger(__name__)

SUPPORTED_TEXT_EXTENSIONS = {".md", ".txt"}
SUPPORTED_PDF_EXTENSIONS = {".pdf"}
SUPPORTED_EXTENSIONS = SUPPORTED_TEXT_EXTENSIONS | SUPPORTED_PDF_EXTENSIONS


class GeminiFlashcardService:
    def __init__(
        self,
        api_key: str,
        model: str,
        prompts_file: Path,
        syllabus_file: Path | None = None,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._prompts_file = prompts_file
        self._syllabus_file = syllabus_file

    def _load_system_prompt(self) -> str:
        if not self._prompts_file.exists():
            raise FileNotFoundError(
                f"Arquivo de critérios de prompt não encontrado: {self._prompts_file}"
            )
        parts = [self._prompts_file.read_text(encoding="utf-8").strip()]
        if self._syllabus_file and self._syllabus_file.exists():
            parts.append(self._syllabus_file.read_text(encoding="utf-8").strip())
        return "\n\n---\n\n".join(parts)

    def _build_config(self) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=self._load_system_prompt(),
            response_mime_type="application/json",
            response_schema=FlashcardDeckResponse,
            temperature=0.3,
        )

    @staticmethod
    def _parse_response(response: types.GenerateContentResponse) -> list[Flashcard]:
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, FlashcardDeckResponse):
            return parsed.cards

        text = getattr(response, "text", None)
        if not text:
            raise ValueError("O Gemini retornou uma resposta vazia.")

        deck_response = FlashcardDeckResponse.model_validate_json(text)
        return deck_response.cards

    def _generate_from_text_sync(
        self,
        content: str,
        source_name: str | None = None,
    ) -> list[Flashcard]:
        header = (
            f"Gere flashcards de alta qualidade a partir do material abaixo (arquivo: {source_name})."
            if source_name
            else "Gere flashcards de alta qualidade a partir do texto de estudo abaixo."
        )
        prompt = f"{header}\n\n---\n{content}\n---"

        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=self._build_config(),
        )
        return self._parse_response(response)

    def _generate_from_pdf_sync(self, file_path: Path) -> list[Flashcard]:
        uploaded_file = self._client.files.upload(
            file=str(file_path),
            config=types.UploadFileConfig(mime_type="application/pdf"),
        )
        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=[
                    uploaded_file,
                    "Analise cuidadosamente o documento PDF anexo e gere flashcards de alta qualidade seguindo todas as diretrizes.",
                ],
                config=self._build_config(),
            )
            return self._parse_response(response)
        finally:
            if uploaded_file and uploaded_file.name:
                try:
                    self._client.files.delete(name=uploaded_file.name)
                except Exception:
                    logger.warning(
                        "Não foi possível remover arquivo temporário do Gemini: %s",
                        uploaded_file.name,
                        exc_info=True,
                    )

    @staticmethod
    def _read_text_file(file_path: Path) -> str:
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="latin-1")

    async def generate_from_text(self, text: str) -> list[Flashcard]:
        return await asyncio.to_thread(self._generate_from_text_sync, text)

    async def generate_from_file(self, file_path: Path) -> list[Flashcard]:
        suffix = file_path.suffix.lower()
        if suffix in SUPPORTED_PDF_EXTENSIONS:
            return await asyncio.to_thread(self._generate_from_pdf_sync, file_path)

        if suffix in SUPPORTED_TEXT_EXTENSIONS:
            content = self._read_text_file(file_path).strip()
            if not content:
                raise ValueError("O arquivo enviado está vazio.")
            return await asyncio.to_thread(
                self._generate_from_text_sync,
                content,
                file_path.name,
            )

        raise ValueError(f"Formato de arquivo não suportado: {suffix}")
