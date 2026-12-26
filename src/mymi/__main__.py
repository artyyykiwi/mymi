"""Makes `python -m mymi` the same as `mymi`."""

import sys

from mymi import cli

if __name__ == "__main__":
    sys.exit(cli.main())
