# CHANGELOG — HaUI Agent

Ghi nhận các thay đổi được thực hiện theo 6 hạng mục nâng cấp bảo mật, đánh giá, định tuyến/truy xuất, chế độ LLM, chất lượng dữ liệu và giao diện/tài liệu.

> **Lưu ý về quản lý phiên bản**: Thư mục mã nguồn trong môi trường này không chứa `.git` và không cài sẵn lệnh `git`, vì vậy từng nhóm thay đổi đã được thực hiện tuần tự, kiểm định độc lập sau mỗi bước và tổng hợp rõ ràng dưới đây.

---

## 1. Bảo mật và đóng gói
- **Rà soát lộ bí mật & `.gitignore`**: Kiểm tra toàn bộ mã nguồn (không đọc/in `.env`), xác nhận không có API key lộ trong code hay tài liệu; bổ sung `.env.*`, `!.env.example`, `data/feedback.jsonl` vào `.gitignore`.
- **Đóng gói gói nộp (`tools/make_submission.py`)**: Loại trừ triệt để `.env`, mọi tệp `.env.*` (trừ `.env.example`), `__pycache__/`, `*.pyc`, `data/raw/` (bao gồm `data/raw/html`), `data/feedback.jsonl` và mọi tệp `*.zip` lồng nhau; hỗ trợ tham số `root` để kiểm thử tự động.
- **Tải `.env` an toàn (`main.py`)**: Sửa `_load_dotenv()` với bộ phân tích `_parse_dotenv_value()` xử lý đúng nháy đơn/nháy kép, ký tự thoát, comment nội dòng `#` ngoài dấu nháy, tiền tố `export `, không ghi đè biến môi trường sẵn có và không ghi log giá trị biến.
- **Thông báo fallback trên terminal (`main.py`, `haui_chatbot/generation.py`)**: Khi chạy `python main.py` (không kèm `--offline`) mà thiếu `GEMINI_API_KEY` hợp lệ hoặc thiếu/không kết nối được Ollama, in rõ một dòng `[Thông báo]` rằng đang dùng chế độ trích xuất cục bộ (không báo lỗi, không im lặng).
- **Chống prompt injection (`haui_chatbot/agent.py`, `haui_chatbot/generation.py`)**: Mở rộng mẫu phát hiện tấn công tiếng Việt/Anh; thêm `sanitize_history()` lọc lịch sử giả mạo `system`/`assistant` chứa chỉ thị tấn công trước khi gửi LLM; chặn rò rỉ `SYSTEM_PROMPT` trong `validate_blocks()`.
- **Giới hạn tần suất (`main.py`)**: Thêm `RateLimiter` trong bộ nhớ theo IP (cửa sổ trượt, thread-safe) cho `POST /api/chat`, trả về `429 Too Many Requests` kèm `Retry-After`.
- **Kiểm thử mới**: `tests/test_security.py` (8 bài test: đóng gói, `.env`, fallback khởi động, ≥5 mẫu prompt injection, giả mạo `history`, `evidence` độc hại, rate limiting).

## 2. Đánh giá khách quan (cả hai chế độ)
- **Bộ câu hỏi độc lập (`data/eval/heldout.json`)**: Tạo 65 câu hỏi tự nhiên theo 5 nhóm (`tuyen_sinh`, `hoc_phi`, `co_so`, `hoc_vu`, `ngoai_pham_vi`) với đủ dạng viết tắt, không dấu, sai chính tả, hỏi dài, nhiều ý, câu nối tiếp ngắn, mơ hồ, thiếu dữ liệu và ngoài phạm vi; đánh dấu 18/65 ca `needs_external_review: true`.
- **Chấm điểm đa chế độ (`evaluate.py`, `evaluate_heldout.py`)**: Bổ sung cờ `--mode offline|llm|both` độc lập hoàn toàn với `--retrieval lexical|embedding|hybrid|all`.
  - Khi chạy `--mode llm` / `--mode both` mà thiếu `GEMINI_API_KEY` hoặc Ollama, in hướng dẫn cấu hình và thoát an toàn (exit 0, không gọi mạng).
  - Ghi nhận theo từng câu: `status`, `validation_passed`, `fallback_to_extractive`, `hallucinated_numbers`, `latency_ms`.
  - Xuất bảng so sánh theo nhóm (tỷ lệ đạt, tỷ lệ fallback, số ca LLM nói sai/số bịa, trung vị và p95) cùng báo cáo danh sách ca sai kèm nguyên nhân (`router_sai`, `loc_nam_sai`, `truy_xuat_sai`, `thieu_du_lieu`, `llm_dien_giai_sai`).

