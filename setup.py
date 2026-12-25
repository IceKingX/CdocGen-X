# -*- coding: utf-8 -*-
from distutils.core import setup
import glob
from py2exe import freeze

from cdocgen import __version__

# py -3 setup.py pye2xe

freeze(
    version_info={"version": __version__},
    options={
        "compressed": 1,
        "packages": ["common", "clang", "visio"],
        "includes": ["encodings", "ply"],
    },
    zipfile='library.zip',
    console=['cdocgen.py', 'cdoctool.py'],
    data_files=[
        #   ("user", glob.glob("user\\*.doc")),
        ("txt", glob.glob("txt\\*.c")),
        ("bug", glob.glob("bug\\*.c"))
    ])
