# tallies: agent hỏi đáp trên bảng tính bẩn, chạy model nhỏ, biết từ chối

Ngày: 2026-11-28. Trạng thái: bản nháp lần 2, chờ duyệt.
Tên `tallies` là tên tạm (mình chọn). Người xây có thể đổi sau khi kiểm tra trùng tên trên PyPI/GitHub.

**Phạm vi (người dùng chốt):** chỉ thiết kế và xây một codebase **chạy được**. Không chạy benchmark, README không đưa con số đo nào. Chỉ giữ một lệnh eval nhỏ kèm vài file mẫu có đáp án, để ai muốn thì tự chạy.

## 1. Ý định và lý do

Đây là một repo cá nhân làm mới từ đầu. Nó chỉ lấy **ý tưởng** đã chứng minh được ở Zalo AI Challenge 2026 (bài DataMate), không lấy code, không lấy dữ liệu của cuộc thi.

Repo có hai người đọc:

- **Nhà tuyển dụng (vị trí AI/LLM engineer):** cần thấy kiến trúc rõ ràng, có tầng kiểm soát độ tin cậy, có test, và có cách đánh giá được thiết kế sẵn.
- **Người dùng GitHub:** sẽ bấm star nếu cài được và hỏi được trên file của chính họ trong khoảng 5 phút, trên một laptop bình thường.

**Sản phẩm:** người dùng đưa vào một file Excel/CSV "bẩn" và hỏi bằng ngôn ngữ tự nhiên (tiếng Anh hoặc tiếng Việt). Công cụ sẽ:

- trả lời kèm **bằng chứng**: câu SQL đã chạy, các dòng dữ liệu đã dùng, và độ tin cậy;
- hoặc **từ chối kèm lý do** khi dữ liệu không đủ để trả lời.

**Khác PandasAI ở đâu:** PandasAI cho model viết code rồi chạy luôn, và trên trang của nó không thấy có bước kiểm tra kết quả hay từ chối trả lời. tallies khác ở ba điểm:

1. Model chỉ viết **kế hoạch truy vấn**. Code mình viết sẽ dịch kế hoạch đó sang SQL.
2. Có bước bỏ phiếu giữa nhiều lần chạy, và trả lời sớm khi hai cách chạy đồng ý với nhau.
3. Có **decision model** (Strands Decider của AWS) cho các câu hỏi dạng có/không và chọn-một-trong-nhiều, kèm xác suất.

**Cơ sở cho ý tưởng (số đo từ DataMate, không đưa vào README của repo mới):**

- Model Qwen3.5-9B tăng từ 0.600 lên 0.864 trên leaderboard.
- Khi lần chạy không-think và có-think đồng ý, kết quả gần như luôn đúng trên train.

**Bài học thất bại phải sửa:** ở private test, tầng đặc tả bám vào các bảng riêng của ngành bán lẻ (orders/lines, 35 loại câu hỏi), nên 11/14 loại cửa hàng mới không dựng được bảng nào. Còn bộ quy tắc "trả lời được không" chỉ là regex học theo tập train.

## 2. Mục tiêu, không làm, và những điều coi là thất bại

**Mục tiêu (v1)**

1. Cài bằng `pip install tallies`. Một lệnh `tallies ask file.xlsx "..."` chạy được với Ollama trên laptop **không có GPU**.
2. Có Python API: `ask(path_or_df, question) -> Answer`. Answer gồm:
   - giá trị và kiểu đáp án;
   - SQL đã chạy và các dòng bằng chứng;
   - độ tin cậy;
   - đã từ chối hay chưa, và lý do;
   - các bước đã đi qua.
3. Đọc được file bẩn và in ra **báo cáo làm sạch**: dòng nào bị bỏ, vì sao, và mỗi cột được hiểu thành kiểu gì.
4. Tầng kế hoạch truy vấn **tổng quát**: chạy trên bảng gốc của bất kỳ file nào, không có loại câu hỏi riêng theo ngành.
5. Module độ tin cậy (gọi là module B) là một gói con dùng độc lập được. Nó gồm: bỏ phiếu, cascade, chính sách từ chối, và chạy lại log.
6. Một lệnh `tallies eval` nhỏ, kèm vài file mẫu bẩn có đáp án (§6).
7. Giao diện web nhỏ chạy local để demo, kèm GIF cho README.

