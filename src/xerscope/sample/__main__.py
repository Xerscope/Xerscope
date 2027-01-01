"""``python -m xerscope.sample [folder]``: write the demo series in the folder, data/sample by default."""

import sys

from .series import generate

if __name__ == "__main__":
    for written in generate(sys.argv[1] if len(sys.argv) > 1 else "data/sample"):
        print(written)
