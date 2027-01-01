import sys

if sys.version_info < (3, 10):
    sys.exit("t3ossimilator needs Python 3.10 or newer")

from t3ossimilator.cli import main  # noqa: E402

sys.exit(main())
