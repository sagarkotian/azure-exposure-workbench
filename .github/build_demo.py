"""Build the public site from a fresh synthetic run, never from saved reports."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO_TENANT = "10000000-0000-4000-8000-000000000001"


def build(site):
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp) / "demo"
        subprocess.run(
            [sys.executable, "-B", "-m", "exposure_engine", "demo",
             "--no-workbench", "--out", str(report)],
            cwd=ROOT, check=True,
        )
        manifest = json.loads((report / "run_manifest.json").read_bytes())
        page = report / "Azure_Tenant_Exposure_Map.html"
        payload = page.read_text(encoding="utf-8").split("const D=", 1)[1]
        data, _ = json.JSONDecoder().raw_decode(payload)
        if (manifest["synthetic"] is not True or data["synthetic"] is not True
                or data["tenants"] != [DEMO_TENANT] or "workbench" in data
                or data["snapshot"] != manifest["snapshot"]
                or not data["graph"]["edges"]):
            raise ValueError("Refusing to publish an unexpected demo dataset")
        site.mkdir()
        shutil.copyfile(page, site / "index.html")
        shutil.copyfile(ROOT / "LICENSE", site / "LICENSE")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