**Không làm trong v1**

- Benchmark lớn, bộ tạo dữ liệu nhiều ngành, thí nghiệm A/B, hiệu chỉnh ngưỡng trên dữ liệu, bảng số đo trong README.
- Vẽ biểu đồ hoặc dashboard BI.
- Kết nối database. Chỉ hỗ trợ Excel/CSV/Parquet, đọc vào DuckDB.
- Hội thoại nhiều lượt có trí nhớ.
- Dịch vụ cloud.
- Agent tự khám phá dữ liệu bằng vòng lặp tool (Cách 3).

**Coi là thất bại dù code vẫn chạy**

- Kế hoạch truy vấn lại có các loại câu hỏi riêng theo ngành (lặp lại lỗi của DataMate).
- README khẳng định độ chính xác hay điểm số mà repo chưa đo.
- Chỉ chạy được khi có API trả phí hoặc GPU lớn.
- Dùng dữ liệu, câu hỏi hay đáp án của Zalo.
- Trả lời sai một cách tự tin trong khi lẽ ra phải từ chối.
- Có placeholder, test bị skip, hoặc nhánh code chưa làm mà vẫn bị coi là xong.

## 3. Ràng buộc

- Python ≥ 3.10, giấy phép Apache-2.0. README và code viết bằng tiếng Anh. Câu hỏi hỗ trợ cả tiếng Anh và tiếng Việt.
- **LLM:** gọi qua một endpoint tương thích OpenAI, nên dùng được Ollama, vLLM, hoặc API khác do người dùng tự cấu hình.
  - Mặc định là một model nhỏ chạy qua Ollama.
  - Phải bật/tắt được chế độ thinking.
  - **Trong quá trình xây không dùng API trả phí.**
- **Decision model:** Strands Decider, chạy qua HTTP server (§5.5).
  - Đây là phần cài thêm: `pip install tallies[decider]`.
  - Không có Decider thì dùng `llm_fallback`.
  - Chưa biết Decider xử lý tiếng Việt tốt đến đâu.
- **Thực thi:** DuckDB chạy trong tiến trình. Chỉ được đọc, có giới hạn thời gian. Code Python do model viết **không được chạy** trong v1; chỉ chạy SQL.
- **Kiểm tra "chạy được" (người dùng chốt):**
  - Test tự động dùng LLM và Decider giả lập (mock).
  - Cộng **một lần chạy thật nhỏ**: vài câu hỏi trên file mẫu, với một model nhỏ miễn phí qua Ollama trên laptop của người dùng.
  - Lần chạy này chỉ để kiểm tra prompt và việc parse đầu ra của model thật, không phải để đo điểm.

**Thứ tự ưu tiên (người dùng chốt):** làm phần lõi trước, không có hạn cứng.

1. Đọc và làm sạch file, cùng hồ sơ dữ liệu.
2. Kế hoạch truy vấn → SQL, và module B.
3. Đường SQL dự phòng, bỏ phiếu, cascade.
4. Các gate Decider (backend `strands` và `llm_fallback`).
5. CLI/API hoàn chỉnh, `tallies eval`, file mẫu, đóng gói.
6. Giao diện web và GIF.

Nếu thiếu thời gian thì cắt từ cuối danh sách lên.

## 4. Các cách đã cân nhắc

| Cách | Tóm tắt | Được | Mất |
|---|---|---|---|
| **1. Kế hoạch truy vấn → SQL (đã chọn)** | Model viết kế hoạch JSON; bộ dịch sang SQL; cascade; dự phòng bằng SQL K mẫu + bỏ phiếu; Decider làm cổng và trọng tài | Giữ ý mạnh nhất của DataMate; model nhỏ làm tốt; có bằng chứng | Phải giữ kế hoạch tổng quát; bộ dịch là phần khó |
| 2. SQL thẳng + bỏ phiếu + kiểm tra | Model viết SQL K lần, gom theo kết quả, Decider chấm | Đơn giản, chạy với mọi bảng | Không có tầng chắc chắn; code tự do của model nhỏ chỉ đúng khoảng 40% ở câu khó; giống PandasAI/Vanna |
| 3. Agent tool-loop | Model khám phá bằng tool, Decider chọn bước | Demo đẹp | Decision model làm tác nhân hành động thì kém (arXiv 2611.17167); chậm; khó kiểm soát |

