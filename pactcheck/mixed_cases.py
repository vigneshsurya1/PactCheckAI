"""Ten cases that mix input types: pasted WhatsApp/SMS text, photo-style images and PDFs.

Each case is a promise and a bill in a different combination of formats, with the answer the
app must give. The image and PDF files are generated once from the text below (synthetic data)
and kept in tests/data/mixed_cases so every run reads the same files.

Run: python -m pactcheck.mixed_cases [-v]          (add --make to regenerate the files)
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from .ingestion import ingest_file, ingest_text
from .reader import read_evidence
from .summary import answer
from .verification import verify

FOLDER = Path(__file__).resolve().parent.parent / "tests" / "data" / "mixed_cases"
FONT = "C:/Windows/Fonts/arial.ttf"
FOOT = "Sample document - synthetic test data"


@dataclass
class Doc:
    kind: str  # "text" (pasted), "image" (photo-style PNG) or "pdf"
    body: str


@dataclass
class Case:
    title: str
    offer: Doc
    bill: Doc
    kind: str  # expected answer kind: yes | no | gst | diff
    amount: str  # text that must appear in the headline ("" when no amount)


CASES: dict[str, Case] = {
    "01": Case(
        "WhatsApp paste vs invoice PDF: free installation billed",
        Doc("text", "[21/11/26, 10:02 AM] Ravi (Sunrise Appliances): Sir, Coolwave 190 L Single Door Refrigerator is "
                    "₹17,700 including GST.\n[21/11/26, 10:03 AM] Ravi (Sunrise Appliances): Free installation and "
                    "free delivery.\n[21/11/26, 10:05 AM] Customer: OK, send the bill"),
        Doc("pdf", "TAX INVOICE\nSunrise Appliances\nInvoice No: SA/1181   Date: 21/11/2026\n"
                   "# Description Qty Rate Amount\n"
                   "1 Coolwave 190 L Single Door Refrigerator 1 15,000.00 15,000.00\n"
                   "2 Installation Charges 1 500.00 500.00\n"
                   "Subtotal 15,500.00\nCGST 9% 1,395.00\nSGST 9% 1,395.00\nGrand Total 18,290.00"),
        "yes", "₹590.00"),
    "02": Case(
        "WhatsApp paste vs invoice photo: price matches",
        Doc("text", "[20/11/26, 6:40 PM] Meena (Bright Vision): We have the Lumex 43 inch 4K Smart TV for ₹41,300 "
                    "including GST.\n[20/11/26, 6:41 PM] Customer: Great, I'll take it"),
        Doc("image", "TAX INVOICE\nBright Vision Electronics\nInvoice No: BV-2207  Date: 20/11/2026\n"
                     "# Description Qty Rate Amount\n1 Lumex 43\" 4K Smart TV 1 35,000.00 35,000.00\n"
                     "Subtotal: ₹35,000.00\nCGST 9%: ₹3,150.00\nSGST 9%: ₹3,150.00\nTotal Amount: ₹41,300.00"),
        "no", ""),
    "03": Case(
        "Quotation PDF vs bill text pasted from an email: discount not applied",
        Doc("pdf", "QUOTATION\nWorkWell Office Furniture\nQuote No: WW-Q-311   Date: 10/11/2026\n"
                   "# Description Qty Rate Amount\n1 Ergonomic Office Chair 4 5,000.00 20,000.00\n"
                   "2 Executive Desk 2 12,000.00 24,000.00\nSubtotal 44,000.00\nDiscount 2,000.00\n"
                   "Taxable Value 42,000.00\nGST 18% 7,560.00\nGrand Total 49,560.00"),
        Doc("text", "Invoice WW-INV-902 from WorkWell Office Furniture\n"
                    "# Description Qty Rate Amount\n1 Ergonomic Office Chair 4 5,000.00 20,000.00\n"
                    "2 Executive Desk 2 12,000.00 24,000.00\nSubtotal 44,000.00\nGST 18% 7,920.00\n"
                    "Grand Total 51,920.00"),
        "yes", "₹2,360.00"),
    "04": Case(
        "Order note photo vs restaurant bill PDF: GST added on top",
        Doc("image", "Paneer Tikka - 280\nButter Naan x4 - 160\nDal Makhani - 220\nTotal: 660"),
        Doc("pdf", "Spice Garden Family Restaurant\nBill No: 4471   Date: 21/11/2026\n"
                   "# Item Qty Rate Amount\n1 Paneer Tikka 1 280.00 280.00\n2 Butter Naan 4 40.00 160.00\n"
                   "3 Dal Makhani 1 220.00 220.00\nSubtotal 660.00\nCGST 2.5% 16.50\nSGST 2.5% 16.50\n"
                   "Grand Total (Incl. 5% GST) 693.00"),
        "gst", "₹33.00"),
    "05": Case(
        "Pasted text vs invoice photo: price raised",
        Doc("text", "City Mobiles: Novaphone A5 8GB/128GB price ₹30,999 incl. GST. Offer valid till 30/11/2026."),
        Doc("image", "City Mobiles\nInvoice No: CM-5521  Date: 21/11/2026\n# Description Qty Rate Amount\n"
                     "1 Novaphone A5 8GB 128GB 1 32,499.00 32,499.00\nAll prices inclusive of GST\n"
                     "Total: ₹32,499.00"),
        "yes", "₹1,500.00"),
    "06": Case(
        "Broadband SMS paste vs bill PDF: plan and installation",
        Doc("text", "SkyNet Fiber: Welcome! Your 100 Mbps plan is Rs 599/month + GST 18% for the first 3 months. "
                    "Installation is FREE. Activation date: 01/10/2026."),
        Doc("pdf", "SkyNet Fiber - Broadband Bill\nBill Date: 01/11/2026\nBill period: 01/10/2026 to 31/10/2026\n"
                   "Plan 100 Mbps - Monthly Rental Rs 799.00\nInstallation Charges Rs 1,000.00\n"
                   "GST 18% Rs 323.82\nTotal Payable Rs 2,122.82"),
        "yes", "₹1,416.00"),
    "07": Case(
        "Pasted text vs pasted text: charged less",
        Doc("text", "Arun (Pedal Point Cycles): Trailblazer 21-speed mountain cycle is ₹12,000 including GST."),
        Doc("text", "Pedal Point Cycles - Invoice PP-118\nTrailblazer 21-Speed Mountain Cycle ₹11,500.00 (incl. GST)\n"
                    "Total ₹11,500.00"),
        "no", "₹500.00"),
    "08": Case(
        "Quotation photo vs invoice PDF: dual band promised, single band billed",
        Doc("image", "QUOTATION - NetLink Store\nNimbus AX3000 Dual Band WiFi 6 Router - Rs 4,999 incl. GST\n"
                     "Free home delivery"),
        Doc("pdf", "TAX INVOICE\nNetLink Store\nInvoice No: NL-771   Date: 21/11/2026\n"
                   "# Description Qty Rate Amount\n1 Nimbus AX3000 Single Band WiFi 6 Router 1 4,999.00 4,999.00\n"
                   "All prices inclusive of GST\nTotal 4,999.00"),
        "diff", ""),
    "09": Case(
        "'No GST' estimate pasted vs tax invoice PDF: GST added",
        Doc("text", "Estimate from Vasant Kirana (NO GST)\nBasmati Rice 5 kg - 550\nSunflower Oil 2 L - 290\n"
                    "Total: 840"),
        Doc("pdf", "TAX INVOICE\nVasant Kirana & General Stores\nInvoice No: VK/1050   Date: 21/11/2026\n"
                   "# Description Qty Rate Amount\n1 Basmati Rice 5 kg 110.00 550.00\n"
                   "2 Sunflower Oil 2 L 145.00 290.00\nSubtotal 840.00\nCGST 2.5% 21.00\nSGST 2.5% 21.00\n"
                   "Grand Total 882.00"),
        "yes", "₹42.00"),
    "10": Case(
        "Shopping cart PDF vs invoice photo: delivery and packing added",
        Doc("pdf", "HomeNest - Your Cart\nSheesham Wood Study Table - ₹7,999 (incl. GST)\nDelivery: FREE\n"
                   "Order Total: ₹7,999"),
        Doc("image", "HomeNest\nInvoice No: HN-30412  Date: 21/11/2026\n# Description Qty Rate Amount\n"
                     "1 Sheesham Wood Study Table 1 7,999.00 7,999.00\n2 Delivery Charges 1 299.00 299.00\n"
                     "3 Packing Charges 1 149.00 149.00\nAll amounts inclusive of GST\nTotal: ₹8,447.00"),
        "yes", "₹448.00"),
}


# ---------------------------------------------------------------- file generation

def _image(text: str, path: Path, seed: int) -> None:
    """A photo-style picture of a printed page: slight tilt, soft focus, off-white paper."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    font = ImageFont.truetype(FONT, 30)
    lines = text.splitlines() + ["", FOOT]
    width, height = 1100, 120 + 52 * len(lines)
    page = Image.new("RGB", (width, height), (248, 246, 240))
    draw = ImageDraw.Draw(page)
    for n, line in enumerate(lines):
        draw.text((60, 60 + 52 * n), line, fill=(25, 25, 30), font=font if line != FOOT else ImageFont.truetype(FONT, 20))
    page = page.rotate(1.2 if seed % 2 else -1.0, expand=True, fillcolor=(120, 110, 95), resample=Image.BICUBIC)
    page.filter(ImageFilter.GaussianBlur(0.6)).save(path, "PNG")


