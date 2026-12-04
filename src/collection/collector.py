"""
Cào bình luận top-level từ các bài Facebook công khai.

"""

import argparse
import csv
import hashlib
import random
import re
import shutil
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
from dateutil import parser as dtparser
from playwright.sync_api import sync_playwright

from src.collection import config as C

TZ = ZoneInfo(C.TIMEZONE_ID)

COMMENT_COLS = [
    "comment_id",
    "post_id",
    "parent_comment_id",
    "comment_text",
    "commented_at",
    "reaction_count",
    "is_reply",
    "crawled_at",
]
LOG_COLS = [
    "run_id",
    "post_key",
    "post_id",
    "started_at",
    "finished_at",
    "sampling_mode",
    "requested_limit",
    "fetched_count",
    "status",
    "error_reason",
]

MORE_RE = re.compile(
    r"Xem thêm bình luận|Xem các bình luận trước|Xem thêm các bình luận|"
    r"Xem \d+ bình luận khác|View more comments|View previous comments|"
    r"See more comments|View \d+ more comments",
    re.I,
)
SORT_RE = re.compile(
    r"Phù hợp nhất|Mới nhất|Tất cả bình luận|Most relevant|Newest|All comments", re.I
)
ALL_RE = re.compile(r"Tất cả bình luận|All comments", re.I)
NEWEST_RE = re.compile(r"Mới nhất|Newest", re.I)
UNAVAILABLE_RE = re.compile(
    r"Nội dung này hiện không hiển thị|Bạn hiện không xem được nội dung này|"
    r"This content isn't available|This Page Isn't Available|Trang này không hiển thị",
    re.I,
)

# Chỉ lấy bình luận cấp 1: link thời gian có comment_id nhưng KHÔNG có reply_comment_id.
# Không đọc tên/profile người bình luận.
EXTRACT_JS = r"""
() => {
  const out = new Map();
  const id = a => { try {
    const u = new URL(a.href, location.href);
    if (u.searchParams.has('reply_comment_id')) return null;
    const c = u.searchParams.get('comment_id');
    return c && /^\d+$/.test(c) ? c : null;
  } catch { return null; } };
  for (const link of document.querySelectorAll('a[href*="comment_id"]')) {
    const cid = id(link);
    if (!cid || out.has(cid)) continue;
    let box = link.parentElement;
    for (let depth = 0; box && depth < 12; depth++, box = box.parentElement) {
      const ids = new Set([...box.querySelectorAll('a[href*="comment_id"]')].map(id).filter(Boolean));
      if (ids.size > 1) break;
      if (box.querySelector('a[href*="reply_comment_id"]')) break;
      let nodes = [...box.querySelectorAll('[dir="auto"]')].filter(n =>
        !n.closest('a,button,[role="button"]') &&
        !n.querySelector('[dir="auto"]') && n.getClientRects().length);
      const parts = nodes.map(n => {
        const c = n.cloneNode(true);
        c.querySelectorAll('img[alt]').forEach(i => i.replaceWith(document.createTextNode(i.alt)));
        return (c.textContent || '').trim();
      }).filter(t => t && !/^(Thích|Phản hồi|Trả lời|Like|Reply|Xem thêm|See more|\d+\s*(phút|giờ|ngày|tuần|năm|h|d|w|y))$/i.test(t));
      if (!parts.length) continue;
      let react = null;
      for (const e of box.querySelectorAll('[aria-label]')) {
        const m = (e.getAttribute('aria-label') || '').match(/^(\d[\d.,]*\s*[KkMN]?)\s*(reactions?|cảm xúc)/i);
        if (m) { react = m[1]; break; }
      }
      out.set(cid, {cid, text: [...new Set(parts)].join('\n'), react});
      break;
    }
  }
  return [...out.values()];
}
"""


class Checkpoint(Exception):
    pass


# ---------- tiện ích ----------
def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def sleep(page, rng):
    page.wait_for_timeout(int(random.uniform(*rng) * 1000))


