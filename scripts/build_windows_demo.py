r"""Build the offline demo from a Git checkout with 64-bit CPython 3.12 on Windows.

Run in PowerShell from the project root. Use a clean venv so optional packages on
the maintainer's computer are never bundled. SQLite is built into Python.

    py -3.12 -m venv .venv
    $deps = Get-Content requirements.txt | Where-Object { $_ -notmatch '^psycopg' }
    .\.venv\Scripts\python.exe -m pip install $deps pyinstaller==6.19.0
    .\.venv\Scripts\python.exe scripts/build_windows_demo.py --output ..\release

Stage any new static files in Git before building. The bundle contains only the
temporary demo, not a server deployment or the browser extension.
"""
import argparse
from importlib.metadata import distributions
from pathlib import Path
import platform
import runpy
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
EXE = "WalmartResearchDemo"
VERSION = runpy.run_path(str(ROOT / "service/__init__.py"))["VERSION"]

GUIDE = f"""Walmart Research v{VERSION} · Windows x64 本地演示

1. 将 ZIP 完整解压到电脑上。保留 _internal 文件夹和程序的相对位置。
2. 双击 {EXE}.exe。默认浏览器会打开临时看板。若没有打开，请复制窗口中的一次性链接。
3. 在「关键词总览」选择 sofa，勾选 Aster，切换排名和价格。打开「智能选品」查看评分依据。
4. 在程序窗口按回车键或 Ctrl+C 停止演示并清除临时数据库。仅关闭网页不会停止程序。

每次启动自动分配本机端口。请勿转发一次性链接。重新打开程序即可生成新链接。
所有演示商品和评论均为虚构。演示不运行在线采集、发信和模型调用。请勿导入私人数据。
退出后临时数据库会清除，自行导出的文件仍保留在本机。
如需持续跟踪商品，可申请正式账号，提交后等待管理员审批。
https://wmtnb.com/login#register

项目主页与源码   https://github.com/CALOS985/walmart-research

English quick start
Extract the whole ZIP and run {EXE}.exe. The dashboard opens in your default browser.
Keep the console open. Press Enter or Ctrl+C in that window to stop and clear the temporary database.
The sample listings and reviews are fictional. Collection, email and online AI are disabled.
Apply for a hosted account at https://wmtnb.com/login?lang=en#register and wait for approval.
"""


def copy_licenses(folder):
    shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE.txt")
    shutil.copyfile(ROOT / "NOTICE.md", folder / "NOTICE.md")
    licenses = folder / "licenses"
    licenses.mkdir()
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", licenses / "Python.txt")
    for package in distributions():
        for file in package.files or ():
            if (file.parts[0].endswith(".dist-info")
                    and file.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "AUTHORS"))):
                target = licenses / f"{package.name}-{package.version}" / file.name
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(file.locate(), target)


def build(work, output):
    assets = work / "assets"
    sources = ["--", "static/", "service/voc_engine/report/"]
    if subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", *sources], cwd=ROOT):
        raise SystemExit("Untracked UI files found. Review and stage the public assets before building.")
    files = subprocess.check_output(
        ["git", "ls-files", "-z", *sources], cwd=ROOT
    ).decode("utf-8").split("\0")
    for name in filter(None, files):
        path = assets / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, path)
    # A single PNG frame in an ICO container, using the dashboard's existing icon.
    image = (assets / "static/favicon.png").read_bytes()
    width, height = struct.unpack(">II", image[16:24])
    icon = work / "dashboard.ico"
    icon.write_bytes(struct.pack("<HHHBBBBHHII", 0, 1, 1, width, height, 0, 0, 1, 32, len(image), 22) + image)
    subprocess.run([
        sys.executable, "-I", "-m", "PyInstaller", "--onedir", "--noupx",
        "--name", EXE, "--icon", str(icon), "--paths", str(ROOT),
        "--specpath", str(work), "--workpath", str(work / "build"),
        "--distpath", str(work), "--add-data", f"{assets}:.",
        "--hidden-import", "sqlalchemy.dialects.sqlite", str(ROOT / "demo.py")
    ], cwd=work, check=True)
    bundle = work / EXE
    copy_licenses(bundle)
    (bundle / "使用说明.txt").write_text(GUIDE, encoding="utf-8-sig")
    archive = output / f"walmart-research-{VERSION}-windows-x64"
    print(shutil.make_archive(str(archive), "zip", work, EXE))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build Windows x64 offline demo ZIP")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if sys.platform != "win32" or platform.machine() != "AMD64" or sys.maxsize <= 2**32:
        parser.error("Use 64-bit Python on Windows x64.")
    if sys.base_prefix == sys.prefix:
        parser.error("Use a clean Python venv. See the instructions at the top of this script.")
    args.output.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix="build-demo-", dir=args.output.resolve()) as directory:
        build(Path(directory), args.output.resolve())
