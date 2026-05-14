"""
Google Maps 評論抓取工具（SeleniumBase UC 反偵測版 v2）

改良重點 vs v1：
- 店家名稱／評分／評論總數抓取更健壯（多 selector + retry）
- 加入隨機 delay 與 UA 旋轉，降低被 Google 偵測機率
- 抓完印星等分布摘要，使用者一眼看懂結果
- 進度條改成 [N/max] 格式，更直觀

用法：
  python scraper.py "店家名稱 地區"
  python scraper.py --url "Google Maps URL"
  python scraper.py "美龍食品行 頭份" --max 50 --output reviews.json
  python scraper.py "店名" --sort all              # 四種排序合併去重（推薦）
"""

import argparse
import json
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from seleniumbase import SB
from selenium.webdriver.common.action_chains import ActionChains
from bs4 import BeautifulSoup


# ---------- 反偵測：隨機 delay 與 UA ----------

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_2_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
]


def jitter_sleep(base: float, spread: float = 0.5):
    """加入隨機抖動的 sleep，仿真人。"""
    delay = base + random.uniform(0, spread)
    time.sleep(delay)


# ---------- 主要常數 ----------

SORT_OPTIONS = {
    "relevant": 0,
    "newest": 1,
    "highest": 2,
    "lowest": 3,
}

SORT_LABELS = {
    "relevant": "最相關（熱門）",
    "newest": "最新",
    "highest": "最高評分",
    "lowest": "最低評分",
}

# 評論區塊 selector（如果 Google 改版可以調這裡）
REVIEW_BLOCK = "div.jftiEf.fontBodyMedium"

# 滾動容器（多個候選）
SCROLL_SELECTORS = [
    ".m6QErb.DxyBCb.kA9KIf.dS8AEf.XiKgde",
    ".m6QErb.DxyBCb.kA9KIf.dS8AEf",
    "div.m6QErb.DxyBCb",
]


# ---------- 搜尋與導航 ----------

def get_place_url_from_search(sb, query: str) -> str:
    """用搜尋詞找店家 URL"""
    search_url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}"
    sb.open(search_url)
    jitter_sleep(4)

    if "/place/" in sb.get_current_url():
        return sb.get_current_url()

    # 多個結果 → 點第一個
    try:
        sb.click('[role="feed"] > div:first-child a', timeout=8)
        jitter_sleep(3)
    except Exception:
        pass

    return sb.get_current_url()


def navigate_to_reviews(sb, url: str, sort_by: str = "newest"):
    """切到評論分頁並排序"""
    sb.open(url)
    jitter_sleep(4)

    # Step 1：點「評論」分頁
    clicked_tab = False
    try:
        tabs = sb.find_elements('[role="tab"]')
        for tab in tabs:
            if "評論" in tab.text or "Reviews" in tab.text:
                tab.click()
                jitter_sleep(3)
                clicked_tab = True
                print("[*] 已點擊評論分頁", file=sys.stderr)
                break
    except Exception:
        pass

    if not clicked_tab:
        # 備用：用 URL 參數強制打開
        if "!9m1!1b1" not in url:
            if url.endswith("/"):
                url = url[:-1]
            if "data=" in url:
                url = url.rstrip("&") + "!9m1!1b1"
            else:
                url += "?entry=ttu!9m1!1b1"
        sb.open(url)
        jitter_sleep(4)
        print("[*] 用 URL 參數開啟評論", file=sys.stderr)

    # Step 2：等評論載入
    for _ in range(10):
        try:
            reviews = sb.find_elements(REVIEW_BLOCK)
            if len(reviews) > 0:
                print(f"[*] 評論已載入（{len(reviews)} 則）", file=sys.stderr)
                break
        except Exception:
            pass
        time.sleep(1)

    # Step 3：排序
    sort_index = SORT_OPTIONS.get(sort_by, 1)
    sort_selectors = [
        'button[aria-label="排序評論"]',
        'button[aria-label="Sort reviews"]',
        'button[data-value="Sort"]',
        'button.g88MCb',
    ]
    sorted_ok = False
    for sort_sel in sort_selectors:
        try:
            sb.click(sort_sel, timeout=4)
            time.sleep(1)
            menu_items = sb.find_elements('div[role="menuitemradio"]')
            if len(menu_items) > sort_index:
                menu_items[sort_index].click()
                jitter_sleep(4)
                print(f"[*] 排序：{SORT_LABELS.get(sort_by, sort_by)}", file=sys.stderr)
                sorted_ok = True
                break
        except Exception:
            continue
    if not sorted_ok:
        print("[!] 排序按鈕找不到，用預設排序", file=sys.stderr)

    # Step 4：排序後重新確認評論面板還在
    for _ in range(10):
        try:
            reviews = sb.find_elements(REVIEW_BLOCK)
            if len(reviews) > 0:
                break
        except Exception:
            pass
        time.sleep(1)


