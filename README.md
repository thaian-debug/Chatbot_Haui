# HaUI Agent | Chatbot hỏi đáp thông tin Đại học Công nghiệp Hà Nội

**HaUI Agent** là sản phẩm của đề tài nghiên cứu khoa học sinh viên năm học 2025–2026. Chatbot tiếng Việt kết hợp tác tử điều phối và RAG (*Retrieval-Augmented Generation*) để hỗ trợ thí sinh, sinh viên tra cứu thông tin công khai về HaUI.

Mỗi câu trả lời có căn cứ đi kèm trích dẫn để người dùng đối chiếu. Giao diện tập trung vào hội thoại và **Kho nguồn**, nơi liệt kê các tài liệu chính thức đã dùng để xây dựng kho tri thức.

## Chạy nhanh

Cần **Python 3.10 trở lên** và một trình duyệt web. Chế độ offline dùng thư viện chuẩn Python và giao diện đi kèm.

1. Clone hoặc tải repository từ GitHub.
2. Mở terminal tại thư mục chứa `main.py` và chạy lệnh sau.

   ```sh
   python main.py --offline
   ```

3. Mở [http://127.0.0.1:8000](http://127.0.0.1:8000).

Nếu hệ thống dùng lệnh `python3`, dùng lệnh đó thay cho `python`. Nếu cổng 8000 đang bận, chạy `python main.py --offline --port 8080` và mở địa chỉ được in trong terminal. Nhấn **Ctrl+C** để dừng máy chủ. Cần Internet khi mở liên kết đến trang nguồn HaUI.

## Thử một cuộc hội thoại

| Câu hỏi | Điểm cần quan sát |
| --- | --- |
| Điểm chuẩn CNTT HaUI năm 2026 là bao nhiêu? | Tác tử Curriculum chọn nguồn đúng ngành và năm. |
| Còn Kỹ thuật phần mềm? | Gửi ngay sau câu trước. Hệ thống giữ chủ đề điểm chuẩn và năm 2026. |
| Học phí đại học chính quy năm học 2026–2027 và cơ sở 3 của HaUI ở đâu? | Hai phần được tra cứu riêng và trả lời kèm nguồn tương ứng. |
| Điểm chuẩn CNTT năm 2099? | Hệ thống báo thiếu nguồn cho năm được hỏi. |

Mở trích dẫn dưới câu trả lời để đối chiếu thông tin hoặc chọn **Kho nguồn** để xem danh sách tài liệu. [Kịch bản demo đầy đủ](docs/DEMO.md)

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
| **Curriculum** | Tuyển sinh và chương trình đào tạo. |
| **Regulations** | Học phí, cơ sở, liên hệ, học vụ và đời sống sinh viên. |
| **General** | Hướng dẫn sử dụng, làm rõ câu hỏi và xử lý truy vấn ngoài phạm vi. |

Luồng này chạy trên máy chủ. Router nhận diện ý định bằng các mẫu tiếng Việt. Bộ truy xuất xếp hạng theo độ khớp của từ, cụm từ và độ tương đồng cosine trên vector TF-IDF ký tự. Tác tử kiểm tra chủ đề, đối tượng và năm áp dụng trước khi tổng hợp. [Thiết kế chi tiết và hợp đồng API](docs/ARCHITECTURE.md)

## Chế độ trả lời

| Chế độ | Cách xử lý |
| --- | --- |
| **Offline** | Trả lời bằng nội dung đã biên tập trong các bản ghi truy xuất được. Phù hợp khi cần demo trên máy có sẵn Python. |
| **LLM** | Gửi câu hỏi và đoạn tri thức đã chọn đến mô hình để tổng hợp câu trả lời tiếng Việt. Nếu dịch vụ gặp lỗi hoặc đầu ra không qua kiểm tra, chatbot dùng nội dung trích xuất. |

### Gemini API

Trong PowerShell, đặt biến môi trường cho phiên terminal. Lệnh nhập khóa sẽ che giá trị khi gõ.

```powershell
$env:HAUI_LLM_PROVIDER = "gemini"
$env:HAUI_LLM_MODEL = "gemini-2.5-flash"
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password
python main.py
```

Đổi `HAUI_LLM_MODEL` nếu tài khoản dùng mô hình tương thích khác. Khi bật Gemini, câu hỏi, truy vấn đã chuẩn hóa và các đoạn tri thức đã chọn được gửi đến dịch vụ. Lưu khóa trong biến môi trường và giữ khóa ngoài repository. [Tài liệu Gemini API](https://ai.google.dev/gemini-api/docs/openai)

### Ollama cục bộ

Khởi động Ollama tại `127.0.0.1:11434`. Dùng tên mô hình đã tải hiển thị trong `ollama list`.

```powershell
$env:HAUI_LLM_PROVIDER = "ollama"
$env:HAUI_LLM_MODEL = "<tên-mô-hình-đã-tải>"
python main.py
```

Máy chủ sử dụng mô hình được cấu hình khi có đoạn tri thức phù hợp để tổng hợp. [Tài liệu Ollama](https://docs.ollama.com/api/openai-compatibility)

## Cấu trúc repository

| Đường dẫn | Nội dung |
| --- | --- |
| [`main.py`](main.py) | Điểm khởi động, máy chủ HTTP cục bộ và API. |
| [`haui_chatbot/`](haui_chatbot/) | Định tuyến, ngữ cảnh hội thoại, truy xuất và tổng hợp câu trả lời. |
| [`static/`](static/) | Giao diện web bằng HTML, CSS và JavaScript. |
| [`data/knowledge.json`](data/knowledge.json) | Kho tri thức có chủ đề, từ khóa, năm áp dụng và nguồn. |
| [`evaluate.py`](evaluate.py) và [`tests/`](tests/) | Bộ truy vấn kiểm định và bài kiểm thử tự động. |
| [`docs/`](docs/) | Thiết kế hệ thống, API và kịch bản trình bày. |

## Kiểm thử và kết quả

```sh
python -m unittest discover -s tests -v
python evaluate.py
```

| Hạng mục | Kết quả trên bản demo |
| --- | --- |
| Truy vấn kiểm định offline | **53/53 đạt**, theo trạng thái trả lời, bản ghi được trích dẫn và dữ kiện kỳ vọng của từng ca. |
| Kiểm thử tự động | **11 bài đạt**, bao gồm API, câu hỏi nối tiếp, nguồn trích dẫn và chuyển về chế độ trích xuất. |
| Tích hợp LLM | Đã kiểm tra định dạng yêu cầu, kiểm tra đầu ra và xử lý lỗi bằng phản hồi mô phỏng. Cần chạy riêng với mô hình thật khi cấu hình xong. |

`evaluate.py` cũng in thời gian xử lý trung vị và phân vị 95 (p95) trên máy đang chạy. Các kết quả trên phản ánh phạm vi của bộ kiểm định đi kèm repository.

## Dữ liệu và phạm vi sử dụng

Bản kho tri thức ngày **29/11/2026** có **68 mục từ 36 nguồn chính thức của HaUI**, bao phủ tuyển sinh, đào tạo, học phí, cơ sở, liên hệ và học vụ. Năm áp dụng được lưu cùng các thông tin thay đổi theo kỳ, chẳng hạn điểm chuẩn và học phí.

Ứng dụng phục vụ demo nghiên cứu cục bộ và tra cứu thông tin công khai. Khi HaUI có thông báo mới, nhóm cần cập nhật kho tri thức và chạy lại kiểm thử. Thông tin học tập theo tài khoản được tra cứu qua cổng chính thức của trường. [Quy trình cập nhật kho tri thức](docs/ARCHITECTURE.md#quy-trình-cập-nhật-kho)