def parse_count(s):
    """'1,2K' -> 1200 ; '1.234' -> 1234 ; '2 N' -> 2000 ; không đọc được -> None."""
    if not s:
        return None
    s = s.strip()
    m = re.fullmatch(r"([\d.,]+)\s*([KkMmNn]|Tr)?", s)
    if not m:
        return None
    num, suf = m.group(1), (m.group(2) or "").lower()
    if suf:
        mult = {"k": 1_000, "n": 1_000, "m": 1_000_000, "tr": 1_000_000}[suf]
        return int(round(float(num.replace(",", ".")) * mult))
    digits = re.sub(r"[.,]", "", num)
    return int(digits) if digits else None


def parse_fb_datetime(text):
    """Tooltip tuyệt đối (vi/en) -> ISO 8601 +07:00 ; lỗi -> ''."""
    if not text:
        return ""
    t = " ".join(text.split())
    try:
        dm = re.search(r"(\d{1,2})\s*tháng\s*(\d{1,2}),?\s*(\d{4})", t, re.I)
        if dm:
            d, mo, y = map(int, dm.groups())
            tm = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM|SA|CH)?", t, re.I)
            hh, mm = (int(tm.group(1)), int(tm.group(2))) if tm else (0, 0)
            ap = (tm.group(4) or "").upper() if tm else ""
            if ap in ("PM", "CH") and hh < 12:
                hh += 12
            if ap in ("AM", "SA") and hh == 12:
                hh = 0
            return datetime(y, mo, d, hh, mm, tzinfo=TZ).isoformat(timespec="seconds")
        dt = dtparser.parse(t.replace(" at ", " "), fuzzy=True)
        return dt.replace(tzinfo=TZ).isoformat(timespec="seconds")
    except Exception:
        return ""


def append_rows(path, cols, rows):
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    if not is_new:
        with path.open(encoding="utf-8-sig", newline="") as f:
            if next(csv.reader(f)) != cols:
                raise ValueError(f"CSV schema mismatch: {path}")
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        if is_new:
            w.writeheader()
        w.writerows(rows)


def existing_comment_ids():
    if not C.RAW_COMMENTS_FILE.exists():
        return set()
    df = pd.read_csv(C.RAW_COMMENTS_FILE, dtype=str, keep_default_na=False)
    return set(df["comment_id"])


def drop_post_comments(post_id):
    if not C.RAW_COMMENTS_FILE.exists():
        return
    df = pd.read_csv(C.RAW_COMMENTS_FILE, dtype=str, keep_default_na=False)
    df[df["post_id"] != post_id].to_csv(
        C.RAW_COMMENTS_FILE, index=False, encoding="utf-8"
    )


def update_posts(paths, url, fields):
    """Ghi trạng thái/số liệu vào các file posts (khớp theo post_url)."""
    for p in paths:
        df = pd.read_csv(p, dtype=str, keep_default_na=False)
        mask = df["post_url"] == url
        if mask.any():
            for k, v in fields.items():
                if v is not None:
                    df.loc[mask, k] = str(v)
            df.to_csv(p, index=False, encoding="utf-8")


# ---------- thao tác trang ----------
def check_page(page):
    if (
        re.search(r"checkpoint|/login", page.url)
        or page.locator('input[name="email"]').count()
    ):
        raise Checkpoint(f"Phiên hết hạn hoặc bị checkpoint: {page.url}")
    body = page.inner_text("body")[:3000]
    if UNAVAILABLE_RE.search(body):
        raise RuntimeError("unavailable")


def resolve_post_id(page, current):
    if re.fullmatch(r"\d+(?:_\d+)?", current or ""):
        return current, "kept"
    url = page.url
    for pat in [
        r"/posts/(?:[^/?]+/)?(\d+)",
        r"/videos/(\d+)",
        r"/reel/(\d+)",
        r"[?&](?:story_fbid|fbid|v)=(\d+)",
    ]:
        m = re.search(pat, url)
        if m:
            return m.group(1), "url"
    html = page.content()
    for pat in [r'"top_level_post_id":"(\d+)"', r'"post_id":"(\d+)"']:
        m = re.search(pat, html)
        if m:
            return m.group(1), "html"
    raise RuntimeError("post_id_unresolved")


