"""生成可交付的源码/部署包。

刻意排除：
- data/：包含演示数据库和真实导入账单，不能随源码外发
- .env*：密钥
- __pycache__ / .venv / .git / dist
"""
from __future__ import annotations

import os
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
VERSION = "1.1.0"
ARCHIVE = DIST / f"home-ledger-v{VERSION}-source.zip"

EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "data", "dist", "__pycache__", ".pytest_cache", ".mypy_cache",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".db", ".db-wal", ".db-shm"}
INCLUDED_TOP_LEVEL = {
    "app", "deploy", "docs", "samples", "scripts", "tests",
    "README.md", "DEPLOYMENT.md", "Dockerfile", "docker-compose.yml",
    "requirements.txt", "requirements-dev.txt", "run.ps1", "run.sh", "run-demo.ps1", "run.cmd", "run-demo.cmd", "allow-phone-demo.cmd",
    ".env.production.example", ".env.llm.example", ".dockerignore", ".gitignore",
}


def iter_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(ROOT.iterdir()):
        name = path.name
        if name.startswith(".") and name not in {".env.production.example", ".dockerignore", ".gitignore"}:
            continue
        if name not in INCLUDED_TOP_LEVEL:
            continue
        if path.is_file():
            if path.suffix not in EXCLUDED_SUFFIXES:
                files.append(path)
            continue
        for current, dirnames, filenames in os.walk(path):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
            for filename in sorted(filenames):
                item = Path(current) / filename
                if item.suffix in EXCLUDED_SUFFIXES:
                    continue
                if item.name.startswith(".env"):
                    continue
                files.append(item)
    return files


def main() -> None:
    DIST.mkdir(exist_ok=True)
    files = iter_files()
    manifest = [
        "HomeLedger 家和账房 · 源码与部署包",
        f"版本: v{VERSION}",
        f"打包时间: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        "已排除: data/（真实/演示数据库）、.env 密钥、.venv、__pycache__、.git、dist",
        f"文件数: {len(files)}",
        "",
        "部署入口: DEPLOYMENT.md",
        "阿里云采购: docs/阿里云采购清单.md",
        "启动演示: run.ps1 / run.sh",
        "",
    ]
    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for item in files:
            archive.write(item, f"home-ledger/{item.relative_to(ROOT).as_posix()}")
        archive.writestr("home-ledger/PACKAGE_MANIFEST.txt", "\n".join(manifest))
    size_mb = ARCHIVE.stat().st_size / 1024 / 1024
    print(f"created {ARCHIVE} ({size_mb:.2f} MB, {len(files)} files)")


if __name__ == "__main__":
    main()
