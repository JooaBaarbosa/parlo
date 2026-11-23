import argparse
import asyncio
import getpass
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx2

from parlo.auth.passwords import hash_password
from parlo.config import get_settings
from parlo.db import make_engine, make_session_factory
from parlo.jobs.cleanup import purge_expired_visitors
from parlo.llm.base import LLMError
from parlo.llm.factory import make_llm
from parlo.reading import repository as reading_repo
from parlo.reading.catalog import load_catalog
from parlo.reading.glossary import estimate_gloss_cost, gloss_page
from parlo.reading.importer import ImportResult, import_catalog
from parlo.reading.models import ReadingPage
from parlo.vocab.importer import import_words

KAGGLE_DATASET = "mohammadkhr/oxford-english-vocabulary-with-ipa-and-collocations"
CSV_NAME = "oxford_english_vocabulary.csv"


def _download() -> Path:
    import kagglehub

    return Path(kagglehub.dataset_download(KAGGLE_DATASET)) / CSV_NAME


async def _import(csv_path: Path) -> int:
    engine = make_engine(get_settings().database_url)
    try:
        async with make_session_factory(engine)() as session:
            return await import_words(session, csv_path)
    finally:
        await engine.dispose()


async def _cleanup() -> int:
    engine = make_engine(get_settings().database_url)
    try:
        async with make_session_factory(engine)() as session:
            return await purge_expired_visitors(session, datetime.now(UTC))
    finally:
        await engine.dispose()


async def _import_readings(
    catalog: Path, source_dir: Path | None
) -> dict[str, ImportResult | Exception]:
    entries = load_catalog(catalog)
    engine = make_engine(get_settings().database_url)
    try:
        async with (
            make_session_factory(engine)() as session,
            httpx2.AsyncClient(timeout=60, follow_redirects=True) as client,
        ):
            return await import_catalog(session, entries, source_dir=source_dir, client=client)
    finally:
        await engine.dispose()


def _report_readings(results: dict[str, ImportResult | Exception]) -> bool:
    """Print one line per book; True when every book was imported."""
    ok = True
    for book_id, result in results.items():
        if isinstance(result, ImportResult):
            print(
                f"{book_id}: {result.pages} páginas ({result.changed} novas ou alteradas, "
                f"{result.removed} removidas)"
            )
        else:
            ok = False
            print(f"{book_id}: ERRO {type(result).__name__}: {result}")
    return ok


async def _gloss_readings(assume_yes: bool) -> int:
    """Gloss every page without a glossary; returns the process exit code."""
    settings = get_settings()
    if settings.gloss_model not in settings.model_prices:
        print(
            f"Modelo {settings.gloss_model!r} sem preço em PARLO_MODEL_PRICES; "
            "configure o preço antes de gerar glossários.",
            file=sys.stderr,
        )
        return 1
    engine = make_engine(settings.database_url)
    llm = make_llm(settings)
    try:
        async with make_session_factory(engine)() as db:
            pages = await reading_repo.pages_without_glossary(db)
            if not pages:
                print("Nenhuma página sem glossário")
                return 0
            cost = estimate_gloss_cost(pages, settings)
            # A rollback after a failed page expires the loaded pages, so keep plain values
            # and reload each page by id.
            queue = [(p.id, f"{p.book_id} seção {p.section} página {p.page}") for p in pages]
            print(
                f"{len(pages)} páginas, custo estimado até US$ {cost:.2f}, "
                "contando uma nova tentativa por lote"
            )
            if not assume_yes:
                try:
                    answer = await asyncio.to_thread(input, "Continuar? [s/N] ")
                except EOFError:
                    answer = ""
                if answer.strip().lower() != "s":
                    return 1
            failed: list[str] = []
            for page_id, label in queue:
                try:
                    page = await db.get_one(ReadingPage, page_id)
                    saved = await gloss_page(db, llm, settings, page)
                except LLMError as exc:
                    await db.rollback()
                    failed.append(label)
                    print(f"{label}: ERRO {type(exc).__name__}: {exc}")
                else:
                    print(f"{label}: {saved} entradas")
            if failed:
                print("Páginas que falharam:")
                for label in failed:
                    print(f"  {label}")
                return 1
            return 0
    finally:
        await llm.aclose()
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="parlo")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-words", help="Importa o CSV de vocabulario")
    imp.add_argument("csv_path", nargs="?", type=Path)
    imp.add_argument("--download", action="store_true", help="Baixa o CSV via kagglehub")
    readings = sub.add_parser("import-readings", help="Importa os livros do readings.yaml")
    readings.add_argument("--catalog", type=Path, help="Caminho do readings.yaml")
    readings.add_argument(
        "--source-dir", type=Path, help="Le pg{id}.txt desta pasta em vez de baixar"
    )
    gloss = sub.add_parser("gloss-readings", help="Gera o glossário das páginas pelo LLM")
    gloss.add_argument("--yes", action="store_true", help="Não pede confirmação")
    sub.add_parser("hash-password", help="Gera o hash argon2 para PARLO_OWNER_PASSWORD_HASH")
    sub.add_parser("cleanup", help="Apaga dados de visitantes com mais de 24h")
    args = parser.parse_args(argv)

    if args.command == "import-words":
        if args.download == (args.csv_path is not None):
            parser.error("informe <csv_path> ou --download")
        path: Path = _download() if args.download else args.csv_path
        count = asyncio.run(_import(path))
        print(f"{count} palavras importadas")
    elif args.command == "import-readings":
        catalog: Path = args.catalog or get_settings().readings_path
        if not _report_readings(asyncio.run(_import_readings(catalog, args.source_dir))):
            sys.exit(1)
    elif args.command == "gloss-readings":
        code = asyncio.run(_gloss_readings(args.yes))
        if code:
            sys.exit(code)
    elif args.command == "cleanup":
        print(f"{asyncio.run(_cleanup())} visitantes apagados")
    elif args.command == "hash-password":
        print(hash_password(getpass.getpass("Senha: ")))


if __name__ == "__main__":
    main()
