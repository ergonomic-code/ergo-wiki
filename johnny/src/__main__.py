"""Точка входа Johnny для проектного раннера."""

import sys

from johnny_core.runner.cli import main

sys.exit(main(sys.argv[1:]))
