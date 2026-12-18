"""Round-trip the dashboard's offline exports. The browser makes no model call."""
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard

STAMP = "2026-12-16T20:35:00Z"
REPORT = dict(
    id="private-id", title='调研 / 冬季 <落地灯> & "机会"', created_at=STAMP, updated_at=STAMP,
    question="用户关心哪些功能？\nAPI_KEY=secret-only",
    answer="## 关键发现\n**耐用性**仍需验证 [1]。\n- 对比样本\n\n"
           "| Item ID | 历史售价 | 声明 |\n|:---|---:|---|\n"
           "| 001234567890123456789 | $179.99 | 规格 A\\|B |\n"
           "| 109 | 0 | =1+1 |\n"
           "\n<img src=x onerror=alert(1)>\n> 库存为参考。\n",
    sources=[dict(kind="keyword", id="private-source", label="关键词 · 落地灯", text="2026-12-12 · Best Seller\n=1+1",
                  selection={"token": "private-selection"}, url="https://private.example/metadata",
                  charts=[dict(title="价格", labels=["12/01", "12/02", "12/03"], values=[179.99, 0, None],
                               unit="美元", type="line")])],
)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def download(p, report, fmt):
    with p.expect_download() as waiter:
        p.evaluate('([report, fmt]) => reportExport.download(report, fmt)', [report, fmt])
    file = waiter.value
    assert file.suggested_filename.endswith("." + fmt)
    assert "/" not in file.suggested_filename and "\\" not in file.suggested_filename
    with ZipFile(file.path()) as z:
        assert z.testzip() is None
        docs = {name: ET.fromstring(z.read(name)) for name in z.namelist()}
        assert "_rels/.rels" in docs and "[Content_Types].xml" in docs
        for name in z.namelist():
            assert b"private-" not in z.read(name)
            assert b"private.example" not in z.read(name)
            assert b"secret-only" not in z.read(name)
            assert b'TargetMode="External"' not in z.read(name)
        return docs


def test_report_export_docx_xlsx_preserve_tables_literal_ids_and_chart_samples(dashboard):
    p = dashboard
    report = dict(REPORT, answer=REPORT["answer"] + "长文本" * 11000 + "结尾 🚀")
    docs = download(p, report, "docx")
    word = docs["word/document.xml"]
    content = "".join(word.itertext())
    assert "2026-12-17 04:35:00" in content and "关键发现" in content
    assert "结尾 🚀" in content and "[1] 关键词 · 落地灯" in content
    assert "耐用性仍需验证 [1]。" in content and "库存为参考。" in content
    table, graph = word.iter(W + "tbl")
    assert len(list(table.iter(W + "tr"))) == 3
    assert "规格 A|B" in "".join(table.itertext())
    assert "179.99" in "".join(graph.itertext()) and "12/030" not in "".join(graph.itertext())
    docs = download(p, report, "xlsx")
    book = docs["xl/workbook.xml"]
    assert [v.attrib["name"] for v in book.iter(S + "sheet")] == ["调研报告", "分析表 1", "数据来源", "图表数据"]
    def cells(n):
        sheet = docs[f"xl/worksheets/sheet{n}.xml"]
        assert not list(sheet.iter(S + "f"))
        return {v.attrib["r"]: (v.attrib["t"], "".join(v.itertext())) for v in sheet.iter(S + "c")}
    answer, table, sources, graph = [cells(i) for i in range(1,5)]
    assert "结尾 🚀" in "".join(v for _,v in answer.values())
    assert table["A2"] == ("inlineStr", "001234567890123456789")
    assert table["C2"] == ("inlineStr", "规格 A|B")
    assert table["C3"] == ("inlineStr", "=1+1") == sources["C3"]
    assert graph["D2"] == ("n", "179.99")
    assert graph["D3"] == ("n", "0") and graph["D4"] == ("inlineStr", "—")


def test_report_export_print_to_pdf_only_report_not_other_views(dashboard):
    p = dashboard
    current = p.title()
    p.evaluate("() => {window.print=()=>{window.printCalled=true;};}")
    p.evaluate("report=>reportExport.download(report,'pdf')",REPORT)
    assert p.evaluate("window.printCalled")
    paper = p.locator("#report-paper")
    expect(paper).to_be_hidden()
    p.emulate_media(media="print")
    expect(paper).to_be_visible()
    expect(p.locator("#main")).to_be_hidden()
    expect(p.locator("#report-paper table")).to_have_count(2)
    expect(p.locator("#report-paper img")).to_have_count(0)
    assert "secret-only" not in paper.inner_text() and "[1] 关键词" in paper.inner_text()
    pdf = p.pdf(prefer_css_page_size=True)
    assert pdf.startswith(b"%PDF-") and len(pdf) > 5000
    try:
        from pypdf import PdfReader
    except ImportError:
        pass
    else:
        doc = PdfReader(BytesIO(pdf))
        output = "".join(page.extract_text() for page in doc.pages)
        assert "001234567890123456789" in output and "179.99" in output
        assert "Walmart US" not in output
        assert abs(float(doc.pages[0].mediabox.width)-595)<2
    p.emulate_media(media="screen")
    p.evaluate("() => window.dispatchEvent(new Event('afterprint'))")
    expect(paper).to_have_count(0)
    assert p.title()==current
    expect(p.locator("#keyword-query")).to_be_visible()


def test_wide_tables_repeat_key_and_show_answer_time_for_archived_chat(dashboard):
    p = dashboard
    table = ("| 产品 | 排名 | 价格 | 评分 | 评价 | 增量 | 库存 | 日期 |\n"
             + "|---" * 8 + "|\n"
             + "| 落地灯 | 2 | 179 | 4.2 | 50 | +2 | 13 | 12/14 |")
    report = dict(REPORT, answer=table, answered_at="2026-12-13T00:00:00Z", sources=[])
    doc = download(p, report, "docx")["word/document.xml"]
    tables = list(doc.iter(W + "tbl"))
    assert len(tables)==2 and all("落地灯" in "".join(t.itertext()) for t in tables)
    text = "".join(doc.itertext())
    assert "未附调研来源" in text and "2026-12-13 08:00:00" in text
    book = download(p, report, "xlsx")
    assert len(list(book["xl/workbook.xml"].iter(S + "sheet")))==3
    assert "12/14" in "".join(book["xl/worksheets/sheet2.xml"].itertext())
    assert "未附调研来源" in "".join(book["xl/worksheets/sheet3.xml"].itertext())
