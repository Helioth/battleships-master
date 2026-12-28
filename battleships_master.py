#!/usr/bin/env python3
"""Starts BattleShips Master."""

import os
import sys


def main():
    if "--version" in sys.argv[1:]:
        from battleships import VERSION

        print(f"BattleShips Master {VERSION}")
        return 0
    try:
        import numpy  # noqa: F401
        from battleships.window import Application
    except (ImportError, ValueError) as error:
        print(
            f"BattleShips Master needs GTK 3 and NumPy for Python 3: {error}\n"
            f"This installs what is missing: {os.path.join(os.path.dirname(os.path.abspath(__file__)), 'install.sh')}",
            file=sys.stderr,
        )
        return 1
    application = Application()
    status = application.run(sys.argv)
    if application.restart:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), *sys.argv[1:]])
    return status


if __name__ == "__main__":
    sys.exit(main())