Người dùng đã chọn **Cách 1, có Cách 2 làm đường dự phòng bên trong**.

## 5. Thiết kế

```
file ─► 5.1 Đọc & làm sạch ─► 5.2 Hồ sơ dữ liệu ─┐
                                                 ▼
câu hỏi ─► 5.5 Cổng "trả lời được?" ──(không)──► từ chối + lý do
                 │(có)
                 ▼
     5.3 Kế hoạch (không-think) ║ Kế hoạch (có-think)  [chế độ full]
                 │  dịch → SQL → DuckDB
                 ▼
   hai kết quả bằng nhau? ──có──► trả lời (bằng chứng = SQL + dòng)
                 │không / kế hoạch không áp dụng được
                 ▼
     5.4 SQL K mẫu → chạy → gom theo kết quả → bỏ phiếu (phiếu kế hoạch nặng hơn)
                 ▼
     5.5 Decider làm trọng tài nếu phiếu bị chia → ngưỡng từ chối → trả lời / từ chối
```

### 5.1 Đọc và làm sạch

- **Đầu vào:** xlsx (nhiều sheet), csv, parquet.
- **Tìm bảng:** dòng tiêu đề không nằm ở dòng 1, tiêu đề trên hai dòng, ô bị gộp.
- **Bẫy cần xử lý** (đều đã gặp thật ở DataMate):
  - dòng tổng phụ ("TỔNG NGÀY 09/04", "Total") có thể nằm ở bất kỳ cột nào. Không được nhầm các từ như "Tống" hay "Công tắc", vì khi bỏ dấu chúng thành "tong"/"cong" giống chữ "tổng"/"cộng";
  - tiền viết kiểu "2tr150", "1.200.000đ", "1,2k";
  - ngày lưu dạng số serial của Excel, giờ lưu dạng phân số của ngày;
  - dòng trùng hệt nhau;
  - dòng tiếp nối không ghi mã đơn: cần điền mã từ dòng trên xuống, nhưng không làm vậy với cột ngày giờ vốn đã được chép trên mọi dòng;
  - cùng một giá trị nhưng viết khác nhau: gom thành cụm, giữ bảng ánh xạ.
- **Đầu ra:**
  - các bảng sạch trong DuckDB;
  - bảng gốc, giữ lại để đối chiếu;
  - **báo cáo làm sạch**, có bản cho máy đọc và bản cho người đọc.
- Mọi phép làm sạch phải **được ghi lại**, không làm âm thầm.
- Có kiểm tra bất biến. Ví dụ: tổng cột tiền sau khi bỏ dòng tổng phụ phải khớp với chính các dòng tổng đó.

### 5.2 Hồ sơ dữ liệu

- Với mỗi cột, ghi lại:
  - kiểu dữ liệu;
  - vai trò đoán được (thời gian / số đo / phân loại / định danh / văn bản);
  - khoảng giá trị và giá trị mẫu;
  - từ điển giá trị, với cột phân loại.
- Hồ sơ được đưa vào prompt cho model.
- Hồ sơ cũng là **danh sách lựa chọn** để Decider ánh xạ từ trong câu hỏi sang cột (ví dụ "doanh thu" là cột nào).
- Hồ sơ có giới hạn độ dài để vừa ngữ cảnh của model nhỏ.

### 5.3 Kế hoạch truy vấn (DSL) và bộ dịch

Kế hoạch là JSON có schema, và chỉ dùng **các phép tổng quát**:

- `source`: bảng nguồn. v1 dùng một bảng, hoặc hai bảng nối theo khoá đã phát hiện.
- `measure`: `count | count_distinct | sum | avg | min | max | ratio(a,b)`, kèm biểu thức trên cột.
- `filters`: `eq | in | contains | range | is_null`, và khoảng thời gian (ngày/tuần/tháng/quý/năm, tương đối hoặc tuyệt đối).
- `group_by`, `time_bucket`, `order` + `top_k`.
- `compare`: so kỳ này với kỳ trước, ra chênh lệch hoặc %.
- `answer_type`: số / tên / danh sách / phần trăm / có-không / ngày.

**Bộ dịch** đổi kế hoạch thành SQL cho DuckDB. Trước khi chạy, nó kiểm tra:

