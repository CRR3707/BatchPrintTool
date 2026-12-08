"""Child-process entry for Word/Excel conversion."""
import sys

from office_convert import worker_main

if __name__ == "__main__":
    raise SystemExit(worker_main(sys.argv[1:]))
