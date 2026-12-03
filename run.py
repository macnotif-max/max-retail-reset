"""Point d'entrée utilisé pour fabriquer MaxRetailReset.exe (PyInstaller)."""

import sys

from maxreset.app import main

if __name__ == "__main__":
    sys.exit(main())