- tên cột phải có thật;
- giá trị lọc phải có trong dữ liệu. Nếu không có, nó lấy các giá trị gần nhất để Decider hoặc LLM chọn, hoặc báo "không áp dụng được";
- kiểu dữ liệu phải khớp với phép tính.

Có thêm `normalize_plan` để sửa các lỗi định dạng hay gặp của model nhỏ.

**Quy tắc vàng:** không thêm phép nào chỉ có nghĩa trong một ngành, như "công nợ" hay "tồn kho". Câu hỏi nào không diễn đạt được bằng các phép trên thì đi đường SQL dự phòng. Có một test kiểm tra rằng danh sách phép không chứa từ khoá của ngành nào.

### 5.4 Cascade và bỏ phiếu (thuộc module B)

1. **Chế độ `full`:**
   - Viết kế hoạch hai lần: một lần không-think, một lần có-think.
   - Nếu cả hai chạy được và **kết quả sau khi chuẩn hoá bằng nhau**, trả lời luôn, không cần sinh mẫu SQL.
   - Nếu không, sinh K mẫu SQL (mặc định K=3), chạy từng mẫu, gom các mẫu theo kết quả đã chuẩn hoá.
   - Phiếu của kế hoạch có-think được nhân hệ số (mặc định 1.5, theo kinh nghiệm DataMate với Qwen).
2. **Chế độ `fast` (mặc định của `ask`):**
   - Viết một kế hoạch không-think.
   - Nếu kế hoạch không áp dụng được thì sinh SQL K=1.
   - Lý do chọn mặc định này: một lời gọi có thinking của model 9B trên CPU có thể mất vài phút.
3. **Chuẩn hoá kết quả trước khi so:**
   - làm tròn số;
   - so tên không dấu, không phân biệt hoa thường;
   - coi danh sách là tập hợp nếu câu hỏi không đòi thứ tự.

### 5.5 Decision gates (Decider)

Interface `Decider` gồm ba hàm:

- `yes_no(state, q) -> p`
- `choose(state, q, options) -> (option, probs)`
- `score(state, q, scale) -> (level, probs)`

Có hai backend:

- **`strands`:** gọi HTTP server của Strands Decider. Theo README của repo `strands-labs/strands-decider`, đọc ngày 2026-11-28 và chưa tự chạy thử:
  - Khởi động bằng `strands-decider serve <model> --port 8000`.
  - Gửi POST tới `/v1/systemone` với JSON gồm `state` (văn bản ngữ cảnh) và `questions`. Mỗi câu hỏi có `type` và `instructions`.
  - Ba loại câu hỏi:
    - `noul`: trả về điểm 0–1, gần 1 nghĩa là "có";
    - `choice`: trả về lựa chọn, độ tin cậy, và xác suất cho từng lựa chọn. Danh sách lựa chọn gửi kèm theo từng request;
    - `score`: trả về một mức trên thang có thứ tự.
  - Phản hồi có kèm `latency_ms`.
  - Bản v1 Qwen3.5-2B nặng khoảng 4.5 GB và chạy được trên CPU.
- **`llm_fallback`:** dùng chính LLM, lấy xác suất từ logprob của token đáp án. Nếu endpoint không trả logprob thì hỏi trực tiếp, và đánh dấu độ tin cậy là "thô".

**Bước 0 của kế hoạch triển khai là một spike ngắn:**

- cài Decider và gọi thử được cả ba loại câu hỏi;
- ghi lại độ dài ngữ cảnh tối đa.

Nếu không cài được, hoặc API khác với mô tả trên, `llm_fallback` trở thành backend chính và backend `strands` để sau.

**Bốn chỗ dùng Decider:**

1. **Trả lời được không?** (`yes_no`): dưới ngưỡng thì từ chối kèm lý do, ví dụ "không có cột nào nói về giới tính khách".
2. **Ánh xạ cột / giá trị** (`choose`): chọn trong danh sách cột hoặc giá trị có thật.
3. **Định tuyến** (`choose`): đi đường kế hoạch, đi thẳng SQL, hay hỏi lại người dùng. Lựa chọn "hỏi lại" chỉ có trong CLI và UI; trong `eval` thì nó được tính là từ chối.
4. **Trọng tài khi phiếu bị chia** (`choose`): Decider nhận các ứng viên, mỗi ứng viên kèm câu SQL và vài dòng kết quả. Decider ở đây đóng vai **chấm điểm sau khi đã chạy**, không đóng vai ra quyết định hành động.

