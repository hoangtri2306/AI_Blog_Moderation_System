# CLAUDE.md — Quy trình làm việc chuẩn (đọc file này khi bắt đầu mọi session)

Đây là **hợp đồng làm việc** giữa user và coding agent. Khi user nói "đọc CLAUDE.md" hoặc "continue", agent PHẢI tuân theo quy trình dưới đây để đảm bảo các session làm việc nhất quán, không đụng nhau, không regression.

---

## 1. Bắt buộc đọc trước khi làm (theo đúng thứ tự)

1. `CLAUDE.md` (file này) — quy trình + luật bảo mật.
2. `README.md` — kiến trúc tổng quan.
3. `git log --oneline -15` — xem session trước đã làm gì, tránh sửa trùng.

> Thư mục `plan/` (audit 48 bug + PROGRESS + implementation plan) đã **lưu trữ và xoá khỏi repo** (session 2026-12-21).
> Bản gốc nằm trên Agent Drive: `/doan-plan-archive/` (PROGRESS.md, BUGS.md, IMPLEMENTATION_PLAN.md) — tra cứu ở đó khi cần lịch sử bug/lỗ hổng bảo mật.
> Nếu file nào thiếu → dừng lại báo user, KHÔNG tự suy đoán.

## 2. Quy trình fix 1 bug

1. **Chỉ làm 1 bug tại một thời điểm** (trừ khi bug phụ thuộc nhau thì làm chung nhưng ghi rõ).
2. Đọc code hiện tại xung quanh vùng sửa **trước khi** đổi (controllers/services/repos/models/routes liên quan, cả frontend nếu cần).
3. Implement **thay đổi tối thiểu, chính xác**:
   - Không refactor vô can, không đổi tên hàm/biến ngoài scope, không "làm đẹp" code không liên quan.
   - Tuân thủ convention hiện có (class service singleton, repository pattern, camelCase, Vietnamese messages hiện có giữ nguyên).
   - Nếu cần thư viện mới → cài qua npm (có ghi vào package.json), ưu tiên thư viện phổ biến, kiểm tra version tương thích.
4. **Validate ngay sau khi sửa:**
   - Backend: `node --check <file>` cho từng file đã đổi.
   - Trước khi commit: chạy toàn bộ validation ở mục 5 bên dưới.
5. **Commit + push** ngay sau khi validate xong (theo Git workflow ở mục 6).

## 3. Những điều TUYỆT ĐỐI KHÔNG ĐƯỢC LÀM

- ❌ Sửa code khi chưa đọc `git log` + code hiện tại (dễ đụng việc session trước).
- ❌ Commit `.env`, `uploads/`, `final_model/`, `node_modules/` (đã gitignore — kiểm tra `git status` trước commit).
- ❌ Vô hiệu hóa hoặc "làm nhẹ" các fix bảo mật đã làm (P0/P1) vì tiện lợi — nếu cần thay đổi, phải báo user.
- ❌ `git push --force` lên main.
- ❌ Giữ nguyên lỗi đã biết khi sửa file chạm tới vùng đó (nếu gặp bug khác liên quan → ghi chú lại và báo user, không lơ đi).

## 4. Các lỗi bảo mật đã sửa — CẤM tái xuất hiện

- **Register không được nhận role từ client** (luôn `'USER'`).
- **`content_html` PHẢI được sanitize server-side** trước khi lưu (không render HTML user nhập trực tiếp).
- **Socket.io PHẢI xác thực token** và chỉ join phòng của chính user.
- **Mọi thao tác theo id (xóa/sửa/đọc chi tiết) PHẢI kiểm tra quyền sở hữu / membership.**
- **Post PRIVATE/HIDDEN không được hiển thị cho người ngoài.**
- **Refresh token không được trả về trong JSON body / không lưu localStorage.**

## 5. Validation (bắt buộc trước mỗi commit)

```bash
# Backend syntax (toàn bộ)
cd /f/doan
find . -name '*.js' -not -path './node_modules/*' -not -path './frontend/*' | while read f; do node --check "$f" || echo "FAIL: $f"; done

# Dependencies
cd /f/doan && npm audit --omit=dev 2>&1 | tail -5
cd /f/doan/frontend && npm audit --omit=dev 2>&1 | tail -5

# Lint frontend (chấp nhận lỗi có sẵn của BUG-033, KHÔNG được tạo lỗi mới)
cd /f/doan/frontend && npx eslint . 2>&1 | grep -E "error|warning" | head -30

# Python syntax
python -m py_compile ai_service/main.py
```

## 6. Git workflow

- Branch: làm trực tiếp trên `main` (user yêu cầu tự động commit + push).
- Message convention:
  - `fix(security): P0 <mô tả lỗ hổng>`
  - `fix(bug): P1 BUG-0xx <mô tả>`
  - `chore(clean): <mô tả dọn dẹp>`
  - `docs: <mô tả>`
- `git push origin main` sau khi commit.

## 7. Stack & cấu trúc

- **Backend:** Node.js + Express 5 + Mongoose 8. Entry `app.js`. Layered: `routes/ → controllers/ → services/ → repositories/ → models/`.
- **Frontend:** Next.js 16 (App Router) + React 19 + Tailwind 4. `frontend/app/**`, `frontend/components/**`, `frontend/services/**`, `frontend/hooks/**`.
- **AI Service:** FastAPI (`ai_service/main.py`), XLM-Roberta, port 8000.
- **Run:** `start_all.ps1` (PowerShell) hoặc chạy 3 service riêng (xem README.md).

## 8. Khi kết thúc session

- Tóm tắt ngắn cho user: việc gì đã xong, đã kiểm tra ở mức nào (written / parses / runs / tested), commit hash.
- Đảm bảo mọi thay đổi đã **commit + push**.
- Đề xuất bước tiếp theo cụ thể.
