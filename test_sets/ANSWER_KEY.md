# Test sets — answer key

Five synthetic pairs: a handwritten-style **estimate** (the promise) and a printed **invoice** (the bill).
Upload `setN_estimate.png` as **The promise** and `setN_invoice.png` as **The bill**.
All shops, brands and people are fictional. Look at this file only after testing.

| Set | Shop | The mistake | Expected answer |
|---|---|---|---|
| 1 | Sunrise Electronics | Estimate: Frostline 1.5 Ton **5 Star** AC. Invoice: **3 Star** AC, same price ₹38,500. Free installation not on the invoice. | ⚠️ **Not overcharged, but wrong item**: 5 Star promised, 3 Star billed |
| 2 | Kumar Furniture House | Delivery and assembly were promised **free**; invoice charges Delivery ₹600 and Assembly ₹400. | ⚠️ **Yes, overcharged ₹1,000** (delivery +₹600, assembly +₹400) |
| 3 | Bright Vision TV Centre | TV quoted ₹14,999, billed **₹15,999**. The promised **free wall mount** is missing from the invoice. | ⚠️ **Yes, overcharged ₹1,000** (TV +₹1,000); wall mount shown as not on the bill |
| 4 | Green Leaf Stationers | Estimate: **5** A4 paper reams (₹1,250). Invoice: **6** reams (₹1,500). Pens and stapler match. | ⚠️ **Yes, overcharged ₹250** (one extra ream) |
| 5 | FreshFit Gym | Estimate: ₹18,000 membership, joining fee **waived**, **10% discount**, total ₹16,200. Invoice: no discount, joining fee ₹1,000 charged, total ₹19,000. | ⚠️ **Yes, overcharged ₹2,800** (discount ₹1,800 not given + joining fee ₹1,000) |

All prices include GST on both sides, so no GST arithmetic is needed for these sets.