**Ngưỡng:** mỗi gate có một ngưỡng mặc định do người xây chọn, chỉnh được bằng file cấu hình. README ghi rõ các ngưỡng này **chưa được hiệu chỉnh** trên dữ liệu.

### 5.6 Module B: `tallies.reliability`

Không phụ thuộc gì vào phần bảng tính. Gồm:

- `vote(candidates, weights, normalize)`
- `cascade(fast, slow, fallback)`
- `AbstainPolicy`: ngưỡng riêng cho từng gate.
- `replay(logs, policy)`: chấm lại log cũ **mà không gọi model**.
- Định dạng log JSONL cho mỗi câu hỏi. Log lưu mọi lời gọi model, kế hoạch, SQL, kết quả, và quyết định của các gate.

README có một ví dụ ngắn dùng module B cho một tác vụ khác (phân loại hoặc trích xuất), để cho thấy module này độc lập.

### 5.7 Giao diện

- **CLI:**
  - `ask`
  - `inspect`: in hồ sơ dữ liệu và báo cáo làm sạch
  - `eval`
- **Python API** như §2.
- **Giao diện web nhỏ chạy local:** tải file lên, hỏi, xem đáp án, bằng chứng, độ tin cậy và báo cáo làm sạch. Framework do người xây chọn.

## 6. Eval nhỏ và kiểm tra

- **File mẫu trong `examples/`:** khoảng 3–5 file bẩn tự tạo, gồm tiếng Anh và tiếng Việt và vài loại hình khác nhau. Mỗi file có khoảng 10–20 câu hỏi.
  - Đáp án được **tính bằng code** từ dữ liệu sạch gốc, không lấy từ LLM.
  - Mỗi file có vài câu không trả lời được.
- **"Không trả lời được"** chỉ gồm hai loại:
  - dữ liệu không có thông tin được hỏi (không có cột hoặc giá trị tương ứng);
  - khoảng thời gian hỏi nằm ngoài dữ liệu.
- Câu mà DSL không diễn đạt được nhưng SQL làm được vẫn là **câu trả lời được**, và phải giải bằng đường dự phòng.
- **`tallies eval <thư mục>`** chạy hết các câu và in ra:
  - số câu đúng, sai, từ chối;
  - điểm = (đúng − sai)/n;
  - file log JSONL.

  Lệnh này có sẵn để người dùng tự chạy. Repo không công bố kết quả của nó.
- **Test tự động (pytest):**
  - Phần đọc và làm sạch: mỗi bẫy ở §5.1 có test riêng.
  - Bộ dịch kế hoạch sang SQL: mỗi phép có test, gồm cả test cho trường hợp lỗi.
  - Module B: test bỏ phiếu, cascade, và replay.
  - Decider: test bằng mock HTTP.
  - Toàn bộ đường `ask`: chạy với LLM giả lập.
- **Một lần chạy thật nhỏ:** vài câu trên một file mẫu, với một model nhỏ miễn phí qua Ollama trên laptop của người dùng. Ghi lại lỗi parse hoặc prompt nếu có rồi sửa.

## 7. Phần để người xây quyết định

- Tên cuối cùng, cấu trúc thư mục, công cụ đóng gói, CI.
- Framework giao diện web, cách quay GIF.
- Chi tiết schema JSON của kế hoạch, miễn là giữ đúng tập phép ở §5.3.
- Model mặc định cho Ollama; giá trị mặc định của K, các ngưỡng, và hệ số phiếu.
- Thuật toán gom cụm các giá trị viết khác nhau.

## 8. Rủi ro đã biết

- **Decider có thể yếu với tiếng Việt hoặc với dữ liệu dạng bảng.** Cách giảm: có sẵn `llm_fallback`, và Decider chỉ là phần cài thêm.
- **Không đo nên không biết chất lượng thật.** Cách giảm: README nói thẳng điều này, và hướng người đọc tới `tallies eval`.
- **DSL có thể phình dần theo từng ngành.** Cách giảm: áp quy tắc vàng ở §5.3, kèm test kiểm tra.
- **Model nhỏ trên CPU chạy chậm.** Cách giảm: `ask` mặc định chạy chế độ `fast`.
