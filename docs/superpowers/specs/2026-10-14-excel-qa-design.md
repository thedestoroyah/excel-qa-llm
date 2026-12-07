# Thiết kế: Hỏi đáp trên bảng tính Excel (Vòng Khu vực – Bảng C)

- Ngày: 2026-10-14
- Hạn nộp: 12h00 17/10/2026 · Dữ liệu đợt 2: 09h00 16/10 · Vấn đáp: 18/10

## 1. Mục tiêu và ràng buộc

**Mục tiêu:** trả lời đúng nhiều câu nhất (exact match) trên tập kiểm thử ẩn; tie-break bằng thời gian trung bình/câu, rồi token trung bình/câu.

**Ràng buộc từ đề:**

| Hạng mục | Giới hạn |
|---|---|
| LLM khi chấm | `qwen/qwen3.7-flash` qua OpenRouter, API key cấu hình ngoài mã nguồn |
| Chi phí LLM | ≤ 0.10 USD/câu (kể cả retry) |
| Thời gian | ≤ 40 phút / 20 câu, máy 6 vCPU, 12 GB RAM |
| Bộ nhớ | RAM ≤ 4 GB, đĩa ≤ 1 GB khi chạy; zip ≤ 100 MB (Giải đáp thắc mắc, câu 3) |
| I/O | Tham số do hệ thống chấm truyền: `--xlsx-dir --queries --output --openrouter-key --openrouter-model --openrouter-base-url`; output `submission.csv` UTF-8 (`id,answer`), mỗi id đúng một dòng, **xếp theo id tăng dần** (id là số tự nhiên), không trả lời được thì để rỗng; không sửa `/input`; log chỉ ra stdout/stderr; thoát mã 0 sau khi ghi xong |
| Nộp | `AI26C0057.zip`, `Dockerfile` ở gốc zip, `ENTRYPOINT ["python", "main.py"]`, Linux amd64, không GPU, image chứa sẵn thư viện, không chứa key; kèm `README.md` |
| Chấm | BTC chuẩn hoá trước khi so (chữ thường, bỏ khoảng trắng thừa, gạch ngang, ngoặc, nháy, dấu thập phân); token = input + reasoning |
| Giá Qwen3.7 Flash | 0.03 USD / 1M token vào, 0.13 USD / 1M token ra |

**Ràng buộc của nhóm:** 3 người, Python khá vững; phải giải thích và sửa được mã khi vấn đáp → mỗi module một trách nhiệm, dễ trình bày.

**Giả định:** tập ẩn tương tự đợt 1 (bảng BLS có tiêu đề phân cấp, ô gộp, nhóm dòng; bảng danh sách kiểu `p4_t01`), nhưng phải chịu được: nhiều sheet, nhiều bảng/sheet, sheet lớn, câu hỏi tiếng Việt.

**Quan sát từ dữ liệu đợt 1** (`Public data 1/`, 10 file, 20 câu):
- `sample_submission.csv` chứa đáp án đúng → dùng làm dev set.
- Bảng nhỏ (≤ ~134 dòng × 13 cột) → đưa nguyên lưới vào prompt là khả thi.
- Có công thức trong ô (`p4_t02!H9 = "=H1"`), cột "Indent Level" (`p4_t03`), 2 bảng trong 1 sheet (`p4_t02`).
- Quy ước ngầm: "average across all education levels" tính cả cột tổng (q007 = 3.14; BTC xác nhận trong Giải đáp thắc mắc câu 1: "across all" không nói rõ cấp nhóm thì lấy mọi cột trong phạm vi dòng); "youngest on admission date" = tuổi tại ngày nhập học (q001).
- Định dạng khắt khe: `40.60, 37.60`, không dấu phẩy hàng nghìn, đáp án nhiều giá trị.

## 2. Hướng tiếp cận

Program-of-Thought + ensemble + formatter luật:
1. Đưa **lưới ô thô có toạ độ** (không đoán header bằng luật) vào prompt.
2. LLM sinh code pandas → chạy sandbox → tự sửa lỗi; song song một solver trả lời trực tiếp.
3. Bỏ phiếu theo ngữ nghĩa, trọng tài LLM khi hoà.
4. Formatter luật làm lưới an toàn cho exact match.

Đã loại: (A) LLM trả lời thẳng — yếu ở tính toán/sắp xếp; (B) PoT đơn lẻ — không có cơ chế tự kiểm.

## 3. Kiến trúc

