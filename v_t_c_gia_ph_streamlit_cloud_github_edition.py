# ==============================================================================
# VŨ TỘC GIA PHẢ — DI SẢN ĐỒNG BẰNG SÔNG HỒNG (STREAMLIT CLOUD + GITHUB EDITION)
# ==============================================================================
# HƯỚNG DẪN TRIỂN KHAI NHANH LÊN GITHUB & STREAMLIT COMMUNITY CLOUD:
# 1. Tạo kho lưu trữ (Repository) trên GitHub và đẩy tệp `app.py` này lên nhánh `main`.
# 2. Tạo thêm tệp `requirements.txt` cùng thư mục với nội dung 2 dòng:
#       streamlit>=1.35.0
#       Pillow>=10.0.0
# 3. Truy cập https://share.streamlit.io -> New app -> Chọn Repo & file `app.py` -> Deploy.
# 4. (Khuyên dùng) Vào Settings -> Secrets trên Streamlit Cloud và dán cấu hình:
#       GITHUB_OWNER = "ten-tai-khoan-github"
#       GITHUB_REPO = "ten-repo-gia-pha"
#       GITHUB_BRANCH = "main"
#       GITHUB_PATH = "data/vutoc_giapha.json"
#       GITHUB_TOKEN = "github_pat_..."
# ==============================================================================

import base64
import csv
import datetime
import hashlib
import html
import io
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st
import streamlit.components.v1 as components

# Cố gắng nạp Pillow để cắt vuông & nén ảnh đại diện siêu nhẹ (~25KB)
try:
    from PIL import Image, ImageOps
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# ==================== 1. CẤU HÌNH TRANG & HẰNG SỐ HỆ THỐNG ====================
st.set_page_config(
    page_title="Vũ Tộc Gia Phả — Di Sản Đồng Bằng Sông Hồng",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

LOCAL_BACKUP_FILE = "vutoc_giapha_local.json"
DEFAULT_ADMIN_PASS = "vutoc2026"
DEFAULT_VIEWER_PASS = "hovu2026"

CAN = ["Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý"]
CHI = ["Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi"]


# ==================== 2. TIỆN ÍCH CƠ BẢN & BẢO MẬT SHA-256 ====================
def sha256_hash(text: str) -> str:
    """Băm mật khẩu bằng SHA-256 để không bao giờ lưu mật khẩu dạng văn bản thuần."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def esc(val: Any) -> str:
    """Escape HTML an toàn cho mọi chuỗi hiển thị."""
    if val is None:
        return ""
    return html.escape(str(val), quote=True)


def to_roman(num: Any) -> str:
    """Chuyển số Đời (1, 2, 3...) sang chữ số La Mã (I, II, III...)."""
    try:
        n = int(num)
    except (TypeError, ValueError):
        return "I"
    if n < 1:
        return "I"
    table = [
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
        (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
        (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    ]
    out = []
    for val, sym in table:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def format_vnd(amount: Any) -> str:
    """Định dạng tiền tệ Việt Nam Đồng chuẩn."""
    try:
        val = int(float(amount))
    except (TypeError, ValueError):
        val = 0
    return f"{val:,}".replace(",", ".") + " đ"


def get_initials(full_name: str) -> str:
    """Lấy 2 ký tự viết tắt làm ảnh đại diện dự phòng."""
    parts = (full_name or "").strip().split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    return (full_name[:2] if full_name else "武").upper()


def get_secret(key: str, default: str = "") -> str:
    """Đọc an toàn khóa bí mật từ Streamlit Cloud Secrets nếu có."""
    try:
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return os.environ.get(key, default).strip()


# ==================== 3. THUẬT TOÁN ÂM – DƯƠNG LỊCH VIỆT NAM (HỒ NGỌC ĐỨC, UTC+7) ====================
def get_year_canchi(year: int) -> str:
    return f"{CAN[(year + 6) % 10]} {CHI[(year + 8) % 12]}"


def jd_from_date(dd: int, mm: int, yy: int) -> int:
    a = (14 - mm) // 12
    y = yy + 4800 - a
    m = mm + 12 * a - 3
    jd = dd + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
    if jd < 2299161:
        jd = dd + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
    return jd


def jd_to_date(jd: int) -> Tuple[int, int, int]:
    if jd > 2299160:
        a = jd + 32044
        b = (4 * a + 3) // 146097
        c = a - (b * 146097) // 4
    else:
        b = 0
        c = jd + 32082
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year = b * 100 + d - 4800 + (m // 10)
    return day, month, year


def new_moon(k: int) -> float:
    T = k / 1236.85
    T2 = T * T
    T3 = T2 * T
    dr = math.pi / 180.0
    jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * T2 - 0.000000155 * T3
    jd1 += 0.00033 * math.sin((166.56 + 132.87 * T - 0.009173 * T2) * dr)
    M = 359.2242 + 29.10535608 * k - 0.0000333 * T2 - 0.00000347 * T3
    Mpr = 306.0253 + 385.81691806 * k + 0.0107306 * T2 + 0.00001236 * T3
    F = 21.2964 + 390.67050646 * k - 0.0016528 * T2 - 0.00000239 * T3
    C1 = (0.1734 - 0.000393 * T) * math.sin(M * dr) + 0.0021 * math.sin(2 * dr * M)
    C1 = C1 - 0.4068 * math.sin(Mpr * dr) + 0.0161 * math.sin(dr * 2 * Mpr)
    C1 -= 0.0004 * math.sin(dr * 3 * Mpr)
    C1 = C1 + 0.0104 * math.sin(dr * 2 * F) - 0.0051 * math.sin(dr * (M + Mpr))
    C1 = C1 - 0.0074 * math.sin(dr * (M - Mpr)) + 0.0004 * math.sin(dr * (2 * F + M))
    C1 = C1 - 0.0004 * math.sin(dr * (2 * F - M)) - 0.0006 * math.sin(dr * (2 * F + Mpr))
    C1 = C1 + 0.0010 * math.sin(dr * (2 * F - Mpr)) + 0.0005 * math.sin(dr * (2 * Mpr + M))
    if T < -11:
        deltat = 0.001 + 0.000839 * T + 0.0002261 * T2 - 0.00000845 * T3 - 0.000000081 * T * T3
    else:
        deltat = -0.000278 + 0.000265 * T + 0.000262 * T2
    return jd1 + C1 - deltat


def get_new_moon_day(k: int, time_zone: int = 7) -> int:
    return int(math.floor(new_moon(k) + 0.5 + time_zone / 24.0))


def sun_longitude(jdn: float) -> float:
    T = (jdn - 2451545.0) / 36525.0
    T2 = T * T
    dr = math.pi / 180.0
    M = 357.52910 + 35999.05030 * T - 0.0001559 * T2 - 0.00000048 * T * T2
    L0 = 280.46645 + 36000.76983 * T + 0.0003032 * T2
    DL = (1.914600 - 0.004817 * T - 0.000014 * T2) * math.sin(dr * M)
    DL += (0.019993 - 0.000101 * T) * math.sin(dr * 2 * M) + 0.000290 * math.sin(dr * 3 * M)
    L = (L0 + DL) * dr
    L = L - math.pi * 2 * math.floor(L / (math.pi * 2))
    return L


def get_sun_longitude(day_number: int, time_zone: int = 7) -> int:
    return int(math.floor((sun_longitude(day_number - 0.5 - time_zone / 24.0) / math.pi) * 6))


def get_lunar_month11(yy: int, time_zone: int = 7) -> int:
    off = jd_from_date(31, 12, yy) - 2415021
    k = int(math.floor(off / 29.530588853))
    nm = get_new_moon_day(k, time_zone)
    if get_sun_longitude(nm, time_zone) >= 9:
        nm = get_new_moon_day(k - 1, time_zone)
    return nm


def get_leap_month_offset(a11: int, time_zone: int = 7) -> int:
    k = int(math.floor((a11 - 2415021.076998695) / 29.530588853 + 0.5))
    last = 0
    i = 1
    arc = get_sun_longitude(get_new_moon_day(k + i, time_zone), time_zone)
    while arc != last and i < 14:
        last = arc
        i += 1
        arc = get_sun_longitude(get_new_moon_day(k + i, time_zone), time_zone)
    return i - 1


def convert_lunar_to_solar(
    lunar_day: int, lunar_month: int, lunar_year: int, lunar_leap: int = 0, time_zone: int = 7
) -> Tuple[int, int, int]:
    """Quy đổi ngày Âm lịch Việt Nam (UTC+7) sang ngày Dương lịch tương ứng."""
    if lunar_month < 11:
        a11 = get_lunar_month11(lunar_year - 1, time_zone)
        b11 = get_lunar_month11(lunar_year, time_zone)
    else:
        a11 = get_lunar_month11(lunar_year, time_zone)
        b11 = get_lunar_month11(lunar_year + 1, time_zone)
    k = int(math.floor(0.5 + (a11 - 2415021.076998695) / 29.530588853))
    off = lunar_month - 11
    if off < 0:
        off += 12
    if b11 - a11 > 365:
        leap_off = get_leap_month_offset(a11, time_zone)
        leap_month = leap_off - 2
        if leap_month < 0:
            leap_month += 12
        if lunar_leap != 0 and lunar_month != leap_month:
            return 1, 1, lunar_year
        if lunar_leap != 0 or off >= leap_off:
            off += 1
    month_start = get_new_moon_day(k + off, time_zone)
    return jd_to_date(month_start + lunar_day - 1)


# ==================== 4. KHỞI TẠO DỮ LIỆU TRẮNG & BẢO MẬT 2 LỚP ====================
def get_empty_starter_data() -> Dict[str, Any]:
    """Khởi tạo cấu trúc dữ liệu sạch để người dùng tự xây dựng từ Đời Thứ 1."""
    secret_admin = get_secret("ADMIN_PASSWORD")
    secret_viewer = get_secret("VIEWER_PASSWORD")
    return {
        "securityConfig": {
            "adminPasswordHash": sha256_hash(secret_admin or DEFAULT_ADMIN_PASS),
            "viewerPasswordHash": sha256_hash(secret_viewer or DEFAULT_VIEWER_PASS),
            "requireViewerPassword": True,
            "isDefaultAdmin": not bool(secret_admin),
            "isDefaultViewer": not bool(secret_viewer),
            "updatedAt": None,
        },
        "clanInfo": {
            "name": "VŨ TỘC GIA PHẢ",
            "subTitle": "Di Sản Đồng Bằng Sông Hồng • Nhân Hậu — Trí Tuệ",
            "hometown": "Đồng bằng sông Hồng, Việt Nam",
            "hoanhPhi": "Đức Lưu Quang (德 流 光)",
            "cauDoi": "Tổ công tông đức thiên niên thịnh — Tử hiếu tôn hiền vạn đại vinh",
        },
        "members": [],
        "funds": [],
        "hannom": [
            {
                "type": "Hoành Phi Từ Đường",
                "han": "德 流 光",
                "phonetic": "Đức Lưu Quang",
                "meaning": "Đức độ của tổ tiên tỏa sáng lưu truyền mãi tới muôn đời con cháu.",
            },
            {
                "type": "Câu Đối Đại Tự",
                "han": "祖 功 宗 德 千 年 盛 • 子 孝 孫 賢 萬 代 榮",
                "phonetic": "Tổ công tông đức thiên niên thịnh — Tử hiếu tôn hiền vạn đại vinh",
                "meaning": "Công đức tổ tiên ngàn năm hưng thịnh — Con cháu hiếu thảo hiền tài muôn đời vinh hiển.",
            },
        ],
        "chronicle": {
            "origin": (
                "Dòng họ Vũ (Võ) Việt Nam khởi nguồn từ Đức Thủy Tổ Vũ Hồn tại làng Mộ Trạch (Hải Dương), "
                "phát triển hưng thịnh khắp vùng Đồng bằng sông Hồng với truyền thống \"Nhân Hậu — Trí Tuệ\", "
                "hiếu học và trọng nghĩa tình.\n\n"
                "Quản trị viên (Admin) có thể chỉnh sửa trực tiếp để ghi chép nguồn gốc chi họ nhà mình."
            ),
            "rules": (
                "1. Con cháu nội ngoại lấy chữ Hiếu làm đầu, kính trên nhường dưới, giữ gìn đoàn kết gia tộc.\n"
                "2. Hằng năm vào ngày Giỗ Tổ (mùng 8 tháng Giêng Âm lịch), Tiết Thanh Minh và Lễ Chạp họ, "
                "con cháu thu xếp về Từ đường dâng hương tưởng niệm.\n"
                "3. Khuyến khích tinh thần hiếu học, đóng góp Quỹ Khuyến học – Khuyến tài để động viên thế hệ trẻ.\n"
                "4. Mọi thông tin gia phả được bảo mật 2 lớp (Mật khẩu Khách xem & Mật khẩu Admin). "
                "Chỉ Admin mới có quyền cập nhật hồ sơ, ảnh đại diện và tài chính dòng họ."
            ),
        },
    }


def normalize_app_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """Đảm bảo tương thích ngược với tệp JSON cũ và luôn có đủ securityConfig 2 lớp."""
    starter = get_empty_starter_data()
    if not isinstance(data, dict):
        return starter
    merged = {**starter, **data}
    if not isinstance(merged.get("members"), list):
        merged["members"] = []
    if not isinstance(merged.get("funds"), list):
        merged["funds"] = []
    if not isinstance(merged.get("hannom"), list):
        merged["hannom"] = starter["hannom"]
    if not isinstance(merged.get("clanInfo"), dict):
        merged["clanInfo"] = starter["clanInfo"]
    if not isinstance(merged.get("chronicle"), dict):
        merged["chronicle"] = starter["chronicle"]

    sec = merged.get("securityConfig") or {}
    # Tương thích ngược nếu nhập tệp JSON từ bản HTML cũ (dùng adminConfig)
    old_admin = merged.get("adminConfig") or {}
    if not sec.get("adminPasswordHash"):
        sec["adminPasswordHash"] = old_admin.get("passwordHash") or starter["securityConfig"]["adminPasswordHash"]
        sec["isDefaultAdmin"] = old_admin.get("isDefaultPassword", starter["securityConfig"]["isDefaultAdmin"])
    if not sec.get("viewerPasswordHash"):
        sec["viewerPasswordHash"] = starter["securityConfig"]["viewerPasswordHash"]
        sec["isDefaultViewer"] = starter["securityConfig"]["isDefaultViewer"]
    if "requireViewerPassword" not in sec:
        sec["requireViewerPassword"] = True
    merged["securityConfig"] = sec
    return merged


# ==================== 5. KẾT NỐI GITHUB CLOUD REST API (THUẦN STDLIB) ====================
def get_gh_config() -> Dict[str, Any]:
    if "gh_cfg" not in st.session_state:
        st.session_state.gh_cfg = {
            "owner": get_secret("GITHUB_OWNER", ""),
            "repo": get_secret("GITHUB_REPO", ""),
            "branch": get_secret("GITHUB_BRANCH", "main") or "main",
            "path": get_secret("GITHUB_PATH", "data/vutoc_giapha.json") or "data/vutoc_giapha.json",
            "token": get_secret("GITHUB_TOKEN", ""),
            "is_private": get_secret("GITHUB_PRIVATE", "").lower() in ("1", "true", "yes"),
        }
    return st.session_state.gh_cfg


def gh_api_request(
    url: str, method: str = "GET", token: str = "", payload: Optional[Dict[str, Any]] = None
) -> Tuple[bool, Any, str]:
    """Gọi GitHub REST API an toàn bằng urllib.request (không phụ thuộc thư viện ngoài)."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "VuToc-GiaPha-StreamlitCloud",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return True, json.loads(raw) if raw else {}, ""
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8")
            err_json = json.loads(err_body)
            err_msg = err_json.get("message", f"HTTP {e.code}")
        except Exception:
            err_msg = f"HTTP {e.code}: {err_body[:160]}"
        return False, None, err_msg
    except Exception as ex:
        return False, None, str(ex)


def pull_data_from_github(cfg: Dict[str, Any]) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    owner, repo = cfg.get("owner", "").strip(), cfg.get("repo", "").strip()
    branch = cfg.get("branch", "main").strip() or "main"
    path = cfg.get("path", "data/vutoc_giapha.json").strip() or "data/vutoc_giapha.json"
    token = cfg.get("token", "").strip()
    if not owner or not repo:
        return False, None, "Chưa cấu hình GitHub Owner / Repository."

    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(branch)}"
    ok, res, err = gh_api_request(url, "GET", token=token)
    if not ok:
        return False, None, err
    try:
        decoded_str = base64.b64decode(res["content"]).decode("utf-8")
        parsed = normalize_app_data(json.loads(decoded_str))
        return True, parsed, "Đồng bộ thành công từ GitHub Cloud."
    except Exception as ex:
        return False, None, f"Lỗi đọc nội dung JSON: {ex}"


