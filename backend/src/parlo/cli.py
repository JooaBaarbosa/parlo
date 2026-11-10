import argparse
import asyncio
from pathlib import Path

from parlo.config import get_settings
from parlo.db import make_engine, make_session_factory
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="parlo")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-words", help="Importa o CSV de vocabulario")
    imp.add_argument("csv_path", nargs="?", type=Path)
    imp.add_argument("--download", action="store_true", help="Baixa o CSV via kagglehub")
    args = parser.parse_args(argv)

    if args.command == "import-words":
        if args.download == (args.csv_path is not None):
            parser.error("informe <csv_path> ou --download")
        path: Path = _download() if args.download else args.csv_path
        count = asyncio.run(_import(path))
        print(f"{count} palavras importadas")


if __name__ == "__main__":
    main()