def scroll_post_dialog(page):
    dialog = page.locator('[role="dialog"]').last

    if dialog.count() and dialog.is_visible():
        dialog.hover(timeout=3000)
    else:
        page.mouse.move(640, 450)

    for _ in range(5):
        page.mouse.wheel(0, 500)
        page.wait_for_timeout(1000)

    page.wait_for_timeout(2000)


def debug_engagement_dom(page):
    data = page.evaluate(r"""
    () => {
        const result = {};

        result.dialogs =
            document.querySelectorAll('[role="dialog"]').length;

        for (const role of [
            "like_button",
            "comment_button",
            "share_button"
        ]) {
            const markers = [...document.querySelectorAll(
                `[data-ad-rendering-role="${role}"]`
            )];

            result[role] = {
                count: markers.length,
                candidates: markers.slice(0, 10).map(marker => {
                    let node = marker;
                    const levels = [];

                    for (let i = 0; i < 5 && node; i++) {
                        levels.push({
                            level: i,
                            tag: node.tagName,
                            visible: node.getClientRects().length > 0,
                            numbers: [...node.querySelectorAll(
                                'span[dir="auto"]'
                            )]
                            .map(s => s.textContent.trim())
                            .filter(t =>
                                /^\d+(?:[.,]\d+)*\s*(K|M|N|Tr)?$/i.test(t)
                            )
                        });

                        node = node.parentElement;
                    }

                    return {
                        inside_dialog: !!marker.closest('[role="dialog"]'),
                        levels
                    };
                })
            };
        }

        return result;
    }
    """)

    import json

    print("\n=== DEBUG DOM START ===")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print("=== DEBUG DOM END ===\n")


def get_post_meta(page):
    meta = {
        "post_text": None,
        "comment_count": None,
        "share_count": None,
        "reaction_count": None,
    }

    data = page.evaluate(r"""
    () => {
        const visible = el => {
            if (!el || !el.getClientRects().length)
                return false;

            const style = getComputedStyle(el);

            return style.display !== "none"
                && style.visibility !== "hidden";
        };

        const numberPattern =
            /^\d+(?:[.,]\d+)*\s*(?:K|M|N|Tr)?$/i;

        const roles = {
            reaction_count: "like_button",
            comment_count: "comment_button",
            share_count: "share_button"
        };

        const result = {
            reaction_count: null,
            comment_count: null,
            share_count: null,
            post_text: null
        };

        // Tìm các dialog chứa thanh tương tác.
        const dialogs = [
            ...document.querySelectorAll('[role="dialog"]')
        ].filter(visible);

        const postDialogs = dialogs.filter(dialog =>
            Object.values(roles).every(role =>
                [...dialog.querySelectorAll(
                    `[data-ad-rendering-role="${role}"]`
                )].some(marker =>
                    visible(marker) &&
                    marker.closest('[role="dialog"]') === dialog
                )
            )
        );

        // Chỉ chọn dialog nếu xác định được duy nhất.
        const root = postDialogs.length === 1
            ? postDialogs[0]
            : null;

        function readCount(role) {
            const markers = [
                ...(root || document).querySelectorAll(
                    `[data-ad-rendering-role="${role}"]`
                )
            ];

            const candidates = [];

            for (const marker of markers) {
                const container =
                    marker.parentElement?.parentElement;

                if (!visible(marker) ||
                    !visible(container)) continue;

                const dialog =
                    marker.closest('[role="dialog"]');

                if (root && dialog !== root) continue;

                const numbers = [
                    ...container.querySelectorAll(
                        'span[dir="auto"]'
                    )
                ]
                    .filter(visible)
                    .map(el => el.textContent.trim())
                    .filter(t => numberPattern.test(t));

                if (numbers.length === 1) {
                    candidates.push({
                        value: numbers[0],
                        insideDialog: visible(dialog)
                    });
                }
            }

            // Ưu tiên dữ liệu trong dialog.
            const inside = candidates.filter(
                c => c.insideDialog
            );

            if (inside.length === 1) {
                return inside[0].value;
            }

            // Có nhiều ứng viên trong dialog:
            // không tự chọn để tránh lấy nhầm.
            if (inside.length > 1) {
                return null;
            }

            // Có dialog nhưng không xác định được
            // thanh tương tác: không lấy bài nền.
            if (dialogs.length > 0) {
                return null;
            }

            // Fallback cho bài không có dialog.
            return candidates.length === 1
                ? candidates[0].value
                : null;
        }

        for (const [field, role] of Object.entries(roles)) {
            result[field] = readCount(role);
        }

        // Nội dung bài đăng.
        const messages = [
            ...(root || document).querySelectorAll(
                '[data-ad-rendering-role="story_message"],' +
                '[data-ad-comet-preview="message"],' +
                '[data-ad-preview="message"]'
            )
        ].filter(visible);

        if (messages.length === 1) {
            result.post_text =
                messages[0].innerText.trim() || null;
        }

        return result;
    }
    """)

    for field in [
        "reaction_count",
        "comment_count",
        "share_count",
    ]:
        raw = data.get(field)

        if raw:
            try:
                meta[field] = parse_count(raw)
            except (ValueError, TypeError):
                meta[field] = None

    meta["post_text"] = data.get("post_text")

    print(
        "  Raw engagement:",
        {
            "reaction_count": data["reaction_count"],
            "comment_count": data["comment_count"],
            "share_count": data["share_count"],
        },
    )

    print(
        "  Engagement:",
        {
            "reaction_count": meta["reaction_count"],
            "comment_count": meta["comment_count"],
            "share_count": meta["share_count"],
        },
    )

    return meta