def upload_avatar_bytes_to_github(
    cfg: Dict[str, Any], member_id: str, member_name: str, jpeg_bytes: bytes
) -> Tuple[bool, str, str, str]:
    """Đẩy ảnh đại diện nén JPEG lên assets/avatars/member_<id>.jpg trên GitHub Cloud."""
    owner, repo, token = cfg.get("owner", ""), cfg.get("repo", ""), cfg.get("token", "")
    branch = cfg.get("branch", "main") or "main"
    if not owner or not repo or not token:
        return False, "", "", "Thiếu thông tin Repo hoặc GitHub Token."

    repo_path = f"assets/avatars/member_{member_id}.jpg"
    api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(repo_path)}"
    sha = None
    ok_chk, ex_data, _ = gh_api_request(f"{api_url}?ref={urllib.parse.quote(branch)}", "GET", token=token)
    if ok_chk and isinstance(ex_data, dict):
        sha = ex_data.get("sha")

    body: Dict[str, Any] = {
        "message": f"Cập nhật ảnh đại diện thành viên {member_name}",
        "content": base64.b64encode(jpeg_bytes).decode("ascii"),
        "branch": branch,
    }
    if sha:
        body["sha"] = sha

    ok_put, _, err = gh_api_request(api_url, "PUT", token=token, payload=body)
    if not ok_put:
        return False, "", "", err
    raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{repo_path}?t={int(datetime.datetime.now().timestamp())}"
    return True, repo_path, raw_url, "Đã tải ảnh lên GitHub Cloud!"