def _pdf(text: str, path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="ar", fontfile=FONT)
    y = 70
    for line in text.splitlines() + ["", FOOT]:
        page.insert_text((50, y), line, fontname="ar", fontsize=11 if line != FOOT else 8)
        y += 20
    doc.subset_fonts()  # embed only the characters used (keeps each PDF small)
    doc.save(path, garbage=4, deflate=True)


def make_files(cases: dict | None = None, folder: Path | None = None) -> None:
    cases, folder = cases or CASES, folder or FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for n, (case_id, case) in enumerate(cases.items()):
        for role, doc in (("offer", case.offer), ("bill", case.bill)):
            if doc.kind == "image":
                _image(doc.body, folder / f"case{case_id}_{role}.png", n)
            elif doc.kind == "pdf":
                _pdf(doc.body, folder / f"case{case_id}_{role}.pdf")


# ---------------------------------------------------------------- evaluation

def _evidence(role: str, case_id: str, doc: Doc, use_aws: bool, folder: Path):
    if doc.kind == "text":
        return ingest_text(role, doc.body)
    path = folder / f"case{case_id}_{'offer' if role == 'offer' else 'bill'}.{'png' if doc.kind == 'image' else 'pdf'}"
    return ingest_file(role, path.name, path.read_bytes(), use_aws=use_aws)


