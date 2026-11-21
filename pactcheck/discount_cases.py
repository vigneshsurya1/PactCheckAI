"""Eight discount cases: bills that show a discount, and quotes that promise one.

Covers flat ₹ and % discounts, a discount column in the item table, discount before GST, a coupon,
an unpromised extra discount, and a promised discount the bill left out. Inputs mix pasted text,
photo-style images and PDFs. Files are generated from the text below into tests/data/discount_cases.

Run: python -m pactcheck.discount_cases [-v] [--aws]     (add --make to regenerate the files)
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import mixed_cases
from .mixed_cases import Case, Doc

FOLDER = Path(__file__).resolve().parent.parent / "tests" / "data" / "discount_cases"

CASES: dict[str, Case] = {
    "01": Case(
        "Quote at the discounted price; bill shows MRP minus discount (matches)",
        Doc("text", "[21/11/26, 11:10 AM] Kitchen World: Prestige Induction Cooktop is ₹2,499 after discount "
                    "(MRP ₹3,200), including GST."),
        Doc("image", "Kitchen World\nInvoice No: KW-881  Date: 21/11/2026\n# Description Qty Rate Amount\n"
                     "1 Prestige Induction Cooktop 1 3,200.00 3,200.00\nDiscount: -₹701.00\n"
                     "All prices inclusive of GST\nTotal: ₹2,499.00"),
        "no", ""),
    "02": Case(
        "Flat ₹1,000 discount promised, bill gave ₹500",
        Doc("text", "WorkWell: Ergonomic Office Chair ₹6,000 each, 4 chairs. Flat ₹1,000 discount on the order. "
                    "All prices include GST."),
        Doc("pdf", "TAX INVOICE\nWorkWell Office Furniture\nInvoice No: WW-1204   Date: 21/11/2026\n"
                   "# Description Qty Rate Amount\n1 Ergonomic Office Chair 4 6,000.00 24,000.00\n"
                   "Discount 500.00\nAll prices inclusive of GST\nTotal 23,500.00"),
        "yes", "₹500.00"),
    "03": Case(
        "10% discount promised, bill gave 5%",
        Doc("pdf", "QUOTATION\nHome Appliance Hub\nQuote No: HA-Q-77   Date: 18/11/2026\n"
                   "Bosch Mixer Grinder 750W - Rs 5,000 (incl. GST)\nSpecial offer: 10% discount on this mixer"),
        Doc("text", "Home Appliance Hub - Invoice HA-5512\nBosch Mixer Grinder 750W 5,000.00\nDiscount 5% -250.00\n"
                    "Total 4,750.00 (incl. GST)"),
        "yes", "₹250.00"),
    "04": Case(
        "Discount column in the bill's item table (matches)",
        Doc("text", "Philips Air Fryer HD9200 for ₹8,100 including GST after 10% off."),
        Doc("image", "Gadget Point\nInvoice No: GP-3310  Date: 21/11/2026\n# Description Qty Rate Disc% Amount\n"
                     "1 Philips Air Fryer HD9200 1 9,000.00 10% 8,100.00\nAll prices inclusive of GST\n"
                     "Total: ₹8,100.00"),
        "no", ""),
    "05": Case(
        "₹5,000 discount before GST promised, bill gave ₹2,000",
        Doc("text", "Dell Inspiron 15 Laptop: ₹50,000 + GST 18%. You get a flat ₹5,000 discount."),
        Doc("pdf", "TAX INVOICE\nLaptop Bazaar\nInvoice No: LB-2290   Date: 21/11/2026\n"
                   "# Description Qty Rate Amount\n1 Dell Inspiron 15 Laptop 1 50,000.00 50,000.00\n"
                   "Subtotal 50,000.00\nDiscount 2,000.00\nTaxable Value 48,000.00\nCGST 9% 4,320.00\n"
                   "SGST 9% 4,320.00\nGrand Total 56,640.00"),
        "yes", "₹3,540.00"),
    "06": Case(
        "15% festive discount promised, bill has no discount",
        Doc("image", "Festive Offer - Usha Ceiling Fan\nPrice Rs 4,000 (incl. GST)\nFlat 15% off on this fan "
                     "till 30/11/2026"),
        Doc("pdf", "TAX INVOICE\nFan Mart\nInvoice No: FM-640   Date: 21/11/2026\n# Description Qty Rate Amount\n"
                   "1 Usha Ceiling Fan 1 4,000.00 4,000.00\nAll prices inclusive of GST\nTotal 4,000.00"),
        "yes", "₹600.00"),
    "07": Case(
        "Bill gives an extra discount nobody promised (paid less)",
        Doc("text", "Wooden bookshelf ₹7,500 including GST, sir."),
        Doc("image", "Timber Crafts\nInvoice No: TC-118  Date: 21/11/2026\n# Description Qty Rate Amount\n"
                     "1 Wooden Bookshelf 1 7,500.00 7,500.00\nSpecial Discount: -₹500.00\n"
                     "All prices inclusive of GST\nTotal: ₹7,000.00"),
        "no", "₹500.00"),
    "08": Case(
        "Coupon promised and applied (matches)",
        Doc("text", "SoundHub: Boat Stone Bluetooth Speaker ₹2,499 incl. GST. Use code SAVE200 for ₹200 off on "
                    "orders above ₹2,000."),
        Doc("text", "SoundHub Invoice SH-7781\nBoat Stone Bluetooth Speaker 2,499.00\nCoupon SAVE200 -200.00\n"
                    "Total ₹2,299.00 (incl. GST)"),
        "no", ""),
}


def make_files() -> None:
    mixed_cases.make_files(CASES, FOLDER)


def check(case_id: str, use_aws: bool = False) -> tuple[bool, str]:
    return mixed_cases.check(case_id, use_aws, CASES, FOLDER)


def run_case(case_id: str, use_aws: bool = False):
    return mixed_cases.run_case(case_id, use_aws, CASES, FOLDER)


def run(verbose: bool = False, use_aws: bool = False):
    return mixed_cases.run(verbose, use_aws, CASES, FOLDER, label="discount")


if __name__ == "__main__":
    if "--make" in sys.argv:
        make_files()
    run(verbose="-v" in sys.argv, use_aws="--aws" in sys.argv)
