"""Membuat PDF sederhana sebagai bahan demo penandatanganan.

Output default: input/contoh.pdf
"""
from __future__ import annotations

import argparse
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"

TITLE = "Surat Keterangan Demo"
BODY = [
    "Dokumen ini dibuat secara otomatis sebagai contoh untuk aplikasi "
    "tanda tangan elektronik (TTE) sederhana.",
    "Setelah dokumen ini ditandatangani, sertifikat elektronik akan "
    "ditempelkan ke dalam file PDF dan hasilnya disimpan di folder signed/.",
    "Setiap perubahan pada isi PDF setelah penandatanganan akan "
    "menggugurkan tanda tangan, sehingga integritas dokumen dapat "
    "diperiksa ulang kapan saja.",
]


def create_sample_pdf(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        title=TITLE,
        author="Demo TTE App",
    )
    story = [
        Paragraph(TITLE, styles["Title"]),
        Spacer(1, 0.8 * cm),
        Paragraph(
            "Nomor: 001/DEMO/TTE/2026 &nbsp;&nbsp; Tanggal: 19 Desember 2026",
            styles["Normal"],
        ),
        Spacer(1, 0.8 * cm),
    ]
    for text in BODY:
        story.append(Paragraph(text, styles["BodyText"]))
        story.append(Spacer(1, 0.4 * cm))
    story.append(Spacer(1, 1.2 * cm))
    story.append(Paragraph("Hormat kami,", styles["Normal"]))
    story.append(Spacer(1, 1.6 * cm))
    story.append(Paragraph("________________________", styles["Normal"]))
    story.append(Paragraph("Demo TTE Signer &mdash; Demo TTE App", styles["Normal"]))
    doc.build(story)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat PDF contoh untuk demo TTE.")
    parser.add_argument(
        "--out", type=Path, default=INPUT_DIR / "contoh.pdf", help="Path output PDF"
    )
    args = parser.parse_args()
    path = create_sample_pdf(args.out)
    print(f"PDF contoh dibuat: {path}")


if __name__ == "__main__":
    main()
