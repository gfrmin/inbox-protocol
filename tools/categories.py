"""Write this Python's Unicode version and every code point's general category, as JSON."""

import json
import sys
import unicodedata

json.dump(
    {
        "version": unicodedata.unidata_version,
        "categories": [unicodedata.category(chr(i)) for i in range(0x110000)],
    },
    open(sys.argv[1], "w"),
)
