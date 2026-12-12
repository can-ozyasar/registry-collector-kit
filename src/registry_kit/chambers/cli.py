"""CLI entry point for config-driven chamber directory scraping."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .generic import GenericChamberScraper, SiteConfig
from .storage import Storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="registry_kit.chambers", description=__doc__)
    parser.add_argument("--config", required=True, type=Path, help="Site JSON configuration")
    parser.add_argument("--output-dir", type=Path, default=Path("outputs"))
    parser.add_argument("--max-pages", type=int)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--ignore-robots", action="store_true")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=args.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    config = SiteConfig.from_json(args.config)
    overrides = {"resume": args.resume, "respect_robots": not args.ignore_robots}
    if args.max_pages:
        overrides["max_pages"] = args.max_pages
    with Storage(args.output_dir) as storage:
        stats = GenericChamberScraper(storage, config, **overrides).run()
    return 0 if stats.stopped_reason.startswith(("completed", "max_pages")) else 1


if __name__ == "__main__":
    sys.exit(main())