def run_case(case_id: str, use_aws: bool = False, cases: dict | None = None, folder: Path | None = None):
    cases, folder = cases or CASES, folder or FOLDER
    case = cases[case_id]
    offer = _evidence("offer", case_id, case.offer, use_aws, folder)
    bill = _evidence("outcome", case_id, case.bill, use_aws, folder)
    facts, warnings = read_evidence(offer, bill)
    findings = verify(facts)
    return facts, findings, answer(findings, facts), warnings


def check(case_id: str, use_aws: bool = False, cases: dict | None = None, folder: Path | None = None) -> tuple[bool, str]:
    case = (cases or CASES)[case_id]
    _, _, result, _ = run_case(case_id, use_aws, cases, folder)
    ok = result.kind == case.kind and (not case.amount or case.amount in result.headline)
    return ok, f"got [{result.kind}] {result.headline}; expected [{case.kind}] {case.amount}".strip()


def run(verbose: bool = False, use_aws: bool = False, cases: dict | None = None, folder: Path | None = None,
        label: str = "mixed-input") -> list[tuple[str, bool, str]]:
    cases = cases or CASES
    results = []
    for case_id, case in cases.items():
        ok, detail = check(case_id, use_aws, cases, folder)
        results.append((case_id, ok, detail))
        if verbose:
            print(f"{case_id} {'PASS' if ok else 'FAIL'}  {case.offer.kind:>5} vs {case.bill.kind:<5} {case.title}")
            print(f"      {detail}")
    passed = sum(ok for _, ok, _ in results)
    print(f"{passed}/{len(results)} {label} cases correct ({'AWS' if use_aws else 'local'} reading)")
    return results


if __name__ == "__main__":
    if "--make" in sys.argv:
        make_files()
    run(verbose="-v" in sys.argv, use_aws="--aws" in sys.argv)