def open_video_comments(page, url):
    if not re.search(r"/share/v/|/videos/|/reel/|[?&]v=", url + " " + page.url):
        return
    if page.locator('a[href*="comment_id"]').count():
        return
    buttons = page.get_by_role(
        "button",
        name=re.compile(
            r"^(?:Bình luận|Comment|Comments|Xem bình luận|View comments|[\d.,]+\s*(?:bình luận|comments?))$",
            re.I,
        ),
    )
    if buttons.count() == 1:
        try:
            buttons.first.click(timeout=3000)
            page.wait_for_timeout(2500)
        except Exception:
            pass


def set_all_comments(page):
    """Ép 'Tất cả bình luận'. Trả về chế độ thực tế để ghi vào crawl_log."""
    try:
        sw = page.get_by_role("button", name=SORT_RE).first
        if not sw.count():
            return "unknown"
        label = sw.inner_text()
        if ALL_RE.search(label):
            return "all_comments"
        sw.click()
        page.wait_for_timeout(1200)
        for rx, name in [(ALL_RE, "all_comments"), (NEWEST_RE, "newest")]:
            item = page.get_by_role("menuitem").filter(has_text=rx).first
            if item.count():
                item.click()
                page.wait_for_timeout(2500)
                return name
        page.keyboard.press("Escape")
        return "most_relevant_default"
    except Exception:
        return "unknown"


def click_more(page):
    clicked = False
    btns = page.locator('div[role="button"], span[role="button"]').filter(
        has_text=MORE_RE
    )
    for i in range(min(btns.count(), 3)):
        try:
            btns.nth(i).click(timeout=2000)
            clicked = True
            page.wait_for_timeout(800)
        except Exception:
            pass
    return clicked


def is_video_page(page, url):
    return bool(
        re.search(r"/reel/|/share/[rv]/|/videos/|[?&]v=", url + " " + page.url, re.I)
    )


def guard_video(page, expected_url):
    if page.url.split("#")[0].rstrip("/") != expected_url:
        raise RuntimeError("video_navigation_changed")


def prepare_video_panel(page, manual=False):
    # Never wheel over the video. Open a uniquely identified comment control.
    if not page.evaluate(VIDEO_PANEL_JS):
        controls = page.get_by_role(
            "button",
            name=re.compile(
                r"^(?:(?:Xem |View )?(?:bình luận|comments?)|[\d.,]+\s*(?:bình luận|comments?))$",
                re.I,
            ),
        )
        visible = [b for b in controls.all() if b.is_visible()]
        if len(visible) == 1:
            visible[0].click(timeout=3000)
            page.wait_for_timeout(2000)
    if manual and not page.evaluate(VIDEO_PANEL_JS):
        input("  Mở bảng bình luận của đúng video trong Chromium, rồi nhấn Enter: ")
    page.wait_for_timeout(1000)
    if not page.evaluate(VIDEO_PANEL_JS):
        raise RuntimeError("video_comment_panel_not_found")