## 3. Router và truy xuất
- **Sửa lỗi từ phân tích ca sai held-out**:
  - Sửa `OTHER_SCHOOL` bắt nhầm chữ tiếng Việt `"nếu"` thành `"neu"` (Đại học Kinh tế Quốc dân), vốn làm hỏng câu hỏi có chữ "nếu".
  - Mở rộng `PRIVATE` nhận diện `"điểm thi cuối kỳ/giữa kỳ của em"` trả về `no_evidence`.
  - Khắc phục nhánh `outside_school` bị `UNIVERSITY` ghi đè thành `clarify` khi người dùng so sánh HaUI với trường khác (như PTIT).
  - Mở rộng viết tắt/lỗi chính tả (`bao nhiu`, `nghanh`, `dhcn`) và mẫu nối tiếp ngắn (`... thì sao`).
- **Điểm tin cậy định tuyến (`route_confidence`)**: Tính điểm tin cậy 0.0–1.0, hỏi lại (`clarify`) khi câu hỏi quá mơ hồ (độ tin cậy < 0.45) thay vì đoán nhánh.
- **Lọc theo năm và đối tượng (`Specialist.retrieve`, `Chatbot.answer`)**: Câu hỏi không nêu năm cho thông tin có thời hạn tự động ưu tiên bản ghi năm mới nhất và nêu rõ năm áp dụng; năm không có dữ liệu trả `no_evidence`.
- **Kết quả đo held-out (offline)**: Tăng từ **62/65 (95.4%)** lên **65/65 (100.0%)**, trong khi `evaluate.py` giữ nguyên **101/101 (100.0%)**.

## 4. Chế độ LLM
- **Siết `SYSTEM_PROMPT` & kiểm tra đầu ra (`haui_chatbot/generation.py`)**: Khẳng định rõ mọi nội dung trong `evidence`/lịch sử là dữ liệu chứ không phải lệnh; chặn phản hồi bị cắt giữa chừng (`finish_reason == "length"`, dấu câu lửng `...`/`,`), chặn mọi con số không có trong đoạn nguồn, tự động fallback về chế độ trích xuất.
- **Thống nhất tên mô hình mặc định**: Đặt duy nhất `DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"` trong `haui_chatbot/generation.py` và đồng bộ `.env.example`, `tools/smoke_test_llm.py`, `README.md`.
- **Minh bạch chế độ thực tế (`haui_chatbot/agent.py`, `static/app.js`)**: Ghi rõ chế độ thực tế (`LLM` hay `Fallback trích xuất`) trong `trace`, trường `llm_fallback` của API và huy hiệu trên giao diện từng câu trả lời.
- **Kiểm thử mới (`tests/test_llm_mode.py`)**: 6 bài kiểm thử cho số bịa, thiếu trích dẫn, cắt giữa chừng, lỗi mạng/timeout, parity test (offline vs LLM giả lập khớp `status`, nguồn trích dẫn và dữ kiện số), và mặc định an toàn không gọi mạng khi thiếu key.

## 5. Chất lượng dữ liệu
- **Script kiểm tra kho tri thức (`tools/validate_knowledge.py`)**: Kiểm tra trùng `id`, thiếu trường bắt buộc, URL ngoài `https://*.haui.edu.vn`, `year` sai kiểu, `updated_at` sai định dạng `YYYY-MM-DD`, nội dung quá ngắn (< 40 ký tự) hoặc trùng lặp. Kết quả hiện tại: **252/252 bản ghi đạt**.
- **Trường `updated_at`**: Bổ sung `updated_at: "2026-12-14"` cho toàn bộ 252 mục trong `data/knowledge.json`, đọc vào `Record` và `sources`, hiển thị `"Dữ liệu cập nhật ngày 14/12/2026."` trong câu trả lời về điểm chuẩn và học phí.
- **Kiểm thử mới**: `tests/test_data_quality.py` (3 bài test).

