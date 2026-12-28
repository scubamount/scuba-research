"""Bundle the native command when Blood is available at build time."""

import os
from pathlib import Path
import shutil
import subprocess

from setuptools import Extension, setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_ext import build_ext
from setuptools.errors import CompileError


class BloodBuild(build_ext):
    # This is an executable, not an importable shared library.
    def get_ext_filename(self, fullname):
        return fullname.replace(".", os.sep)

    def build_extension(self, ext):
        output = Path(self.get_ext_fullpath(ext.name)).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.unlink(missing_ok=True)
        try:
            subprocess.run(
                ["blood", "build", "-o", str(output)], cwd="blood", check=True
            )
        except (OSError, subprocess.CalledProcessError) as error:
            output.unlink(missing_ok=True)
            raise CompileError(str(error)) from error


class Wheel(bdist_wheel):
    def get_tag(self):
        # Only the platform matters. The executable does not link to Python.
        return "py3", "none", super().get_tag()[2]


native = Extension("scuba_research._blood", sources=[], optional=True)
setup(
    cmdclass={"build_ext": BloodBuild, "bdist_wheel": Wheel},
    ext_modules=[native] if os.name == "posix" and shutil.which("blood") else [],
)