# Locate the actual scroll ancestor of comment links, not the tall content div.
VIDEO_PANEL_JS = r"""
() => {
    const attr = 'data-collector-comment-panel';
    document.querySelectorAll('[' + attr + ']').forEach(e => e.removeAttribute(attr));
    const candidates = new Map();
    for (const link of document.querySelectorAll('a[href*="comment_id"]')) {
        const lr = link.getBoundingClientRect();
        if (!link.getClientRects().length || lr.left < innerWidth * .48) continue;
        for (let el = link.parentElement; el && el !== document.body; el = el.parentElement) {
            const r = el.getBoundingClientRect();
            if (r.left < innerWidth * .48 || r.width < 180 || r.height < 100) continue;
            if (!/auto|scroll|overlay/.test(getComputedStyle(el).overflowY)) continue;
            if (el.scrollHeight <= el.clientHeight + 8) continue;
            const x = (Math.max(0,r.left) + Math.min(innerWidth,r.right))/2;
            const top = Math.max(0,r.top), bottom = Math.min(innerHeight,r.bottom);
            if (bottom-top < 100 || x >= innerWidth) continue;
            const y = top + (bottom-top)*.55;
            const hit = document.elementFromPoint(x,y);
            if (!hit || !el.contains(hit)) continue;
            const old = candidates.get(el);
            candidates.set(el, {el,x,y,count:(old?.count || 0)+1,
                top:el.scrollTop, height:el.clientHeight, total:el.scrollHeight});
        }
    }
    const list = [...candidates.values()].sort((a,b)=>b.count-a.count || a.height-b.height);
    if (!list.length) {
        const links = [...document.querySelectorAll('a[href*="comment_id"]')].filter(a => a.getClientRects().length && a.getBoundingClientRect().left > innerWidth*.48);
        if (!links.length) return null;
        let el = links[0].parentElement;
        while (el && el !== document.body) {
            const r = el.getBoundingClientRect();
            if (r.left >= innerWidth*.48 && r.width >= 180 && r.height >= 100 && links.every(a=>el.contains(a))) {
                el.setAttribute(attr,'1');
                return {x:Math.min(innerWidth-10,r.left+r.width/2),y:Math.min(innerHeight-20,Math.max(0,r.top)+100),top:el.scrollTop,height:el.clientHeight,total:el.scrollHeight, fallback:true};
            }
            el=el.parentElement;
        }
        return null;
    }
    const {el,...info} = list[0];
    el.setAttribute(attr,'1');
    return info;
}
"""


def scroll_video_panel(page):
    panel = page.evaluate(VIDEO_PANEL_JS)
    if not panel:
        print("  [Reel] Không xác định được vùng bình luận.")
        return False
    original_url = page.url.split("#")[0].rstrip("/")
    step = max(100, min(350, int(panel["height"] * 0.55)))
    if not panel.get("fallback"):
        # Scroll only the verified element; never send wheel to the video.
        result = page.evaluate(
            r"""step => {
            const el = document.querySelector('[data-collector-comment-panel]');
            if (!el) return null;
            const before = el.scrollTop;
            el.scrollTop += step;
            return {before, after:el.scrollTop, client:el.clientHeight, total:el.scrollHeight};
        }""",
            step,
        )
        page.wait_for_timeout(2500)
        guard_video(page, original_url)
        print(f"  [Reel] panel metrics: {result}")
        if result and result["after"] > result["before"]:
            return True
    # At bottom or no scrollable ancestor: allow manual scroll on right only.
    if getattr(page, "_collector_manual_scroll", False):
        input(
            "  [Reel] Cuộn bảng bình luận bên phải trong Chromium (không đổi video), rồi Enter: "
        )
        guard_video(page, original_url)
        page.wait_for_timeout(1200)
        return True
    return False