```
main.py           CLI: --input <dir> --output <csv> [--ids id1,id2]
config.py         đọc env/.env
excel_loader.py   xlsx → Workbook{sheet_name: Grid}, cache theo file
renderer.py       Grid → text cho prompt
llm.py            client OpenAI-compatible, rate limiter, retry, đếm token, cache đĩa
sandbox.py        chạy code LLM trong subprocess
solvers.py        solve_code(), solve_direct(), judge()
formatter.py      tách format spec từ câu hỏi, chuẩn hoá đáp án
voter.py          khoá ngữ nghĩa, bỏ phiếu, fallback
eval.py           (dev) so submission với đáp án, báo cáo
prompts/          template prompt dạng file text
tests/            pytest
```

### 3.1 Cấu hình (`.env`, có `.env.example`)

| Biến | Ý nghĩa | Dev (Gemini) | Nộp (Qwen) |
|---|---|---|---|
| `LLM_BASE_URL` | endpoint OpenAI-compatible | `https://generativelanguage.googleapis.com/v1beta/openai/` | `https://openrouter.ai/api/v1` |
| `LLM_API_KEY` | khoá API | key AI Studio | key OpenRouter |
| `LLM_MODEL` | model ID | `gemini-3.1-flash-lite` (xác minh ID khi chạy) | `qwen/qwen3.7-flash` |
| `RPM_LIMIT` | request/phút, 0 = không giới hạn | 15 | 0 |
| `N_VOTES` | số lần solve_code/câu | 1 | 3 |
| `REASONING` | `off` / `low` | đo trên dev set rồi chọn | đo trên dev set rồi chọn |
| `LLM_CACHE` | cache phản hồi xuống đĩa | `1` | `0` |
| `QUESTION_TIMEOUT_S` | timeout mỗi câu | 90 | 90 |
| `TOTAL_BUDGET_S_PER_Q` | đồng hồ tổng = giá trị này × số câu (đề cho 120 s/câu; chừa 25% an toàn) | 90 | 90 |
| `PRICE_IN_PER_M`, `PRICE_OUT_PER_M` | đơn giá USD/1M token để chặn chi phí | 0 | theo bảng giá OpenRouter |

Mặc định trong code là cấu hình "Nộp" (trừ key), để máy BTC chỉ cần đặt `LLM_API_KEY`.

### 3.2 `excel_loader`
- `openpyxl.load_workbook(path, data_only=True)`; nếu ô công thức không có giá trị cache → load lần hai `data_only=False`, resolve tham chiếu ô đơn (`=H1`, `=Sheet!H1`); công thức khác giữ chuỗi.
- Mỗi sheet → `Grid`: `pandas.DataFrame`, index = số dòng Excel (1-based), cột = chữ cái (`A`, `B`, …).
- Ô gộp: điền giá trị ô gốc vào mọi ô thuộc vùng gộp.
- Chuẩn hoá: datetime → giữ kiểu `datetime` trong DataFrame, render ISO `YYYY-MM-DD`; chuỗi strip, rỗng → NaN.
- Cache theo đường dẫn file (một file nhiều câu hỏi chỉ load một lần).

### 3.3 `renderer`
- Mỗi sheet: dòng tiêu đề `### Sheet: <tên> (rows a–b, cols A–X)`, sau đó bảng `row | A | B | …`, bỏ dòng hoàn toàn rỗng; xuống dòng trong ô thay bằng khoảng trắng.
- Sheet > 150 dòng có dữ liệu: hiện 40 dòng đầu + 5 dòng cuối + ghi chú `… N rows omitted; full data available in code`.
- Render tất cả sheet của workbook.

### 3.4 `llm`
- Thư viện `openai` (AsyncOpenAI) với `base_url` cấu hình → một client cho cả Gemini và OpenRouter.
- Rate limiter token-bucket theo `RPM_LIMIT`.
- Retry 429/5xx/timeout: exponential backoff + jitter, tối đa 3 lần; 401/403 → dừng sớm với thông báo rõ.
- Ghi nhận `usage` (prompt/completion tokens) từng lời gọi; cộng dồn theo câu.
- Cache đĩa: key = sha256(model + messages + temperature + sample_index), lưu `cache/<key>.json`.
- `REASONING`: ánh xạ sang tham số riêng từng provider nếu cần (xác minh khi chạy thử).

### 3.5 `solvers`

