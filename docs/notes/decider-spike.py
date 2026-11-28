import json, subprocess, time, urllib.request, os
env = dict(os.environ, CUDA_VISIBLE_DEVICES="", HF_HUB_DISABLE_PROGRESS_BARS="1")
M = "StrandsAgents/strands-decider-2B-qwen3.5-v1-2610"
srv = subprocess.Popen([".venv-decider/bin/python", "serve_bf16.py", "serve", M, "--port", "8765", "--device", "cpu", "--no-warmup", "--max-batch", "4"],
                       stdout=open("serve.log", "w"), stderr=subprocess.STDOUT, env=env)
def post(body):
    req = urllib.request.Request("http://127.0.0.1:8765/v1/systemone", json.dumps(body).encode(), {"content-type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r), time.time() - t
    except urllib.error.HTTPError as e:
        return {"http_error": e.code, "body": e.read().decode()[:500]}, time.time() - t
for _ in range(240):
    try:
        post({"state": "x", "questions": {"q": {"type": "noul", "instructions": "Is this text?"}}}); break
    except Exception: time.sleep(5)
P = "Table sales(date DATE, customer TEXT, item TEXT, amount DOUBLE), 1200 rows from 2026-01-02 to 2026-04-20. item values: Ca phe sua, Tra dao, Banh mi."
PV = "Bảng ban_hang(ngay DATE, khach TEXT, mon TEXT, thanh_tien DOUBLE), 1200 dòng từ 02/01/2026 đến 20/04/2026. Giá trị mon: Cà phê sữa, Trà đào, Bánh mì."
A_EN = "Can the question be answered from this table? Question: "
A_VI = "Câu hỏi có trả lời được từ bảng này không? Câu hỏi: "
cases = [
 ("noul_en_yes", P, {"type":"noul","instructions":A_EN+"What was total revenue in March 2026?"}),
 ("noul_en_no_gender", P, {"type":"noul","instructions":A_EN+"How many female customers bought tea?"}),
 ("noul_vi_yes", PV, {"type":"noul","instructions":A_VI+"Doanh thu tháng 3/2026 là bao nhiêu?"}),
 ("noul_vi_no_gender", PV, {"type":"noul","instructions":A_VI+"Có bao nhiêu khách nữ mua trà?"}),
 ("noul_vi_no_outrange", PV, {"type":"noul","instructions":A_VI+"Doanh thu năm 2024 là bao nhiêu?"}),
 ("noul_en_yes_with_criteria", P, {"type":"noul","instructions":"Question: What was total revenue in March 2026?","criteria":{"true":"every column and period the question needs exists in the table","false":"the table lacks a column or the period the question needs"}}),
 ("noul_en_no_with_criteria", P, {"type":"noul","instructions":"Question: How many female customers bought tea?","criteria":{"true":"every column and period the question needs exists in the table","false":"the table lacks a column or the period the question needs"}}),
 ("choice_col_vi", PV, {"type":"choice","instructions":"Which column holds what the question calls doanh thu?","criteria":{"ngay":None,"khach":None,"mon":None,"thanh_tien":None}}),
 ("choice_value_vi", PV, {"type":"choice","instructions":"The question mentions cafe sua. Which stored value of mon does it mean?","criteria":{"Cà phê sữa":None,"Trà đào":None,"Bánh mì":None,"none of these":None}}),
 ("choice_judge", P, {"type":"choice","instructions":"Question: total revenue in March 2026. Which candidate answer is right?","criteria":{"A":"85000, from SELECT sum(amount) FROM sales WHERE date >= 2026-03-01 AND date < 2026-04-01","B":"175000, from SELECT sum(amount) FROM sales"}}),
 ("score_en", P, {"type":"score","instructions":"How ambiguous is the question: best product?","criteria":["clear","somewhat ambiguous","very ambiguous"]}),
 ("long_state_3000tok", " ".join(f"col{i} TEXT," for i in range(1500)), {"type":"noul","instructions":"Is there a column named col7?"}),
]
with open("spike.jsonl", "w") as f:
    for name, state, qq in cases:
        d, dt = post({"state": state, "questions": {"a": qq}})
        rec = {"case": name, "answer": d.get("answers", {}).get("a", d), "latency_ms_server": d.get("latency_ms"), "wall_s": round(dt, 2), "input_tokens": d.get("usage", {}).get("input_tokens")}
        f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
srv.terminate(); srv.wait(30)
print("done")