def load_comments(page, target, no_time=False, video_url=None):
    collected = {}
    stall = 0
    for _ in range(C.MAX_SCROLL_ROUNDS):
        check_page(page)
        if video_url:
            guard_video(page, video_url)
            if not page.evaluate(VIDEO_PANEL_JS):
                return "panel_not_found", list(collected.values())
        else:
            expand_truncated(page)
        before = len(collected)
        for item in page.evaluate(
            EXTRACT_JS
            if not video_url
            else EXTRACT_JS.replace(
                "if (!cid || out.has(cid))",
                "if (!link.closest('[data-collector-comment-panel]') || !link.getClientRects().length || !cid || out.has(cid))",
            )
        ):
            if item["cid"] not in collected and item["text"].strip():
                item["timestamp"] = (
                    ""
                    if no_time
                    else read_timestamp(page, item["cid"], safe_video=bool(video_url))
                )
                if video_url:
                    guard_video(page, video_url)
                collected[item["cid"]] = item
                if len(collected) >= target:
                    return "limit", list(collected.values())
        if video_url:
            print(
                f"  [Reel] observed={len(collected)}; new_in_round={len(collected)-before}"
            )
        stall = stall + 1 if len(collected) == before else 0
        if stall >= (
            max(8, C.STALL_ROUNDS_TO_STOP) if video_url else C.STALL_ROUNDS_TO_STOP
        ):
            return "stalled", list(collected.values())
        if video_url:
            if not scroll_video_panel(page):
                return "panel_stalled", list(collected.values())
        else:
            click_more(page)
            page.mouse.wheel(0, 1000)
        sleep(page, C.DELAY_BETWEEN_SCROLLS)
    return "max_rounds", list(collected.values())


def debug_page(page, run_id):
    # Chỉ lưu thống kê selector, không lưu HTML, cookie hoặc ảnh chứa danh tính.
    counts = page.evaluate("""() => ({
        articles: document.querySelectorAll('[role=article]').length,
        comment_links: document.querySelectorAll('a[href*=comment_id]').length,
        dialogs: document.querySelectorAll('[role=dialog]').length
    })""")
    print("  DOM diagnostic:", counts)
    print("  Kiểm tra trực tiếp cửa sổ Facebook: bài và bình luận có hiển thị không?")


def expand_truncated(page):
    for rx in ("Xem thêm", "See more"):
        btns = page.locator('div[role="article"] div[role="button"]').filter(
            has_text=re.compile(rf"^{rx}$")
        )
        for i in range(min(btns.count(), 60)):
            try:
                btns.nth(i).click(timeout=1000)
            except Exception:
                pass


def read_timestamp(page, cid, safe_video=False):
    loc = page.locator(
        f'a[href*="comment_id={cid}"]:not([href*="reply_comment_id"])'
    ).first
    try:
        if safe_video:
            loc = page.locator(
                f'[data-collector-comment-panel] a[href*="comment_id={cid}"]:not([href*="reply_comment_id"])'
            ).first
            if not loc.count():
                return ""
            box = loc.bounding_box(timeout=1000)
            vp = page.viewport_size
            if (
                not box
                or not vp
                or not (0 <= box["x"] < vp["width"] and 0 <= box["y"] < vp["height"])
            ):
                return ""
            if not loc.evaluate(
                "el => { const r=el.getBoundingClientRect(); const h=document.elementFromPoint(r.x+Math.min(2,r.width/2),r.y+Math.min(2,r.height/2)); return !!h && el.contains(h); }"
            ):
                return ""
            page.mouse.move(
                box["x"] + min(2, box["width"] / 2),
                box["y"] + min(2, box["height"] / 2),
            )
        else:
            loc.scroll_into_view_if_needed(timeout=3000)
            loc.hover(timeout=3000)
        tip = page.locator('[role="tooltip"]').last
        tip.wait_for(state="visible", timeout=2500)
        text = tip.inner_text()
        page.mouse.move(0, 0)
        page.wait_for_timeout(300)
        return parse_fb_datetime(text)
    except Exception:
        return ""


