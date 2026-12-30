from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from src.anki_builder import (
    BASIC_MODEL_NAME,
    CARD_CSS,
    CLOZE_MODEL_NAME,
    CLOZE_PATTERN,
)
from src.schemas import Flashcard

logger = logging.getLogger(__name__)


class AnkiConnectError(RuntimeError):
    """Erro retornado pela API do AnkiConnect."""


@dataclass(frozen=True)
class SyncResult:
    deck_counts: dict[str, int]
    added_cards: int
    duplicate_cards: int
    basic_count: int
    cloze_count: int
    synced_to_ankiweb: bool


class AnkiConnectService:
    def __init__(
        self,
        url: str,
        api_key: str | None = None,
        auto_sync: bool = True,
        timeout: float = 60.0,
    ) -> None:
        self._url = url.rstrip("/")
        self._api_key = api_key or None
        self._auto_sync = auto_sync
        self._timeout = timeout

    async def _invoke(
        self,
        client: httpx.AsyncClient,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"action": action, "version": 6}
        if self._api_key:
            payload["key"] = self._api_key
        if params is not None:
            payload["params"] = params

        response = await client.post(self._url, json=payload)
        response.raise_for_status()
        data = response.json()

        if not isinstance(data, dict) or "error" not in data or "result" not in data:
            raise AnkiConnectError(f"Resposta inesperada do AnkiConnect na ação '{action}'.")
        if data["error"] is not None:
            raise AnkiConnectError(f"AnkiConnect '{action}' falhou: {data['error']}")
        return data["result"]

    async def _ensure_models(self, client: httpx.AsyncClient) -> None:
        existing_models = set(await self._invoke(client, "modelNames"))

        if BASIC_MODEL_NAME not in existing_models:
            await self._invoke(
                client,
                "createModel",
                {
                    "modelName": BASIC_MODEL_NAME,
                    "inOrderFields": ["Front", "Back"],
                    "css": CARD_CSS,
                    "isCloze": False,
                    "cardTemplates": [
                        {
                            "Name": "Card 1",
                            "Front": '<div class="front">{{Front}}</div>',
                            "Back": (
                                '<div class="front">{{FrontSide}}</div>'
                                '<hr id="answer"><div class="back">{{Back}}</div>'
                            ),
                        }
                    ],
                },
            )

        if CLOZE_MODEL_NAME not in existing_models:
            await self._invoke(
                client,
                "createModel",
                {
                    "modelName": CLOZE_MODEL_NAME,
                    "inOrderFields": ["Text", "Extra"],
                    "css": CARD_CSS,
                    "isCloze": True,
                    "cardTemplates": [
                        {
                            "Name": "Cloze",
                            "Front": '<div class="front">{{cloze:Text}}</div>',
                            "Back": (
                                '<div class="front">{{cloze:Text}}</div>'
                                '{{#Extra}}<hr id="answer"><div class="extra">{{Extra}}</div>{{/Extra}}'
                            ),
                        }
                    ],
                },
            )

    async def push_cards(
        self,
        cards: list[Flashcard],
        deck_name: str | None = None,
    ) -> SyncResult:
        override_deck = (
            deck_name.strip()
            if deck_name and deck_name.strip() and deck_name.strip().lower() != "auto"
            else None
        )

        notes_payload: list[dict[str, Any]] = []
        note_meta: list[tuple[str, str]] = []  # (target_deck_name, "basic" | "cloze")
        target_decks: set[str] = set()

        for card in cards:
            front = card.front.strip()
            back = card.back.strip()
            if not front:
                continue

            is_valid_cloze = card.card_type == "cloze" and bool(CLOZE_PATTERN.search(front))
            if not is_valid_cloze and not back:
                continue

            target_deck = override_deck or card.deck_name
            target_decks.add(target_deck)

            if is_valid_cloze:
                notes_payload.append(
                    {
                        "deckName": target_deck,
                        "modelName": CLOZE_MODEL_NAME,
                        "fields": {"Text": front, "Extra": back},
                        "options": {"allowDuplicate": False},
                        "tags": card.tags,
                    }
                )
                note_meta.append((target_deck, "cloze"))
            else:
                notes_payload.append(
                    {
                        "deckName": target_deck,
                        "modelName": BASIC_MODEL_NAME,
                        "fields": {"Front": front, "Back": back},
                        "options": {"allowDuplicate": False},
                        "tags": card.tags,
                    }
                )
                note_meta.append((target_deck, "basic"))

        if not notes_payload:
            raise ValueError("Nenhum flashcard válido foi gerado a partir do conteúdo fornecido.")

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            await self._ensure_models(client)

            for deck in sorted(target_decks):
                await self._invoke(client, "createDeck", {"deck": deck})

            note_ids: list[int | None] = await self._invoke(
                client,
                "addNotes",
                {"notes": notes_payload},
            )

            deck_counts: dict[str, int] = {}
            added_cards = 0
            duplicate_cards = 0
            basic_count = 0
            cloze_count = 0

            for note_id, (target_deck, kind) in zip(note_ids, note_meta, strict=True):
                if note_id is None:
                    duplicate_cards += 1
                    continue
                added_cards += 1
                deck_counts[target_deck] = deck_counts.get(target_deck, 0) + 1
                if kind == "cloze":
                    cloze_count += 1
                else:
                    basic_count += 1

            synced = False
            if self._auto_sync:
                await self._invoke(client, "sync")
                synced = True

        return SyncResult(
            deck_counts=deck_counts,
            added_cards=added_cards,
            duplicate_cards=duplicate_cards,
            basic_count=basic_count,
            cloze_count=cloze_count,
            synced_to_ankiweb=synced,
        )
