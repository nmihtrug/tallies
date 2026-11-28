# Example datasets

Four small, synthetic, deliberately messy files. Each folder has one data file and `questions.jsonl` with
`{"id", "question", "answer_type", "answer", "answerable"}` per line. Gold answers are computed with pandas
from the clean data before the traps are injected; two questions per dataset are unanswerable on purpose
(a concept the data lacks, and a period outside the data).

| Folder | File | Language | Traps |
|---|---|---|---|
| `shop_vi` | `data.xlsx` | Vietnamese | title row, subtotal row per day, `2tr150` / `35k` / `1.200.000đ` money, Excel serial and `dd/mm/yyyy` dates, order id only on the first line, a duplicated line, `ca phe sua` vs `Cà phê sữa` |
| `cafe_en` | `data.xlsx` | English | two title rows, a two-row merged header (`Payment / Cash`, `Payment / Card`), monthly `Total` rows, identical real sales |
| `rental_vi` | `data.csv` | Vietnamese | CSV of strings, `dd/mm/yyyy` dates, mixed money formats |
| `payroll_en` | `data.xlsx` | English | two sheets joined on `Staff ID` |

```bash
python examples/build_examples.py      # regenerate everything (deterministic)
tallies inspect examples/shop_vi/data.xlsx
tallies eval examples/
```

`reliability_demo.py` shows `tallies.reliability` on a task that has nothing to do with spreadsheets.
