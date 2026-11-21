"""Photo cases read with Amazon Textract (needs AWS credentials; costs a few pages per case).

Run: python -m pactcheck.aws_cases
"""
from .ingestion import ingest_file
from .reader import read_evidence
from .verification import verify, totals_gap
cases = [('furniture', 'tests/data/furniture/quote.webp', 'tests/data/furniture/invoice.webp', 25750),
         ('croma', 'tests/data/estimate_handwritten.png', 'tests/data/receipt_croma.png', 9000)]
for n in range(1, 6):
    cases.append((f'hw0{n}', f'tests/data/handwritten_cases/case0{n}_quote.png', f'tests/data/handwritten_cases/case0{n}_invoice.png', [300, 750, 199, 849.60, 1299][n - 1]))
ok = 0
for name, q, i, exp in cases:
    o = ingest_file('offer', q, open(q, 'rb').read(), use_aws=True)
    b = ingest_file('outcome', i, open(i, 'rb').read(), use_aws=True)
    f, w = read_evidence(o, b)
    v = verify(f)
    tot = sum(x.delta for x in v if x.verdict == 'potential_mismatch' and x.delta and x.delta > 0)
    good = float(tot) == float(exp)
    ok += good
    print(name, '| overcharge', tot, '| expected', exp, '| PASS' if good else '| FAIL', '| totals', f.offer_total, f.bill_total, 'gap', totals_gap(f, v))
print(ok, '/', len(cases))
