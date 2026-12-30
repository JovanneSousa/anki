from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field, field_validator

BacenDeckName = Literal[
    "BACEN::Português",
    "BACEN::Inglês",
    "BACEN::RLM",
    "BACEN::Legislação_e_Etica",
    "BACEN::Fundamentos_Arquitetura_Modelagem_e_Bancos_de_Dados",
    "BACEN::Programação_e_Engenharia_de_Software_Aplicada_a_Dados",
    "BACEN::Engenharia_Integração_e_Processamento_de_Dados",
    "BACEN::Probabilidade_Estatística_Econometria_e_Inferência",
    "BACEN::Análise_Inteligência_de_Negócios_e_Visualização_de_Dados",
    "BACEN::Aprendizado_de_Máquina_Ciência_de_Dados_e_Inteligência_Artificial",
    "BACEN::Qualidade_Governança_Privacidade_Segurança_Ética_e_IA_Responsável",
    "BACEN::Inteligência_de_Decisão_Setor_Público_e_Contexto_Institucional",
]


def sanitize_tag(tag: str) -> str:
    """Normaliza tags para o formato aceito pelo Anki (sem espaços, minúsculas)."""
    normalized = unicodedata.normalize("NFKD", tag.strip().lower())
    ascii_tag = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-z0-9_:-]+", "_", ascii_tag)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned


class Flashcard(BaseModel):
    deck_name: BacenDeckName = Field(
        description=(
            "Baralho exato do edital do BACEN correspondente ao assunto deste card."
        )
    )
    card_type: Literal["basic", "cloze"] = Field(
        description=(
            "Tipo do flashcard: 'basic' para pergunta e resposta direta, "
            "ou 'cloze' para omissão de palavras usando {{c1::termo}}."
        )
    )
    front: str = Field(
        description=(
            "Para 'basic': pergunta objetiva e autocontida. "
            "Para 'cloze': frase completa contendo marcações {{c1::termo}}."
        )
    )
    back: str = Field(
        default="",
        description=(
            "Para 'basic': resposta curta e precisa. "
            "Para 'cloze': nota extra opcional (contexto, explicação ou mnemônico)."
        ),
    )
    tags: list[str] = Field(
        default_factory=list,
        description="De 2 a 4 tags relevantes, sem espaços (usando underscore '_').",
    )

    @field_validator("front", "back", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("tags", mode="before")
    @classmethod
    def normalize_tags(cls, value: object) -> list[str]:
        if not value:
            return []
        if isinstance(value, str):
            raw_tags = value.split()
        else:
            raw_tags = list(value)  # type: ignore[arg-type]

        seen: set[str] = set()
        result: list[str] = []
        for raw in raw_tags:
            tag = sanitize_tag(str(raw))
            if tag and tag not in seen:
                seen.add(tag)
                result.append(tag)
        return result


class FlashcardDeckResponse(BaseModel):
    cards: list[Flashcard] = Field(
        description="Lista de flashcards gerados a partir do material de estudo."
    )
