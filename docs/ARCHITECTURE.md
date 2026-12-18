# Kiến trúc HaUI Agent

Bản triển khai bám theo Chương 2 của báo cáo SVNCKH 2025–2026 và sơ đồ nhóm cung cấp. Khối RAG trong sơ đồ được áp dụng cho dữ liệu đại học, với phạm vi tìm kiếm theo chủ đề, đối tượng và năm.

```mermaid
flowchart TD
    Q["Tiếp nhận câu hỏi"] --> R["Router Agent"]
    R --> C["Curriculum · tuyển sinh, đào tạo"]
    R --> P["Regulations · học phí, cơ sở, liên hệ, học vụ"]
    R --> G["General · hướng dẫn, hỏi rõ, ngoài phạm vi"]
    C --> H["Khôi phục ngữ cảnh hội thoại khi cần"]
    P --> H
    H --> T["Truy xuất kho tri thức HaUI"]
    T --> E{"Có nguồn phù hợp?"}
    E -->|Có| A["Tổng hợp từ nguồn và gắn trích dẫn"]
    E -->|Có thể tối ưu| W["Viết lại truy vấn và thử lại một lần"]
    W --> V{"Đủ bằng chứng?"}
    V -->|Có| A
    E -->|Thiếu nguồn| F["Hỏi rõ hoặc báo thiếu nguồn"]
    V -->|Thiếu nguồn| F
    G --> O["Trả kết quả và nguồn"]
    F --> O
    A --> O
```

## Thành phần

| Thành phần | Vai trò |
| --- | --- |
| `main.py` | Chạy HTTP trên loopback, phục vụ giao diện và API, kiểm tra dữ liệu gửi lên. |
| `haui_chatbot/agent.py` | Nhận diện nhóm ý định, chuyển truy vấn cho tác tử phụ trách, lọc theo phạm vi, xử lý thiếu nguồn và câu hỏi tiếp nối. |
| `haui_chatbot/retrieval.py` | Chuẩn hóa Unicode tiếng Việt, mở rộng viết tắt, xếp hạng `lexical` (TF-IDF + luật), `embedding` (Gemini Embeddings) hoặc `hybrid` kèm fallback an toàn về `lexical`. |
| `haui_chatbot/generation.py` | Gửi ngữ cảnh đã chọn cùng `SYSTEM_PROMPT` tới LLM nếu được bật, kiểm tra cấu trúc, số liệu và mức khớp từ trước khi gắn nguồn. |
| `static/` | Giao diện web, lịch sử phiên, trích dẫn và danh mục nguồn. |
| `evaluate.py` & `evaluate_heldout.py` | Đo trạng thái trả lời, nguồn kỳ vọng và thời gian xử lý trên bộ 101 ca (`evaluate.py`), kiểm định độc lập (`evaluate_heldout.py`) và 16 bài kiểm thử trong `tests/`. |

## Định tuyến và truy xuất

- **Curriculum** phụ trách tuyển sinh và chương trình đào tạo. **Regulations** phụ trách học phí, địa chỉ, liên hệ và dịch vụ. **General** hướng dẫn sử dụng, hỏi thêm thông tin hoặc trả lời về phạm vi.
- Khi câu hỏi có nhiều yêu cầu tách được, mỗi tác tử tra cứu phần của mình. Câu trả lời ghép các đoạn đã xác minh và nêu phần còn thiếu nguồn.
- Máy chủ đọc tối đa 12 tin nhắn gần nhất để khôi phục chủ đề và năm của câu hỏi tiếp nối. Lịch sử được gửi cùng yêu cầu từ trình duyệt.
- Bộ truy xuất xây chỉ mục trong bộ nhớ khi khởi động. Kiểu vector thưa và lọc theo miền phù hợp với tập dữ liệu cục bộ. Điều phối dùng mẫu ý định có thể đọc trong mã. Hai lựa chọn này giúp demo tái lập trên máy có sẵn Python.
- Hệ thống ưu tiên năm được hỏi. Các câu về mức thu hoặc tuyển sinh có năm rõ ràng cần bản ghi đúng năm. Điểm và học phí chỉ có ý nghĩa với điều kiện ghi trong đoạn nguồn.
- Khi LLM đang bật, hệ thống cung cấp đúng các đoạn đã truy xuất. Kiểm tra đầu ra giúp chặn nguồn sai định dạng và số mới, song kiểm tra bề mặt không xác minh toàn bộ ý nghĩa của một câu diễn giải. Bản demo trích xuất nguyên văn nội dung đã biên tập trong kho.

## Quy trình cập nhật kho

1. Mở thông báo, đề án hoặc trang chính thức thuộc tên miền `haui.edu.vn`, tìm đúng nội dung áp dụng.
2. Tách một nội dung trả lời độc lập thành một bản ghi có `id` duy nhất, `category`, `title`, `content`, `keywords` và `source` gồm `title`, `url`.
3. Đặt `year` là năm bắt đầu của đợt tuyển sinh hoặc năm học khi dữ kiện có thời hạn. Dùng `null` cho dữ kiện chung. Ghi rõ khóa, chương trình hoặc hệ áp dụng trong nội dung.
4. Thêm truy vấn kỳ vọng vào bộ kiểm định, chạy lại hai lệnh kiểm thử và khởi động lại máy chủ.

## API

| Phương thức | Đường dẫn | Kết quả |
| --- | --- | --- |
| GET | `/api/health` | Trạng thái tiến trình. |
| GET | `/api/meta` | Thống kê kho tri thức (256 mục, 144 nguồn), chế độ mô hình, `retrieval_mode` / `retrieval_fallback`, gợi ý câu hỏi. |
| GET | `/api/sources` | Danh mục nguồn chính thức. |
| POST | `/api/chat` | Câu trả lời, trạng thái, nguồn và thông tin chẩn đoán về tác tử, truy vấn đã chuẩn hóa và các bước xử lý. |

```json
{
  "message": "Điểm chuẩn ngành Công nghệ thông tin HaUI năm 2026 là bao nhiêu?",
  "history": []
}
```

Lịch sử là danh sách các đối tượng có `role` là `user` hoặc `assistant` và trường `content`. Giá trị `status` có thể là `answered`, `clarify`, `no_evidence` hoặc `out_of_scope`.

Trường `trace` dùng để kiểm thử và theo dõi quá trình định tuyến, truy xuất và tổng hợp tại API. Giao diện chat hiển thị phản hồi, trích dẫn và câu hỏi gợi ý.
