"""Package the current iPhone Xcode project for the 996 download route."""

import os
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


source = Path(__file__).resolve().parents[1] / "apps" / "ios"
destination = Path(sys.argv[1])
temporary = destination.with_suffix(destination.suffix + ".tmp")
files = sorted([source / "README.md", *source.glob("Working996/**/*.swift"),
                *source.glob("Working996/Assets.xcassets/**/*"),
                *source.glob("Working996.xcodeproj/**/*")])
files = [path for path in files if path.is_file()]
if not files or source / "Working996.xcodeproj" / "project.pbxproj" not in files:
    raise SystemExit("iPhone project is incomplete")
destination.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
    for path in files:
        archive.write(path, path.relative_to(source).as_posix())
os.replace(temporary, destination)
print(f"packaged {len(files)} files")
