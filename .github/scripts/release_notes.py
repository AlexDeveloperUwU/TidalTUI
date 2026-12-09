"""Print the CHANGELOG.md section for a version (argv[1]) to stdout."""
import re
import sys
from pathlib import Path

version = sys.argv[1]
text = Path("CHANGELOG.md").read_text(encoding="utf-8")
m = re.search(
    rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M
)
if not m:
    sys.exit(f"No CHANGELOG.md entry found for version {version}")
print(m.group(1).strip())
