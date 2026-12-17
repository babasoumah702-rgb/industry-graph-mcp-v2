"""Offline tests for XLSX / DOCX / PDF document parsing."""

from __future__ import annotations

from pathlib import Path

import docx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import openpyxl

from industry_graph_mcp.connectors.document_parser import parse_bytes, parse_local_file


def test_parse_xlsx_docx_and_pdf(tmp_path: Path) -> None:
    # 1. XLSX
    xlsx_path = tmp_path / "roster.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["企业名称", "所属区县"])
    ws.append(["深圳市海鸥智飞科技有限公司", "南山区"])
    wb.save(xlsx_path)

    res_xlsx = parse_local_file(xlsx_path)
    assert res_xlsx["kind"] == "xlsx"
    assert "深圳市海鸥智飞科技有限公司" in res_xlsx["text"]
    assert len(res_xlsx["tables_rows"]) == 2

    # 2. DOCX
    docx_path = tmp_path / "notice.docx"
    d = docx.Document()
    d.add_paragraph("2025年拟认定专精特新企业公示")
    tbl = d.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "企业"
    tbl.cell(0, 1).text = "产品"
    tbl.cell(1, 0).text = "深圳云翼飞控有限公司"
    tbl.cell(1, 1).text = "飞控模块"
    d.save(docx_path)

    res_docx = parse_local_file(docx_path)
    assert res_docx["kind"] == "docx"
    assert "深圳云翼飞控有限公司" in res_docx["text"]

    # 3. PDF (fonttype=42 keeps ASCII glyphs searchable for pypdf)
    pdf_path = tmp_path / "sample.pdf"
    plt.rcParams["pdf.fonttype"] = 42
    fig = plt.figure(figsize=(4, 2))
    fig.text(0.1, 0.5, "Shenzhen MicroUAV Innovation Co Ltd - 91440300MA5ABC1234", fontsize=11)
    fig.savefig(pdf_path, format="pdf")
    plt.close(fig)

    res_pdf = parse_bytes(pdf_path.read_bytes(), url="https://sz.gov.cn/sample.pdf")
    assert res_pdf["kind"] == "pdf"
    assert "Shenzhen MicroUAV" in res_pdf["text"]
