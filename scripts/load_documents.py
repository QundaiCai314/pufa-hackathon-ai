"""Index local text PDFs with the same schema and embedding model as the API."""
import argparse
import asyncio
from pathlib import Path
import sys

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.rag_service import rag_service


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs", type=Path, nargs="+")
    args = parser.parse_args()
    for filename in args.pdfs:
        if rag_service.is_indexed(filename.stem):
            print(f"{filename.name}: already indexed")
            continue
        with fitz.open(filename) as pdf:
            pages = [
                {"page_num": page.number + 1, "text_blocks": [{"content": page.get_text(sort=True)}]}
                for page in pdf
            ]
        chunks = await rag_service.index_document(filename.stem, {"pages": pages}, {})
        if not chunks:
            raise SystemExit(f"{filename.name}: no indexable text")
        print(f"{filename.name}: {chunks} chunks indexed")


if __name__ == "__main__":
    asyncio.run(main())
