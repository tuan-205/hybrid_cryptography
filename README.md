# Mô phỏng đối soát COD (CODFlow)

Ứng dụng desktop và công cụ dòng lệnh mô phỏng quy trình đối soát thu hộ (COD) bảo mật lai giữa Bên phát hành (Issuer) và Shop, phát triển dựa trên bài báo của Fauzi và cộng sự (*IJECE*, Vol. 15, No. 6, 2025).

* **Bảo mật dữ liệu bản ghi:** Mã hóa lai từng dòng vận đơn bằng **AES-256-GCM** (khóa 256-bit và nonce 12 byte ngẫu nhiên riêng, gắn AAD ngữ cảnh) và bọc khóa phiên bằng **RSA-OAEP (SHA-256, 2048-bit)**.
* **Xác thực & Toàn vẹn đa tầng:** Ký số `metadata` bằng **RSA-PSS (SHA-256)**, kiểm chứng từng vận đơn bằng **cây Merkle (SHA-256)** kèm proof độc lập, và liên kết lịch sử phiên bản (`v1..vN`) qua **hash chain** (`previous_hash`, lưu tệp JSON không ghi đè).
* **Đối chứng thuật toán thực tế:** Tích hợp cài đặt **Twofish-256 (CTR + HMAC-SHA256) + ElGamal-2048 (RFC 3526 Group 14)** để đo và so sánh trực tiếp thời gian thực thi với **AES+RSA** trên từng phiên bản.

---

## Yêu cầu & Cài đặt

* **Python 3.10 trở lên** (phụ thuộc thư viện `cryptography>=41`).
* Giao diện desktop dùng **Tkinter** (có sẵn trên Windows/macOS; trên Linux có thể cần cài thêm gói `python3-tk`).

Tại thư mục gốc dự án:

```powershell
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
python -m pip install -e .
```

> **Mẹo trên Windows PowerShell:** Nếu PowerShell chặn chạy `Activate.ps1` do ExecutionPolicy, có thể giữ nguyên không kích hoạt và gọi trực tiếp `.\.venv\Scripts\python.exe` cho mọi lệnh bên dưới (ví dụ `.\.venv\Scripts\python.exe -m hybrid_crypto.gui`).

---

## Giao diện desktop (`CODFlow`)

Khởi chạy ứng dụng:

```powershell
python -m hybrid_crypto.gui
```

### Quy trình sử dụng nhanh (4 bước)
1. Vào **Khóa & CSV** → chọn thư mục trống và bấm **Tạo khóa** (sinh 4 tệp khóa RSA-2048 cho Issuer & Shop).
2. Bấm **Dùng mẫu** (hoặc **Chọn CSV…**), nhập `Mã phiên` / `Mã shop` rồi bấm **Chốt phiên** trên thanh tiêu đề để ký, mã hóa và tạo gói phiên đầu tiên (`v1`).
3. Tại **Tổng quan**, dùng thẻ **Chỉnh sửa dòng** (`Sửa dòng` hoặc `+ Thêm mới`) để sửa số liệu, thêm/xóa dòng (`Kiểm tra sửa` xem phát hiện sai lệch) và bấm **Chốt phiên** trên thanh tiêu đề để tạo `v2..vN`. Khi đang xem bản cũ, bấm **Về bản mới nhất** trên thanh tiêu đề để quay lại bản mới nhất.
4. Chuyển sang **Thử tấn công**, **Merkle & Diff** hoặc **Thực nghiệm báo** để kiểm tra cây Merkle, đối chiếu thay đổi giữa các phiên bản và đo hiệu năng thực tế.

### Các mục chức năng trên thanh điều hướng
Thanh điều hướng bên trái (bấm logo **CODFlow** để thu gọn/mở rộng) gồm 5 trang:

1. **Tổng quan**: Hiển thị thẻ trạng thái xác thực, 4 thẻ KPI tài chính (hiển thị đầy đủ số tiền không viết tắt và tỷ lệ % COD), bảng **Danh sách vận đơn đối soát** (lọc `Tất cả / Đúng / Lệch`, cột `Số liệu`, nút `Lưu CSV`, `Chi tiết`, nhấp đúp dòng xem chi tiết) với thẻ **Chỉnh sửa dòng** ngay bên dưới (`Sửa dòng` / `+ Thêm mới`, `Kiểm tra sửa`, `Xóa dòng`, `Tự tính`, `Khôi phục gốc`). Cột phải hiển thị **Kết quả xác thực** (4 chỉ báo `RSA-PSS`, `AES-256-GCM`, `Merkle Proof`, `Chuỗi Version`) và **Thiết lập nhanh** dạng checklist có nút hành động trực tiếp.
2. **Khóa & CSV**: Quản lý bộ 4 khóa RSA-2048 (đánh dấu khóa riêng bí mật, khóa nút `Tạo khóa` khi thư mục đã có khóa, hiển thị vân tay SHA-256 và trạng thái khớp cặp khóa) và nạp file CSV đầu vào (`Chọn CSV…`, `Dùng mẫu`) để xem trước trước khi bấm **Chốt phiên**.
3. **Thử tấn công**: Mô phỏng trong RAM 3 kịch bản giả mạo (sửa Merkle Root trong Metadata, lật 1 bit bản mã AES-GCM, sửa đường dẫn Merkle Proof) và hiển thị tầng bảo vệ phát hiện lỗi.
4. **Merkle & Diff**: Vẽ cây Merkle SHA-256 theo chiều ngang (nhấp lá để xem Proof, hiển thị nút nhân đôi nét đứt khi số nút lẻ, chú thích `[L/R]`), hiển thị hash phiên trước/hiện tại có dấu tiếng Việt và nút sao chép, danh sách các phiên bản, chọn 2 phiên bản so sánh qua bảng Diff (tô vàng dòng sửa) và **Xuất báo cáo .TXT**.
5. **Thực nghiệm báo**:
   * **Kiểm tra toàn vẹn của các phiên**: Nạp nhiều tệp phiên `.JSON` (`v1..vN`), tô đỏ version gốc bị sửa và các version liên đới phía sau. Nhấp đúp vào version gốc bị sửa sẽ mở lại đúng bản sao lỗi tại **Tổng quan** (chỉ hoàn tác khi bấm `Khôi phục gốc`, lưu version mới hoặc `Xóa danh sách`).
   * **Thời gian thực thi các phiên**: Trống khi mới mở ứng dụng; sau khi có các phiên và bấm **Đo & Cập nhật biểu đồ**, hệ thống đo thực tế bằng `time.perf_counter()` trên từng version cho 3 chuỗi **AES+RSA+Merkle**, **AES+RSA** và **Twofish+ElGamal**, hiển thị kèm cột **Số đơn** và biểu đồ đường.

---

## Chạy qua dòng lệnh (CLI)

Có thể gọi qua `python -m hybrid_crypto` hoặc lệnh `cod-demo` (sau khi `pip install -e .`):

```bash
python -m hybrid_crypto keys keys
python -m hybrid_crypto seal data/input/sample_cod.csv results/raw/ds001-v1.json --session DS001 --shop SHOP001 --issuer-private keys/issuer_private.pem --issuer-public keys/issuer_public.pem --shop-public keys/shop_public.pem
python -m hybrid_crypto open results/raw/ds001-v1.json --shop-private keys/shop_private.pem --issuer-public keys/issuer_public.pem
```

* Tạo phiên bản tiếp theo bằng lệnh `seal` với tệp CSV mới, đường dẫn đầu ra mới và thêm `--previous results/raw/ds001-v1.json`; khi mở lại cũng truyền `--previous` để kiểm tra liên kết hash chain.
* Tệp đầu ra JSON không cho phép ghi đè. Chạy `python -m hybrid_crypto --help` để xem toàn bộ tùy chọn.

---

## Thực nghiệm & Kiểm thử tự động

```powershell
python experiments/tamper_demo.py
python experiments/paper_experiment.py
python -m unittest discover -s tests -v
```

* `experiments/tamper_demo.py`: Sửa phí `VD001` từ `25.000` thành `75.000` đ và tiền shop nhận từ `275.000` thành `225.000` đ; phép tính vẫn đúng nhưng Merkle proof không khớp root gốc, sau đó chốt phiên bản mới `v2`.
* `experiments/paper_experiment.py`: Tái hiện thực nghiệm 10 khối đối sánh Mục 5.1 & 5.2 của bài báo và xuất kết quả ra `results/paper_comparison_report.txt` cùng `results/paper_efficiency_10_blocks.csv`.
* `tests/`: Chạy toàn bộ bộ kiểm thử tự động (luồng chốt/mở/giả mạo, tiện ích báo cáo & tấn công, luồng giao diện headless, và kiểm chứng 2 test vector chuẩn của Twofish-256 + ElGamal-2048).

---

## Cấu trúc thư mục & Quy định dữ liệu

```text
hybrid_cryptography/
├── src/hybrid_crypto/   # Mã nguồn lõi (crypto, twofish_elgamal, integrity, records, session, storage, cli, gui, helpers)
├── data/input/          # Dữ liệu mẫu (sample_cod.csv, paper_10_blocks.csv)
├── experiments/         # Kịch bản demo giả mạo và thực nghiệm đối sánh bài báo
├── results/             # Báo cáo và bảng số liệu xuất từ thực nghiệm
├── tests/               # Bộ unit test (unittest)
├── docs/design.md       # Chi tiết thiết kế mật mã và các giới hạn mô phỏng
└── pyproject.toml       # Cấu hình đóng gói và phụ thuộc
```

* **Định dạng CSV đầu vào:** Gồm đúng 4 cột `tracking_id,cod,shipping_fee,shop_amount`; các khoản tiền là số nguyên không âm, không trùng mã vận đơn và thỏa `cod - shipping_fee == shop_amount`.
* **Lưu ý bảo mật demo:** Khóa `.pem` sinh ra lưu không mã hóa và chỉ phục vụ mô phỏng cục bộ với dữ liệu giả lập. Xem thêm [docs/design.md](docs/design.md) để biết chi tiết thiết kế và giới hạn.
