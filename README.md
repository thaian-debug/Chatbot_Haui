# HaUI Agent | Chatbot hỏi đáp thông tin Đại học Công nghiệp Hà Nội

**HaUI Agent** là sản phẩm của đề tài nghiên cứu khoa học sinh viên năm học 2025–2026. Chatbot tiếng Việt kết hợp tác tử điều phối (*Router Agent*) và RAG (*Retrieval-Augmented Generation*) để hỗ trợ thí sinh, sinh viên tra cứu thông tin công khai về Trường Đại học Công nghiệp Hà Nội (HaUI).

Mỗi câu trả lời có căn cứ đều đi kèm trích dẫn nguồn chính thức (`haui.edu.vn`) để đối chiếu, hiển thị ngày cập nhật dữ liệu với thông tin điểm chuẩn và học phí, cùng **Kho nguồn** liệt kê toàn bộ tài liệu đã dùng để xây dựng kho tri thức.

## Chạy nhanh

Cần **Python 3.10 trở lên** và một trình duyệt web. Chế độ offline chỉ dùng thư viện chuẩn Python, không cần cài thêm thư viện ngoài và không cần kết nối Internet để trả lời.

1. Clone hoặc tải repository.
2. Mở terminal tại thư mục chứa `main.py` và chạy:

   ```sh
   python main.py --offline
   ```

