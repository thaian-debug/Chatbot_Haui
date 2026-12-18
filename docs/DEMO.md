# Kịch bản demo HaUI Agent

Chạy `python main.py --offline` rồi mở trình duyệt tại địa chỉ terminal in ra. Dự kiến trình bày trong 4–5 phút.

| Truy vấn | Nội dung có thể trình bày |
| --- | --- |
| HaUI có những phương thức xét tuyển nào năm 2026? | Router chọn Curriculum. Mở trích dẫn để đối chiếu cùng thông báo tuyển sinh. |
| Điểm chuẩn CNTT HaUI năm 2026 là bao nhiêu? | Bộ truy xuất nhận biết chữ viết tắt và tìm đúng ngành, đúng năm. |
| Còn Kỹ thuật phần mềm? | Hỏi ngay sau câu trên. Đối chiếu câu trả lời và trích dẫn để xác nhận chatbot giữ chủ đề điểm chuẩn và năm 2026. |
| Học phí đại học chính quy năm học 2026–2027 và cơ sở 3 của HaUI ở đâu? | Truy vấn ghép cần nguồn học phí và nguồn địa chỉ. Mỗi phần đi theo tác tử phụ trách. |
| Điểm chuẩn CNTT năm 2099? | Tác tử kiểm tra năm và phản hồi thiếu nguồn. |
| Mã ngành? | Tác tử yêu cầu người hỏi xác định tên ngành. |

Mở **Kho nguồn** để minh họa cách đối chiếu thông tin (**252 mục từ 143 nguồn chính thức**), rồi chạy `python evaluate.py` (**101/101 truy vấn**) để trình bày kết quả tại máy.

Kết quả kiểm định đi kèm đo truy vấn giả lập trên phiên bản này. Chương 3 của báo cáo mô tả một thí nghiệm AutoRAG với 400 câu hỏi và các số liệu BLEU/ROUGE riêng. Ghi đúng phạm vi của từng thí nghiệm khi trình bày.