def push_data_to_github(
    cfg: Dict[str, Any], data: Dict[str, Any], commit_msg: str = "Cập nhật Vũ Tộc Gia Phả"
) -> Tuple[bool, str]:
    """Đẩy toàn bộ ảnh đại diện chưa đồng bộ và file JSON gia phả lên GitHub Cloud."""
    owner, repo, token = cfg.get("owner", ""), cfg.get("repo", ""), cfg.get("token", "")
    branch = cfg.get("branch", "main") or "main"
    path = cfg.get("path", "data/vutoc_giapha.json") or "data/vutoc_giapha.json"
    if not owner or not repo or not token:
        return False, "Cần có đầy đủ Owner, Repository và GitHub Token (Contents: Read & Write)."

    # 1. Đẩy các ảnh đại diện đang lưu cục bộ dạng base64 lên thư mục assets/avatars/
    uploaded_cnt = 0
    for m in data.get("members", []):
        if m.get("avatarDataUrl") and not m.get("avatarSynced"):
            try:
                b64_part = m["avatarDataUrl"].split(",", 1)[1]
                jpeg_bytes = base64.b64decode(b64_part)
                ok_av, rpath, rurl, _ = upload_avatar_bytes_to_github(cfg, m["id"], m.get("fullName", ""), jpeg_bytes)
                if ok_av:
                    m["avatarRepoPath"] = rpath
                    m["avatarUrl"] = rurl
                    m["avatarSynced"] = True
                    st.session_state.avatar_cache[m["id"]] = m["avatarDataUrl"]
                    m.pop("avatarDataUrl", None)
                    uploaded_cnt += 1
            except Exception:
                pass

    # 2. Đẩy tệp JSON chính
    api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}"
    sha = None
    ok_chk, ex_data, _ = gh_api_request(f"{api_url}?ref={urllib.parse.quote(branch)}", "GET", token=token)
    if ok_chk and isinstance(ex_data, dict):
        sha = ex_data.get("sha")

    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    body: Dict[str, Any] = {
        "message": commit_msg or "Cập nhật Vũ Tộc Gia Phả",
        "content": base64.b64encode(json_str.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        body["sha"] = sha

    ok_put, _, err = gh_api_request(api_url, "PUT", token=token, payload=body)
    if not ok_put:
        return False, f"Lỗi Push GitHub: {err}"
    save_local_data(data)
    extra = f" (kèm {uploaded_cnt} ảnh đại diện)" if uploaded_cnt else ""
    return True, f"Đã đồng bộ dữ liệu{extra} lên GitHub Cloud thành công!"


def fetch_github_commits(cfg: Dict[str, Any], limit: int = 10) -> List[Dict[str, Any]]:
    owner, repo = cfg.get("owner", ""), cfg.get("repo", "")
    branch = cfg.get("branch", "main") or "main"
    path = cfg.get("path", "data/vutoc_giapha.json") or "data/vutoc_giapha.json"
    if not owner or not repo:
        return []
    url = (
        f"https://api.github.com/repos/{owner}/{repo}/commits"
        f"?path={urllib.parse.quote(path)}&sha={urllib.parse.quote(branch)}&per_page={limit}"
    )
    ok, res, _ = gh_api_request(url, "GET", token=cfg.get("token", ""))
    return res if ok and isinstance(res, list) else []


def restore_from_github_commit(cfg: Dict[str, Any], commit_sha: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    owner, repo = cfg.get("owner", ""), cfg.get("repo", "")
    path = cfg.get("path", "data/vutoc_giapha.json") or "data/vutoc_giapha.json"
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}?ref={commit_sha}"
    ok, res, err = gh_api_request(url, "GET", token=cfg.get("token", ""))
    if not ok:
        return False, None, err
    try:
        parsed = normalize_app_data(json.loads(base64.b64decode(res["content"]).decode("utf-8")))
        return True, parsed, "Đã khôi phục phiên bản cũ từ GitHub!"
    except Exception as ex:
        return False, None, str(ex)


def process_avatar_image(raw_bytes: bytes, size: int = 320, quality: int = 82) -> Tuple[bytes, str]:
    """Cắt vuông trung tâm & nén ảnh đại diện 320x320px JPEG (~25KB)."""
    if HAS_PIL:
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            img = ImageOps.exif_transpose(img).convert("RGB")
            w, h = img.size
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            img = img.crop((left, top, left + side, top + side))
            img = img.resize((size, size), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            out_bytes = buf.getvalue()
            return out_bytes, "data:image/jpeg;base64," + base64.b64encode(out_bytes).decode("ascii")
        except Exception:
            pass
    return raw_bytes, "data:image/jpeg;base64," + base64.b64encode(raw_bytes).decode("ascii")


def get_avatar_src(member: Dict[str, Any]) -> str:
    """Trả về nguồn ảnh (Data URL hoặc GitHub Raw URL), tự tải qua Token nếu là Private Repo."""
    if not member:
        return ""
    if member.get("avatarDataUrl"):
        return member["avatarDataUrl"]
    mid = member.get("id", "")
    if mid in st.session_state.avatar_cache:
        return st.session_state.avatar_cache[mid]
    cfg = get_gh_config()
    if cfg.get("is_private") and member.get("avatarRepoPath") and cfg.get("token"):
        url = (
            f"https://api.github.com/repos/{cfg['owner']}/{cfg['repo']}/contents/"
            f"{urllib.parse.quote(member['avatarRepoPath'])}?ref={urllib.parse.quote(cfg['branch'])}"
        )
        ok, res, _ = gh_api_request(url, "GET", token=cfg["token"])
        if ok and isinstance(res, dict) and res.get("content"):
            durl = "data:image/jpeg;base64," + res["content"].replace("\n", "")
            st.session_state.avatar_cache[mid] = durl
            return durl
    return member.get("avatarUrl", "")


# ==================== 6. LƯU TRỮ CỤC BỘ & KHỞI TẠO SESSION STATE ====================
def save_local_data(data: Dict[str, Any]) -> None:
    try:
        with open(LOCAL_BACKUP_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load_initial_data() -> Tuple[Dict[str, Any], str]:
    """Ưu tiên tải từ GitHub Cloud nếu đã cấu hình Secrets; nếu không dùng bản cục bộ hoặc khởi tạo trắng."""
    cfg = get_gh_config()
    if cfg.get("owner") and cfg.get("repo"):
        ok, remote_data, _ = pull_data_from_github(cfg)
        if ok and remote_data:
            save_local_data(remote_data)
            return remote_data, f"GitHub Cloud ({cfg['repo']})"

    if os.path.exists(LOCAL_BACKUP_FILE):
        try:
            with open(LOCAL_BACKUP_FILE, "r", encoding="utf-8") as f:
                return normalize_app_data(json.load(f)), "Lưu cục bộ"
        except Exception:
            pass

    return get_empty_starter_data(), "Khởi tạo mới"


def init_session_state() -> None:
    if "avatar_cache" not in st.session_state:
        st.session_state.avatar_cache = {}
    if "app_data" not in st.session_state:
        data, source = load_initial_data()
        st.session_state.app_data = data
        st.session_state.sync_status = source
    if "auth_role" not in st.session_state:
        # 'admin' | 'viewer' | None
        sec = st.session_state.app_data.get("securityConfig", {})
        st.session_state.auth_role = None if sec.get("requireViewerPassword", True) else "viewer"
    if "privacy_mode" not in st.session_state:
        st.session_state.privacy_mode = False
    if "selected_member_id" not in st.session_state:
        st.session_state.selected_member_id = ""
    if "editing_member_id" not in st.session_state:
        st.session_state.editing_member_id = None


def is_admin() -> bool:
    return st.session_state.get("auth_role") == "admin"


def mask_private(member: Dict[str, Any], value: str, kind: str = "text") -> str:
    if not value:
        return "—"
    if not st.session_state.get("privacy_mode") or not member.get("isAlive", True):
        return value
    s = str(value)
    if kind == "phone":
        return ("•" * max(0, len(s) - 3)) + s[-3:]
    if kind == "birth":
        return "••/••/" + s[-4:] if len(s) >= 4 else "••••"
    return "[Đã ẩn theo chế độ riêng tư]"


# ==================== 7. GIAO DIỆN NÂNG CẤP SƠN SON THẾP VÀNG — GIẤY DÓ BẮC BỘ ====================
def inject_heritage_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=Noto+Serif:ital,wght@0,500;0,700;1,500&family=Playfair+Display:wght@700;800&display=swap');

        :root {
            --paper: #FAF4E8;
            --paper-deep: #F2E7D3;
            --surface: #FFFDF8;
            --crimson: #7B1515;
            --crimson-dark: #540D0D;
            --gold: #C8932B;
            --gold-pale: #FCF3DD;
            --jade: #1F5B45;
            --ink: #221B17;
            --muted: #6C5F54;
            --border: #E2D2B8;
        }

        html, body, [class*="css"] {
            font-family: 'Be Vietnam Pro', sans-serif;
            color: var(--ink);
        }

        /* Nền giấy dó họa tiết nhẹ */
        .stApp {
            background-color: var(--paper);
            background-image:
                radial-gradient(rgba(200, 147, 43, 0.13) 1px, transparent 1px),
                linear-gradient(180deg, #FCF7EC 0%, #F7EFE0 100%);
            background-size: 26px 26px, 100% 100%;
        }

        /* Sidebar sang trọng tông giấy cổ */
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #F5ECDA 0%, #EFE2CA 100%);
            border-right: 2px solid rgba(200, 147, 43, 0.55);
        }

        /* Hoành Phi chính đầu trang */
        .hoanh-phi-banner {
            position: relative;
            background: linear-gradient(135deg, #641010 0%, #861B1B 48%, #590D0D 100%);
            border: 2.5px solid #D7A43B;
            border-radius: 20px;
            padding: 22px 26px;
            margin-bottom: 18px;
            box-shadow: 0 12px 28px rgba(84, 13, 13, 0.18), inset 0 0 0 4px rgba(252, 243, 221, 0.12);
            color: #FCF3DD;
            overflow: hidden;
        }
        .hoanh-phi-banner::before {
            content: "武";
            position: absolute;
            right: 24px;
            top: -12px;
            font-family: 'Noto Serif', serif;
            font-size: 130px;
            color: rgba(215, 164, 59, 0.11);
            pointer-events: none;
            line-height: 1;
        }
        .hp-badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 999px;
            background: rgba(215, 164, 59, 0.22);
            border: 1px solid rgba(215, 164, 59, 0.65);
            color: #FBE6B2;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            margin-bottom: 6px;
        }
        .hp-title {
            font-family: 'Playfair Display', 'Noto Serif', serif;
            font-size: clamp(1.55rem, 2.8vw, 2.25rem);
            font-weight: 800;
            color: #FFE9B3;
            margin: 0;
            letter-spacing: 0.02em;
            text-shadow: 0 2px 10px rgba(0, 0, 0, 0.28);
        }
        .hp-sub {
            font-size: 0.9rem;
            color: #F6E5C5;
            margin-top: 4px;
            opacity: 0.94;
        }
        .hp-couplet {
            margin-top: 12px;
            padding-top: 10px;
            border-top: 1px solid rgba(215, 164, 59, 0.35);
            font-family: 'Noto Serif', serif;
            font-style: italic;
            font-size: 0.88rem;
            color: #F7D88B;
        }

        /* Thẻ thống kê & nội dung chuẩn di sản */
        .heritage-card {
            background: var(--surface);
            border: 1.5px solid var(--border);
            border-radius: 16px;
            padding: 16px 18px;
            box-shadow: 0 4px 14px rgba(34, 27, 23, 0.05);
            margin-bottom: 12px;
        }
        .heritage-card-gold {
            background: linear-gradient(180deg, #FFFDF8 0%, #FCF4E2 100%);
            border: 1.8px solid #D4A13B;
            border-radius: 16px;
            padding: 16px 18px;
            box-shadow: 0 6px 18px rgba(123, 21, 21, 0.07);
            margin-bottom: 12px;
        }
        .metric-label {
            font-size: 12px;
            color: var(--muted);
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }
        .metric-value {
            font-family: 'Playfair Display', 'Noto Serif', serif;
            font-size: 1.8rem;
            font-weight: 800;
            margin-top: 4px;
            line-height: 1.1;
        }

        /* Cổng Bảo Mật 2 Lớp */
        .gate-wrapper {
            max-width: 560px;
            margin: 18px auto 8px auto;
            background: linear-gradient(180deg, #FFFDF9 0%, #FAF1DF 100%);
            border: 2.5px solid #C8932B;
            border-radius: 24px;
            padding: 28px 28px 18px 28px;
            box-shadow: 0 18px 42px rgba(84, 13, 13, 0.14);
            text-align: center;
        }
        .gate-seal {
            width: 72px;
            height: 72px;
            margin: 0 auto 12px auto;
            border-radius: 20px;
            background: linear-gradient(145deg, #8B1B1B, #590E0E);
            border: 2.5px solid #DFB04C;
            color: #FFE7AC;
            font-family: 'Noto Serif', serif;
            font-size: 38px;
            font-weight: 700;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 8px 20px rgba(123, 21, 21, 0.28);
        }

        /* Tùy chỉnh Tabs Streamlit đẹp mắt */
        .stTabs [data-baseweb="tab-list"] {
            gap: 6px;
            background: rgba(123, 21, 21, 0.07);
            padding: 6px;
            border-radius: 14px;
            border: 1px solid var(--border);
        }
        .stTabs [data-baseweb="tab"] {
            border-radius: 10px;
            padding: 8px 14px;
            font-weight: 600;
            color: var(--crimson);
        }
        .stTabs [aria-selected="true"] {
            background: linear-gradient(135deg, #7B1515, #991E1E) !important;
            color: #FFF4D6 !important;
            box-shadow: 0 3px 10px rgba(123, 21, 21, 0.25);
        }

        /* Nút bấm chính */
        div.stButton > button[kind="primary"] {
            background: linear-gradient(135deg, #851818, #631010);
            border: 1.5px solid #D4A13B;
            color: #FFF5DC;
            border-radius: 12px;
            font-weight: 700;
        }
        div.stButton > button[kind="primary"]:hover {
            background: linear-gradient(135deg, #9C1F1F, #741414);
            color: #FFFFFF;
        }
        div.stButton > button {
            border-radius: 12px;
            font-weight: 600;
        }

        /* Ẩn footer mặc định Streamlit để trang gọn gàng như Web App riêng */
        #MainMenu { visibility: hidden; }
        footer { visibility: hidden; }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ==================== 8. MÀN HÌNH CỔNG BẢO MẬT 2 LỚP (KHÁCH XEM & ADMIN) ====================
def render_security_gate() -> None:
    clan = st.session_state.app_data.get("clanInfo", {})
    sec = st.session_state.app_data.get("securityConfig", {})

    st.markdown(
        f"""
        <div class="gate-wrapper">
            <div class="gate-seal">武</div>
            <div class="hp-badge" style="background:#7B1515;color:#FFE7AC;border-color:#C8932B;">Cổng Từ Đường Bảo Mật 2 Lớp</div>
            <h1 style="font-family:'Playfair Display',serif;color:#7B1515;font-size:1.85rem;margin:6px 0 4px 0;">
                {esc(clan.get("name", "VŨ TỘC GIA PHẢ"))}
            </h1>
            <p style="color:#6C5F54;font-size:0.9rem;margin-bottom:8px;">
                {esc(clan.get("subTitle", "Di Sản Đồng Bằng Sông Hồng • Nhân Hậu — Trí Tuệ"))}
            </p>
            <p style="font-family:'Noto Serif',serif;font-style:italic;color:#9A6F18;font-size:0.86rem;margin-bottom:0;">
                “{esc(clan.get("hoanhPhi", "Đức Lưu Quang"))}”
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, col_center, _ = st.columns([1, 2.1, 1])
    with col_center:
        mode = st.radio(
            "Chọn tư cách truy cập",
            ["👁️ Khách / Thành viên Dòng họ (Chỉ xem)", "👑 Quản trị viên Hội đồng Gia tộc (Admin)"],
            horizontal=True,
        )
        with st.form("gate_login_form", clear_on_submit=False):
            is_admin_pick = mode.startswith("👑")
            pwd = st.text_input(
                "Nhập Mật khẩu Quản trị viên (Admin)" if is_admin_pick else "Nhập Mật khẩu Thành viên / Khách xem",
                type="password",
                placeholder="Nhập mật khẩu dòng họ...",
            )
            submitted = st.form_submit_button("🔓 Mở Cổng Gia Phả", type="primary", use_container_width=True)

        if submitted:
            h = sha256_hash(pwd)
            admin_h = sec.get("adminPasswordHash", sha256_hash(DEFAULT_ADMIN_PASS))
            viewer_h = sec.get("viewerPasswordHash", sha256_hash(DEFAULT_VIEWER_PASS))

            if is_admin_pick:
                if h == admin_h:
                    st.session_state.auth_role = "admin"
                    st.toast("Đăng nhập Quản trị viên (Admin) thành công!", icon="👑")
                    st.rerun()
                else:
                    st.error("Mật khẩu Quản trị viên (Admin) không chính xác.")
            else:
                # Cho phép dùng mật khẩu khách xem (hoặc mật khẩu admin cũng mở được)
                if h == viewer_h:
                    st.session_state.auth_role = "viewer"
                    st.toast("Chào mừng con cháu dòng họ truy cập Gia phả!", icon="🙏")
                    st.rerun()
                elif h == admin_h:
                    st.session_state.auth_role = "admin"
                    st.toast("Đã nhận diện mật khẩu Admin — mở toàn quyền quản trị!", icon="👑")
                    st.rerun()
                else:
                    st.error("Mật khẩu Khách xem chưa đúng. Vui lòng liên hệ Ban Khánh Tiết / Trưởng họ.")

        # Hiển thị gợi ý mật khẩu mặc định chỉ khi Admin chưa đổi mật khẩu khởi tạo
        if sec.get("isDefaultViewer") or sec.get("isDefaultAdmin"):
            hints = []
            if sec.get("isDefaultViewer"):
                hints.append(f"Mật khẩu Khách xem mặc định: **`{DEFAULT_VIEWER_PASS}`**")
            if sec.get("isDefaultAdmin"):
                hints.append(f"Mật khẩu Admin mặc định: **`{DEFAULT_ADMIN_PASS}`**")
            st.info(
                "💡 **Thiết lập lần đầu:** " + "  |  ".join(hints)
                + "\n\nSau khi đăng nhập Admin, hãy vào tab **☁️ Bảo Mật & GitHub** để đổi cả 2 mật khẩu riêng cho dòng họ rồi bấm **Push lên GitHub Cloud**."
            )


# ==================== 9. THUẬT TOÁN VẼ PHẢ ĐỒ SVG TƯƠNG TÁC (PAN/ZOOM/MINIMAP) ====================
def build_interactive_svg_html(members: List[Dict[str, Any]], orientation: str = "vertical") -> str:
    """Tạo thành phần Phả Đồ SVG tương tác mượt mà (kéo thả, phóng to/thu nhỏ, Minimap, ảnh đại diện)."""
    node_w, node_h = 232, 92
    gap_x = 34 if orientation == "vertical" else 76
    gap_y = 72 if orientation == "vertical" else 28

    by_id = {m["id"]: m for m in members}
    children_map: Dict[str, List[Dict[str, Any]]] = {}
    for m in members:
        pid = m.get("parentId")
        key = pid if (pid and pid in by_id and pid != m["id"]) else "__ROOT__"
        children_map.setdefault(key, []).append(m)

    roots = sorted(children_map.get("__ROOT__", []), key=lambda x: x.get("generation", 1))
    nodes: List[Dict[str, Any]] = []
    edges: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    visited = set()
    cursor = [0.0]

    def layout_subtree(member: Dict[str, Any], depth: int) -> Optional[Dict[str, Any]]:
        if member["id"] in visited:
            return None
        visited.add(member["id"])
        kids = [c for c in children_map.get(member["id"], []) if c["id"] not in visited]
        child_nodes = []
        if not kids:
            pos_primary = cursor[0]
            cursor[0] += (node_w + gap_x) if orientation == "vertical" else (node_h + gap_y)
        else:
            for k in kids:
                cn = layout_subtree(k, depth + 1)
                if cn:
                    child_nodes.append(cn)
            if child_nodes:
                if orientation == "vertical":
                    pos_primary = (child_nodes[0]["x"] + child_nodes[-1]["x"]) / 2.0
                else:
                    pos_primary = (child_nodes[0]["y"] + child_nodes[-1]["y"]) / 2.0
            else:
                pos_primary = cursor[0]
                cursor[0] += (node_w + gap_x) if orientation == "vertical" else (node_h + gap_y)

        x = pos_primary if orientation == "vertical" else depth * (node_w + gap_x)
        y = depth * (node_h + gap_y) if orientation == "vertical" else pos_primary
        n_obj = {"member": member, "x": x, "y": y, "w": node_w, "h": node_h}
        nodes.append(n_obj)
        for cn in child_nodes:
            edges.append((n_obj, cn))
        return n_obj

    for r in roots:
        layout_subtree(r, 0)
    for m in members:
        if m["id"] not in visited:
            layout_subtree(m, 0)

    if not nodes:
        min_x, min_y, max_x, max_y = 0, 0, 400, 200
    else:
        min_x = min(n["x"] for n in nodes)
        min_y = min(n["y"] for n in nodes)
        max_x = max(n["x"] + n["w"] for n in nodes)
        max_y = max(n["y"] + n["h"] for n in nodes)
    bw = max(max_x - min_x, 1)
    bh = max(max_y - min_y, 1)

    defs_parts = []
    edge_parts = []
    node_parts = []
    mini_parts = []
    search_index = []

    for f, t in edges:
        if orientation == "vertical":
            x1, y1 = f["x"] + f["w"] / 2, f["y"] + f["h"]
            x2, y2 = t["x"] + t["w"] / 2, t["y"]
            mid = (y1 + y2) / 2
            d = f"M {x1} {y1} L {x1} {mid} L {x2} {mid} L {x2} {y2}"
        else:
            x1, y1 = f["x"] + f["w"], f["y"] + f["h"] / 2
            x2, y2 = t["x"], t["y"] + t["h"] / 2
            mid = (x1 + x2) / 2
            d = f"M {x1} {y1} L {mid} {y1} L {mid} {y2} L {x2} {y2}"
        is_thua_tu = t["member"].get("roleType") == "Thừa tự"
        stroke = "#7E22CE" if is_thua_tu else "#C8932B"
        dash = ' stroke-dasharray="6,4"' if is_thua_tu else ""
        edge_parts.append(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="2.2"{dash} />')

    for n in nodes:
        m = n["member"]
        mid = m["id"]
        is_alive = m.get("isAlive", True)
        role_type = m.get("roleType", "Thứ nam")
        stroke_col = "#B8860B" if role_type == "Đích tôn" else ("#7B1515" if not is_alive else "#D2C0A4")
        header_col = "#1F5B45" if is_alive else "#7B1515"
        av_src = get_avatar_src(m)
        defs_parts.append(f'<clipPath id="clip-{esc(mid)}"><circle cx="30" cy="57" r="20" /></clipPath>')

        spouses = m.get("spouses") or []
        spouse_txt = " • ".join(
            f"{'Chính' if s.get('role') == 'Chính thất' else 'Kế' if s.get('role') == 'Kế thất' else 'Thứ' if s.get('role') == 'Thứ thất' else 'Phu'}: {s.get('name', '')}"
            for s in spouses
        )
        if is_alive:
            life_txt = f"SN: {mask_private(m, m.get('birthDate', ''), 'birth')}" if m.get("birthDate") else "Đang tại thế"
        else:
            ld = m.get("deathLunarDay") or 0
            lm = m.get("deathLunarMonth") or 0
            gio = f" (Giỗ {ld}/{lm} ÂL)" if ld and lm else ""
            life_txt = f"{m.get('birthDate') or '?'} – {m.get('deathDate') or '?'}{gio}"

        name_disp = m.get("fullName", "")
        if len(name_disp) > 19:
            name_disp = name_disp[:18] + "…"
        sub_disp = spouse_txt if spouse_txt else role_type
        if len(sub_disp) > 25:
            sub_disp = sub_disp[:24] + "…"

        av_svg = (
            f'<image href="{esc(av_src)}" x="10" y="37" width="40" height="40" preserveAspectRatio="xMidYMid slice" clip-path="url(#clip-{esc(mid)})" />'
            if av_src
            else f'<text x="30" y="61" text-anchor="middle" fill="#7B1515" font-size="12.5" font-weight="700" font-family="Noto Serif, serif">{esc(get_initials(m.get("fullName", "")))}</text>'
        )

        node_parts.append(
            f'''
            <g id="node-{esc(mid)}" transform="translate({n["x"]}, {n["y"]})" class="tree-node">
                <rect class="hl-ring" x="-6" y="-6" width="{n["w"] + 12}" height="{n["h"] + 12}" rx="17" fill="none" stroke="#7B1515" stroke-width="0" opacity="0" />
                <rect width="{n["w"]}" height="{n["h"]}" rx="13" fill="#FFFDF8" stroke="{stroke_col}" stroke-width="{'2.4' if role_type == 'Đích tôn' else '1.5'}" filter="drop-shadow(0 3px 6px rgba(34,27,23,0.09))" />
                <path d="M 0 13 Q 0 0 13 0 L {n["w"] - 13} 0 Q {n["w"]} 0 {n["w"]} 13 L {n["w"]} 24 L 0 24 Z" fill="{header_col}" />
                <text x="11" y="16" fill="#FCF3DD" font-size="10" font-weight="700" font-family="Be Vietnam Pro, sans-serif">ĐỜI {to_roman(m.get("generation", 1))} • {esc(m.get("branch", "Đại Tông")).upper()}</text>
                <circle cx="{n["w"] - 13}" cy="12" r="4.2" fill="{' #4ADE80' if is_alive else '#FCD34D'}" />
                <circle cx="30" cy="57" r="21.5" fill="#FCF3DD" stroke="{stroke_col}" stroke-width="1.8" />
                {av_svg}
                <text x="58" y="46" fill="#221B17" font-size="13" font-weight="700" font-family="Noto Serif, serif">{esc(name_disp)}</text>
                <text x="58" y="63" fill="#6C5F54" font-size="10.2" font-family="Be Vietnam Pro, sans-serif">{esc(life_txt)}</text>
                <text x="58" y="79" fill="#7B1515" font-size="9.8" font-weight="600" font-family="Be Vietnam Pro, sans-serif">{esc(sub_disp)}</text>
            </g>
            '''
        )
        mini_parts.append(
            f'<rect x="{n["x"]}" y="{n["y"]}" width="{n["w"]}" height="{n["h"]}" rx="10" fill="{header_col}" opacity="0.85" />'
        )
        search_index.append({"id": mid, "name": m.get("fullName", ""), "cx": n["x"] + n["w"] / 2, "cy": n["y"] + n["h"] / 2})

    options_html = "".join(f'<option value="{esc(item["name"])}"></option>' for item in search_index)
    search_json = json.dumps(search_index, ensure_ascii=False)

    return f"""
    <!DOCTYPE html>
    <html lang="vi">
    <head>
      <meta charset="UTF-8" />
      <link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@500;600;700&family=Noto+Serif:wght@600;700&display=swap" rel="stylesheet" />
      <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
          font-family: 'Be Vietnam Pro', sans-serif;
          background: #FFFDF8;
          overflow: hidden;
          user-select: none;
        }}
        .wrap {{
          position: relative;
          width: 100%;
          height: 540px;
          border: 2px solid #DFC8A2;
          border-radius: 18px;
          overflow: hidden;
          background-color: #FFFDF8;
          background-image: radial-gradient(#DFD1B8 1px, transparent 1px);
          background-size: 22px 22px;
        }}
        .toolbar {{
          position: absolute;
          top: 12px; left: 12px; right: 12px;
          z-index: 10;
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          gap: 8px;
          pointer-events: none;
        }}
        .pill {{
          pointer-events: auto;
          background: rgba(255, 253, 248, 0.94);
          border: 1px solid #DFC8A2;
          border-radius: 12px;
          padding: 6px 10px;
          display: flex;
          align-items: center;
          gap: 10px;
          font-size: 11.5px;
          box-shadow: 0 3px 10px rgba(34,27,23,0.08);
        }}
        .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; margin-right: 4px; }}
        .ctrl-btn {{
          border: 1px solid #DFC8A2;
          background: #FAF4E8;
          color: #221B17;
          border-radius: 8px;
          padding: 4px 9px;
          font-weight: 700;
          cursor: pointer;
          font-size: 12px;
        }}
        .ctrl-btn:hover {{ background: #FCF3DD; border-color: #C8932B; color: #7B1515; }}
        .search-input {{
          border: 1px solid #DFC8A2;
          background: #FAF4E8;
          border-radius: 8px;
          padding: 5px 9px;
          font-size: 12px;
          width: 175px;
          outline: none;
        }}
        .search-input:focus {{ border-color: #7B1515; }}
        svg#main-svg {{ width: 100%; height: 100%; cursor: grab; touch-action: none; }}
        svg#main-svg:active {{ cursor: grabbing; }}
        .minimap {{
          position: absolute;
          bottom: 12px; right: 12px;
          width: 175px; height: 110px;
          background: rgba(255, 253, 248, 0.95);
          border: 1.5px solid #C8932B;
          border-radius: 12px;
          overflow: hidden;
          box-shadow: 0 4px 12px rgba(0,0,0,0.12);
        }}
        .mini-hdr {{
          background: #FCF3DD;
          border-bottom: 1px solid #E2D2B8;
          padding: 3px 8px;
          font-size: 9.5px;
          font-weight: 700;
          color: #7B1515;
          display: flex;
          justify-content: space-between;
        }}
        @keyframes pulseHL {{
          0%, 100% {{ stroke-width: 3.5; opacity: 0.95; }}
          50% {{ stroke-width: 7; opacity: 0.4; }}
        }}
        .hl-active {{ animation: pulseHL 1.2s ease-in-out infinite; }}
      </style>
    </head>
    <body>
      <div class="wrap">
        <div class="toolbar">
          <div class="pill">
            <span><span class="dot" style="background:#1F5B45"></span>Tại thế</span>
            <span><span class="dot" style="background:#7B1515"></span>Đã khuất</span>
            <span><span style="display:inline-block;width:14px;border-top:2px solid #C8932B;vertical-align:middle;margin-right:4px"></span>Trực hệ</span>
            <span><span style="display:inline-block;width:14px;border-top:2px dashed #7E22CE;vertical-align:middle;margin-right:4px"></span>Thừa tự</span>
          </div>
          <div class="pill">
            <input class="search-input" list="m-list" placeholder="Tìm nhanh thành viên..." oninput="jumpByName(this.value)" />
            <datalist id="m-list">{options_html}</datalist>
            <button class="ctrl-btn" onclick="zoom(0.85)">−</button>
            <button class="ctrl-btn" onclick="fitView()">Vừa khung</button>
            <button class="ctrl-btn" onclick="zoom(1.18)">＋</button>
          </div>
        </div>

        <svg id="main-svg">
          <defs>{"".join(defs_parts)}</defs>
          <g id="vp">{"".join(edge_parts)}{"".join(node_parts)}</g>
        </svg>

        <div class="minimap">
          <div class="mini-hdr"><span>BẢN ĐỒ THU NHỎ</span><span>{len(nodes)} người</span></div>
          <svg viewBox="{min_x - 24} {min_y - 24} {bw + 48} {bh + 48}" style="width:100%;height:calc(100% - 20px);">
            {"".join(mini_parts)}
          </svg>
        </div>
      </div>

      <script>
        const bounds = {{ minX: {min_x}, minY: {min_y}, w: {bw}, h: {bh} }};
        const searchIndex = {search_json};
        const svg = document.getElementById('main-svg');
        const vp = document.getElementById('vp');
        let tf = {{ x: 40, y: 50, s: 0.9 }};

        function applyTf() {{
          vp.setAttribute('transform', `translate(${{tf.x}}, ${{tf.y}}) scale(${{tf.s}})`);
        }}
        function fitView() {{
          const r = svg.getBoundingClientRect();
          const pad = 54;
          tf.s = Math.min(1.05, Math.max(0.28, Math.min((r.width - pad*2)/bounds.w, (r.height - pad*2)/bounds.h)));
          tf.x = (r.width - bounds.w * tf.s)/2 - bounds.minX * tf.s;
          tf.y = Math.max(46, (r.height - bounds.h * tf.s)/2 - bounds.minY * tf.s);
          applyTf();
        }}
        function zoom(f) {{
          const r = svg.getBoundingClientRect();
          const cx = r.width / 2, cy = r.height / 2;
          const ns = Math.min(2.2, Math.max(0.22, tf.s * f));
          const ratio = ns / tf.s;
          tf.x = cx - (cx - tf.x) * ratio;
          tf.y = cy - (cy - tf.y) * ratio;
          tf.s = ns;
          applyTf();
        }}
        function jumpByName(val) {{
          const item = searchIndex.find(x => x.name.toLowerCase() === val.trim().toLowerCase());
          if (!item) return;
          document.querySelectorAll('.hl-ring').forEach(el => {{ el.classList.remove('hl-active'); el.setAttribute('opacity', '0'); }});
          const g = document.getElementById('node-' + item.id);
          if (g) {{
            const ring = g.querySelector('.hl-ring');
            if (ring) {{ ring.classList.add('hl-active'); ring.setAttribute('opacity', '1'); }}
          }}
          const r = svg.getBoundingClientRect();
          tf.s = 1.0;
          tf.x = r.width / 2 - item.cx;
          tf.y = r.height / 2 - item.cy;
          applyTf();
        }}

        let drag = false, sx = 0, sy = 0;
        svg.addEventListener('mousedown', e => {{ drag = true; sx = e.clientX - tf.x; sy = e.clientY - tf.y; }});
        window.addEventListener('mousemove', e => {{ if (!drag) return; tf.x = e.clientX - sx; tf.y = e.clientY - sy; applyTf(); }});
        window.addEventListener('mouseup', () => {{ drag = false; }});
        svg.addEventListener('wheel', e => {{ e.preventDefault(); zoom(e.deltaY < 0 ? 1.1 : 0.9); }}, {{ passive: false }});
        svg.addEventListener('touchstart', e => {{ if (e.touches.length === 1) {{ drag = true; sx = e.touches[0].clientX - tf.x; sy = e.touches[0].clientY - tf.y; }} }}, {{ passive: true }});
        svg.addEventListener('touchmove', e => {{ if (drag && e.touches.length === 1) {{ tf.x = e.touches[0].clientX - sx; tf.y = e.touches[0].clientY - sy; applyTf(); }} }}, {{ passive: true }});
        svg.addEventListener('touchend', () => {{ drag = false; }});
        window.addEventListener('load', fitView);
        setTimeout(fitView, 60);
      </script>
    </body>
    </html>
    """


# ==================== 10. THUẬT TOÁN TRA CỨU XƯNG HÔ & NGŨ PHỤC BẮC BỘ ====================
def compute_kinship(members: List[Dict[str, Any]], id_a: str, id_b: str) -> Dict[str, str]:
    by_id = {m["id"]: m for m in members}
    if id_a == id_b or id_a not in by_id or id_b not in by_id:
        return {"error": "Hãy chọn 2 thành viên khác nhau để đối chiếu vai vế."}

    def ancestor_chain(mid: str) -> List[Dict[str, Any]]:
        chain, seen, cur = [], set(), by_id.get(mid)
        while cur and cur["id"] not in seen:
            chain.append(cur)
            seen.add(cur["id"])
            cur = by_id.get(cur.get("parentId"))
        return chain

    ca, cb = ancestor_chain(id_a), ancestor_chain(id_b)
    lca, da, db = None, 0, 0
    for i, node_a in enumerate(ca):
        for j, node_b in enumerate(cb):
            if node_a["id"] == node_b["id"]:
                lca, da, db = node_a, i, j
                break
        if lca:
            break

    if not lca:
        return {"error": "Chưa tìm thấy Tổ tiên chung trực hệ giữa hai người (cần nối chung Cha/Mẹ về Thủy Tổ)."}

    A, B = by_id[id_a], by_id[id_b]
    diff = da - db
    if db == 0:
        call = (
            ("Cha / Bố" if B.get("gender") == "Nam" else "Mẹ") if da == 1
            else "Ông / Bà nội" if da == 2
            else "Cụ" if da == 3
            else "Kỵ" if da == 4
            else f"Tổ đời trên ({da} bậc)"
        )
    elif da == 0:
        call = "Con" if db == 1 else "Cháu nội" if db == 2 else "Chắt" if db == 3 else "Chút" if db == 4 else f"Hậu duệ ({db} bậc)"
    elif diff == 0:
        call = "Anh / Chị / Em " + ("ruột" if da == 1 else "con chú con bác" if da == 2 else f"họ đời thứ {da}")
    elif diff == 1:
        call = "Bác / Chú" if B.get("gender") == "Nam" else "Cô"
    elif diff == -1:
        call = "Cháu"
    elif diff == 2:
        call = "Ông chú / Ông bác" if B.get("gender") == "Nam" else "Bà cô"
    elif diff == -2:
        call = "Cháu (kém 2 bậc)"
    else:
        call = f"Bề trên hơn {diff} bậc" if diff > 0 else f"Bề dưới kém {abs(diff)} bậc"

    steps = max(da, db)
    ngu_phuc = (
        "Bậc 1–2 (Trảm thôi / Tư thôi — Ruột thịt trực hệ)" if steps <= 1
        else "Bậc 3 (Đại công — Chú bác, anh em con chú bác)" if steps == 2
        else "Bậc 4 (Tiểu công — Trong phạm vi 4 đời)" if steps == 3
        else "Bậc 5 (Ty ma — Đời thứ 5, cuối Ngũ phục)" if steps == 4
        else "Ngoài Ngũ phục (Họ xa trên 5 đời — miễn để tang theo cổ lệ)"
    )
    return {
        "lca": f"{lca['fullName']} (Đời {to_roman(lca.get('generation', 1))})",
        "call": f"{A['fullName']} gọi {B['fullName']} là {call}",
        "nguphuc": ngu_phuc,
    }


# ==================== 11. CÁC PHÂN HỆ CHÍNH CỦA ỨNG DỤNG ====================
def render_sidebar() -> None:
    data = st.session_state.app_data
    clan = data.get("clanInfo", {})
    admin = is_admin()
    cfg = get_gh_config()

    with st.sidebar:
        st.markdown(
            f"""
            <div style="text-align:center;padding:12px 8px;border-bottom:1.5px solid #D4A13B;margin-bottom:12px;">
                <div style="width:54px;height:54px;margin:0 auto 8px auto;border-radius:15px;background:#7B1515;border:2px solid #D7A43B;color:#FFE7AC;font-family:'Noto Serif',serif;font-size:28px;font-weight:700;display:flex;align-items:center;justify-content:center;">武</div>
                <div style="font-family:'Playfair Display',serif;font-weight:800;color:#7B1515;font-size:1.05rem;">{esc(clan.get("name", "VŨ TỘC GIA PHẢ"))}</div>
                <div style="font-size:11px;color:#6C5F54;margin-top:2px;">{esc(clan.get("hometown", ""))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Thẻ trạng thái phân quyền
        if admin:
            st.success("👑 **Quyền hiện tại:** Quản trị viên (Admin)\n\nToàn quyền thêm/sửa/xóa, chụp ảnh & đẩy GitHub Cloud.")
        else:
            st.info("👁️ **Quyền hiện tại:** Khách / Thành viên Xem\n\nChế độ Chỉ Xem bảo vệ dữ liệu dòng họ.")

        # Chế độ ẩn thông tin người đang sống
        st.session_state.privacy_mode = st.toggle(
            "🔒 Ẩn SĐT & địa chỉ người còn sống",
            value=st.session_state.privacy_mode,
        )

        st.markdown("---")
        st.caption(f"☁️ Nguồn dữ liệu: **{st.session_state.get('sync_status', 'Lưu cục bộ')}**")
        st.caption(f"👥 Nhân khẩu: **{len(data['members'])}** • 💰 Phiếu quỹ: **{len(data['funds'])}**")

        # Nút Push nhanh cho Admin nếu đã kết nối GitHub
        if admin and cfg.get("owner") and cfg.get("repo") and cfg.get("token"):
            if st.button("⬆️ Đẩy nhanh lên GitHub Cloud", type="primary", use_container_width=True):
                with st.spinner("Đang đẩy dữ liệu & ảnh đại diện lên GitHub..."):
                    ok, msg = push_data_to_github(cfg, st.session_state.app_data)
                if ok:
                    st.session_state.sync_status = f"GitHub Cloud ({cfg['repo']})"
                    st.success(msg)
                else:
                    st.error(msg)

        # Nâng cấp phiên Khách -> Admin hoặc Đăng xuất
        st.markdown("---")
        if not admin:
            with st.expander("👑 Nâng quyền lên Quản trị viên (Admin)"):
                with st.form("upgrade_admin_form"):
                    ap = st.text_input("Mật khẩu Admin", type="password")
                    if st.form_submit_button("Mở quyền Admin", use_container_width=True):
                        sec = data.get("securityConfig", {})
                        if sha256_hash(ap) == sec.get("adminPasswordHash", sha256_hash(DEFAULT_ADMIN_PASS)):
                            st.session_state.auth_role = "admin"
                            st.toast("Đã chuyển sang chế độ Quản trị viên!", icon="👑")
                            st.rerun()
                        else:
                            st.error("Mật khẩu Admin chưa đúng.")

        if st.button("🚪 Khóa Cổng / Đăng xuất", use_container_width=True):
            st.session_state.auth_role = None
            st.rerun()


def render_member_editor(edit_member: Optional[Dict[str, Any]] = None, default_parent_id: str = "") -> None:
    """Form thêm/sửa thành viên kèm chụp ảnh Camera trực tiếp (Chỉ dành cho Admin)."""
    data = st.session_state.app_data
    members = data["members"]
    is_founder = len(members) == 0 and edit_member is None

    st.markdown(
        f"### {'🏛️ Khởi Tạo Thủy Tổ (Đời Thứ 1)' if is_founder else ('✏️ Chỉnh Sửa: ' + edit_member['fullName']) if edit_member else '➕ Thêm Thành Viên Mới'}"
    )

    # Khối chụp ảnh đại diện bằng Camera hoặc Tải ảnh từ thiết bị
    av_col1, av_col2 = st.columns([1, 2.2])
    with av_col1:
        cur_av = get_avatar_src(edit_member) if edit_member else ""
        if cur_av:
            st.image(cur_av, width=130, caption="Ảnh hiện tại")
        else:
            st.markdown(
                '<div style="width:120px;height:120px;border-radius:999px;background:#FCF3DD;border:2.5px solid #C8932B;display:flex;align-items:center;justify-content:center;font-family:\'Noto Serif\',serif;font-size:38px;color:#7B1515;font-weight:700;">武</div>',
                unsafe_allow_html=True,
            )

    with av_col2:
        av_mode = st.radio(
            "Ảnh đại diện (tự cắt vuông 320×320px & lưu lên GitHub Cloud)",
            ["Giữ nguyên / Không đổi", "📸 Chụp trực tiếp bằng Camera", "🖼️ Tải ảnh từ máy / điện thoại", "🗑️ Xóa ảnh đại diện"],
            horizontal=True,
            key=f"av_mode_{edit_member['id'] if edit_member else 'new'}",
        )
        captured_img = None
        if av_mode == "📸 Chụp trực tiếp bằng Camera":
            captured_img = st.camera_input("Chụp chân dung thành viên", key=f"cam_{edit_member['id'] if edit_member else 'new'}")
        elif av_mode == "🖼️ Tải ảnh từ máy / điện thoại":
            captured_img = st.file_uploader("Chọn tệp ảnh JPG/PNG", type=["jpg", "jpeg", "png", "webp"], key=f"upl_{edit_member['id'] if edit_member else 'new'}")

    # Danh sách cha/mẹ trực hệ
    parent_choices = [("", "-- Thủy tổ / Gốc chi --")] + [
        (m["id"], f"Đời {to_roman(m.get('generation', 1))} — {m['fullName']} ({m.get('branch', '')})")
        for m in sorted(members, key=lambda x: x.get("generation", 1))
        if not edit_member or m["id"] != edit_member["id"]
    ]
    parent_ids = [x[0] for x in parent_choices]
    parent_labels = {x[0]: x[1] for x in parent_choices}
    cur_pid = edit_member.get("parentId", "") if edit_member else default_parent_id
    pid_idx = parent_ids.index(cur_pid) if cur_pid in parent_ids else 0

    parent_obj = next((m for m in members if m["id"] == cur_pid), None)
    default_gen = (
        1 if is_founder
        else edit_member.get("generation", 1) if edit_member
        else (parent_obj.get("generation", 1) + 1 if parent_obj else 1)
    )
    branches = ["Đại Tông", "Chi Giáp", "Chi Ất", "Chi Bính", "Chi Đinh"]
    cur_branch = edit_member.get("branch", "Đại Tông") if edit_member else ("Đại Tông" if is_founder else (parent_obj.get("branch", "Chi Giáp") if parent_obj else "Chi Giáp"))
    if cur_branch not in branches:
        branches.append(cur_branch)

    roles = ["Đích tôn", "Thứ nam", "Nữ tộc", "Thừa tự"]
    cur_role = edit_member.get("roleType", "Thứ nam") if edit_member else ("Đích tôn" if is_founder else "Thứ nam")

    with st.form(f"member_form_{edit_member['id'] if edit_member else 'new'}"):
        c1, c2 = st.columns(2)
        with c1:
            full_name = st.text_input("Họ và tên *", value=edit_member.get("fullName", "") if edit_member else "")
            parent_id = st.selectbox("Cha / Mẹ trực hệ", parent_ids, index=pid_idx, format_func=lambda x: parent_labels[x])
            generation = st.number_input("Đời thứ *", min_value=1, max_value=40, value=int(default_gen))
            branch = st.selectbox("Chi / Phái", branches, index=branches.index(cur_branch))
            role_type = st.selectbox("Vai vế Bắc Bộ", roles, index=roles.index(cur_role) if cur_role in roles else 1)
            gender = st.selectbox("Giới tính", ["Nam", "Nữ"], index=0 if (not edit_member or edit_member.get("gender") == "Nam") else 1)
            is_alive = st.selectbox("Tình trạng", [True, False], index=0 if (edit_member.get("isAlive", True) if edit_member else not is_founder) else 1, format_func=lambda x: "Đang tại thế" if x else "Đã khuất")
            taboo_name = st.text_input("Tên Húy", value=edit_member.get("tabooName", "") if edit_member else "")
            courtesy_name = st.text_input("Tên Tự / Tên Hiệu", value=edit_member.get("courtesyName", "") if edit_member else "")
        with c2:
            title = st.text_input("Chức sắc / Học vị / Nghề nghiệp", value=edit_member.get("title", "") if edit_member else "")
            first_spouse = (edit_member.get("spouses") or [{}])[0].get("name", "") if edit_member else ""
            spouse_name = st.text_input("Vợ / Chồng (Chính thất / Phu quân)", value=first_spouse)
            birth_date = st.text_input("Ngày / Năm sinh", value=edit_member.get("birthDate", "") if edit_member else "", placeholder="vd: 1955 hoặc 12/05/1988")
            death_date = st.text_input("Năm mất (nếu đã khuất)", value=edit_member.get("deathDate", "") if edit_member else "")
            d1, d2 = st.columns(2)
            with d1:
                lunar_day = st.number_input("Ngày Giỗ ÂL", min_value=0, max_value=30, value=int(edit_member.get("deathLunarDay", 0) or 0) if edit_member else 0)
            with d2:
                lunar_month = st.number_input("Tháng Giỗ ÂL", min_value=0, max_value=12, value=int(edit_member.get("deathLunarMonth", 0) or 0) if edit_member else 0)
            phone = st.text_input("Số điện thoại", value=edit_member.get("phone", "") if edit_member else "")
            address = st.text_input("Địa chỉ / Quê quán", value=edit_member.get("address", "") if edit_member else "")
            burial_site = st.text_input("Khu mộ / Nghĩa trang", value=edit_member.get("burialSite", "") if edit_member else "")
            g1, g2 = st.columns(2)
            with g1:
                lat_str = st.text_input("Vĩ độ GPS (Lat)", value=str(edit_member.get("lat") or "") if edit_member else "", placeholder="20.9234")
            with g2:
                lng_str = st.text_input("Kinh độ GPS (Lng)", value=str(edit_member.get("lng") or "") if edit_member else "", placeholder="106.1852")

        bio = st.text_area("Tiểu sử & Công đức", value=edit_member.get("biography", "") if edit_member else "", height=90)
        b_save, b_cancel = st.columns([1.2, 1])
        submit = b_save.form_submit_button("💾 Lưu Hồ Sơ Thành Viên", type="primary", use_container_width=True)
        cancel = b_cancel.form_submit_button("Hủy bỏ", use_container_width=True)

    if cancel:
        st.session_state.editing_member_id = None
        st.rerun()

    if submit:
        if not full_name.strip():
            st.error("Vui lòng nhập Họ và tên thành viên.")
            return

        spouses = list(edit_member.get("spouses", [])) if edit_member else []
        if spouse_name.strip():
            if spouses:
                spouses[0]["name"] = spouse_name.strip()
            else:
                spouses.append({
                    "name": spouse_name.strip(),
                    "role": "Chính thất" if gender == "Nam" else "Phu quân",
                    "hometown": "",
                    "deathLunarDay": 0,
                    "deathLunarMonth": 0,
                })

        try:
            lat_val = float(lat_str.strip()) if lat_str.strip() else None
            lng_val = float(lng_str.strip()) if lng_str.strip() else None
        except ValueError:
            lat_val, lng_val = None, None

        mid = edit_member["id"] if edit_member else f"m{int(datetime.datetime.now().timestamp() * 1000)}"
        record = {
            **(edit_member or {}),
            "id": mid,
            "fullName": full_name.strip(),
            "parentId": parent_id or None,
            "generation": int(generation),
            "branch": branch,
            "roleType": role_type,
            "gender": gender,
            "isAlive": bool(is_alive),
            "tabooName": taboo_name.strip(),
            "courtesyName": courtesy_name.strip(),
            "title": title.strip(),
            "birthDate": birth_date.strip(),
            "deathDate": "" if is_alive else death_date.strip(),
            "deathLunarDay": 0 if is_alive else int(lunar_day),
            "deathLunarMonth": 0 if is_alive else int(lunar_month),
            "phone": phone.strip(),
            "address": address.strip(),
            "burialSite": burial_site.strip(),
            "lat": lat_val,
            "lng": lng_val,
            "spouses": spouses,
            "biography": bio.strip(),
        }

        # Xử lý ảnh đại diện & tự động đồng bộ GitHub Cloud nếu đã cấu hình Token
        if av_mode == "🗑️ Xóa ảnh đại diện":
            for k in ("avatarDataUrl", "avatarUrl", "avatarRepoPath"):
                record.pop(k, None)
            record["avatarSynced"] = False
            st.session_state.avatar_cache.pop(mid, None)
        elif captured_img is not None:
            raw_bytes = captured_img.getvalue()
            jpg_bytes, data_url = process_avatar_image(raw_bytes)
            cfg = get_gh_config()
            if cfg.get("owner") and cfg.get("repo") and cfg.get("token"):
                ok_av, rpath, rurl, _ = upload_avatar_bytes_to_github(cfg, mid, record["fullName"], jpg_bytes)
                if ok_av:
                    record["avatarRepoPath"] = rpath
                    record["avatarUrl"] = rurl
                    record["avatarSynced"] = True
                    record.pop("avatarDataUrl", None)
                    st.session_state.avatar_cache[mid] = data_url
                    st.toast("Đã lưu ảnh đại diện trực tiếp lên GitHub Cloud!", icon="☁️")
                else:
                    record["avatarDataUrl"] = data_url
                    record["avatarSynced"] = False
            else:
                record["avatarDataUrl"] = data_url
                record["avatarSynced"] = False

        if edit_member:
            idx = next((i for i, x in enumerate(members) if x["id"] == mid), -1)
            if idx != -1:
                members[idx] = record
        else:
            members.append(record)

        save_local_data(data)
        st.session_state.selected_member_id = mid
        st.session_state.editing_member_id = None
        st.toast(f"Đã lưu hồ sơ {record['fullName']}!", icon="✅")
        st.rerun()


def render_tab_tree() -> None:
    data = st.session_state.app_data
    members = data["members"]
    admin = is_admin()

    # Nếu đang mở form thêm/sửa thành viên
    if admin and st.session_state.editing_member_id is not None:
        edit_id = st.session_state.editing_member_id
        if edit_id == "__NEW__":
            render_member_editor(None, "")
            return
        elif edit_id.startswith("__CHILD__:"):
            render_member_editor(None, edit_id.split(":", 1)[1])
            return
        else:
            target = next((m for m in members if m["id"] == edit_id), None)
            render_member_editor(target, "")
            return

    # Trạng thái khởi tạo trắng
    if not members:
        st.markdown(
            """
            <div class="heritage-card-gold" style="text-align:center;padding:38px 24px;">
                <div style="font-size:44px;margin-bottom:8px;">🌳</div>
                <h2 style="font-family:'Playfair Display',serif;color:#7B1515;margin-bottom:8px;">Khởi Tạo Gia Phả Dòng Họ Từ Đời Thứ 1</h2>
                <p style="color:#6C5F54;max-width:560px;margin:0 auto 12px auto;font-size:0.93rem;">
                    Hệ thống đang ở trạng thái sạch. Quản trị viên có thể bắt đầu tạo hồ sơ Thủy Tổ (Đời I),
                    chụp ảnh đại diện bằng Camera và đồng bộ toàn bộ lên GitHub Cloud để con cháu truy cập qua Streamlit Cloud.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if admin:
            c1, c2, _ = st.columns([1.4, 1.4, 2])
            if c1.button("＋ Khởi Tạo Thủy Tổ (Đời Thứ 1)", type="primary", use_container_width=True):
                st.session_state.editing_member_id = "__NEW__"
                st.rerun()
            if c2.button("☁️ Tải Dữ Liệu từ GitHub", use_container_width=True):
                ok, remote, msg = pull_data_from_github(get_gh_config())
                if ok and remote:
                    st.session_state.app_data = remote
                    save_local_data(remote)
                    st.success(msg)
                    st.rerun()
                else:
                    st.warning(msg)
        else:
            st.info("Gia phả chưa có dữ liệu. Vui lòng đăng nhập Quản trị viên (Admin) ở thanh bên trái để khởi tạo.")
        return

    # Thanh công cụ phía trên Phả Đồ
    tc1, tc2, tc3 = st.columns([1.2, 1.5, 1.5])
    with tc1:
        orient = st.radio("Hướng Phả Đồ", ["vertical", "horizontal"], horizontal=True, format_func=lambda x: "⬇️ Cây Dọc" if x == "vertical" else "➡️ Cây Ngang")
    with tc2:
        member_options = [m["id"] for m in sorted(members, key=lambda x: (x.get("generation", 1), x.get("fullName", "")))]
        label_map = {m["id"]: f"Đời {to_roman(m.get('generation', 1))} — {m['fullName']} ({m.get('branch', '')})" for m in members}
        cur_sel = st.session_state.selected_member_id if st.session_state.selected_member_id in member_options else member_options[0]
        sel_id = st.selectbox("Xem hồ sơ chi tiết thành viên", member_options, index=member_options.index(cur_sel), format_func=lambda x: label_map[x])
        st.session_state.selected_member_id = sel_id
    with tc3:
        st.write("")
        if admin:
            if st.button("＋ Thêm Thành Viên Mới", type="primary", use_container_width=True):
                st.session_state.editing_member_id = "__NEW__"
                st.rerun()

    # Nhúng Phả đồ SVG tương tác
    svg_html = build_interactive_svg_html(members, orient)
    components.html(svg_html, height=555, scrolling=False)

    # Khung Hồ Sơ Chi Tiết & Tra Cứu Xưng Hô bên dưới
    col_prof, col_kin = st.columns([1.45, 1])

    with col_prof:
        m = next((x for x in members if x["id"] == sel_id), members[0])
        av_src = get_avatar_src(m)
        parent = next((p for p in members if p["id"] == m.get("parentId")), None)
        kids = [c for c in members if c.get("parentId") == m["id"]]

        st.markdown('<div class="heritage-card">', unsafe_allow_html=True)
        pc1, pc2 = st.columns([1, 2.8])
        with pc1:
            if av_src:
                st.image(av_src, width=115)
            else:
                st.markdown(
                    f'<div style="width:98px;height:98px;border-radius:999px;background:#FCF3DD;border:2.5px solid #C8932B;display:flex;align-items:center;justify-content:center;font-family:\'Noto Serif\',serif;font-size:30px;color:#7B1515;font-weight:700;">{esc(get_initials(m["fullName"]))}</div>',
                    unsafe_allow_html=True,
                )
            st.caption("☁️ GitHub Cloud" if m.get("avatarSynced") else ("💾 Cục bộ" if m.get("avatarDataUrl") else "Chưa có ảnh"))
        with pc2:
            st.markdown(
                f"<span style='background:#FCF3DD;color:#7B1515;padding:3px 9px;border-radius:8px;font-size:11px;font-weight:700;border:1px solid #D4A13B;'>Đời {to_roman(m.get('generation', 1))} • {esc(m.get('branch', ''))} • {esc(m.get('roleType', ''))}</span>",
                unsafe_allow_html=True,
            )
            st.markdown(f"#### {m['fullName']}")
            if m.get("tabooName") or m.get("courtesyName"):
                st.caption(f"Tên Húy: {m.get('tabooName') or '—'}  |  Tên Tự/Hiệu: {m.get('courtesyName') or '—'}")
            st.write(f"**Tình trạng:** {'🟢 Đang tại thế' if m.get('isAlive', True) else '🕯️ Đã khuất'}  |  **Chức sắc/Học vị:** {m.get('title') or '—'}")
            if m.get("isAlive", True):
                st.write(f"**Ngày sinh:** {mask_private(m, m.get('birthDate', ''), 'birth')}  |  **SĐT:** {mask_private(m, m.get('phone', ''), 'phone')}")
            else:
                gio = f" (Giỗ {m.get('deathLunarDay')}/{m.get('deathLunarMonth')} ÂL)" if m.get("deathLunarDay") and m.get("deathLunarMonth") else ""
                st.write(f"**Sinh – Mất:** {m.get('birthDate') or '?'} – {m.get('deathDate') or '?'}{gio}")
            st.write(f"**Địa chỉ:** {mask_private(m, m.get('address', ''), 'addr')}")
            st.write(f"**Cha/Mẹ trực hệ:** {parent['fullName'] if parent else 'Thủy Tổ / Gốc chi'}  |  **Con trực hệ:** {', '.join(c['fullName'] for c in kids) if kids else 'Chưa cập nhật'}")
            if m.get("spouses"):
                sp_txt = " ; ".join(f"{s.get('role', '')}: **{s.get('name', '')}**" for s in m["spouses"])
                st.markdown(f"**Hôn phối:** {sp_txt}")
            if m.get("biography"):
                st.info(m["biography"])

        if admin:
            ac1, ac2, ac3 = st.columns(3)
            if ac1.button("✏️ Sửa Hồ Sơ & Ảnh", key=f"btn_edit_{m['id']}", use_container_width=True):
                st.session_state.editing_member_id = m["id"]
                st.rerun()
            if ac2.button("＋ Thêm Con", key=f"btn_child_{m['id']}", use_container_width=True):
                st.session_state.editing_member_id = f"__CHILD__:{m['id']}"
                st.rerun()
            if ac3.button("🗑️ Xóa Hồ Sơ", key=f"btn_del_{m['id']}", use_container_width=True):
                data["members"] = [x for x in members if x["id"] != m["id"]]
                for c in data["members"]:
                    if c.get("parentId") == m["id"]:
                        c["parentId"] = None
                save_local_data(data)
                st.session_state.selected_member_id = ""
                st.toast("Đã xóa hồ sơ thành viên.", icon="🗑️")
                st.rerun()

            with st.expander("💍 Thêm vợ / chồng kế tiếp (Chính thất / Kế thất / Thứ thất)"):
                with st.form(f"sp_form_{m['id']}"):
                    sc1, sc2 = st.columns(2)
                    sn = sc1.text_input("Họ tên hôn phối *")
                    sr = sc2.selectbox("Danh phận", ["Chính thất", "Kế thất", "Thứ thất", "Phu quân"])
                    sc3, sc4, sc5 = st.columns([2, 1, 1])
                    sh = sc3.text_input("Quê quán")
                    sld = sc4.number_input("Ngày giỗ ÂL", 0, 30, 0)
                    slm = sc5.number_input("Tháng giỗ ÂL", 0, 12, 0)
                    if st.form_submit_button("Lưu hôn phối", type="primary"):
                        if sn.strip():
                            m.setdefault("spouses", []).append({
                                "name": sn.strip(), "role": sr, "hometown": sh.strip(),
                                "deathLunarDay": int(sld), "deathLunarMonth": int(slm),
                            })
                            save_local_data(data)
                            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    with col_kin:
        st.markdown('<div class="heritage-card-gold">', unsafe_allow_html=True)
        st.markdown("#### 🧭 Tra Cứu Xưng Hô & Ngũ Phục Bắc Bộ")
        if len(members) < 2:
            st.caption("Cần ít nhất 2 thành viên để tra cứu vai vế và bậc Ngũ phục.")
        else:
            ka = st.selectbox("Người thứ nhất (A)", member_options, index=0, format_func=lambda x: label_map[x], key="kin_a")
            kb = st.selectbox("Người thứ hai (B)", member_options, index=min(1, len(member_options) - 1), format_func=lambda x: label_map[x], key="kin_b")
            res = compute_kinship(members, ka, kb)
            if "error" in res:
                st.warning(res["error"])
            else:
                st.success(f"**Cách gọi:** {res['call']}")
                st.write(f"**Tổ tiên chung gần nhất:** {res['lca']}")
                st.caption(f"**Quy tắc Ngũ Phục:** {res['nguphuc']}")
        st.markdown("</div>", unsafe_allow_html=True)


def render_tab_registry() -> None:
    members = st.session_state.app_data["members"]
    total = len(members)
    alive = sum(1 for m in members if m.get("isAlive", True))
    deceased = total - alive
    max_gen = max((m.get("generation", 1) for m in members), default=0)

    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(f'<div class="heritage-card"><div class="metric-label">Tổng Nhân Khẩu</div><div class="metric-value" style="color:#7B1515">{total}</div></div>', unsafe_allow_html=True)
    k2.markdown(f'<div class="heritage-card"><div class="metric-label">Đang Tại Thế</div><div class="metric-value" style="color:#1F5B45">{alive}</div></div>', unsafe_allow_html=True)
    k3.markdown(f'<div class="heritage-card"><div class="metric-label">Tiền Nhân Đã Khuất</div><div class="metric-value" style="color:#9A6F18">{deceased}</div></div>', unsafe_allow_html=True)
    k4.markdown(f'<div class="heritage-card"><div class="metric-label">Số Đời Đã Lập</div><div class="metric-value" style="color:#221B17">{to_roman(max_gen) if max_gen else "—"}</div></div>', unsafe_allow_html=True)

    f1, f2, f3, f4 = st.columns([2, 1.2, 1.2, 1.2])
    q = f1.text_input("Tìm họ tên, tên húy, chức sắc...", key="reg_q").strip().lower()
    branches = sorted({m.get("branch", "Đại Tông") for m in members})
    f_branch = f2.selectbox("Lọc theo Chi", ["Tất cả"] + branches)
    f_status = f3.selectbox("Tình trạng", ["Tất cả", "Đang tại thế", "Đã khuất"])

    filtered = []
    for m in sorted(members, key=lambda x: (x.get("generation", 1), x.get("fullName", ""))):
        hay = f"{m.get('fullName','')} {m.get('tabooName','')} {m.get('title','')}".lower()
        if q and q not in hay:
            continue
        if f_branch != "Tất cả" and m.get("branch") != f_branch:
            continue
        if f_status == "Đang tại thế" and not m.get("isAlive", True):
            continue
        if f_status == "Đã khuất" and m.get("isAlive", True):
            continue
        filtered.append(m)

    # Xuất CSV chuẩn UTF-8 BOM cho Excel
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Đời", "Chi/Phái", "Họ Tên", "Tên Húy", "Vai Vế", "Giới Tính", "Tình Trạng", "Sinh", "Mất", "Giỗ ÂL", "Hôn Phối", "Chức Sắc", "SĐT", "Địa Chỉ"])
    for m in filtered:
        writer.writerow([
            m.get("generation", 1), m.get("branch", ""), m.get("fullName", ""), m.get("tabooName", ""),
            m.get("roleType", ""), m.get("gender", ""), "Tại thế" if m.get("isAlive", True) else "Đã khuất",
            mask_private(m, m.get("birthDate", ""), "birth"), m.get("deathDate", ""),
            f"{m.get('deathLunarDay')}/{m.get('deathLunarMonth')}" if m.get("deathLunarDay") else "",
            "; ".join(f"{s.get('role')}: {s.get('name')}" for s in (m.get("spouses") or [])),
            m.get("title", ""), mask_private(m, m.get("phone", ""), "phone"), mask_private(m, m.get("address", ""), "addr"),
        ])
    f4.write("")
    f4.download_button(
        "📊 Xuất Excel (CSV)",
        data=("\ufeff" + buf.getvalue()).encode("utf-8"),
        file_name="vutoc_giapha_thanhvien.csv",
        mime="text/csv",
        use_container_width=True,
    )

    if not filtered:
        st.info("Chưa có dữ liệu thành viên phù hợp bộ lọc.")
        return

    table_rows = []
    for m in filtered:
        table_rows.append({
            "Đời": f"Đời {to_roman(m.get('generation', 1))}",
            "Chi / Phái": m.get("branch", ""),
            "Họ và Tên": m.get("fullName", ""),
            "Vai Vế": m.get("roleType", ""),
            "Tình Trạng": "🟢 Tại thế" if m.get("isAlive", True) else "🕯️ Đã khuất",
            "Sinh / Mất": mask_private(m, m.get("birthDate", ""), "birth") if m.get("isAlive", True) else f"{m.get('birthDate') or '?'}–{m.get('deathDate') or '?'}",
            "Hôn Phối": ", ".join(s.get("name", "") for s in (m.get("spouses") or [])) or "—",
            "Học Vị / SĐT": f"{m.get('title') or '—'}" + (f" • {mask_private(m, m.get('phone',''), 'phone')}" if m.get("isAlive", True) and m.get("phone") else ""),
        })
    st.dataframe(table_rows, use_container_width=True, hide_index=True)


def render_tab_lunar() -> None:
    data = st.session_state.app_data
    col_l, col_r = st.columns([1.65, 1])

    with col_l:
        year = st.selectbox(
            "Năm quy đổi Âm lịch Việt Nam (UTC+7) → Dương lịch",
            [2025, 2026, 2027, 2028, 2029, 2030],
            index=1,
            format_func=lambda y: f"Năm {y} ({get_year_canchi(y)})",
        )
        events = [
            {"title": "Đại Lễ Giỗ Thủy Tổ Vũ Hồn (Mộ Trạch)", "tag": "Đại Lễ Vũ Tộc", "ld": 8, "lm": 1, "fixed": None},
            {"title": "Tiết Thanh Minh — Tảo Mộ Tổ Tiên", "tag": "Tiết Lễ Cổ Truyền", "ld": 0, "lm": 0, "fixed": (4, 4, year)},
            {"title": "Đại Lễ Vu Lan Báo Hiếu", "tag": "Tiết Lễ Cổ Truyền", "ld": 15, "lm": 7, "fixed": None},
            {"title": "Lễ Chạp Họ & Tổng Kết Cuối Năm", "tag": "Đại Lễ Vũ Tộc", "ld": 20, "lm": 12, "fixed": None},
        ]
        for m in data["members"]:
            if not m.get("isAlive", True) and m.get("deathLunarDay") and m.get("deathLunarMonth"):
                events.append({
                    "title": f"Giỗ Cụ {m['fullName']} (Đời {to_roman(m.get('generation', 1))} • {m.get('branch', '')})",
                    "tag": "Giỗ Tổ Chi" if m.get("generation", 1) <= 2 else "Giỗ Thường",
                    "ld": int(m["deathLunarDay"]), "lm": int(m["deathLunarMonth"]), "fixed": None,
                })
            for s in m.get("spouses") or []:
                if s.get("deathLunarDay") and s.get("deathLunarMonth"):
                    events.append({
                        "title": f"Giỗ Bà/Ông {s['name']} ({s.get('role', '')} của {m['fullName']})",
                        "tag": "Giỗ Hôn Phối",
                        "ld": int(s["deathLunarDay"]), "lm": int(s["deathLunarMonth"]), "fixed": None,
                    })

        today = datetime.date.today()
        enriched = []
        for ev in events:
            sd, sm, sy = ev["fixed"] if ev["fixed"] else convert_lunar_to_solar(ev["ld"], ev["lm"], year)
            s_date = datetime.date(sy, sm, sd)
            diff = (s_date - today).days
            enriched.append({**ev, "solar": s_date, "diff": diff})
        enriched.sort(key=lambda x: x["solar"])

        for ev in enriched:
            cd = "Hôm nay" if ev["diff"] == 0 else (f"Còn {ev['diff']} ngày" if ev["diff"] > 0 else f"Đã qua {abs(ev['diff'])} ngày")
            lunar_str = f"Ngày {ev['ld']}/{ev['lm']} Âm lịch" if ev["ld"] else "Theo tiết khí Dương lịch"
            st.markdown(
                f"""
                <div class="heritage-card" style="display:flex;justify-content:space-between;align-items:center;gap:12px;">
                    <div>
                        <span style="background:#7B1515;color:#FFE7AC;padding:2px 8px;border-radius:6px;font-size:10.5px;font-weight:700;">{esc(ev['tag'])}</span>
                        <span style="color:#7B1515;font-size:12px;font-weight:700;margin-left:8px;">{lunar_str}</span>
                        <div style="font-family:'Noto Serif',serif;font-weight:700;font-size:15px;margin-top:4px;">{esc(ev['title'])}</div>
                    </div>
                    <div style="text-align:right;white-space:nowrap;">
                        <div style="color:#1F5B45;font-weight:700;font-size:13px;">DL: {ev['solar'].strftime('%d/%m/%Y')}</div>
                        <div style="color:#6C5F54;font-size:11.5px;">{cd}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_r:
        st.markdown('<div class="heritage-card-gold">', unsafe_allow_html=True)
        st.markdown("#### 📜 Văn Khấn Cổ Truyền Bắc Bộ")
        p_type = st.selectbox("Chọn bài văn khấn", ["Giỗ Tổ Từ Đường (08/01 ÂL)", "Ngày Giỗ Gia Tiên", "Tảo Mộ Tiết Thanh Minh"])
        target = st.text_input("Tên tiền nhân được cúng (tùy chọn)", value="Chư vị Tiên Linh dòng họ Vũ")
        canchi = get_year_canchi(year)
        home = data.get("clanInfo", {}).get("hometown", "Đồng bằng sông Hồng")

        if p_type.startswith("Giỗ Tổ"):
            prayer = (
                f"Nam mô A Di Đà Phật! (3 lần)\n\n"
                f"Con lạy chín phương Trời, mười phương Chư Phật, Chư Phật mười phương.\n"
                f"Con kính lạy Đức Thủy Tổ Vũ Hồn cùng Hội đồng Tiên Tổ nội ngoại dòng họ Vũ.\n\n"
                f"Hôm nay là ngày mùng 8 tháng Giêng, năm {canchi} ({year}).\n"
                f"Tại Từ đường dòng họ Vũ — {home}.\n"
                f"Toàn thể con cháu nội ngoại thành tâm sắm sửa hương hoa lễ vật kính dâng trước án.\n"
                f"Cúi xin Thủy Tổ cùng Chư vị Tiên Linh chứng giám lòng thành, phù hộ độ trì cho toàn tộc "
                f"trên dưới thuận hòa, con cháu hiếu thảo học giỏi, vạn sự cát tường.\n\nCẩn cáo!"
            )
        elif p_type.startswith("Tảo Mộ"):
            prayer = (
                f"Nam mô A Di Đà Phật! (3 lần)\n\n"
                f"Con kính lạy Chư vị Thần Linh Thổ Địa cai quản xứ này.\n"
                f"Con kính lạy Hương linh Tiền nhân: {target}.\n\n"
                f"Hôm nay nhân Tiết Thanh Minh, năm {canchi} ({year}).\n"
                f"Con cháu họ Vũ chúng con kính cẩn về trước phần mộ dọn dẹp cỏ cây, sửa sang mộ phần, "
                f"dâng nén tâm hương tưởng nhớ công đức sinh thành dưỡng dục.\n"
                f"Cúi xin Chư vị Thần Linh và Tiên Tổ chứng giám, phù hộ dòng tộc bình an hưng thịnh.\n\nCẩn cáo!"
            )
        else:
            prayer = (
                f"Nam mô A Di Đà Phật! (3 lần)\n\n"
                f"Con kính lạy Hoàng Thiên Hậu Thổ chư vị Tôn thần.\n"
                f"Con kính lạy Tổ tiên nội ngoại họ Vũ.\n"
                f"Hôm nay là ngày Chính Kỵ của Cụ: {target}, năm {canchi} ({year}).\n"
                f"Tại: {home}.\n\n"
                f"Con cháu thành kính sửa biện mâm cơm canh thanh đạm, hương đăng trà quả kính mời "
                f"Hương linh Cụ cùng Chư vị Tiền nhân về thụ hưởng.\n"
                f"Cúi xin Tiên linh phù hộ độ trì cho con cháu luôn đoàn kết, giữ gìn gia phong họ Vũ.\n\nNam mô A Di Đà Phật!"
            )

        st.text_area("Nội dung Văn Khấn (có thể sao chép hoặc tải xuống)", value=prayer, height=340)
        st.download_button("📥 Tải bài Văn Khấn (.txt)", data=prayer.encode("utf-8"), file_name="van_khan_vu_toc.txt", use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)


def render_tab_finance() -> None:
    data = st.session_state.app_data
    funds = data["funds"]
    admin = is_admin()

    total_in = sum(int(f.get("amount", 0)) for f in funds if f.get("type") == "THU")
    total_out = sum(int(f.get("amount", 0)) for f in funds if f.get("type") == "CHI")
    bal = total_in - total_out

    c1, c2, c3 = st.columns(3)
    c1.markdown(f'<div class="heritage-card"><div class="metric-label">Tổng Thu / Công Đức</div><div class="metric-value" style="color:#1F5B45">+{format_vnd(total_in)}</div></div>', unsafe_allow_html=True)
    c2.markdown(f'<div class="heritage-card"><div class="metric-label">Tổng Chi Việc Họ</div><div class="metric-value" style="color:#7B1515">-{format_vnd(total_out)}</div></div>', unsafe_allow_html=True)
    c3.markdown(f'<div class="heritage-card-gold"><div class="metric-label">Số Dư Tồn Quỹ Hiện Tại</div><div class="metric-value" style="color:#221B17">{format_vnd(bal)}</div></div>', unsafe_allow_html=True)

    cats = ["Quỹ Hoạt Động & Tế Lễ", "Quỹ Khuyến Học – Khuyến Tài", "Quỹ Tu Bổ Từ Đường"]
    bc = st.columns(3)
    for idx, cat in enumerate(cats):
        ci = sum(int(f.get("amount", 0)) for f in funds if f.get("category") == cat and f.get("type") == "THU")
        co = sum(int(f.get("amount", 0)) for f in funds if f.get("category") == cat and f.get("type") == "CHI")
        with bc[idx]:
            st.markdown(f'<div class="heritage-card"><strong>{esc(cat)}</strong><br><span style="font-size:12px;color:#1F5B45">Thu: {format_vnd(ci)}</span> • <span style="font-size:12px;color:#7B1515">Chi: {format_vnd(co)}</span><br><strong style="font-size:13px">Tồn: {format_vnd(ci - co)}</strong></div>', unsafe_allow_html=True)

    if admin:
        with st.expander("➕ Lập Phiếu Thu / Chi Ban Khánh Tiết (Chỉ Admin)"):
            with st.form("fund_add_form"):
                fc1, fc2, fc3 = st.columns(3)
                ftype = fc1.selectbox("Loại phiếu", ["THU", "CHI"])
                fdate = fc2.date_input("Ngày ghi sổ", value=datetime.date.today())
                fcat = fc3.selectbox("Nguồn quỹ", cats)
                fc4, fc5 = st.columns([1.6, 1])
                factor = fc4.text_input("Người đóng góp / Người nhận *")
                famt = fc5.number_input("Số tiền (VNĐ) *", min_value=1000, step=50000, value=500000)
                fnote = st.text_input("Diễn giải nội dung *")
                if st.form_submit_button("💾 Ghi Sổ Quỹ Họ", type="primary"):
                    if factor.strip() and fnote.strip():
                        funds.append({
                            "id": f"f{int(datetime.datetime.now().timestamp() * 1000)}",
                            "type": ftype, "date": fdate.isoformat(), "category": fcat,
                            "actor": factor.strip(), "amount": int(famt), "note": fnote.strip(),
                        })
                        save_local_data(data)
                        st.toast("Đã ghi phiếu vào Sổ Quỹ Họ!", icon="💰")
                        st.rerun()
                    else:
                        st.error("Vui lòng nhập đầy đủ người đóng/nhận và nội dung.")

    # Xuất CSV kế toán
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Ngày", "Loại", "Nguồn Quỹ", "Người Đóng/Nhận", "Nội Dung", "Số Tiền (VNĐ)"])
    for f in sorted(funds, key=lambda x: x.get("date", ""), reverse=True):
        w.writerow([f.get("date"), f.get("type"), f.get("category"), f.get("actor"), f.get("note"), f.get("amount")])
    st.download_button("📊 Xuất CSV Sổ Quỹ Kế Toán", data=("\ufeff" + buf.getvalue()).encode("utf-8"), file_name="vutoc_soquy_thu_chi.csv", mime="text/csv")

    if not funds:
        st.info("Sổ quỹ đang trống. Quản trị viên có thể mở mục 'Lập Phiếu Thu / Chi' ở trên để bắt đầu ghi sổ.")
        return

    for f in sorted(funds, key=lambda x: x.get("date", ""), reverse=True):
        r1, r2, r3 = st.columns([3.5, 1.3, 0.7])
        col_amt = "#1F5B45" if f.get("type") == "THU" else "#7B1515"
        sign = "+" if f.get("type") == "THU" else "-"
        r1.markdown(f"**{esc(f.get('actor'))}** — {esc(f.get('note'))}  \n<span style='font-size:12px;color:#6C5F54'>{esc(f.get('date'))} • {esc(f.get('category'))}</span>", unsafe_allow_html=True)
        r2.markdown(f"<div style='text-align:right;font-weight:700;color:{col_amt};padding-top:4px'>{sign}{format_vnd(f.get('amount'))}</div>", unsafe_allow_html=True)
        if admin and r3.button("🗑️", key=f"df_{f['id']}", help="Xóa phiếu này"):
            data["funds"] = [x for x in funds if x["id"] != f["id"]]
            save_local_data(data)
            st.rerun()


def render_tab_heritage() -> None:
    data = st.session_state.app_data
    admin = is_admin()
    sub1, sub2, sub3 = st.tabs(["📍 Mộ Phần & Bản Đồ GPS", "🖌️ Di Sản Hán – Nôm", "📖 Phả Ký & Tộc Ước"])

    with sub1:
        deceased = [m for m in data["members"] if not m.get("isAlive", True)]
        if not deceased:
            st.info("Chưa có dữ liệu mộ phần tiền nhân. Khi thêm thành viên đã khuất có gắn tọa độ GPS, bản đồ chỉ đường sẽ tự hiển thị tại đây.")
        else:
            gps_points = [{"lat": m["lat"], "lon": m["lng"]} for m in deceased if m.get("lat") and m.get("lng")]
            if gps_points:
                st.map(gps_points, zoom=13)
            cols = st.columns(2)
            for idx, m in enumerate(sorted(deceased, key=lambda x: x.get("generation", 1))):
                with cols[idx % 2]:
                    link = (
                        f'<a href="https://www.google.com/maps/search/?api=1&query={m["lat"]},{m["lng"]}" target="_blank" style="display:inline-block;margin-top:8px;padding:6px 12px;background:#1F5B45;color:#fff;border-radius:9px;text-decoration:none;font-size:12px;font-weight:700;">🗺️ Chỉ đường Google Maps</a>'
                        if m.get("lat") and m.get("lng")
                        else '<span style="font-size:11.5px;color:#6C5F54;font-style:italic;">Chưa gắn tọa độ GPS</span>'
                    )
                    st.markdown(
                        f"""
                        <div class="heritage-card">
                            <span style="background:#F8E7E7;color:#7B1515;padding:2px 8px;border-radius:6px;font-size:11px;font-weight:700;">Đời {to_roman(m.get('generation', 1))} • {esc(m.get('branch', ''))}</span>
                            <div style="font-family:'Noto Serif',serif;font-weight:700;font-size:16px;margin:6px 0 2px 0;">{esc(m['fullName'])}</div>
                            <div style="font-size:12.5px;color:#6C5F54;">📍 {esc(m.get('burialSite') or 'Chưa cập nhật vị trí phần mộ')}</div>
                            {link}
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

    with sub2:
        if admin:
            with st.expander("➕ Bổ sung Hoành Phi / Câu Đối / Văn Bia Hán–Nôm"):
                with st.form("hn_add"):
                    ht = st.text_input("Loại hình", placeholder="Hoành Phi / Câu Đối / Văn Bia / Sắc Phong")
                    hh = st.text_input("Nguyên bản chữ Hán – Nôm *")
                    hp = st.text_input("Phiên âm Hán – Việt *")
                    hm = st.text_area("Dịch nghĩa Quốc ngữ *")
                    if st.form_submit_button("💾 Lưu Tư Liệu", type="primary"):
                        if hh.strip() and hp.strip():
                            data.setdefault("hannom", []).append({"type": ht or "Văn Bia", "han": hh.strip(), "phonetic": hp.strip(), "meaning": hm.strip()})
                            save_local_data(data)
                            st.rerun()
        hcols = st.columns(2)
        for idx, item in enumerate(data.get("hannom", [])):
            with hcols[idx % 2]:
                st.markdown(
                    f"""
                    <div class="heritage-card-gold">
                        <span style="background:#7B1515;color:#FFE7AC;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700;">{esc(item.get('type'))}</span>
                        <div style="font-family:'Noto Serif',serif;font-size:26px;color:#7B1515;text-align:center;padding:12px;margin:10px 0;background:#FFFDF8;border:1px solid #E2D2B8;border-radius:12px;letter-spacing:0.15em;">{esc(item.get('han'))}</div>
                        <div style="font-size:13.5px;"><strong style="color:#9A6F18">Phiên âm:</strong> <em>{esc(item.get('phonetic'))}</em></div>
                        <div style="font-size:13px;margin-top:4px;color:#221B17;"><strong>Dịch nghĩa:</strong> {esc(item.get('meaning'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if admin and st.button("🗑️ Xóa mục này", key=f"del_hn_{idx}"):
                    data["hannom"].pop(idx)
                    save_local_data(data)
                    st.rerun()

    with sub3:
        chron = data.get("chronicle", {})
        if admin:
            with st.form("chron_form"):
                orig = st.text_area("Phả Ký — Nguồn Gốc Dòng Họ", value=chron.get("origin", ""), height=170)
                rules = st.text_area("Tộc Ước — Gia Phong Lễ Nghi", value=chron.get("rules", ""), height=190)
                if st.form_submit_button("💾 Lưu Phả Ký & Tộc Ước", type="primary"):
                    data["chronicle"] = {"origin": orig, "rules": rules}
                    save_local_data(data)
                    st.success("Đã lưu Phả Ký & Tộc Ước!")
        else:
            st.markdown(f'<div class="heritage-card"><h4>📜 Phả Ký — Nguồn Gốc Dòng Họ</h4><div style="white-space:pre-line;line-height:1.7">{esc(chron.get("origin",""))}</div></div>', unsafe_allow_html=True)
            st.markdown(f'<div class="heritage-card"><h4>⚖️ Tộc Ước — Gia Phong Lễ Nghi</h4><div style="white-space:pre-line;line-height:1.7">{esc(chron.get("rules",""))}</div></div>', unsafe_allow_html=True)


def render_tab_cloud_and_security() -> None:
    data = st.session_state.app_data
    sec = data["securityConfig"]
    clan = data["clanInfo"]
    cfg = get_gh_config()
    admin = is_admin()

    if not admin:
        st.warning("🔒 Khu vực quản trị Mật khẩu 2 lớp, Cấu hình dòng họ và Đồng bộ GitHub Cloud chỉ dành cho **Quản trị viên (Admin)**.")
        st.download_button(
            "💾 Tải bản sao lưu vutoc_giapha.json (Chỉ xem)",
            data=json.dumps({**data, "securityConfig": {"note": "hidden"}}, ensure_ascii=False, indent=2).encode("utf-8"),
            file_name="vutoc_giapha_readonly.json",
            mime="application/json",
        )
        return

    c_left, c_right = st.columns([1.25, 1])

    # Cột trái: Đồng bộ GitHub Cloud & Triển khai Streamlit Cloud
    with c_left:
        st.markdown('<div class="heritage-card">', unsafe_allow_html=True)
        st.markdown("#### ☁️ Đồng Bộ Dữ Liệu & Ảnh Đại Diện Lên GitHub Cloud")
        with st.form("gh_cfg_form"):
            g1, g2 = st.columns(2)
            owner = g1.text_input("GitHub Owner / Username *", value=cfg.get("owner", ""), placeholder="vd: vutoc-motrach")
            repo = g2.text_input("Tên Repository *", value=cfg.get("repo", ""), placeholder="vd: gia-pha-ho-vu")
            g3, g4 = st.columns(2)
            branch = g3.text_input("Nhánh (Branch)", value=cfg.get("branch", "main"))
            path = g4.text_input("Đường dẫn tệp JSON", value=cfg.get("path", "data/vutoc_giapha.json"))
            token = st.text_input("GitHub Personal Access Token (Contents: Read & Write)", value=cfg.get("token", ""), type="password", help="Khuyên dùng: khai báo trong Streamlit Cloud Secrets để không cần nhập tay.")
            is_priv = st.checkbox("Kho lưu trữ Riêng tư (Private Repo)", value=cfg.get("is_private", False))
            cmsg = st.text_input("Lời nhắn Commit", value="Cập nhật Gia phả Vũ Tộc, ảnh đại diện & bảo mật")

            b1, b2 = st.columns(2)
            do_pull = b1.form_submit_button("⬇️ Tải từ GitHub (Pull)", use_container_width=True)
            do_push = b2.form_submit_button("⬆️ Đẩy Dữ Liệu & Ảnh lên GitHub (Push)", type="primary", use_container_width=True)

        if do_pull or do_push:
            st.session_state.gh_cfg = {
                "owner": owner.strip(), "repo": repo.strip(),
                "branch": branch.strip() or "main", "path": path.strip() or "data/vutoc_giapha.json",
                "token": token.strip(), "is_private": is_priv,
            }
            if do_pull:
                with st.spinner("Đang tải dữ liệu từ GitHub Cloud..."):
                    ok, remote, msg = pull_data_from_github(st.session_state.gh_cfg)
                if ok and remote:
                    st.session_state.app_data = remote
                    save_local_data(remote)
                    st.session_state.sync_status = f"GitHub Cloud ({repo})"
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
            else:
                with st.spinner("Đang tải ảnh & Commit dữ liệu lên GitHub Cloud..."):
                    ok, msg = push_data_to_github(st.session_state.gh_cfg, st.session_state.app_data, cmsg)
                if ok:
                    st.session_state.sync_status = f"GitHub Cloud ({repo})"
                    st.success(msg)
                else:
                    st.error(msg)

        # Lịch sử phiên bản Commit
        with st.expander("🕒 Lịch sử 10 phiên bản Commit gần nhất & Khôi phục"):
            if st.button("🔄 Tải danh sách phiên bản"):
                commits = fetch_github_commits(get_gh_config(), 10)
                st.session_state.gh_commits = commits
            for c in st.session_state.get("gh_commits", []):
                sha = c.get("sha", "")
                cm = c.get("commit", {})
                cc1, cc2 = st.columns([3.5, 1])
                cc1.markdown(f"**{esc(cm.get('message', ''))}**  \n`{sha[:7]}` • {cm.get('author', {}).get('date', '')[:16]}")
                if cc2.button("Khôi phục", key=f"rst_{sha}"):
                    ok, old_data, msg = restore_from_github_commit(get_gh_config(), sha)
                    if ok and old_data:
                        st.session_state.app_data = old_data
                        save_local_data(old_data)
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
        st.markdown("</div>", unsafe_allow_html=True)

        # Hướng dẫn triển khai Streamlit Cloud + GitHub
        with st.expander("🚀 Hướng dẫn Đẩy Code lên GitHub & Chạy trên Streamlit Community Cloud", expanded=True):
            st.markdown(
                """
                1. **Tạo Repository trên GitHub** (có thể để *Public* hoặc *Private*) và tải tệp **`app.py`** này lên nhánh `main`.
                2. Tạo thêm tệp **`requirements.txt`** trong cùng Repo với 2 dòng:
                ```text
                streamlit>=1.35.0
                Pillow>=10.0.0
                ```
                3. Đăng nhập **[share.streamlit.io](https://share.streamlit.io)** bằng tài khoản GitHub → bấm **Create app** → chọn Repo của dòng họ và tệp `app.py` → bấm **Deploy**.
                4. Vào **Manage app → Settings → Secrets** trên Streamlit Cloud, dán cấu hình sau để ứng dụng tự động kết nối GitHub an toàn (Token ẩn hoàn toàn trên máy chủ):
                ```toml
                GITHUB_OWNER = "ten-github-cua-ban"
                GITHUB_REPO = "gia-pha-ho-vu"
                GITHUB_BRANCH = "main"
                GITHUB_PATH = "data/vutoc_giapha.json"
                GITHUB_TOKEN = "github_pat_..."
                GITHUB_PRIVATE = "true"
                ```
                """
            )

    # Cột phải: Quản lý Bảo Mật 2 Mật Khẩu + Thông tin Dòng Họ + JSON
    with c_right:
        st.markdown('<div class="heritage-card-gold">', unsafe_allow_html=True)
        st.markdown("#### 🔐 Quản Lý Mật Khẩu 2 Lớp (Khách Xem & Admin)")
        st.caption("Mật khẩu được mã hóa SHA-256 trong tệp dữ liệu. Hãy bấm **Push lên GitHub** sau khi đổi để áp dụng ngay cho mọi thành viên.")

        req_viewer = st.toggle(
            "Bắt buộc nhập Mật khẩu Khách Xem khi mở trang web",
            value=sec.get("requireViewerPassword", True),
        )
        if req_viewer != sec.get("requireViewerPassword", True):
            sec["requireViewerPassword"] = req_viewer
            save_local_data(data)
            st.toast("Đã cập nhật chế độ khóa Cổng Khách Xem!", icon="🔐")

        with st.form("change_viewer_pass_form"):
            st.markdown("**1. Đổi Mật Khẩu Khách Xem (Cho con cháu dòng họ)**")
            vp_new = st.text_input("Mật khẩu Khách Xem mới (tối thiểu 4 ký tự)", type="password")
            vp_cfm = st.text_input("Nhập lại Mật khẩu Khách Xem mới", type="password")
            if st.form_submit_button("🔑 Lưu Mật Khẩu Khách Xem", use_container_width=True):
                if len(vp_new) < 4:
                    st.error("Mật khẩu Khách Xem cần tối thiểu 4 ký tự.")
                elif vp_new != vp_cfm:
                    st.error("Mật khẩu nhập lại không khớp.")
                elif sha256_hash(vp_new) == sec.get("adminPasswordHash"):
                    st.error("Mật khẩu Khách Xem không nên trùng với Mật khẩu Admin.")
                else:
                    sec["viewerPasswordHash"] = sha256_hash(vp_new)
                    sec["isDefaultViewer"] = False
                    sec["updatedAt"] = datetime.datetime.now().isoformat()
                    save_local_data(data)
                    st.success("Đã đổi Mật khẩu Khách Xem! Nhớ bấm Push lên GitHub Cloud.")

        with st.form("change_admin_pass_form"):
            st.markdown("**2. Đổi Mật Khẩu Quản Trị Viên (Admin)**")
            ap_old = st.text_input("Mật khẩu Admin hiện tại", type="password")
            ap_new = st.text_input("Mật khẩu Admin mới (tối thiểu 6 ký tự)", type="password")
            ap_cfm = st.text_input("Nhập lại Mật khẩu Admin mới", type="password")
            if st.form_submit_button("👑 Lưu Mật Khẩu Admin", type="primary", use_container_width=True):
                if sha256_hash(ap_old) != sec.get("adminPasswordHash"):
                    st.error("Mật khẩu Admin hiện tại chưa chính xác.")
                elif len(ap_new) < 6:
                    st.error("Mật khẩu Admin mới cần tối thiểu 6 ký tự.")
                elif ap_new != ap_cfm:
                    st.error("Mật khẩu nhập lại không khớp.")
                else:
                    sec["adminPasswordHash"] = sha256_hash(ap_new)
                    sec["isDefaultAdmin"] = False
                    sec["updatedAt"] = datetime.datetime.now().isoformat()
                    save_local_data(data)
                    st.success("Đã đổi Mật khẩu Admin! Nhớ bấm Push lên GitHub Cloud.")
        st.markdown("</div>", unsafe_allow_html=True)

        # Cấu hình thông tin dòng họ & Sao lưu JSON
        with st.expander("🏛️ Chỉnh Sửa Hoành Phi, Câu Đối & Tên Dòng Họ"):
            with st.form("clan_info_form"):
                cn = st.text_input("Tên Dòng Họ", value=clan.get("name", ""))
                cs = st.text_input("Khẩu hiệu / Dòng phụ", value=clan.get("subTitle", ""))
                ch = st.text_input("Quê quán / Từ đường", value=clan.get("hometown", ""))
                cp = st.text_input("Hoành Phi", value=clan.get("hoanhPhi", ""))
                cd = st.text_input("Câu Đối", value=clan.get("cauDoi", ""))
                if st.form_submit_button("💾 Lưu Thông Tin Dòng Họ", type="primary"):
                    data["clanInfo"] = {"name": cn, "subTitle": cs, "hometown": ch, "hoanhPhi": cp, "cauDoi": cd}
                    save_local_data(data)
                    st.success("Đã cập nhật thông tin dòng họ!")
                    st.rerun()

        with st.expander("💾 Sao Lưu / Khôi Phục Tệp JSON & Xóa Làm Lại"):
            st.download_button(
                "📥 Tải file vutoc_giapha.json",
                data=json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"),
                file_name="vutoc_giapha.json",
                mime="application/json",
                use_container_width=True,
            )
            imp = st.file_uploader("📂 Nhập dữ liệu từ file JSON", type=["json"])
            if imp is not None:
                try:
                    parsed = normalize_app_data(json.loads(imp.getvalue().decode("utf-8")))
                    st.session_state.app_data = parsed
                    save_local_data(parsed)
                    st.success(f"Đã nhập thành công {len(parsed['members'])} thành viên!")
                    st.rerun()
                except Exception as ex:
                    st.error(f"Lỗi đọc JSON: {ex}")

            st.markdown("---")
            confirm_reset = st.checkbox("Tôi xác nhận muốn xóa toàn bộ danh sách thành viên & quỹ để làm lại từ đầu")
            if st.button("🗑️ Xóa Sạch Dữ Liệu Để Làm Lại", disabled=not confirm_reset, use_container_width=True):
                keep_sec = data["securityConfig"]
                keep_clan = data["clanInfo"]
                fresh = get_empty_starter_data()
                fresh["securityConfig"] = keep_sec
                fresh["clanInfo"] = keep_clan
                st.session_state.app_data = fresh
                save_local_data(fresh)
                st.success("Đã làm sạch dữ liệu thành công!")
                st.rerun()


# ==================== 12. ĐIỂM KHỞI CHẠY CHÍNH CỦA ỨNG DỤNG ====================
def main() -> None:
    init_session_state()
    inject_heritage_css()

    # Nếu chưa vượt qua Cổng Bảo Mật 2 Lớp -> Chỉ hiển thị Màn Hình Khóa
    if st.session_state.auth_role is None:
        render_security_gate()
        return

    render_sidebar()

    # Banner Hoành Phi đầu trang
    clan = st.session_state.app_data.get("clanInfo", {})
    role_badge = "👑 QUẢN TRỊ VIÊN (ADMIN)" if is_admin() else "👁️ THÀNH VIÊN XEM PHẢ"
    st.markdown(
        f"""
        <div class="hoanh-phi-banner">
            <div class="hp-badge">{role_badge} • STREAMLIT CLOUD + GITHUB EDITION</div>
            <h1 class="hp-title">{esc(clan.get("name", "VŨ TỘC GIA PHẢ"))}</h1>
            <div class="hp-sub">{esc(clan.get("subTitle", "Di Sản Đồng Bằng Sông Hồng • Nhân Hậu — Trí Tuệ"))}</div>
            <div class="hp-couplet">✦ {esc(clan.get("hoanhPhi", "Đức Lưu Quang"))} &nbsp;|&nbsp; {esc(clan.get("cauDoi", ""))} ✦</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tabs = st.tabs([
        "🌳 Phả Đồ SVG & Hồ Sơ",
        "📜 Sổ Phả Hệ",
        "🕯️ Lịch Giỗ & Văn Khấn",
        "💰 Quỹ Họ & Thu–Chi",
        "🏛️ Mộ Phần & Hán–Nôm",
        "☁️ Bảo Mật & GitHub",
    ])

    with tabs[0]:
        render_tab_tree()
    with tabs[1]:
        render_tab_registry()
    with tabs[2]:
        render_tab_lunar()
    with tabs[3]:
        render_tab_finance()
    with tabs[4]:
        render_tab_heritage()
    with tabs[5]:
        render_tab_cloud_and_security()


if __name__ == "__main__":
    main()