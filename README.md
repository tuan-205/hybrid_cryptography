# Mô phỏng đối soát COD (CODFlow)

Mô phỏng quy trình bên phát hành chốt CSV, mã hóa lai từng bản ghi cho shop (**AES-256-GCM + RSA-OAEP**), ký số metadata (**RSA-PSS SHA-256**), xác minh bằng **cây Merkle (SHA-256)** và liên kết phiên bản qua **hash chain**. Đây là ứng dụng nghiên cứu dựa trên bài báo Fauzi và cộng sự (*IJECE*, 2025).

## Cài đặt và chạy demo

Cần Python 3.10 trở lên. Tại thư mục dự án:

```powershell
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e .
python experiments/tamper_demo.py
python experiments/paper_experiment.py
python -m unittest discover -s tests -v
```

* `experiments/tamper_demo.py`: sửa phí `VD001` từ `25.000` thành `75.000` đồng và tiền nhận từ `275.000` thành `225.000` đồng; phép tính vẫn đúng nhưng Merkle proof không khớp root gốc, sau đó tạo phiên bản mới.
* `experiments/paper_experiment.py`: chạy thực nghiệm 10 khối đối sánh Mục 5.1 & 5.2 của bài báo và xuất báo cáo vào `results/`.

## Giao diện desktop

Khởi chạy `python -m hybrid_crypto.gui`. Thanh điều hướng bên trái (bấm logo **CODFlow** để thu gọn/mở rộng) gồm 5 mục:

1. **Tổng quan**: Xem tỷ lệ hợp lệ, 4 thẻ KPI tài chính, bảng đối soát (lọc trạng thái, `Xuất CSV`, `Đối chiếu phiên trước`, `Chi tiết`). Khung **Xác thực bảo mật & Sửa bản sao** cho phép `Kiểm tra sửa`, `+ Thêm dòng`, `Xóa dòng`, `Tự tính`, `Khôi phục gốc` và `Lưu version mới (v+)`.
2. **Khóa & CSV**: Tạo/kiểm tra bộ 4 khóa RSA-2048 kèm vân tay SHA-256; chọn hoặc dùng CSV mẫu (`data/input/sample_cod.csv`), thêm/xóa dòng, lưu CSV mới và bấm **Chốt & lưu**.
3. **Thử tấn công**: Mô phỏng trong RAM 3 kịch bản giả mạo (Merkle Root trong Metadata, lật 1 bit Ciphertext AES-GCM, sửa Merkle Proof).
4. **Merkle & Diff**: Hiển thị cây Merkle theo chiều ngang (cuộn/kéo khi cây sâu, bấm lá xem Proof), đối chiếu phiên trước để xem Diff và xuất báo cáo `.TXT`.
5. **Thực nghiệm báo**: Kiểm tra toàn vẹn chuỗi nhiều version (`v1..vN`, đánh dấu đỏ version bị sửa và các version sau bị mất khớp) kèm biểu đồ/bảng đo thời gian thực thi.

Trên Linux có thể cần cài thêm gói Tkinter của hệ điều hành.

## Chạy từng bước qua CLI

```bash
python -m hybrid_crypto keys keys
python -m hybrid_crypto seal data/input/sample_cod.csv results/raw/ds001-v1.json --session DS001 --shop SHOP001 --issuer-private keys/issuer_private.pem --issuer-public keys/issuer_public.pem --shop-public keys/shop_public.pem
python -m hybrid_crypto open results/raw/ds001-v1.json --shop-private keys/shop_private.pem --issuer-public keys/issuer_public.pem
```

Tạo phiên bản tiếp theo bằng lệnh `seal` với CSV đã sửa, file đầu ra mới và thêm `--previous results/raw/ds001-v1.json`; khi mở lại cũng thêm `--previous` để đối chiếu liên kết. File đầu ra không được ghi đè. Dùng `python -m hybrid_crypto --help` để xem các lệnh.

CSV gồm đúng 4 cột `tracking_id,cod,shipping_fee,shop_amount`; số tiền là số nguyên đồng không âm. Khóa demo lưu không mã hóa, hãy giữ riêng thư mục khóa. Xem [docs/design.md](docs/design.md) để biết chi tiết thiết kế và giới hạn.