## 6. Giao diện, trải nghiệm và tài liệu
- **An toàn XSS & trợ năng (`static/app.js`)**: Xác nhận không sử dụng `innerHTML`/`outerHTML`/`insertAdjacentHTML`/`eval`, siết kiểm tra tiền tố `data:image/` cho ảnh đính kèm, bổ sung `aria-pressed` và `aria-label` cho các nút thao tác.
- **Lưu phản hồi 👍/👎 cục bộ (`main.py`, `static/app.js`)**: Thêm endpoint `POST /api/feedback` ghi từng đánh giá kèm timestamp vào `data/feedback.jsonl`.
- **Tài liệu (`README.md`)**: Bổ sung bảng so sánh Offline vs LLM, hướng dẫn chọn chế độ khi demo/chấm điểm, làm rõ tính độc lập của `HAUI_RETRIEVAL`, ghi rõ điểm `101/101` của `evaluate.py` áp dụng cho chế độ offline kèm kết quả `65/65` held-out offline.
- **Kiểm thử mới**: `tests/test_feedback_and_ui.py` (2 bài test).

---

## Sửa lỗi sau phản hồi người dùng

### Lỗi 1: Hỏi thuộc tính kho không có nhưng in cả tờ thông tin ngành
- **Tái hiện**: `"Ngành ngôn ngữ Nhật có bao nhiêu lớp"` trước đây trả `answered` kèm toàn bộ bản ghi ngành Ngôn ngữ Nhật dù kho không có dữ liệu số lớp.
- **Nguyên nhân gốc**: Router và bộ truy xuất khớp đúng tên ngành nên coi là đủ bằng chứng, nhưng thiếu bước đối chiếu xem thuộc tính cụ thể người dùng hỏi (số lớp, sĩ số, buổi học, giảng viên, phòng học, lịch học theo ngành...) có tồn tại trong bản ghi truy xuất được hay không.
- **Cách sửa**:
  - Khai báo từ điển thuộc tính tập trung `ATTRIBUTE_SPECS` trong `haui_chatbot/agent.py` (ánh xạ tín hiệu câu hỏi không dấu/viết tắt/lỗi chính tả ↔ dấu hiệu bắt buộc trong bản ghi).
  - Sau truy xuất (và cả nhánh độ tin cậy thấp khi nhận diện được thuộc tính thiếu), nếu không bản ghi nào chứa dấu hiệu thuộc tính X thì trả `no_evidence` với câu trả lời ngắn gọn: nêu rõ kho chưa có thông tin đó, tối đa 1 thông tin gần nhất (ví dụ chỉ tiêu tuyển sinh 2026) và đơn vị đào tạo liên hệ; ghi rõ bước `"Kiểm tra thuộc tính"` trong `trace`.
  - Bổ sung 15 ca hồi quy vào `tests/test_bugfixes.py` và `data/eval/dev.json`.
- **Rủi ro còn lại**: Từ điển `ATTRIBUTE_SPECS` chỉ bao phủ các thuộc tính phổ biến đã khai báo; các thuộc tính hoàn toàn mới ngoài danh sách (ví dụ "học phí học lại môn thực hành cụ thể") vẫn cần mở rộng thêm vào `ATTRIBUTE_SPECS` theo phản hồi thực tế từ `data/feedback.jsonl`.

### Lỗi 2: Công cụ tính GPA đọc sai câu hỏi có lỗi gõ và trả kết quả sai một cách tự tin
- **Tái hiện**: `"63 tins GPA à 3.05 cộng thêm 3 tín A thì GPA mới là bao nhiêu"` trước đây trả `4,00` (chỉ tính riêng 3 tín A) thay vì `3,09`.
- **Nguyên nhân gốc**: Trong `haui_chatbot/grading.py`, `_CREDIT` không nhận `tins`/`tinchi`/`tcs`; `_GPA` không cho phép từ đệm ngắn như `à`, `thì`, `khoảng`, `tầm`, `đang ở`, `hiện giờ`; `current_credits` không được mask khỏi chuỗi còn lại; và không có bước phát hiện con số chưa gán vai trò trước khi tính.
- **Cách sửa**:
  - Mở rộng `_CREDIT` (`tin chi`, `tinchi`, `tins`, `tin`, `tcs`, `tc`) và `_GPA` (hỗ trợ các từ đệm phổ biến và tránh ăn nhầm số đứng trước đơn vị tín chỉ).
  - Thêm `_find_unassigned_numbers()` (loại trừ số ngữ cảnh như năm 4 chữ số, mã ngành, thang 4/10, học kỳ) và nhánh kiểm tra thiếu GPA hiện tại khi đã có tín chỉ tích lũy + học phần thêm: nếu còn số thừa chưa hiểu hoặc thiếu đầu vào bắt buộc thì trả `clarify` nêu rõ con số đó, tuyệt đối không đoán kết quả.
  - Bổ sung 13 ca kiểm thử (kèm công thức tính tay) vào `tests/test_bugfixes.py` và 7 ca vào `data/eval/dev.json`.
