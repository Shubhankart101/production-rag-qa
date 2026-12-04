"""Shared command-line helpers so every script has the same flags and log format."""

from __future__ import annotations

import argparse
import logging

LOG_FORMAT = "%(levelname)s %(name)s: %(message)s"


def build_parser(description: str) -> argparse.ArgumentParser:
    """Return an argument parser with the flags common to all scripts."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("-v", "--verbose", action="store_true", help="enable debug logging")
    return parser


def configure_logging(verbose: bool = False) -> None:
    """Configure root logging; INFO by default, DEBUG with ``--verbose``."""
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format=LOG_FORMAT)