3. Mở [http://127.0.0.1:8000](http://127.0.0.1:8000).

Nếu hệ thống dùng lệnh `python3`, thay `python` bằng `python3`. Nếu cổng 8000 đang bận, chạy `python main.py --offline --port 8080`. Nhấn **Ctrl+C** để dừng máy chủ.

## Thử một cuộc hội thoại

| Câu hỏi | Điểm cần quan sát |
| --- | --- |
| Điểm chuẩn CNTT HaUI năm 2026 là bao nhiêu? | Tác tử **Curriculum** chọn đúng ngành, đúng năm kèm ngày cập nhật dữ liệu. |
| Còn Kỹ thuật phần mềm? | Gửi ngay sau câu trước; hệ thống giữ chủ đề điểm chuẩn và năm 2026. |
| Học phí đại học chính quy năm học 2026–2027 và cơ sở 3 của HaUI ở đâu? | Hai ý được tách, tra cứu riêng và trả lời kèm nguồn tương ứng. |
| Điểm chuẩn CNTT năm 2099? | Hệ thống báo `no_evidence` do chưa có nguồn cho năm được hỏi. |

Mở trích dẫn dưới câu trả lời để đối chiếu nguồn hoặc chọn **Kho nguồn** để xem danh sách tài liệu. Xem thêm [Kịch bản demo đầy đủ](docs/DEMO.md).

## Kiến trúc

```mermaid
flowchart LR
    A["Câu hỏi"] --> B["Router Agent"]
    B --> C["Curriculum / Regulations"]
    B --> G["General"]
    C --> D["Truy xuất kho tri thức"]
    D --> E{"Đủ bằng chứng?"}
    E -->|Có| F["Tổng hợp và trích dẫn"]
    E -->|Có thể làm rõ| W["Viết lại và truy xuất lại một lần"]
    W --> V{"Đủ bằng chứng sau khi thử lại?"}
    V -->|Có| F
    V -->|Thiếu nguồn| O
    E -->|Thiếu nguồn| O["Hỏi lại hoặc báo thiếu nguồn"]
    F --> H["Phản hồi người dùng"]
    O --> H
    G --> H
```

| Nhánh | Phạm vi |
| --- | --- |
| **Curriculum** | Tuyển sinh (điểm chuẩn, điểm sàn, phương thức, chỉ tiêu) và chương trình đào tạo (mã ngành, tổ hợp, tín chỉ). |
| **Regulations** | Học phí, học bổng, cơ sở – địa chỉ, liên hệ, học vụ, ký túc xá, thư viện và quy đổi/tính GPA. |
| **General** | Hướng dẫn sử dụng, hỏi lại khi độ tin cậy định tuyến thấp hoặc mơ hồ, bảo vệ an toàn và xử lý ngoài phạm vi. |

Luồng xử lý chạy hoàn toàn trên máy chủ cục bộ. Router nhận diện ý định tiếng Việt (hỗ trợ không dấu, viết tắt, câu nhiều ý, câu nối tiếp và điểm tin cậy). Bộ truy xuất hỗ trợ `lexical` (TF-IDF + khớp từ/cụm từ), `embedding` hoặc `hybrid` với lọc cứng theo chủ đề, đối tượng và năm áp dụng. Xem thêm [Thiết kế chi tiết và hợp đồng API](docs/ARCHITECTURE.md).

## Chế độ trả lời: Offline và LLM

| Tiêu chí | Offline (`python main.py --offline`) | LLM (`python main.py` + Gemini / Ollama) |
| --- | --- | --- |
| **Cách trả lời** | Trích nguyên văn nội dung đã biên tập từ bản ghi truy xuất được, gắn trích dẫn `[1]`. | Gửi câu hỏi và đoạn tri thức đã chọn tới LLM để viết lại tự nhiên bằng tiếng Việt; kiểm tra chặt số liệu, trích dẫn và độ hoàn chỉnh rồi fallback về trích xuất nếu không đạt. |
| **Cần mạng / API key** | Không cần mạng, không cần API key, chỉ dùng thư viện chuẩn Python. | Cần mạng + `GEMINI_API_KEY` (Gemini) hoặc máy chủ Ollama cục bộ tại `127.0.0.1:11434`. |
| **Dữ liệu gửi ra ngoài** | Không gửi dữ liệu ra ngoài. | Gemini: gửi câu hỏi, lịch sử gần nhất đã lọc và đoạn tri thức đã chọn đến API Google. Ollama: chỉ xử lý cục bộ. |
| **Độ chính xác** | Cao, bám sát nguyên văn nguồn công bố, không có rủi ro bịa số. | Tương đương về `status`, nguồn trích dẫn và số liệu nhờ bước kiểm tra cứng (số ngoài nguồn sẽ tự fallback về trích xuất), diễn đạt tự nhiên hơn. |
| **Tốc độ** | Rất nhanh (trung vị ~1–3 ms/câu). | Phụ thuộc mô hình và mạng (thường vài trăm ms đến vài giây/câu). |
| **Khi nào nên dùng** | Demo chấm điểm không phụ thuộc mạng, kiểm thử tái lập 100%, môi trường yêu cầu không gửi dữ liệu ra ngoài. | Khi muốn câu trả lời tự nhiên hơn và đã cấu hình `GEMINI_API_KEY` hoặc Ollama cục bộ. |

**Hướng dẫn chọn chế độ khi demo hoặc chấm điểm:**
- **Chấm điểm / demo ổn định không cần mạng**: chạy `python main.py --offline`.
- **Demo có tổng hợp LLM**: cấu hình biến môi trường (hoặc sao chép `.env.example` thành `.env`) rồi chạy `python main.py`. Nếu thiếu `GEMINI_API_KEY` hợp lệ hoặc Ollama không khả dụng, chương trình sẽ in rõ một dòng `[Thông báo]` trong terminal và tự chuyển sang chế độ trích xuất cục bộ (không báo lỗi, không gửi dữ liệu ra ngoài).
- **Minh bạch chế độ thực tế**: Giao diện chat và trường `trace` của `/api/chat` luôn hiển thị rõ từng câu trả lời được tạo bằng `LLM` hay `Fallback trích xuất` / `Trích xuất cục bộ`.
- **Độc lập giữa truy xuất và sinh câu trả lời**: Chế độ truy xuất (`HAUI_RETRIEVAL=lexical|embedding|hybrid`) độc lập hoàn toàn với chế độ trả lời (`--offline` hay LLM). Router, truy xuất, lọc năm/đối tượng và trạng thái `no_evidence` cho kết quả đồng nhất ở cả hai chế độ; LLM chỉ thay thế bước tổng hợp câu trả lời cuối.

### Cấu hình Gemini API

Sao chép [`.env.example`](.env.example) thành `.env` (không commit `.env`) hoặc đặt biến môi trường trong phiên PowerShell:

```powershell
$env:HAUI_LLM_PROVIDER = "gemini"
$env:HAUI_LLM_MODEL = "gemini-2.5-flash"
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password
python main.py
```

Tên mô hình mặc định thống nhất tại một nơi (`DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"` trong `haui_chatbot/generation.py`). Xem thêm [Tài liệu Gemini API](https://ai.google.dev/gemini-api/docs/openai).

### Cấu hình Ollama cục bộ

Khởi động Ollama tại `127.0.0.1:11434` và dùng tên mô hình đã tải trong `ollama list`:

```powershell
$env:HAUI_LLM_PROVIDER = "ollama"
$env:HAUI_LLM_MODEL = "<tên-mô-hình-đã-tải>"
python main.py
```

Xem thêm [Tài liệu Ollama](https://docs.ollama.com/api/openai-compatibility).

## Bảo mật và vận hành

- **Quản lý bí mật**: Tệp `.env`, `data/raw/`, `data/feedback.jsonl`, `__pycache__/` và `*.zip` đều được loại trừ trong [`.gitignore`](.gitignore) và [`tools/make_submission.py`](tools/make_submission.py). Hàm `_load_dotenv` không ghi log giá trị biến môi trường.
- **Chống prompt injection & XSS**: Nội dung trong `knowledge.json` và lịch sử hội thoại từ client luôn được coi là dữ liệu tham khảo (có bộ lọc lịch sử giả mạo và kiểm tra đầu ra chống rò rỉ `SYSTEM_PROMPT`). Giao diện web dựng DOM bằng `textContent` / `createTextNode`, không dùng `innerHTML`.
- **Giới hạn tần suất & phản hồi người dùng**: Endpoint `POST /api/chat` có giới hạn tần suất theo IP trong bộ nhớ (`429 Too Many Requests` kèm `Retry-After`). Nút 👍/👎 trên từng câu trả lời gửi về `POST /api/feedback` và lưu cục bộ tại `data/feedback.jsonl`.
- **API chính**: `GET /api/health`, `GET /api/meta`, `GET /api/sources`, `POST /api/chat`, `POST /api/feedback`.

## Cấu trúc repository

| Đường dẫn | Nội dung |
| --- | --- |
| [`main.py`](main.py) | Máy chủ HTTP cục bộ, nạp `.env`, giới hạn tần suất và các endpoint API. |
| [`haui_chatbot/`](haui_chatbot/) | Router Agent, ngữ cảnh hội thoại, truy xuất (`lexical`/`embedding`/`hybrid`), tổng hợp LLM & kiểm tra đầu ra, tính GPA. |
| [`static/`](static/) | Giao diện web (HTML, CSS, JavaScript), trích dẫn, kho nguồn và nút phản hồi 👍/👎. |
| [`data/knowledge.json`](data/knowledge.json) | Kho tri thức gồm 256 mục từ 144 nguồn `haui.edu.vn` có `year`, `updated_at` và URL đối chiếu. |
| [`data/eval/`](data/eval/) | Bộ kiểm định độc lập [`heldout.json`](data/eval/heldout.json) (65 câu hỏi tự nhiên), [`dev.json`](data/eval/dev.json) (22 ca hồi quy) và tệp mẫu [`heldout_template.json`](data/eval/heldout_template.json). |
| [`evaluate.py`](evaluate.py), [`evaluate_heldout.py`](evaluate_heldout.py), [`tests/`](tests/) | Bộ 101 ca kiểm định đi kèm, bộ chấm held-out hỗ trợ `--mode offline\|llm\|both` và 42 bài kiểm thử tự động. |
| [`tools/`](tools/) | Script kiểm tra chất lượng dữ liệu (`validate_knowledge.py`), đóng gói nộp bài (`make_submission.py`), smoke test LLM (`smoke_test_llm.py`) và tạo chỉ mục embedding. |
| [`docs/`](docs/) & [`CHANGELOG.md`](CHANGELOG.md) | Thiết kế kiến trúc, kịch bản demo và nhật ký thay đổi chi tiết. |

## Kiểm thử và kết quả

```sh
python -m unittest discover -s tests -v
python tools/validate_knowledge.py
python evaluate.py
python evaluate_heldout.py
```

| Hạng mục | Kết quả |
| --- | --- |
| Kiểm thử tự động (`tests/`) | **42/42 đạt**, gồm bảo mật/đóng gói (`.env`, `.zip`), chống prompt injection (≥5 mẫu tấn công), rate limit `/api/chat`, phản hồi JSONL `/api/feedback`, kiểm tra chất lượng `knowledge.json`, kiểm tra thuộc tính thiếu, công cụ tính GPA, phản hồi LLM lỗi mô phỏng, parity test offline vs LLM và truy xuất `lexical`/`embedding`/`hybrid`. |
| Kiểm tra dữ liệu (`tools/validate_knowledge.py`) | **256/256 bản ghi hợp lệ** (không trùng `id`/nội dung, URL chuẩn `https://*.haui.edu.vn`, đủ `year` & `updated_at`). |
| Bộ kiểm định `evaluate.py` (**chỉ chế độ offline**) | **101/101 đạt (100.0%)**, trung vị ~1.5–3.2 ms, p95 ~4–13 ms. **Lưu ý:** điểm 101/101 ban đầu này chỉ áp dụng cho chế độ trích xuất offline. |
| Bộ held-out `data/eval/heldout.json` (chế độ offline) | **65/65 đạt (100.0%)** trên 5 nhóm (Tuyển sinh, Học phí, Cơ sở, Học vụ, Ngoài phạm vi; 18/65 ca đánh dấu `needs_external_review`), trung vị ~1.8 ms, p95 ~6.8 ms. |
| Đánh giá chế độ LLM (`--mode llm` / `--mode both`) | Hỗ trợ chạy trực tiếp khi có `GEMINI_API_KEY` hoặc Ollama; nếu thiếu cấu hình sẽ in hướng dẫn và thoát an toàn không gọi mạng. Kết quả đo LLM thực tế cần chạy trên máy có kết nối API hoặc Ollama cục bộ để thu tỷ lệ fallback và độ trễ thực. |

### Chạy đánh giá đa chế độ (offline / LLM / truy xuất)

```sh
python evaluate.py --mode both                  # So sánh offline và LLM trên 101 ca
python evaluate_heldout.py --mode both          # So sánh offline và LLM theo 5 nhóm trên 65 ca held-out
python evaluate_heldout.py --retrieval all      # So sánh lexical / embedding / hybrid (cần embeddings.json + API key)
```

Khi chạy `--mode llm` hoặc `--mode both`, công cụ ghi lại cho từng câu: trạng thái (`status`), kết quả kiểm tra đầu ra (`validation_passed`), tỷ lệ fallback về trích xuất, số ngoài nguồn (nếu có), thời gian trung vị/p95 theo nhóm và danh sách ca sai kèm phân loại nguyên nhân, xuất chi tiết ra `data/eval/heldout_results.csv`.

Để kiểm tra nhanh 15 câu hỏi đa dạng với Gemini API:

```powershell
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password
$env:HAUI_LLM_MODEL = "gemini-2.5-flash"
python tools/smoke_test_llm.py
```

## Dữ liệu và phạm vi sử dụng

Bản kho tri thức cập nhật ngày **15/12/2026** gồm **256 mục từ 144 nguồn chính thức của HaUI** (Tuyển sinh: 100, Chương trình đào tạo: 94, Học vụ và sinh viên: 36, Cơ sở và địa chỉ: 12, Học phí: 8, Liên hệ: 6), bao phủ 72 ngành đại học chính quy năm 2026, 15 chương trình tiếng Anh, sau đại học (14 ngành thạc sĩ, 12 ngành tiến sĩ), điểm chuẩn các phương thức, học phí, ký túc xá 3 cơ sở, quy chế học vụ, hoạt động sinh viên và liên hệ. Mỗi mục lưu trường `updated_at` và năm áp dụng `year` cho các thông tin thay đổi theo kỳ.

Ứng dụng phục vụ nghiên cứu cục bộ và tra cứu thông tin công khai. Khi HaUI có thông báo mới, nhóm cần cập nhật kho tri thức, chạy `tools/validate_knowledge.py` và chạy lại toàn bộ kiểm thử. Thông tin học tập cá nhân theo tài khoản cần tra cứu trực tiếp trên cổng MyHaUI. Xem [Quy trình cập nhật kho tri thức](docs/ARCHITECTURE.md#quy-trình-cập-nhật-kho).
