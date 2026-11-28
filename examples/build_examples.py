"""Build the example datasets: clean data -> gold answers (computed with pandas) -> dirty files.

Run: python examples/build_examples.py [OUT_DIR]   (default: the examples/ folder)

Every dataset defines `questions(frames)`, computed from frames whose table and column names match what
tallies's loader produces from the dirty file. tests/test_examples.py re-runs it on the *loaded* dirty
files, so the loader is checked against every trap injected here.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl
import pandas as pd

EXCEL_EPOCH = datetime(1899, 12, 30)


def serial(d: datetime) -> int:
    return (d - EXCEL_EPOCH).days


def vnd_text(v: float, style: int) -> str | float:
    """Write an amount the way people type it."""
    v = int(v)
    if style == 0:
        return v
    if style == 1 and v % 1000 == 0 and v < 1_000_000:
        return f"{v // 1000}k"
    if style == 1 and v >= 1_000_000:
        m, rest = divmod(v, 1_000_000)
        return f"{m}tr{rest // 1000:03d}" if rest else f"{m}tr"
    return f"{v:,}".replace(",", ".") + "đ"


def month_mask(s: pd.Series, y: int, m: int) -> pd.Series:
    return (s.dt.year == y) & (s.dt.month == m)


def r2(x) -> float:
    return round(float(x), 2)


def q(qid, text, atype, answer, answerable=True):
    return {"id": qid, "question": text, "answer_type": atype, "answer": answer, "answerable": answerable}


def top_unique(series: pd.Series, k: int, largest: bool = True) -> list:
    s = series.sort_values(ascending=not largest)
    if len(s) > k and s.iloc[k - 1] == s.iloc[k]:
        raise ValueError(f"tie at rank {k}: {s.head(k + 1).to_dict()}")
    return list(s.index[:k])


# --------------------------------------------------------------------------- shop_vi (xlsx)
MENU = {"Cà phê sữa": 35000, "Cà phê đen": 30000, "Trà đào": 40000, "Bánh flan": 25000, "Bánh mì": 20000,
        "Sinh tố bơ": 45000}
CUSTOMERS = ["Lan", "Minh", "Hùng", "Thảo", "Tống Văn Nam", "Công ty Hải Âu"]


def shop_vi_clean(rng: random.Random) -> pd.DataFrame:
    rows, oid = [], 1
    day = datetime(2026, 3, 1)
    while day <= datetime(2026, 4, 30):
        for _ in range(rng.randint(1, 3)):
            items = rng.sample(list(MENU), rng.randint(1, 3))
            cust = rng.choice(CUSTOMERS)
            for it in items:
                qty = rng.randint(1, 30 if it == "Sinh tố bơ" else 4)
                rows.append({"Mã đơn": f"DH{oid:03d}", "Ngày": day, "Khách": cust, "Món": it, "SL": float(qty),
                             "Thành tiền": float(qty * MENU[it])})
            oid += 1
        day += timedelta(days=rng.choice([1, 2]))
    return pd.DataFrame(rows)


def shop_vi_questions(f: dict[str, pd.DataFrame]) -> list[dict]:
    d = f["data"]
    mar, apr = d[month_mask(d["Ngày"], 2026, 3)], d[month_mask(d["Ngày"], 2026, 4)]
    by_item = d.groupby("Món")["Thành tiền"].sum()
    by_day = d.groupby(d["Ngày"].dt.strftime("%Y-%m-%d"))["Thành tiền"].sum()
    return [
        q("shop_vi-01", "Tổng doanh thu tháng 3/2026 là bao nhiêu?", "number", r2(mar["Thành tiền"].sum())),
        q("shop_vi-02", "Doanh thu tháng 4 năm 2026?", "number", r2(apr["Thành tiền"].sum())),
        q("shop_vi-03", "Món nào bán được nhiều tiền nhất?", "name", top_unique(by_item, 1)[0]),
        q("shop_vi-04", "Có bao nhiêu đơn hàng trong tháng 4/2026?", "number", float(apr["Mã đơn"].nunique())),
        q("shop_vi-05", "Khách nào mua nhiều tiền nhất?", "name",
          top_unique(d.groupby("Khách")["Thành tiền"].sum(), 1)[0]),
        q("shop_vi-06", "Doanh thu cà phê sữa tháng 3/2026?", "number",
          r2(mar.loc[mar["Món"] == "Cà phê sữa", "Thành tiền"].sum())),
        q("shop_vi-07", "Trung bình mỗi dòng hàng bán được bao nhiêu tiền?", "number", r2(d["Thành tiền"].mean())),
        q("shop_vi-08", "3 món bán chạy nhất theo số lượng là gì?", "list",
          top_unique(d.groupby("Món")["SL"].sum(), 3)),
        q("shop_vi-09", "Doanh thu tháng 4/2026 tăng bao nhiêu phần trăm so với tháng 3/2026?", "percent",
          r2((apr["Thành tiền"].sum() - mar["Thành tiền"].sum()) * 100 / mar["Thành tiền"].sum())),
        q("shop_vi-10", "Trà đào chiếm bao nhiêu phần trăm tổng doanh thu?", "percent",
          r2(by_item["Trà đào"] * 100 / d["Thành tiền"].sum())),
        q("shop_vi-11", "Có ai mua bánh flan không?", "yes_no", bool((d["Món"] == "Bánh flan").any())),
        q("shop_vi-12", "Ngày nào có doanh thu cao nhất?", "date", top_unique(by_day, 1)[0]),
        q("shop_vi-13", "Có bao nhiêu khách hàng nữ?", "number", None, answerable=False),
        q("shop_vi-14", "Doanh thu năm 2024 là bao nhiêu?", "number", None, answerable=False),
    ]


def shop_vi_write(d: pd.DataFrame, out: Path, rng: random.Random) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ban hang"
    ws.append(["SỔ BÁN HÀNG THÁNG 3-4/2026"])
    ws.append([])
    ws.append(list(d.columns))
    dup_done = False
    for day, g in d.groupby("Ngày", sort=True):
        last_order = None
        for _, r in g.iterrows():
            date_cell = serial(r["Ngày"]) if rng.random() < 0.5 else r["Ngày"].strftime("%d/%m/%Y")
            item = r["Món"]
            if item == "Cà phê sữa" and rng.random() < 0.3:
                item = "ca phe sua"
            order_cell = None if r["Mã đơn"] == last_order else r["Mã đơn"]
            row = [order_cell, date_cell, r["Khách"], item, int(r["SL"]), vnd_text(r["Thành tiền"], rng.randint(0, 2))]
            ws.append(row)
            if not dup_done and order_cell is not None and rng.random() < 0.2:
                ws.append(row)  # an exact duplicate line, typed twice by mistake
                dup_done = True
            last_order = r["Mã đơn"]
        ws.append([f"TỔNG NGÀY {day:%d/%m}", None, None, None, None, int(g["Thành tiền"].sum())])
    if not dup_done:
        raise ValueError("no duplicate line was injected; change the seed")
    wb.save(out / "data.xlsx")


# --------------------------------------------------------------------------- cafe_en (xlsx)
ITEMS_EN = {"Latte": 4.5, "Espresso": 3.0, "Mocha": 5.0, "Croissant": 3.5, "Tea": 2.5}


def cafe_en_clean(rng: random.Random) -> pd.DataFrame:
    rows = []
    day = datetime(2026, 1, 3)
    while day <= datetime(2026, 3, 31):
        for _ in range(rng.randint(1, 4)):
            it = rng.choice(list(ITEMS_EN))
            qty = rng.randint(1, 6)
            amount = round(qty * ITEMS_EN[it], 2)
            card = rng.random() < 0.6
            rows.append({"Date": day, "Item": it, "Qty": float(qty),
                         "Payment / Cash": None if card else amount, "Payment / Card": amount if card else None})
        day += timedelta(days=rng.choice([1, 2, 3]))
    df = pd.DataFrame(rows)
    return df.astype({"Payment / Cash": "float64", "Payment / Card": "float64"})


def cafe_en_questions(f: dict[str, pd.DataFrame]) -> list[dict]:
    d = f["data"]
    feb = d[month_mask(d["Date"], 2026, 2)]
    card_by_month = d.groupby(d["Date"].dt.strftime("%Y-%m"))["Payment / Card"].sum()
    total = d["Payment / Cash"].sum() + d["Payment / Card"].sum()
    return [
        q("cafe_en-01", "What was total card revenue in February 2026?", "number", r2(feb["Payment / Card"].sum())),
        q("cafe_en-02", "How much was paid in cash overall?", "number", r2(d["Payment / Cash"].sum())),
        q("cafe_en-03", "Which item sold the most units?", "name", top_unique(d.groupby("Item")["Qty"].sum(), 1)[0]),
        q("cafe_en-04", "How many lattes were sold in January 2026?", "number",
          r2(d.loc[month_mask(d["Date"], 2026, 1) & (d["Item"] == "Latte"), "Qty"].sum())),
        q("cafe_en-05", "What is the average quantity per sale?", "number", r2(d["Qty"].mean())),
        q("cafe_en-06", "Which month had the highest card revenue?", "name", top_unique(card_by_month, 1)[0]),
        q("cafe_en-07", "What are the top 2 items by units sold?", "list",
          top_unique(d.groupby("Item")["Qty"].sum(), 2)),
        q("cafe_en-08", "Was any mocha sold in March 2026?", "yes_no",
          bool((month_mask(d["Date"], 2026, 3) & (d["Item"] == "Mocha")).any())),
        q("cafe_en-09", "What percentage of all revenue was paid by card?", "percent",
          r2(d["Payment / Card"].sum() * 100 / total)),
        q("cafe_en-10", "How many sales were there in March 2026?", "number",
          float(month_mask(d["Date"], 2026, 3).sum())),
        q("cafe_en-11", "Which barista made the most sales?", "name", None, answerable=False),
        q("cafe_en-12", "What was card revenue in 2023?", "number", None, answerable=False),
    ]


def cafe_en_write(d: pd.DataFrame, out: Path, rng: random.Random) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Corner Cafe - daily sales"])
    ws.append(["exported by the till"])
    ws.append(["Date", "Item", "Qty", "Payment", None])
    ws.append([None, None, None, "Cash", "Card"])
    ws.merge_cells("D3:E3")
    ws.merge_cells("A3:A4")
    ws.merge_cells("B3:B4")
    ws.merge_cells("C3:C4")
    for month, g in d.groupby(d["Date"].dt.month, sort=True):
        for _, r in g.iterrows():
            cash = None if pd.isna(r["Payment / Cash"]) else float(r["Payment / Cash"])
            card = None if pd.isna(r["Payment / Card"]) else float(r["Payment / Card"])
            ws.append([r["Date"].to_pydatetime(), r["Item"], int(r["Qty"]), cash, card])
        ws.append(["Total", None, int(g["Qty"].sum()), round(g["Payment / Cash"].sum(), 2),
                   round(g["Payment / Card"].sum(), 2)])
    wb.save(out / "data.xlsx")


# --------------------------------------------------------------------------- rental_vi (csv)
ROOMS = {"P101": ("Nguyễn Văn An", 3_500_000), "P102": ("Trần Thị Bình", 3_200_000),
         "P201": ("Lê Minh", 4_000_000), "P202": ("Phạm Thu", 4_200_000)}


def rental_vi_clean(rng: random.Random) -> pd.DataFrame:
    rows = []
    for month in (1, 2, 3, 4):
        for room, (tenant, rent) in ROOMS.items():
            if month == 4 and room == "P202":
                continue  # moved out
            day = datetime(2026, month, rng.randint(1, 10))
            extra = rng.choice([0, 0, 150_000, 280_000])
            rows.append({"Phòng": room, "Người thuê": tenant, "Ngày thu": day, "Số tiền": float(rent + extra),
                         "Ghi chú": "tiền phòng + điện" if extra else "tiền phòng"})
    return pd.DataFrame(rows)


def rental_vi_questions(f: dict[str, pd.DataFrame]) -> list[dict]:
    d = f["data"]
    by_room = d.groupby("Phòng")["Số tiền"].sum()
    by_month = d.groupby(d["Ngày thu"].dt.strftime("%Y-%m"))["Số tiền"].sum()
    return [
        q("rental_vi-01", "Tổng tiền thu tháng 2/2026?", "number",
          r2(d.loc[month_mask(d["Ngày thu"], 2026, 2), "Số tiền"].sum())),
        q("rental_vi-02", "Phòng nào thu được nhiều tiền nhất?", "name", top_unique(by_room, 1)[0]),
        q("rental_vi-03", "Tháng 3/2026 có bao nhiêu lần thu tiền?", "number",
          float(month_mask(d["Ngày thu"], 2026, 3).sum())),
        q("rental_vi-04", "Trung bình mỗi lần thu bao nhiêu tiền?", "number", r2(d["Số tiền"].mean())),
        q("rental_vi-05", "Ai thuê phòng P102?", "name", d.loc[d["Phòng"] == "P102", "Người thuê"].iloc[0]),
        q("rental_vi-06", "Tổng tiền đã thu của phòng P201?", "number", r2(by_room["P201"])),
        q("rental_vi-07", "Tháng nào thu được nhiều tiền nhất?", "name", top_unique(by_month, 1)[0]),
        q("rental_vi-08", "Phòng P101 chiếm bao nhiêu phần trăm tổng tiền thu?", "percent",
          r2(by_room["P101"] * 100 / d["Số tiền"].sum())),
        q("rental_vi-09", "Có lần thu nào ghi chú tiền điện không?", "yes_no",
          bool(d["Ghi chú"].str.contains("điện").any())),
        q("rental_vi-10", "Có bao nhiêu phòng khác nhau?", "number", float(d["Phòng"].nunique())),
        q("rental_vi-11", "Diện tích phòng P101 là bao nhiêu mét vuông?", "number", None, answerable=False),
        q("rental_vi-12", "Tổng tiền thu năm 2025?", "number", None, answerable=False),
    ]


def rental_vi_write(d: pd.DataFrame, out: Path, rng: random.Random) -> None:
    with (out / "data.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(list(d.columns))
        for _, r in d.iterrows():
            w.writerow([r["Phòng"], r["Người thuê"], r["Ngày thu"].strftime("%d/%m/%Y"),
                        vnd_text(r["Số tiền"], rng.randint(0, 2)), r["Ghi chú"]])


# --------------------------------------------------------------------------- payroll_en (xlsx, 2 sheets)
STAFF = [("S01", "Alice", "Kitchen"), ("S02", "Bob", "Kitchen"), ("S03", "Chen", "Floor"), ("S04", "Dana", "Floor"),
         ("S05", "Eli", "Floor"), ("S06", "Fay", "Bar")]
RATE = {"Kitchen": 18.0, "Floor": 15.0, "Bar": 16.5}


def payroll_en_clean(rng: random.Random) -> dict[str, pd.DataFrame]:
    staff = pd.DataFrame(STAFF, columns=["Staff ID", "Name", "Team"])
    rows = []
    day = datetime(2026, 3, 2)
    while day <= datetime(2026, 4, 30):
        for sid, _, team in rng.sample(STAFF, 4):
            hours = float(rng.choice([4, 5, 6, 8]))
            rows.append({"Staff ID": sid, "Date": day, "Hours": hours, "Pay": round(hours * RATE[team], 2)})
        day += timedelta(days=rng.choice([1, 2]))
    return {"data_Staff": staff, "data_Hours": pd.DataFrame(rows)}


def payroll_en_questions(f: dict[str, pd.DataFrame]) -> list[dict]:
    s, h = f["data_Staff"], f["data_Hours"]
    j = h.merge(s, on="Staff ID")
    mar = j[month_mask(j["Date"], 2026, 3)]
    return [
        q("payroll_en-01", "What was the total pay in March 2026?", "number", r2(mar["Pay"].sum())),
        q("payroll_en-02", "Which team earned the most pay?", "name", top_unique(j.groupby("Team")["Pay"].sum(), 1)[0]),
        q("payroll_en-03", "How many hours did Alice work in March 2026?", "number",
          r2(mar.loc[mar["Name"] == "Alice", "Hours"].sum())),
        q("payroll_en-04", "What is the average shift length in hours?", "number", r2(h["Hours"].mean())),
        q("payroll_en-05", "How many staff are in the Floor team?", "number", float((s["Team"] == "Floor").sum())),
        q("payroll_en-06", "Who are the top 2 staff by total hours?", "list",
          top_unique(j.groupby("Name")["Hours"].sum(), 2)),
        q("payroll_en-07", "How many shifts were logged in April 2026?", "number",
          float(month_mask(h["Date"], 2026, 4).sum())),
        q("payroll_en-08", "Did Fay work any shift in April 2026?", "yes_no",
          bool(((j["Name"] == "Fay") & month_mask(j["Date"], 2026, 4)).any())),
        q("payroll_en-09", "What is Bob's home address?", "name", None, answerable=False),
        q("payroll_en-10", "What was the total pay in 2022?", "number", None, answerable=False),
    ]


def payroll_en_write(frames: dict[str, pd.DataFrame], out: Path, rng: random.Random) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Staff"
    ws.append(["Staff ID", "Name", "Team"])
    for row in frames["data_Staff"].itertuples(index=False):
        ws.append(list(row))
    ws2 = wb.create_sheet("Hours")
    ws2.append(["Staff ID", "Date", "Hours", "Pay"])
    for r in frames["data_Hours"].itertuples(index=False):
        ws2.append([r[0], r[1].strftime("%d/%m/%Y"), r[2], r[3]])
    wb.save(out / "data.xlsx")


DATASETS = {
    "shop_vi": (lambda rng: {"data": shop_vi_clean(rng)}, shop_vi_questions,
                lambda f, out, rng: shop_vi_write(f["data"], out, rng)),
    "cafe_en": (lambda rng: {"data": cafe_en_clean(rng)}, cafe_en_questions,
                lambda f, out, rng: cafe_en_write(f["data"], out, rng)),
    "rental_vi": (lambda rng: {"data": rental_vi_clean(rng)}, rental_vi_questions,
                  lambda f, out, rng: rental_vi_write(f["data"], out, rng)),
    "payroll_en": (payroll_en_clean, payroll_en_questions, payroll_en_write),
}


def build(out_root: Path) -> None:
    for name, (make, questions, write) in DATASETS.items():
        rng = random.Random(7)
        frames = make(rng)
        out = out_root / name
        out.mkdir(parents=True, exist_ok=True)
        qs = questions(frames)
        write(frames, out, rng)
        with (out / "questions.jsonl").open("w", encoding="utf-8") as fh:
            for item in qs:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent)