# ---------- cào một bài ----------
def crawl_post(page, row, args, run_id, paths):
    started = now_iso()
    url = row["post_url"]
    limit = C.MAX_COMMENTS_PER_POST
    post_id, mode, status, reason, fetched = row["post_id"], "unknown", "failed", "", 0
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        check_page(page)

        post_id, src = resolve_post_id(page, row["post_id"])
        if src == "synthetic":
            reason = "post_id_synthetic"
        video = is_video_page(page, url)
        video_url = page.url.split("#")[0].rstrip("/") if video else None
        if video:
            meta = dict.fromkeys(
                ["post_text", "reaction_count", "comment_count", "share_count"]
            )
            if not args.metadata_only:
                prepare_video_panel(page, args.manual_video)
            guard_video(page, video_url)
        else:
            scroll_post_dialog(page)
            meta = get_post_meta(page)
            open_video_comments(page, url)

        page.wait_for_timeout(2000)

        later = meta.copy() if video else get_post_meta(page)
        for k, v in later.items():
            if meta[k] is None:
                meta[k] = v
        if args.metadata_only:
            update_posts(paths, url, {**meta, "post_id": post_id})
            print("  -> metadata_only; giữ nguyên trạng thái bình luận")
            return
        mode = "unknown" if video else set_all_comments(page)

        stop, items = load_comments(
            page, limit * C.OVERSAMPLE_FACTOR, args.no_time, video_url
        )
        if video_url:
            guard_video(page, video_url)
        if not items:
            debug_page(page, run_id)

        observed = list(items)
        if len(items) > limit:
            items = random.Random(C.SAMPLE_SEED).sample(items, limit)
            sampling = f"{mode}+random_sample_seed{C.SAMPLE_SEED}"
        else:
            sampling = f"{mode}+observed_{stop}"

        done = existing_comment_ids()
        if args.force:
            # Không xóa dữ liệu cũ khi chạy lại.
            pass
        crawled_at, rows = now_iso(), []
        for it in items:
            if it["cid"] in done:
                continue
            ts = it["timestamp"]
            rows.append(
                {
                    "comment_id": it["cid"],
                    "post_id": post_id,
                    "parent_comment_id": "",
                    "comment_text": it["text"],
                    "commented_at": ts,
                    "reaction_count": parse_count(it["react"]),
                    "is_reply": "false",
                    "crawled_at": crawled_at,
                }
            )
        if video and C.RAW_COMMENTS_FILE.exists():
            prior = pd.read_csv(C.RAW_COMMENTS_FILE, dtype=str, keep_default_na=False)
            remaining = max(
                0,
                limit - prior.loc[prior["post_id"].eq(post_id), "comment_id"].nunique(),
            )
            rows = rows[:remaining]
        append_rows(C.RAW_COMMENTS_FILE, COMMENT_COLS, rows)
        if not args.no_time and C.RAW_COMMENTS_FILE.exists():
            old = pd.read_csv(C.RAW_COMMENTS_FILE, dtype=str, keep_default_na=False)
            times = {i["cid"]: i["timestamp"] for i in observed if i["timestamp"]}
            mask = old["post_id"].eq(post_id) & old["commented_at"].eq("")
            old.loc[mask, "commented_at"] = (
                old.loc[mask, "comment_id"].map(times).fillna("")
            )
            old.to_csv(C.RAW_COMMENTS_FILE, index=False, encoding="utf-8")
        fetched = len(rows)
        mode = sampling

        if not items:
            status, reason = "failed", (reason + "|no_comments_extracted").strip("|")
        elif items:
            status, reason = "partial", (
                reason + "|incomplete_or_unverified_coverage"
            ).strip("|")
        else:
            status = "success"

        update_posts(
            paths,
            url,
            {
                "post_id": post_id,
                "post_text": meta["post_text"],
                "reaction_count": meta["reaction_count"],
                "comment_count": meta["comment_count"],
                "share_count": meta["share_count"],
                "crawled_at": now_iso(),
                "crawl_status": status,
            },
        )
    except Checkpoint:
        raise
    except Exception as e:
        status, reason = "failed", (reason + "|" + str(e)[:150]).strip("|")
        if args.metadata_only:
            print("  -> metadata failed:", reason)
            return
        update_posts(paths, url, {"crawl_status": "failed", "crawled_at": now_iso()})

    if status == "failed" and row.get("crawl_status") in ("partial", "success"):
        update_posts(paths, url, {"crawl_status": row["crawl_status"]})
    append_rows(
        C.CRAWL_LOG_FILE,
        LOG_COLS,
        [
            {
                "run_id": run_id,
                "post_key": row.get("post_key", ""),
                "post_id": post_id,
                "started_at": started,
                "finished_at": now_iso(),
                "sampling_mode": mode,
                "requested_limit": limit,
                "fetched_count": fetched,
                "status": status,
                "error_reason": reason,
            }
        ],
    )
    print(f"  -> {status} | {fetched} bình luận | {mode} | {reason}")


