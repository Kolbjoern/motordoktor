"""What PyInstaller starts from.

It cannot use `src/motordoktor/__main__.py`: that folder would then be searched for modules, and
our `platform` would hide Python's own.
"""

import sys

from motordoktor.app import main

sys.exit(main())