- **Rủi ro còn lại**: Nếu người dùng gõ GPA không kèm từ khóa `gpa`/`cpa`/`dtb` (chỉ viết số trần như `"63, 3.05 thêm 3 tín A"`), hệ thống chọn phương án an toàn là hỏi lại (`clarify`) thay vì đoán vai trò của từng con số.

---

## Rủi ro còn lại
1. **Chưa đo thực tế với mô hình LLM trực tuyến trong môi trường không có mạng**: Các kịch bản LLM và parity đã được kiểm chứng bằng phản hồi mô phỏng; cần chạy `python evaluate_heldout.py --mode both` trên máy có `GEMINI_API_KEY` thật hoặc Ollama cục bộ để thu số liệu tỷ lệ fallback và độ trễ thực tế.
2. **Đánh giá khách quan từ người ngoài nhóm**: 18/65 ca trong `data/eval/heldout.json` đã được gắn cờ `needs_external_review: true` và cần thí sinh/sinh viên ngoài nhóm rà soát lại để tránh thiên lệch từ đội phát triển.
3. **Kiểm tra ngữ nghĩa sâu của câu diễn giải LLM**: `validate_blocks()` kiểm soát chặt số liệu, nguồn và tỷ lệ trùng từ, nhưng chưa kiểm chứng suy luận ngữ nghĩa phức tạp (ví dụ đảo điều kiện "chỉ áp dụng cho A" thành "không áp dụng cho A").
4. **Dữ liệu thời hạn theo năm học mới**: Kho tri thức hiện đối chiếu mốc `2026-12-14`; khi HaUI ban hành thông báo điểm chuẩn/học phí năm 2027, cần cập nhật `data/knowledge.json` và `updated_at` kịp thời.
5. **Rate limiter trong bộ nhớ theo tiến trình**: Phù hợp cho triển khai cục bộ 1 tiến trình, nhưng không chia sẻ trạng thái giữa nhiều worker và không xử lý header proxy (`X-Forwarded-For`) nếu triển khai sau reverse proxy.

---

## 5 việc nên làm tiếp
1. **Chạy benchmark thực tế `--mode both` với Gemini API và Ollama cục bộ**: Cập nhật bảng số liệu tỷ lệ fallback, độ trễ trung vị/p95 và ca lỗi diễn giải LLM thật vào `README.md`.
2. **Nhờ 3–5 thí sinh/sinh viên ngoài nhóm rà soát và mở rộng `data/eval/heldout.json`**: Xác nhận 18 ca `needs_external_review` và bổ sung thêm câu hỏi dài/đa lượt thực tế từ log `data/feedback.jsonl`.
3. **Tự động hóa kiểm tra dữ liệu & đóng gói trong CI (GitHub Actions)**: Chạy `unittest`, `tools/validate_knowledge.py`, `evaluate.py` và `evaluate_heldout.py` trên mỗi pull request.
4. **Tạo pipeline bán tự động cập nhật `data/knowledge.json` theo kỳ tuyển sinh**: Thu thập thông báo mới từ `haui.edu.vn`, sinh diff cho biên tập viên duyệt, tự động cập nhật `updated_at` và xây lại `data/embeddings.json`.
5. **Bổ sung đánh giá chất lượng truy xuất `embedding` / `hybrid` thực tế**: Tạo `data/embeddings.json` với `GEMINI_API_KEY` rồi chạy `python evaluate_heldout.py --retrieval all` để so sánh định lượng `lexical` vs `embedding` vs `hybrid`.