# ---------- main ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", choices=["pilot", "all"], default="pilot")
    ap.add_argument("--event", help="chỉ cào một event_id, ví dụ EV005")
    ap.add_argument("--max-posts", type=int)
    ap.add_argument("--video-only", action="store_true")
    ap.add_argument("--post-id", help="chỉ cào đúng post_id")
    ap.add_argument(
        "--retry-failed", action="store_true", help="chỉ cào lại bài failed"
    )
    ap.add_argument(
        "--force", action="store_true", help="cào lại cả bài success/partial"
    )
    ap.add_argument(
        "--no-time", action="store_true", help="bỏ qua đọc giờ (chạy thử nhanh)"
    )
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--event-from", type=str, default=None)
    ap.add_argument("--event-to", type=str, default=None)

    ap.add_argument("--metadata-only", action="store_true")
    ap.add_argument(
        "--manual-scroll",
        action="store_true",
        help="cuộn tay bảng Reel nếu tự động không tiến được",
    )
    ap.add_argument(
        "--manual-video",
        action="store_true",
        help="mở bảng bình luận video thủ công nếu cần",
    )
    args = ap.parse_args()
    from src.collection.repair_crawl_log import repair

    repair(C.CRAWL_LOG_FILE)

    in_file = C.PILOT_POSTS_FILE if args.input == "pilot" else C.POSTS_FILE
    paths = [in_file] + (
        [C.POSTS_FILE] if args.input == "pilot" else [C.PILOT_POSTS_FILE]
    )
    paths = [p for p in paths if p.exists()]
    for p in paths:  # sao lưu một lần
        bak = p.with_suffix(".bak.csv")
        if not bak.exists():
            shutil.copy(p, bak)

    df = pd.read_csv(in_file, dtype=str, keep_default_na=False)
    if args.event:
        df = df[df["event_id"] == args.event]
    if args.event_from:
        df = df[df["event_id"] >= args.event_from.upper()]
    if args.event_to:
        df = df[df["event_id"] <= args.event_to.upper()]
    if args.post_id:
        df = df[df["post_id"] == args.post_id]
    if args.video_only:
        df = df[
            df["post_url"].str.contains(
                r"/reel/|/share/[rv]/|/videos/|[?&]v=", case=False, regex=True
            )
        ]
    if args.retry_failed:
        df = df[df["crawl_status"] == "failed"]
    elif not args.force and not args.metadata_only:
        df = df[~df["crawl_status"].isin(["success", "partial"])]
    if args.max_posts:
        df = df.head(args.max_posts)
    todo = df.to_dict("records")
    print(f"Sẽ cào {len(todo)} bài.")
    if not todo:
        return

    run_id = uuid.uuid4().hex[:8]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=args.headless or C.HEADLESS)
        ctx = browser.new_context(
            storage_state=str(C.STATE_FILE),
            locale=C.LOCALE,
            timezone_id=C.TIMEZONE_ID,
            viewport={"width": 1280, "height": 900},
        )
        page = ctx.new_page()
        page._collector_manual_scroll = args.manual_scroll
        try:
            for i, row in enumerate(todo, 1):
                print(f"[{i}/{len(todo)}] {row['event_id']} {row['post_url']}")
                crawl_post(page, row, args, run_id, paths)
                if i < len(todo):
                    sleep(page, C.DELAY_BETWEEN_POSTS)
        except Checkpoint as e:
            print(
                f"\n[DỪNG] {e}\nĐừng cố vượt checkpoint. Xử lý tay trên trình duyệt "
                "rồi chạy lại (script tự bỏ qua bài đã xong)."
            )
        finally:
            try:
                ctx.storage_state(path=str(C.STATE_FILE))
            except Exception:
                pass
            browser.close()


if __name__ == "__main__":
    main()
