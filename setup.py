
from pathlib import Path
import platform

from setuptools import Extension, setup
from Cython.Build import cythonize


# ------------------------------------------------------------
# Project configuration
# ------------------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parent
ENTRY_POINT = "beck_view_gui.py"

BUILD_DIR = PROJECT_DIR / "build"
CYTHON_DIR = BUILD_DIR / "cython"
EXTENSION_DIR = BUILD_DIR / "cython_ext"

# Exclude files that should not be compiled as extensions.
EXCLUDED_FILES = {
    "setup.py",
    ENTRY_POINT,
}

# ------------------------------------------------------------
# Compiler configuration
# ------------------------------------------------------------

if platform.system() == "Windows":
    compile_args = ["/O2"]
else:
    compile_args = ["-O3"]

# ------------------------------------------------------------
# Discover Python modules
# ------------------------------------------------------------

EXCLUDED_FILES = {
    "setup.py",
    "get-pip.py",
}

python_files = sorted(
    path for path in PROJECT_DIR.glob("*.py")
    if path.name not in EXCLUDED_FILES
    and path.stem.isidentifier()
)

if not python_files:
    raise RuntimeError(
        "No valid Python modules found to compile."
    )

extensions = [
    Extension(
        name=path.stem,
        sources=[str(path)],
        extra_compile_args=compile_args,
    )
    for path in python_files
]

print("Cython modules to compile:")

for path in python_files:
    print(f"  - {path.name}")

# ------------------------------------------------------------
# Build configuration
# ------------------------------------------------------------

setup(
    name="beck_view_gui",
    version="2.0",
    url="https://github.com/JuPfu/beck-view-gui",
    license="MIT",
    author="Juergen Pfundt",
    author_email="juergen.pfundt@gmail.com",
    description="GUI for Beck-View-Digitalize",

    ext_modules=cythonize(
        extensions,
        build_dir=str(CYTHON_DIR),
        compiler_directives={
            "boundscheck": False,
            "wraparound": False,
            "initializedcheck": False,
            "cdivision": True,
            "language_level": 3,
        },
    ),
)
