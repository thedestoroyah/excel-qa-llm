# Excel QA: hỏi đáp trên bảng tính bằng LLM

Bài làm Vòng Khu vực, Bảng C (cuộc thi National Young Creativity Competition AI 2026, Southern Region). Đầu vào là một thư mục file `.xlsx` và một file `queries.json` chứa câu hỏi bằng ngôn ngữ tự nhiên. Đầu ra là `submission.csv` (`id,answer`), mỗi câu hỏi một dòng.

Câu hỏi có thể bằng tiếng Anh, Việt, Pháp, Hàn, Trung. Câu hỏi thường kèm yêu cầu định dạng như "đúng hai chữ số thập phân", "chỉ trả lời Yes/No".

## Cách giải

LLM không tự tính nhẩm. Nó viết code pandas, code chạy trong sandbox, nên con số cuối là kết quả tính thật.

1. **Đọc file** (`excel_loader.py`): đưa mỗi sheet về lưới ô giữ nguyên số dòng Excel và chữ cột, điền ô gộp, tính các công thức tham chiếu. Phần hiểu layout (header nhiều tầng, nhiều bảng trong một sheet) để LLM làm, không viết parser luật.
2. **Render** (`renderer.py`): in lưới thành văn bản có toạ độ (`E=2005-01-03`), bỏ ô rỗng, để code sinh ra dùng đúng `.loc[3, "E"]`.
3. **Giải** (`solvers.py`, `sandbox.py`): sinh code N lần (mặc định 3), tự sửa lỗi tối đa 2 lần, cộng thêm 1 lần trả lời trực tiếp.
4. **Chuẩn hoá** (`formatter.py`): đưa đáp án về đúng định dạng câu hỏi yêu cầu (số nguyên, số chữ số thập phân, Yes/No, nhiều giá trị, bỏ đơn vị).
5. **Bỏ phiếu** (`voter.py`): gộp các ứng viên theo nghĩa. Nếu hoà thì một LLM trọng tài chọn.
6. **Điều phối** (`pipeline.py`, `main.py`): chạy song song mọi câu, có giới hạn thời gian và chi phí, luôn ghi đủ mọi id vào `submission.csv`.

Mặc định dùng `qwen/qwen3.7-flash` qua OpenRouter, nhưng endpoint nào tương thích OpenAI cũng chạy được.

## Kết quả đo trong Docker

| Bộ dữ liệu                              | Đúng | Thời gian   | Chi phí                |
| ------------------------------------------ | ------ | ------------ | ----------------------- |
| Public data 2 (30 câu, có vi/fr/ko/zh)   | 30/30  | khoảng 80 s | khoảng 0.001 USD/câu  |
| Public data 1 (20 câu)                    | 19/20  | khoảng 50 s | khoảng 0.0014 USD/câu |
| Bộ độ bền tự tạo (4 file layout lạ) | 4/4    |              |                         |

RAM đỉnh khoảng 355 MB.

## Chạy thử

Cần Python ≥ 3.11 và một khoá API.

```bash
cd excel_qa
pip install -r requirements.txt
cp .env.example .env        # điền LLM_API_KEY
python main.py --xlsx-dir <thư_mục_xlsx> --queries <queries.json> --output submission.csv
```

Chạy bằng Docker giống máy chấm, cấu hình và chạy test: xem [excel_qa/README.md](excel_qa/README.md).

## Dữ liệu

`Public data 1` và `Public data 2` là dữ liệu công khai do ban tổ chức phát hành (file `.xlsx`, `queries.json`, `sample_submission.csv`; Public data 2 có thêm `answers.json`). Hai thư mục nằm ở gốc repo, ngang hàng `excel_qa/`. Chạy thử:

```bash
cd excel_qa
python main.py --input "../Public data 2" --output submission.csv
```

Đáp án của Public data 2 nằm trong `answers.json`. `eval.py` chỉ đọc CSV (`id,answer`), nên cần đổi định dạng trước khi chấm.

Đề thi và hướng dẫn nộp bài (PDF) không nằm trong repo.

## Cấu trúc

```
excel_qa/   mã nguồn, prompt, test, Dockerfile
docs/       thiết kế và kế hoạch triển khai
```
