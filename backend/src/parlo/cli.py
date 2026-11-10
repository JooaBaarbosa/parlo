import argparse
import asyncio
import getpass
from datetime import UTC, datetime
from pathlib import Path

from parlo.auth.passwords import hash_password
from parlo.config import get_settings
from parlo.db import make_engine, make_session_factory
from parlo.jobs.cleanup import purge_expired_visitors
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="parlo")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-words", help="Importa o CSV de vocabulario")
    imp.add_argument("csv_path", nargs="?", type=Path)
    imp.add_argument("--download", action="store_true", help="Baixa o CSV via kagglehub")
    sub.add_parser("hash-password", help="Gera o hash argon2 para PARLO_OWNER_PASSWORD_HASH")
    sub.add_parser("cleanup", help="Apaga dados de visitantes com mais de 24h")
    args = parser.parse_args(argv)

    if args.command == "import-words":
        if args.download == (args.csv_path is not None):
            parser.error("informe <csv_path> ou --download")
        path: Path = _download() if args.download else args.csv_path
        count = asyncio.run(_import(path))
        print(f"{count} palavras importadas")
    elif args.command == "cleanup":
        print(f"{asyncio.run(_cleanup())} visitantes apagados")
    elif args.command == "hash-password":
        print(hash_password(getpass.getpass("Senha: ")))


if __name__ == "__main__":
    main()
