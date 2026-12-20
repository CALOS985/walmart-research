"""Offline checks for links and examples exposed to first-time visitors."""
from pathlib import Path
import re
from urllib.parse import unquote
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SAMPLES = DOCS / "samples"
REPO = "https://github.com/CALOS985/walmart-research/raw/refs/heads/main/"


def test_document_links():
    failures = []
    for document in [*ROOT.glob("*.md"), *DOCS.glob("*.md"), ROOT / "companion/README.md"]:
        for row, line in enumerate(document.read_text("utf-8").splitlines(), 1):
            for match in re.finditer(r'\]\(([^)]+)\)|(?:href|src)="([^"]+)"', line):
                link = unquote(match[1] or match[2])
                if link.startswith(REPO):
                    path = ROOT / link[len(REPO):]
                    fragment = ""
                elif link.startswith(("https://", "http://", "mailto:")):
                    continue
                else:
                    name, _, fragment = link.partition("#")
                    path = document.parent / name if name else document
                if not path.resolve().is_relative_to(ROOT) or not path.exists():
                    failures.append((document.name, row, link))
                elif fragment and path.suffix == ".md":
                    headings = re.findall(r"^#+ +(.+)$", path.read_text("utf-8"), re.M)
                    slugs = {re.sub(r"[^\w -]", "", title.lower()).strip().replace(" ", "-")
                             for title in headings}
                    if fragment not in slugs:
                        failures.append((document.name, row, link))
    assert not failures, failures


def test_downloads_match_their_sources():
    for archive in [DOCS / "walmart-research-samples.zip", SAMPLES / "sofa-lab.zip"]:
        with ZipFile(archive) as bundle:
            assert bundle.testzip() is None
            for name in bundle.namelist():
                assert Path(name).name == name
                assert bundle.read(name) == (SAMPLES / name).read_bytes()
            if archive.name == "sofa-lab.zip":
                html = bundle.read("sofa-lab.html").decode("utf-8")
                links = {link for link in re.findall('href="([^"]+)"', html)
                         if not link.startswith("https://")}
                assert len(links) == 7 and links == set(bundle.namelist()) - {"sofa-lab.html"}
    with ZipFile(SAMPLES / "sorftime-examples.zip") as bundle:
        assert bundle.testzip() is None
        assert len([name for name in bundle.namelist() if name.endswith(".xlsx")]) == 8
        for name in ["02-sofa-all.xlsx", "03-sofa-max-300.xlsx"]:
            assert bundle.read("sorftime-demo/" + name) == (SAMPLES / ("sorftime-" + name[3:])).read_bytes()


def rows(filename, sheet=1):
    """Read the fixed columns of the shipped sample exports without Excel."""
    with ZipFile(SAMPLES / filename) as book:
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = ["".join(node.itertext()) for node in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))]
        data = ElementTree.fromstring(book.read(f"xl/worksheets/sheet{sheet}.xml"))
        for row in data.findall(".//{*}sheetData/{*}row")[1:]:
            values = {}
            for cell in row.findall("{*}c"):
                key = cell.get("r").rstrip("0123456789")
                value = "".join(cell.itertext())
                values[key] = strings[int(value)] if cell.get("t") == "s" else value
            yield values


def test_readme_numbers_are_reproducible():
    history = [row for row in rows("comparison.xlsx", 2) if row["C"] == "100001"]
    assert len(history) == 14
    assert [(int(history[i]["F"]), float(history[i]["G"])) for i in (0, 9, 10, 13)] == [
        (11, 329.99), (4, 329.99), (5, 299.99), (1, 299.99)]
    studio, = [row for row in rows("opportunities.xlsx") if row["A"] == "100037"]
    assert (studio["D"], studio["G"], studio["N"]) == ("84", "6", "3")
    a, b = rows("wfs-sofa-result.xlsx")
    assert [float(row["N"]) for row in (a, b)] == [74.75, 50.55]
    for name in ("README.md", "README.en.md"):
        text = (ROOT / name).read_text("utf-8")
        for number in ["74.75", "50.55", "1,210", "447.66", "123.05"]:
            assert number in text, (name, number)
        assert "https://wmtnb.com/login" in text and "#register" in text
        for topic in ("keyword", "selection", "report"):
            assert f"docs/images/{topic}-demo.gif" in text
