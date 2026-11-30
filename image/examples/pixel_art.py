"""Make a small pixel-art sprite, fit it into a 64x64 frame with nearest, then check the result.

    python image/examples/pixel_art.py   # writes image/examples/out/source/hero.png and out/fit/hero.png
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # the folder that holds image/ and common/
from image import cli  # noqa: E402
from image.tests.test_image import pixel_art  # noqa: E402

out = HERE / "out"
shutil.rmtree(out, ignore_errors=True)
(out / "source").mkdir(parents=True)
source = pixel_art(out / "source" / "hero.png")
codes = [cli.main(["fit", str(source), "--size", "64x64", "--out", str(out / "fit"), "--filter", "nearest", "--trim",
                   "--pad", "--report", str(out / "fit.json")]),
         cli.main(["check", str(out / "fit" / "hero.png"), "--size", "64x64", "--pot", "--alpha",
                   "--report", str(out / "check.json")])]
sys.exit(max(codes))
