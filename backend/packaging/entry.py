"""What the bundled `tez-backend` runs: the same entry point as the `tez-backend` script."""

import multiprocessing
import sys

from tez.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
