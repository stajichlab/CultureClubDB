"""python -m cultureclubdb.scrape fgsc ...  (or python -m cultureclubdb.scrape.fgsc ...)"""
import importlib
import sys

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(importlib.import_module(f"cultureclubdb.scrape.{sys.argv[1]}").main(sys.argv[2:]))
