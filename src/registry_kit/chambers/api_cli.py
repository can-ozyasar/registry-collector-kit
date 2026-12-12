"""CLI for official REST API registry sources."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .companies_house import CompaniesHouseSource
from .insee_sirene import InseeSireneSource
from .storage import Storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="registry_kit.chambers.api_cli", description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("outputs"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-pages", type=int, default=10_000)
    parser.add_argument("--log-level", default="INFO")
    sub = parser.add_subparsers(dest="source", required=True)

    ch = sub.add_parser("companies-house")
    ch.add_argument("--sic", required=True)
    ch.add_argument("--location")
    ch.add_argument("--incorporated-from")
    ch.add_argument("--status", default="active")

    ins = sub.add_parser("insee")
    ins.add_argument("--naf", required=True)
    ins.add_argument("--include-closed", action="store_true")

    args = parser.parse_args(argv)
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    with Storage(args.output_dir) as storage:
        common = {"resume": args.resume, "max_pages": args.max_pages}
        if args.source == "companies-house":
            source = CompaniesHouseSource(
                storage,
                sic_codes=args.sic.split(","),
                location=args.location,
                status=args.status,
                incorporated_from=args.incorporated_from,
                **common,
            )
        else:
            source = InseeSireneSource(
                storage,
                naf_codes=args.naf.split(","),
                only_active=not args.include_closed,
                **common,
            )
        stats = source.run()
    return 0 if stats.stopped_reason == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
