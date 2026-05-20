#!/usr/bin/env python3
import sys

from doc_backend import main

if __name__ == "__main__":
    sys.argv.insert(1, "search")
    main()