# ---------- 滾動載入 ----------

def _find_scrollable(sb):
    for sel in SCROLL_SELECTORS:
        try:
            el = sb.find_element(sel)
            if el:
                return sel
        except Exception:
            continue
    return None


def scroll_and_load(sb, max_reviews: int):
    """滾動評論區載入更多。輸出 [N/max] 進度條。"""
    scroll_sel = _find_scrollable(sb)
    if scroll_sel:
        print(f"[*] 滾動容器：{scroll_sel}", file=sys.stderr)
    else:
        print("[!] 找不到滾動容器，嘗試備用方式", file=sys.stderr)
        scroll_sel = SCROLL_SELECTORS[0]

    last_count = 0
    last_height = 0
    stale = 0

    for _ in range(500):
        try:
            reviews = sb.find_elements(REVIEW_BLOCK)
            current = len(reviews)
        except Exception:
            current = 0

        if current >= max_reviews:
            print(f"[*] 載入完成 [{current}/{max_reviews}] 達到目標", file=sys.stderr)
            break

        try:
            new_height = sb.execute_script(f"""
                const el = document.querySelector('{scroll_sel}');
                return el ? el.scrollHeight : 0;
            """)
        except Exception:
            new_height = 0

        if current == last_count and new_height == last_height:
            stale += 1
            if stale >= 15:
                print(f"[*] 載入完成 [{current}/{max_reviews}] 已到底", file=sys.stderr)
                break
        else:
            if current > last_count and current % 10 == 0:
                bar = "█" * (current * 20 // max_reviews) + "·" * (20 - current * 20 // max_reviews)
                print(f"    [{bar}] {current}/{max_reviews}", file=sys.stderr)
            stale = 0

        last_count = current
        last_height = new_height

        # 滾動策略
        try:
            try:
                container = sb.find_element(scroll_sel)
                ActionChains(sb.driver).move_to_element(container).click().perform()
            except Exception:
                pass

            sb.execute_script(f"""
                const scrollable = document.querySelector('{scroll_sel}');
                if (scrollable) {{
                    scrollable.scrollTop = scrollable.scrollHeight;
                }}
            """)

            sb.execute_script(f"""
                const reviews = document.querySelectorAll('{REVIEW_BLOCK}');
                if (reviews.length > 0) {{
                    reviews[reviews.length - 1].scrollIntoView(false);
                }}
            """)
        except Exception:
            pass

        # 動態等待 + 隨機抖動
        wait = (1.5 if current < 50 else 2.5) + random.uniform(0, 0.5)
        time.sleep(wait)


def expand_reviews(sb):
    """展開所有「全文」按鈕"""
    try:
        buttons = sb.find_elements('button.w8nwRe.kyuRq')
        for btn in buttons:
            try:
                sb.execute_script("arguments[0].click();", btn)
            except Exception:
                pass
    except Exception:
        pass


# ---------- 提取資料 ----------

def extract_reviews(sb) -> list:
    """提取所有評論"""
    html = sb.get_page_source()
    soup = BeautifulSoup(html, "html.parser")

    reviews = []
    blocks = soup.find_all("div", class_="jftiEf fontBodyMedium")

    for block in blocks:
        review = {
            "id": block.get("data-review-id", ""),
            "username": (block.get("aria-label", "") or "").strip(),
        }

        # 評論內容
        text_el = block.find("span", class_="wiI7pd")
        review["text"] = text_el.text.strip() if text_el else ""

        # 星等（多個 selector 候選）
        review["stars"] = 0
        for cls in ["kvMYJc", "fzvQIb"]:
            star_el = block.find("span", class_=cls)
            if star_el and star_el.get("aria-label"):
                match = re.search(r"(\d)", star_el["aria-label"])
                if match:
                    review["stars"] = int(match.group(1))
                    break

        # 時間
        time_el = block.find("span", class_="rsqaWe")
        review["time"] = time_el.text.strip() if time_el else ""

        if review.get("username") or review.get("text"):
            reviews.append(review)

    return reviews


def get_store_info(sb) -> dict:
    """提取店家基本資訊（multi-selector + 容錯）"""
    html = sb.get_page_source()
    soup = BeautifulSoup(html, "html.parser")

    info = {"name": "", "rating": "", "total_reviews": ""}

    # 名稱：嘗試多個 selector
    name_candidates = [
        ("h1", "DUwDvf"),
        ("h1", "lfPIob"),
        ("h1", None),
    ]
    for tag, cls in name_candidates:
        try:
            if cls:
                el = soup.find(tag, class_=cls)
            else:
                el = soup.find(tag)
            if el and el.text.strip():
                info["name"] = el.text.strip()
                break
        except Exception:
            continue

    # 評分：F7nice 區
    try:
        nice = soup.find("div", class_="F7nice")
        if nice:
            star_el = nice.find("span", class_="ceNzKf")
            if star_el and star_el.get("aria-label"):
                m = re.search(r"([\d.]+)", star_el["aria-label"])
                if m:
                    info["rating"] = m.group(1)

            # 評論數：找 F7nice 區裡 (N) 格式
            count_match = re.search(r"\(([\d,]+)\)", nice.text)
            if count_match:
                info["total_reviews"] = count_match.group(1)

            # Fallback：用 nice 純文字第一個數字當評分（如果上面失敗）
            if not info["rating"]:
                m = re.search(r"([\d.]+)", nice.text)
                if m:
                    info["rating"] = m.group(1)
    except Exception:
        pass

    return info


# ---------- 主流程 ----------

def scrape(query=None, url=None, max_reviews=50, sort_by="newest", show_browser=False) -> dict:
    """單次排序的抓取"""
    headless = not show_browser
    with SB(uc=True, headless=headless, locale_code="zh-TW",
            agent=random.choice(USER_AGENTS)) as sb:
        # 找店家
        if url:
            place_url = url
        elif query:
            place_url = get_place_url_from_search(sb, query)
        else:
            return {"error": "需要店家名稱或 URL"}

        print(f"[*] 店家 URL: {place_url[:80]}...", file=sys.stderr)

        # 在切到評論分頁前先抓店家資訊（H1 與評分還在）
        sb.open(place_url)
        jitter_sleep(4)
        store_info = get_store_info(sb)
        print(f"[*] 店家：{store_info.get('name') or '未知'}", file=sys.stderr)
        print(f"[*] 評分：{store_info.get('rating') or '?'} 星 / "
              f"{store_info.get('total_reviews') or '?'} 則", file=sys.stderr)

        # 導航到評論頁
        navigate_to_reviews(sb, place_url, sort_by=sort_by)

        # 滾動載入
        scroll_and_load(sb, max_reviews)

        # 展開全文
        expand_reviews(sb)

        # 提取
        reviews = extract_reviews(sb)
        print(f"[*] 成功提取 {len(reviews)} 則評論", file=sys.stderr)

        return {
            "store": store_info,
            "url": place_url,
            "sort_by": sort_by,
            "sort_label": SORT_LABELS.get(sort_by, sort_by),
            "scraped_at": datetime.now().isoformat(),
            "reviews_count": len(reviews),
            "reviews": reviews
        }


def print_summary(result: dict):
    """印星等分布摘要到 stderr"""
    reviews = result.get("reviews", [])
    if not reviews:
        return

    from collections import Counter
    stars = Counter(r.get("stars", 0) for r in reviews)
    total = sum(stars.values())
    with_text = sum(1 for r in reviews if r.get("text", "").strip())

    print("", file=sys.stderr)
    print("=" * 50, file=sys.stderr)
    print(f" 抓取摘要：{result.get('store', {}).get('name') or '未知店家'}", file=sys.stderr)
    print("=" * 50, file=sys.stderr)
    print(f"  總計：{total} 則（{with_text} 則含文字）", file=sys.stderr)
    print(f"  星等分布：", file=sys.stderr)
    for s in sorted(stars.keys(), reverse=True):
        pct = stars[s] / total * 100 if total else 0
        bar = "█" * int(pct / 4)
        print(f"    {s} 星 │ {bar:<25} {stars[s]:>3} ({pct:>4.1f}%)", file=sys.stderr)

    avg = sum(s * c for s, c in stars.items()) / total if total else 0
    print(f"  樣本平均：{avg:.2f} 星", file=sys.stderr)
    print("=" * 50, file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(
        description="Google Maps 評論抓取（SeleniumBase UC 反偵測 v2）"
    )
    parser.add_argument("query", nargs="?", help="店家名稱（搜尋用）")
    parser.add_argument("--url", help="直接提供 Google Maps URL")
    parser.add_argument("--max", type=int, default=50, help="最多抓幾則（預設 50）")
    parser.add_argument(
        "--sort", default="newest",
        choices=["relevant", "newest", "highest", "lowest", "all"],
        help="排序：relevant/newest/highest/lowest，或 all=四種合併去重（推薦）"
    )
    parser.add_argument("--output", "-o", help="輸出 JSON 路徑")
    parser.add_argument("--show", action="store_true",
                        help="顯示瀏覽器（除錯用，預設無頭）")

    args = parser.parse_args()

    if not args.query and not args.url:
        parser.error("需要店家名稱或 --url")

    if args.sort == "all":
        # 四種排序合併去重模式
        all_reviews = {}
        store_info = None
        place_url = None

        for sort_mode in ["newest", "relevant", "highest", "lowest"]:
            print(f"\n{'='*40}", file=sys.stderr)
            print(f" 抓取排序：{SORT_LABELS.get(sort_mode, sort_mode)}", file=sys.stderr)
            print(f"{'='*40}", file=sys.stderr)
            result = scrape(
                query=args.query, url=args.url,
                max_reviews=args.max, sort_by=sort_mode,
                show_browser=args.show
            )
            if not store_info and result.get("store"):
                store_info = result["store"]
                place_url = result.get("url", "")

            for r in result.get("reviews", []):
                rid = r.get("id", "")
                if rid and rid not in all_reviews:
                    all_reviews[rid] = r
                elif not rid:
                    key = f"{r.get('username', '')}_{r.get('text', '')[:50]}"
                    if key not in all_reviews:
                        all_reviews[key] = r

            print(f"[*] 累計不重複：{len(all_reviews)} 則", file=sys.stderr)

        merged = list(all_reviews.values())
        result = {
            "store": store_info or {},
            "url": place_url or "",
            "sort_by": "all",
            "sort_label": "四種排序合併去重",
            "scraped_at": datetime.now().isoformat(),
            "reviews_count": len(merged),
            "reviews": merged
        }
    else:
        result = scrape(
            query=args.query, url=args.url,
            max_reviews=args.max, sort_by=args.sort,
            show_browser=args.show
        )

    # 印摘要
    print_summary(result)

    output = json.dumps(result, ensure_ascii=False, indent=2)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"\n[+] 已儲存到 {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
