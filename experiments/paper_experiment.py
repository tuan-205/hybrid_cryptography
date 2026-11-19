"""
Chạy thực nghiệm tái hiện Phần 5.1 (Kiểm tra tính toàn vẹn 10 khối)
và Phần 5.2 (Đo thời gian thực thi 1..10 khối) để đối sánh với bài báo
Fauzi và cộng sự (IJECE Vol. 15, No. 6, 2025, pp. 5679-5689).

Cách chạy:
    python experiments/paper_experiment.py
"""
import csv
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hybrid_crypto import helpers


def main():
    root_dir = Path(__file__).resolve().parents[1]
    out_dir = root_dir / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    integrity_res = helpers.run_paper_integrity_experiment(alter_index=5)
    efficiency_rows = helpers.run_paper_efficiency_experiment(repeats=10)
    report_text = helpers.build_paper_comparison_report(integrity_res, efficiency_rows)

    print(report_text)

    report_path = out_dir / "paper_comparison_report.txt"
    report_path.write_text(report_text, encoding="utf-8")

    csv_path = out_dir / "paper_efficiency_10_blocks.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["block_count", "project_ms", "full_session_ms", "paper_aes_rsa_ms", "paper_twofish_elgamal_ms"],
        )
        writer.writeheader()
        for r in efficiency_rows:
            writer.writerow({k: r[k] for k in writer.fieldnames})

    print(f"Đã lưu báo cáo so sánh tại : {report_path}")
    print(f"Đã lưu bảng số liệu CSV tại: {csv_path}")


if __name__ == "__main__":
    main()

