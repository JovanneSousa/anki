from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import genanki

from src.schemas import Flashcard

# IDs fixos de modelo garantem que novas importações no Anki não dupliquem tipos de nota.
BASIC_MODEL_ID = 1607392319
CLOZE_MODEL_ID = 1607392320
BASIC_MODEL_NAME = "Gemini Bot Basic"
CLOZE_MODEL_NAME = "Gemini Bot Cloze"

CLOZE_PATTERN = re.compile(r"\{\{c\d+::.+?\}\}", re.DOTALL)

CARD_CSS = """
.card {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 18px;
  line-height: 1.55;
  color: #1f2328;
  background-color: #ffffff;
  text-align: left;
  padding: 20px;
  max-width: 680px;
  margin: 0 auto;
  word-wrap: break-word;
}

.front {
  font-size: 19px;
  font-weight: 500;
}

.back, .extra {
  font-size: 17px;
  color: #24292f;
}

.extra {
  margin-top: 12px;
  padding: 12px 14px;
  border-left: 3px solid #0969da;
  background-color: #f6f8fa;
  border-radius: 6px;
  font-size: 15px;
}

hr#answer {
  border: 0;
  border-top: 1px solid #d0d7de;
  margin: 18px 0;
}

.cloze {
  font-weight: 700;
  color: #0969da;
}

code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9em;
  background-color: #f0f3f6;
  color: #1f2328;
  padding: 2px 6px;
  border-radius: 4px;
}

/* Suporte ao modo escuro (AnkiDesktop, AnkiDroid, AnkiMobile) */
.nightMode .card,
.night_mode .card {
  color: #e6edf3;
  background-color: #0d1117;
}

.nightMode .back,
.night_mode .back,
.nightMode .extra,
.night_mode .extra {
  color: #e6edf3;
}

.nightMode .extra,
.night_mode .extra {
  border-left-color: #58a6ff;
  background-color: #161b22;
}

.nightMode hr#answer,
.night_mode hr#answer {
  border-top-color: #30363d;
}

.nightMode .cloze,
.night_mode .cloze {
  color: #58a6ff;
}

.nightMode code,
.night_mode code {
  background-color: #21262d;
  color: #f0f6fc;
}

@media (prefers-color-scheme: dark) {
  .card {
    color: #e6edf3;
    background-color: #0d1117;
  }
  .back, .extra {
    color: #e6edf3;
  }
  .extra {
    border-left-color: #58a6ff;
    background-color: #161b22;
  }
  hr#answer {
    border-top-color: #30363d;
  }
  .cloze {
    color: #58a6ff;
  }
  code {
    background-color: #21262d;
    color: #f0f6fc;
  }
}
""".strip()

BASIC_MODEL = genanki.Model(
    BASIC_MODEL_ID,
    BASIC_MODEL_NAME,
    fields=[
        {"name": "Front"},
        {"name": "Back"},
    ],
    templates=[
        {
            "name": "Card 1",
            "qfmt": '<div class="front">{{Front}}</div>',
            "afmt": '<div class="front">{{FrontSide}}</div><hr id="answer"><div class="back">{{Back}}</div>',
        },
    ],
    css=CARD_CSS,
)

CLOZE_MODEL = genanki.Model(
    CLOZE_MODEL_ID,
    CLOZE_MODEL_NAME,
    model_type=genanki.Model.CLOZE,
    fields=[
        {"name": "Text"},
        {"name": "Extra"},
    ],
    templates=[
        {
            "name": "Cloze",
            "qfmt": '<div class="front">{{cloze:Text}}</div>',
            "afmt": (
                '<div class="front">{{cloze:Text}}</div>'
                "{{#Extra}}<hr id=\"answer\"><div class=\"extra\">{{Extra}}</div>{{/Extra}}"
            ),
        },
    ],
    css=CARD_CSS,
)


@dataclass(frozen=True)
class BuildResult:
    output_path: Path
    deck_counts: dict[str, int]
    total_cards: int
    basic_count: int
    cloze_count: int


def generate_deck_id(deck_name: str) -> int:
    """Gera um deck_id inteiro positivo determinístico baseado no nome do baralho."""
    normalized = deck_name.strip().encode("utf-8")
    digest = hashlib.sha256(normalized).digest()
    # Garante um inteiro positivo de 31 bits na faixa [1_073_741_824, 2_147_483_647]
    return (1 << 30) | (int.from_bytes(digest[:4], "big") & 0x3FFFFFFF)


def sanitize_filename(deck_name: str) -> str:
    """Converte o nome do baralho em um nome de arquivo seguro para o .apkg."""
    normalized = unicodedata.normalize("NFKD", deck_name.strip())
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = ascii_name.replace("::", "_")
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "flashcards"


def build_apkg(
    cards: list[Flashcard],
    deck_name: str | None,
    output_dir: Path,
) -> BuildResult:
    """Empacota Flashcards em um arquivo .apkg (suporta 1 ou vários baralhos)."""
    override_deck = (
        deck_name.strip()
        if deck_name and deck_name.strip() and deck_name.strip().lower() != "auto"
        else None
    )

    decks_by_name: dict[str, genanki.Deck] = {}
    deck_counts: dict[str, int] = {}
    basic_count = 0
    cloze_count = 0

    for card in cards:
        front = card.front.strip()
        back = card.back.strip()
        if not front:
            continue

        is_valid_cloze = card.card_type == "cloze" and bool(CLOZE_PATTERN.search(front))
        if not is_valid_cloze and not back:
            continue

        target_deck_name = override_deck or card.deck_name
        deck = decks_by_name.get(target_deck_name)
        if deck is None:
            deck = genanki.Deck(generate_deck_id(target_deck_name), target_deck_name)
            decks_by_name[target_deck_name] = deck
            deck_counts[target_deck_name] = 0

        if is_valid_cloze:
            note = genanki.Note(
                model=CLOZE_MODEL,
                fields=[front, back],
                tags=card.tags,
            )
            deck.add_note(note)
            cloze_count += 1
        else:
            # Se um card marcado como cloze vier sem {{c1::...}}, faz fallback seguro para básico.
            note = genanki.Note(
                model=BASIC_MODEL,
                fields=[front, back],
                tags=card.tags,
            )
            deck.add_note(note)
            basic_count += 1

        deck_counts[target_deck_name] += 1

    total_cards = basic_count + cloze_count
    if total_cards == 0:
        raise ValueError("Nenhum flashcard válido foi gerado a partir do conteúdo fornecido.")

    if len(decks_by_name) == 1:
        only_deck_name = next(iter(decks_by_name))
        filename = f"{sanitize_filename(only_deck_name)}.apkg"
    else:
        filename = "BACEN_Multidisciplinar.apkg"

    output_path = output_dir / filename
    genanki.Package(list(decks_by_name.values())).write_to_file(str(output_path))

    return BuildResult(
        output_path=output_path,
        deck_counts=deck_counts,
        total_cards=total_cards,
        basic_count=basic_count,
        cloze_count=cloze_count,
    )