Luồng một câu hỏi:
```
query → loader (cache) → renderer
      ├─ solve_code × N_VOTES (sample 0: temperature 0; còn lại 0.7)
      └─ solve_direct × 1
      → formatter → voter → answer
```
Mọi câu hỏi và mọi solver chạy song song bằng `asyncio`, giới hạn bởi rate limiter.

**solve_code:**
- Prompt: lưới đã render + câu hỏi + mô tả môi trường: biến `sheets: dict[str, pd.DataFrame]` (index = số dòng Excel, cột = chữ cái, giá trị giữ kiểu gốc).
- Yêu cầu: trong comment xác định dòng tiêu đề / nhóm dòng / ô cần dùng → tính → gán `answer` (chuỗi đã định dạng theo chỉ dẫn trong câu hỏi; list nếu nhiều giá trị). Chỉ trả về một khối ```python.
- Mục **conventions** trong prompt (cập nhật từ lỗi trên eval), ví dụ: nhãn chép nguyên văn từ bảng, bỏ chú thích `(1)`/`3/`; tuổi "on date X" tính tại ngày X.
- Sửa lỗi: exception / timeout / `answer` là None, NaN, rỗng → gửi lại traceback, tối đa 2 lần; sau đó loại ứng viên.

**solve_direct:** cùng lưới, cho phép suy luận ngắn, kết thúc bằng dòng `ANSWER: …`.

**judge:** gọi khi voter hoà: câu hỏi + lưới + các ứng viên kèm code sinh ra → trả về chỉ số ứng viên được chọn.

Prompt viết tiếng Anh, ghi rõ câu hỏi có thể bằng tiếng Việt và nhãn trả lời phải chép đúng như trong bảng.

### 3.6 `sandbox`
- Mỗi lần chạy: subprocess `python -I` đọc code + dữ liệu (pickle các DataFrame vào file tạm), timeout 10 s, `resource.setrlimit(RLIMIT_AS)` ~300 MB (chỉ Linux; nền tảng khác bỏ qua, timeout vẫn áp dụng).
- Tối đa 4 sandbox đồng thời (semaphore) để tổng bộ nhớ < 1 GB.
- Trả về `answer` (repr JSON-hoá) hoặc lỗi (traceback rút gọn).

### 3.7 `formatter`

Nguyên tắc: **LLM định dạng trước, luật chỉ là lưới an toàn** — chỉ can thiệp khi nhận ra mẫu chắc chắn; mẫu lạ giữ nguyên chuỗi LLM.

1. **Tách format spec** từ câu hỏi bằng regex:

| Mẫu | Xử lý |
|---|---|
| `Yes or No` | yes/true/có/đúng → `Yes`; no/false/không/sai → `No` |
| `integer`, `without commas`, `without units` | bỏ `,`, `$`, `%`, chữ đơn vị; số thực gần nguyên → int |
| `N decimal place(s)` | `Decimal` ROUND_HALF_UP, giữ đủ N chữ số |
| `separated by a comma and one space` / nhiều giá trị | nối `", "`, định dạng từng phần tử |
| nhãn (name, category, industry…) | giữ nguyên văn sau bước làm sạch |

2. **Làm sạch chuỗi:** bỏ tiền tố `ANSWER:`, chú thích cuối `(1)`, `(2)(3)`, `3/`; nối từ ngắt dòng `Con-\nstruction` → `Construction`; gộp khoảng trắng; bỏ dấu câu thừa cuối.
3. **Mặc định khi không có spec:** số nguyên in nguyên (`83`, không `83.0`); số thực in dạng gọn; ngày `YYYY-MM-DD`.
4. **Kiểm tra hợp lệ:** câu hỏi có "only" mà đáp án dài bất thường → lấy giá trị sau `ANSWER:` hoặc dòng cuối; spec yêu cầu số mà không parse được số → đánh dấu `invalid` (voter bỏ qua).
5. Ghi CSV bằng module `csv` (tự quote khi có dấu phẩy).

### 3.8 `voter`
1. Khoá ngữ nghĩa cho mỗi ứng viên: số → `Decimal` chuẩn hoá (`3.1` ≡ `3.10` ≡ `3.10 %`); list → tuple khoá từng phần tử; chuỗi → làm sạch + casefold.
2. Đa số thắng (bỏ ứng viên `invalid`); định dạng đáp án thắng **một lần** bằng formatter.
3. Hoà → `judge`; judge lỗi → ứng viên solve_code sample 0.
4. Mọi solve_code thất bại → solve_direct; không còn gì → `""`.
5. Log `logs/<id>.json`: ứng viên, khoá, phiếu, code, token, thời gian.

## 4. Xử lý lỗi

- **Luôn ghi `submission.csv` hợp lệ**: ghi trong `try/finally`; mỗi id trong `queries.json` đúng một dòng.
- Đồng hồ tổng `TOTAL_BUDGET_S_PER_Q × số câu`: hết giờ → huỷ tác vụ, dùng ứng viên tốt nhất hiện có hoặc `""`.
- Timeout mỗi câu `QUESTION_TIMEOUT_S`.
- Chặn chi phí: nếu chi phí cộng dồn của câu > 0.05 USD → không gọi thêm, bỏ phiếu với ứng viên hiện có.
- Thiếu/hỏng file Excel, `queries.json` có id lỗi → câu đó `""` + log, không dừng cả lượt chạy.
- `queries.json` không đọc được / thiếu `LLM_API_KEY` → thoát với mã lỗi và thông báo rõ (không thể tạo kết quả có nghĩa).

## 5. Kiểm thử

- **Unit (pytest, TDD):** loader (ô gộp, công thức `=H1`, ngày, nhiều sheet); renderer (cắt sheet lớn); formatter (bảng mẫu + ≥ 15 mẫu định dạng dự đoán: phần trăm, 1/3 chữ số thập phân, "in thousands", tháng/năm, thứ tự tăng/giảm…); voter (khoá ngữ nghĩa, hoà, fallback); sandbox (timeout, exception, answer rỗng).
- **Integration:** `FakeLLM` trả lời cố định → chạy end-to-end, kiểm tra CSV đủ id, 2 cột, quote đúng; không tốn request.
- **Eval:** `python eval.py --pred submission.csv --gold <answers.csv>` → accuracy, thời gian & token trung bình/câu, danh sách câu sai + đường dẫn log. Mục tiêu ≥ 18/20 trên đợt 1; chạy lại trên đợt 2.
- **Bộ độ bền:** vài xlsx tự tạo (nhiều sheet, nhiều bảng/sheet, câu tiếng Việt, bảng ~1000 dòng) để chứng minh không overfit.
- Quy trình sửa lỗi: câu sai do định dạng → thêm unit test trước, rồi thêm luật; câu sai do hiểu bảng → cập nhật conventions trong prompt.

## 6. Đóng gói

- `requirements.txt` ghim đúng phiên bản đã test (`openai`, `openpyxl`, `pandas`, `numpy`); `requirements-dev.txt`: `pytest`.
- `Dockerfile` (`python:3.12-slim`, linux/amd64) + `.dockerignore` (loại `.env`, cache, log, dữ liệu).
- `.env.example` (không key), `README.md` (cài đặt, cấu hình 2 provider, lệnh chạy, kiến trúc tóm tắt).
- Script `make_zip` loại `.env`, `cache/`, `logs/`, `__pycache__`, dữ liệu.
- Kiểm tra cuối: giải nén zip vào thư mục mới → `docker build` → `docker run` với `/input` gắn read-only, `--memory 4g --cpus 6` và đúng 6 tham số của hệ thống chấm.
- Dev vẫn chạy được `python main.py --input <dir>` (lối tắt cho `--xlsx-dir`/`--queries`); log JSON từng câu chỉ ghi khi truyền `--log-dir`.
- Python ≥ 3.11 (pandas 3).

## 7. Lịch

| Thời gian | Việc |
|---|---|
| 14–15/10 | loader, renderer, llm, sandbox, solve_code, eval; chạy dev set với Gemini |
| 15–16/10 | formatter, voter, solve_direct, judge; xử lý lỗi; bộ độ bền |
| 16/10 (sau 09h) | chạy đợt 2, tinh chỉnh conventions/formatter; mua key, đo trên Qwen3.7 Flash |
| sáng 17/10 | đóng gói, kiểm tra venv sạch, nộp trước 12h00 |

## 8. Rủi ro đã biết

- Chưa có key Qwen3.7 Flash: prompt tinh chỉnh trên Gemini có thể cần chỉnh lại; cần đo lại accuracy/token trên Qwen trước khi nộp.
- Tham số reasoning có thể khác nhau giữa hai provider.
- Rate limit Gemini (15 RPM, 500 RPD) dùng chung key cho cả nhóm → giới hạn số lượt eval/ngày; giảm bằng `N_VOTES=1`, cache, `--ids`.
- Mẫu định dạng lạ trong tập ẩn: rơi về mức "tốt bằng LLM", không tệ hơn.
