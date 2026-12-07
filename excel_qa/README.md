# Hỏi đáp trên bảng tính Excel — Bảng C, Vòng Khu vực

Trả lời câu hỏi ngôn ngữ tự nhiên trên các tệp `.xlsx` và xuất `submission.csv` (`id,answer`).

## Chạy bằng Docker (cách hệ thống chấm chạy)

```bash
docker build --platform linux/amd64 -t ai26c0057 .
docker run --rm -v <thư_mục_input>:/input:ro -v <thư_mục_output>:/output ai26c0057 \
  --xlsx-dir /input/xlsx_files --queries /input/queries.json --output /output/submission.csv \
  --openrouter-key <key> --openrouter-model qwen/qwen3.7-flash --openrouter-base-url https://openrouter.ai/api/v1
```

`ENTRYPOINT` là `python main.py`. Chương trình chỉ ghi vào đường dẫn `--output`, log ra stderr, và thoát mã 0 sau khi
đã ghi xong `submission.csv`: đủ mọi id, xếp theo id tăng dần, câu không trả lời được để rỗng. Image không chứa khoá
API: khoá được truyền qua `--openrouter-key`.

## Cài đặt không dùng Docker

Yêu cầu Python ≥ 3.11.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate    Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Cấu hình

Các tham số `--openrouter-key`, `--openrouter-model`, `--openrouter-base-url` được ưu tiên hơn mọi cấu hình khác.
Khi chạy dev có thể sao chép `.env.example` thành `.env` rồi điền `LLM_API_KEY`. Mặc định (không cần chỉnh gì thêm) là
cấu hình chấm thi: OpenRouter + `qwen/qwen3.7-flash`. Có thể đặt trực tiếp biến môi trường thay cho `.env`:

```bash
export LLM_API_KEY=sk-or-...
```

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `LLM_API_KEY` | (bắt buộc) | khoá API |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` | endpoint OpenAI-compatible |
| `LLM_MODEL` | `qwen/qwen3.7-flash` | model ID |
| `N_VOTES` | `3` | số lần sinh code mỗi câu (bỏ phiếu) |
| `RPM_LIMIT` | `0` | giới hạn request/phút (0 = không giới hạn) |
| `REASONING` | `off` | `off` / `low` |
| `QUESTION_TIMEOUT_S` | `90` | thời gian tối đa mỗi câu |
| `TOTAL_BUDGET_S_PER_Q` | `90` | đồng hồ tổng = giá trị × số câu |
| `PRICE_IN_PER_M` / `PRICE_OUT_PER_M` | `0.03` / `0.13` | giá USD / 1M token, dùng cho chặn chi phí |

Dùng Gemini (Google AI Studio) để thử nghiệm: xem khối "Dev with Gemini" trong `.env.example`.

## Chạy

```bash
python main.py --xlsx-dir <thư_mục_xlsx> --queries <queries.json> --output submission.csv
# lối tắt khi dev: thư mục chứa xlsx_files/ và queries.json, kèm log JSON từng câu
python main.py --input <thư_mục_dữ_liệu> --output submission.csv --log-dir logs
```

Mỗi id trong `queries.json` có đúng một dòng trong `submission.csv`. Log từng câu (`<log-dir>/<id>.json`) chỉ ghi khi
có `--log-dir`.

Chấm thử trên dữ liệu có đáp án: `python eval.py --pred submission.csv --gold <đáp_án.csv>`.
Chạy test: `pip install -r requirements-dev.txt && python -m pytest`.

## Kiến trúc

1. `excel_loader.py` — đọc từng sheet thành lưới ô (index = số dòng Excel, cột = chữ cái), điền ô gộp, resolve công thức tham chiếu.
2. `renderer.py` — chuyển lưới thành bảng văn bản có toạ độ cho prompt.
3. `solvers.py` — N lần LLM sinh code pandas (chạy trong `sandbox.py`, tự sửa lỗi tối đa 2 lần) + 1 lần trả lời trực tiếp.
4. `formatter.py` — chuẩn hoá đáp án theo chỉ dẫn định dạng trong câu hỏi (số nguyên, số chữ số thập phân, Yes/No, nhiều giá trị).
5. `voter.py` — bỏ phiếu theo ngữ nghĩa; hoà thì LLM trọng tài chọn.
6. `pipeline.py` / `main.py` — chạy song song mọi câu, giới hạn thời gian và chi phí, luôn ghi `submission.csv`.
