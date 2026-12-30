from __future__ import annotations

import html
import logging
import tempfile
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Coroutine

from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import NetworkError, TimedOut
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.anki_builder import BuildResult, build_apkg
from src.ankiconnect_service import AnkiConnectService, SyncResult
from src.config import Settings, load_settings
from src.gemini_service import SUPPORTED_EXTENSIONS, GeminiFlashcardService
from src.schemas import Flashcard

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

MAX_TELEGRAM_DOWNLOAD_BYTES = 20 * 1024 * 1024  # Limite padrão da Bot API (20 MB)
MIN_TEXT_LENGTH = 20
AUTO_DECK_MODE = "auto"


def is_auto_deck(deck_name: str | None) -> bool:
    return not deck_name or deck_name.strip().lower() == AUTO_DECK_MODE


def format_deck_label(deck_name: str | None) -> str:
    if is_auto_deck(deck_name):
        return "Automático (Edital BACEN)"
    return deck_name.strip()  # type: ignore[union-attr]


def restricted(
    func: Callable[[Update, ContextTypes.DEFAULT_TYPE], Coroutine[Any, Any, None]],
) -> Callable[[Update, ContextTypes.DEFAULT_TYPE], Coroutine[Any, Any, None]]:
    """Permite execução apenas para o usuário autorizado em TELEGRAM_ALLOWED_USER_ID."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        settings: Settings = context.bot_data["settings"]
        user = update.effective_user
        if user is None or user.id != settings.telegram_allowed_user_id:
            return
        await func(update, context)

    return wrapper


def get_session_deck_name(context: ContextTypes.DEFAULT_TYPE) -> str:
    settings: Settings = context.bot_data["settings"]
    deck_name = context.user_data.get("deck_name") if context.user_data is not None else None
    if isinstance(deck_name, str) and deck_name.strip():
        return deck_name.strip()
    return settings.default_deck_name


def _format_decks_block(deck_counts: dict[str, int]) -> str:
    if not deck_counts:
        return "📚 <b>Baralho:</b> <i>nenhum card novo</i>"
    if len(deck_counts) == 1:
        only_deck = next(iter(deck_counts))
        return f"📚 <b>Baralho:</b> <code>{html.escape(only_deck)}</code>"
    lines = ["📚 <b>Baralhos classificados:</b>"]
    for name, count in sorted(deck_counts.items()):
        lines.append(f"  • <code>{html.escape(name)}</code> ({count})")
    return "\n".join(lines)


def format_summary_caption(result: BuildResult, fallback_warning: str | None = None) -> str:
    decks_block = _format_decks_block(result.deck_counts)
    warning_block = (
        f"\n\n⚠️ <i>Sync automático indisponível ({html.escape(fallback_warning)}); "
        "enviado como .apkg.</i>"
        if fallback_warning
        else ""
    )
    return (
        f"✅ <b>Flashcards gerados com sucesso!</b>\n\n"
        f"{decks_block}\n"
        f"🃏 <b>Total:</b> {result.total_cards} cards\n"
        f"  • Básicos: {result.basic_count}\n"
        f"  • Cloze: {result.cloze_count}"
        f"{warning_block}"
    )


def format_sync_summary(result: SyncResult) -> str:
    decks_block = _format_decks_block(result.deck_counts)
    dup_line = (
        f"\n♻️ <b>Duplicados ignorados:</b> {result.duplicate_cards}"
        if result.duplicate_cards
        else ""
    )
    sync_line = (
        "\n☁️ <b>Sincronizado com o AnkiWeb!</b> Basta abrir o AnkiDroid."
        if result.synced_to_ankiweb
        else "\n💾 <b>Adicionado ao Anki local</b> (auto-sync desativado)."
    )
    return (
        f"✅ <b>Flashcards importados automaticamente!</b>\n\n"
        f"{decks_block}\n"
        f"🃏 <b>Adicionados:</b> {result.added_cards} cards\n"
        f"  • Básicos: {result.basic_count}\n"
        f"  • Cloze: {result.cloze_count}"
        f"{dup_line}"
        f"{sync_line}"
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if isinstance(err, (NetworkError, TimedOut)):
        logger.warning("Erro transitório de rede com o Telegram (retry automático): %s", err)
        return
    logger.error("Erro inesperado no processamento do bot", exc_info=err)


@restricted
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return
    settings: Settings = context.bot_data["settings"]
    current_label = html.escape(format_deck_label(get_session_deck_name(context)))
    sync_mode = (
        "AnkiConnect + Sync automático"
        if settings.anki_connect_url
        else "Arquivo .apkg no Telegram"
    )
    text = (
        "👋 <b>Anki Flashcards Bot — BACEN</b>\n\n"
        "Envie um material de estudo para gerar flashcards prontos para o Anki:\n"
        "• Arquivos <code>.pdf</code>, <code>.md</code> ou <code>.txt</code>\n"
        "• Ou cole diretamente um texto longo no chat\n\n"
        "<b>Classificação de baralhos:</b>\n"
        "• Modo <code>/deck auto</code>: classifica cada card automaticamente nas disciplinas do edital do BACEN\n"
        "• Modo fixo: use <code>/deck Nome::Do::Baralho</code> ou a legenda do arquivo para sobrescrever\n\n"
        f"📚 <b>Modo atual:</b> <code>{current_label}</code>\n"
        f"🔄 <b>Entrega:</b> <code>{sync_mode}</code>"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


@restricted
async def deck_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return

    if not context.args:
        current_label = html.escape(format_deck_label(get_session_deck_name(context)))
        await update.message.reply_text(
            f"📚 <b>Baralho atual da sessão:</b> <code>{current_label}</code>\n\n"
            "• Para classificação automática pelo edital: <code>/deck auto</code>\n"
            "• Para fixar um baralho manual: <code>/deck Categoria::Subcategoria</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    new_deck = " ".join(context.args).strip()
    if not new_deck:
        await update.message.reply_text(
            "⚠️ Informe um nome válido ou <code>/deck auto</code>.",
            parse_mode=ParseMode.HTML,
        )
        return

    if context.user_data is not None:
        context.user_data["deck_name"] = AUTO_DECK_MODE if is_auto_deck(new_deck) else new_deck

    label = html.escape(format_deck_label(new_deck))
    await update.message.reply_text(
        f"✅ Modo de baralho da sessão atualizado para:\n<code>{label}</code>",
        parse_mode=ParseMode.HTML,
    )


async def _send_apkg_result(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    result: BuildResult,
    fallback_warning: str | None = None,
) -> None:
    assert update.message is not None
    assert update.effective_chat is not None

    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id,
        action=ChatAction.UPLOAD_DOCUMENT,
    )
    with result.output_path.open("rb") as apkg_file:
        await update.message.reply_document(
            document=apkg_file,
            filename=result.output_path.name,
            caption=format_summary_caption(result, fallback_warning=fallback_warning),
            parse_mode=ParseMode.HTML,
        )


async def _deliver_flashcards(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    cards: list[Flashcard],
    deck_name: str,
    tmp_dir: Path,
) -> None:
    assert update.message is not None
    settings: Settings = context.bot_data["settings"]
    anki_connect: AnkiConnectService | None = context.bot_data.get("anki_connect")

    if anki_connect is not None:
        try:
            sync_result = await anki_connect.push_cards(cards=cards, deck_name=deck_name)
            await update.message.reply_text(
                format_sync_summary(sync_result),
                parse_mode=ParseMode.HTML,
            )
            if settings.anki_send_apkg_backup:
                build_result = build_apkg(cards=cards, deck_name=deck_name, output_dir=tmp_dir)
                await _send_apkg_result(update, context, build_result)
            return
        except Exception as exc:
            logger.warning(
                "Falha no AnkiConnect (%s); fazendo fallback para envio de .apkg.",
                exc,
            )
            build_result = build_apkg(cards=cards, deck_name=deck_name, output_dir=tmp_dir)
            await _send_apkg_result(update, context, build_result, fallback_warning=str(exc))
            return

    build_result = build_apkg(cards=cards, deck_name=deck_name, output_dir=tmp_dir)
    await _send_apkg_result(update, context, build_result)


@restricted
async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if message is None or message.document is None:
        return

    document = message.document
    original_name = document.file_name or "documento"
    suffix = Path(original_name).suffix.lower()

    if suffix not in SUPPORTED_EXTENSIONS:
        supported_list = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        await message.reply_text(
            f"⚠️ Formato <code>{html.escape(suffix or 'desconhecido')}</code> não suportado.\n"
            f"Envie arquivos nos formatos: <code>{supported_list}</code>.",
            parse_mode=ParseMode.HTML,
        )
        return

    if document.file_size and document.file_size > MAX_TELEGRAM_DOWNLOAD_BYTES:
        await message.reply_text(
            "⚠️ O arquivo excede o limite de 20 MB da API do Telegram. "
            "Comprima o arquivo ou divida em partes menores."
        )
        return

    deck_name = (
        message.caption.strip()
        if message.caption and message.caption.strip()
        else get_session_deck_name(context)
    )
    deck_label = html.escape(format_deck_label(deck_name))

    status_msg = await message.reply_text(
        f"⏳ Processando <code>{html.escape(original_name)}</code> "
        f"(baralho: <code>{deck_label}</code>)...",
        parse_mode=ParseMode.HTML,
    )

    gemini_service: GeminiFlashcardService = context.bot_data["gemini_service"]

    try:
        with tempfile.TemporaryDirectory(prefix="anki_bot_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            input_path = tmp_dir / f"input{suffix}"

            telegram_file = await context.bot.get_file(document.file_id)
            await telegram_file.download_to_drive(custom_path=str(input_path))

            cards = await gemini_service.generate_from_file(input_path)
            await _deliver_flashcards(update, context, cards, deck_name, tmp_dir)

        await status_msg.delete()
    except Exception as exc:
        logger.exception("Erro ao processar documento %s", original_name)
        await status_msg.edit_text(
            f"❌ Não foi possível gerar os flashcards:\n<code>{html.escape(str(exc))}</code>",
            parse_mode=ParseMode.HTML,
        )


@restricted
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if message is None or not message.text:
        return

    content = message.text.strip()
    if len(content) < MIN_TEXT_LENGTH:
        await message.reply_text(
            "ℹ️ Envie um texto mais completo (pelo menos 20 caracteres), um arquivo "
            "<code>.pdf</code> / <code>.md</code> / <code>.txt</code>, ou use <code>/help</code>.",
            parse_mode=ParseMode.HTML,
        )
        return

    deck_name = get_session_deck_name(context)
    deck_label = html.escape(format_deck_label(deck_name))
    status_msg = await message.reply_text(
        f"⏳ Gerando flashcards (baralho: <code>{deck_label}</code>)...",
        parse_mode=ParseMode.HTML,
    )

    gemini_service: GeminiFlashcardService = context.bot_data["gemini_service"]

    try:
        with tempfile.TemporaryDirectory(prefix="anki_bot_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            cards = await gemini_service.generate_from_text(content)
            await _deliver_flashcards(update, context, cards, deck_name, tmp_dir)

        await status_msg.delete()
    except Exception as exc:
        logger.exception("Erro ao processar mensagem de texto")
        await status_msg.edit_text(
            f"❌ Não foi possível gerar os flashcards:\n<code>{html.escape(str(exc))}</code>",
            parse_mode=ParseMode.HTML,
        )


def build_application(settings: Settings) -> Application:
    app = ApplicationBuilder().token(settings.telegram_bot_token).build()

    app.bot_data["settings"] = settings
    app.bot_data["gemini_service"] = GeminiFlashcardService(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        prompts_file=settings.prompts_file,
        syllabus_file=settings.syllabus_file,
    )
    app.bot_data["anki_connect"] = (
        AnkiConnectService(
            url=settings.anki_connect_url,
            api_key=settings.anki_connect_key,
            auto_sync=settings.anki_auto_sync,
        )
        if settings.anki_connect_url
        else None
    )

    app.add_handler(CommandHandler(["start", "help"], start_command))
    app.add_handler(CommandHandler("deck", deck_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_error_handler(error_handler)

    return app


def main() -> None:
    settings = load_settings()
    logger.info(
        "Iniciando bot (modelo=%s, baralho padrão=%s, anki_connect=%s)",
        settings.gemini_model,
        settings.default_deck_name,
        "ativo" if settings.anki_connect_url else "desativado",
    )
    app = build_application(settings)
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
