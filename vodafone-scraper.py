import argparse
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


URL = "https://www.vodafone.com.tr/numara-tasima-yeni-hat/tarifeler/MNP/postpaid/ALL?icmp=C2D_mobacq_tariffpage_all_tariffcard_redesigned"


# --- App/icon detection (merged & extended) ---
APP_KEYWORDS = {
    "whatsapp": "WhatsApp",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "messenger": "Messenger",
    "tiktok": "TikTok",
    "twitter": "X (Twitter)",
    "youtube": "YouTube",
    "youtubepremium": "YouTube Premium",
    "youtube premium": "YouTube Premium",
    "spotify": "Spotify",
    "netflix": "Netflix",
    "prime": "Prime Video",
    "discord": "Discord",
    "twitch": "Twitch",
    "pubg": "PUBG Mobile",
    "freefire": "Free Fire",
    "league": "League of Legends",
    "lol": "League of Legends",
    "wildrift": "Wild Rift",
    "tft": "TFT",
    "valorant": "Valorant",
    "zula": "Zula",
    "telegram": "Telegram",
}


# --- Brand discount logo detection (file/alt keywords) ---
BRAND_KEYWORDS = {
    "migros": "Migros",
    "defacto": "DeFacto",
    "h-m": "H&M",
    "hm": "H&M",
    "coffy": "Coffy",
    "cuffy": "Coffy",  # seen in cms assets
    "flo": "FLO",
    "koctas": "Koçtaş",
    "getir": "Getir",
    "getiryemek": "GetirYemek",
    "turna": "Turna",
    "beymen": "Beymen",
    "tikla": "Tıkla Gelsin",
    "hop": "HOP Scooter",
    "yemek": "Yemeksepeti",
}


TARIFF_ID_RE = re.compile(r"tariffId/(\d+)", re.IGNORECASE)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _maybe_get_text(el) -> str:
    try:
        return _norm(el.text)
    except Exception:
        return ""


def _extract_tariff_id_from_html(html: str) -> Optional[str]:
    if not html:
        return None
    m = TARIFF_ID_RE.search(html)
    return m.group(1) if m else None


def _detect_from_imgs(images, keyword_map: Dict[str, str]) -> Set[str]:
    found: Set[str] = set()
    for img in images:
        try:
            src = (img.get_attribute("src") or "").lower()
            alt = (img.get_attribute("alt") or "").lower()
            blob = f"{src} {alt}"
            for k, v in keyword_map.items():
                if k in blob:
                    found.add(v)
        except Exception:
            continue
    return found


def _detect_from_html(html_lower: str, keyword_map: Dict[str, str]) -> Set[str]:
    found: Set[str] = set()
    if not html_lower:
        return found
    for k, v in keyword_map.items():
        if k in html_lower:
            found.add(v)
    return found


def _parse_core_fields_from_lines(lines: List[str]) -> Dict[str, str]:
    # Conservative parsing: only extract what we can be confident about.
    out = {"internet": "Yok", "dakika": "Yok", "sms": "Yok", "fiyat": "Belirlenemedi"}

    for line in lines:
        if ("₺" in line) or (" TL" in line) or line.endswith("TL"):
            # Often price appears like "₺248 /ay"
            out["fiyat"] = _norm(line.replace("/ay", ""))
        elif "GB" in line:
            # Prefer the shortest/most data-like GB line
            if out["internet"] == "Yok" or len(line) < len(out["internet"]):
                if len(line) <= 30:
                    out["internet"] = _norm(line)
        elif ("DK" in line) or ("SMS" in line):
            if ("DK" in line) and ("SMS" in line):
                parts = [p.strip() for p in line.split("+")]
                for p in parts:
                    if "DK" in p:
                        out["dakika"] = _norm(p)
                    if "SMS" in p:
                        out["sms"] = _norm(p)
            elif "DK" in line:
                out["dakika"] = _norm(line)
            elif "SMS" in line:
                out["sms"] = _norm(line)
    return out


def _infer_group_key(tarife_adi: str) -> str:
    t = (tarife_adi or "").lower()
    if "online" in t:
        return "online"
    if "ilk hatt" in t:
        return "ilk_hattim"
    if t.startswith("genç") or "freezone" in t or "gnç" in t:
        return "freezone"
    if "red" in t:
        return "red"
    if "firsat" in t or "fırsat" in t:
        return "kirmizi_firsat"
    return "diger"


@dataclass
class SectionCampaignBlock:
    scope_title: str
    discount_text: str
    discount_brands: List[str]
    benefits: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scope_title": self.scope_title,
            "discount_text": self.discount_text,
            "brands": self.discount_brands,
            "benefits": self.benefits,
        }


def _pick_discount_line(lines: List[str]) -> str:
    """
    Prefer a line that clearly looks like a discount statement.
    """
    candidates = []
    for ln in lines:
        low = ln.lower()
        if "indirim" in low:
            score = 0
            if ("tl" in low) or ("₺" in ln):
                score += 3
            if "varan" in low:
                score += 2
            candidates.append((score, ln))
    if candidates:
        candidates.sort(key=lambda x: (x[0], len(x[1])), reverse=True)
        return _norm(candidates[0][1])
    return ""


def _extract_benefit_nodes(container) -> List[Dict[str, Any]]:
    """
    Extract benefit 'tiles' inside a section block. Each benefit usually has:
      - some descriptive text
      - one or more icons (apps/brands)
    """
    items_by_text: Dict[str, Dict[str, Any]] = {}

    # Heuristic: any node that contains an img and some textual content.
    # (We keep it broad to survive Vodafone markup changes.)
    nodes = container.find_elements(By.XPATH, ".//*[.//img and (self::div or self::li or self::section)]")

    for node in nodes:
        try:
            txt = _norm(node.text)
            if not txt:
                continue
            # Avoid swallowing the whole container; skip very large blocks.
            if len(txt) > 200:
                continue

            imgs = node.find_elements(By.TAG_NAME, "img")
            apps = sorted(_detect_from_imgs(imgs, APP_KEYWORDS))
            brands = sorted(_detect_from_imgs(imgs, BRAND_KEYWORDS))

            # If keyword matching by <img> fails, try filenames in node HTML.
            if not apps or not brands:
                html_lower = (node.get_attribute("innerHTML") or "").lower()
                apps = sorted(set(apps) | _detect_from_html(html_lower, APP_KEYWORDS))
                brands = sorted(set(brands) | _detect_from_html(html_lower, BRAND_KEYWORDS))

            item = items_by_text.get(txt)
            if item is None:
                items_by_text[txt] = {"text": txt, "apps": apps, "brands": brands}
            else:
                # Merge if we see same text twice.
                item["apps"] = sorted(set(item.get("apps") or []) | set(apps))
                item["brands"] = sorted(set(item.get("brands") or []) | set(brands))
        except Exception:
            continue

    return list(items_by_text.values())


def _scrape_section_campaign_blocks(driver) -> Dict[str, SectionCampaignBlock]:
    """
    Scrape blocks like:
      'Tüm ... tarifelerinde geçerli'
      'Markalarda X TL’ye varan indirim'
      (brand logos)
      plus other benefits like:
        - 'Sosyal medya ve oyunlarda her ay tarifene ek GB hediyesi'
        - '3 ay ücretsiz dijital platform üyeliği'
    Returns a mapping by inferred group key (online/freezone/red/ilk_hattim/kirmizi_firsat).
    """
    blocks: Dict[str, SectionCampaignBlock] = {}

    # The page repeats sections (carousel/pagination). We keep the first "best" one per group.
    strongs = driver.find_elements(By.XPATH, "//strong[contains(., 'tarifelerinde geçerli')]")
    for st in strongs:
        scope_title = _maybe_get_text(st)
        if not scope_title:
            continue

        # Container heuristic: go up to a reasonably sized parent and inspect inside.
        try:
            container = st.find_element(By.XPATH, "./ancestor::div[1]/..")
        except Exception:
            try:
                container = st.find_element(By.XPATH, "./ancestor::div[2]")
            except Exception:
                continue

        container_text_raw = container.text or ""
        container_text_norm = _norm(container_text_raw)
        raw_lines = [l.strip() for l in container_text_raw.splitlines() if l.strip()]

        # Extract benefit tiles (includes discount tile)
        benefits = _extract_benefit_nodes(container)

        # Pick discount tile text + brands from the benefit that contains 'indirim'
        discount_text = ""
        discount_brands: List[str] = []
        discount_candidates = [b for b in benefits if "indirim" in (b.get("text") or "").lower()]
        if discount_candidates:
            # Prefer one that mentions TL/₺/varan
            discount_text = _pick_discount_line([b["text"] for b in discount_candidates])
            # Find the matching candidate to take its brands list
            chosen = None
            for b in discount_candidates:
                if _norm(b["text"]) == discount_text:
                    chosen = b
                    break
            if chosen is None:
                chosen = discount_candidates[0]
            discount_brands = chosen.get("brands") or []
        else:
            # Fallback: scan container lines
            discount_text = _pick_discount_line(raw_lines)
            # Fallback: all brand logos found in container
            imgs = container.find_elements(By.TAG_NAME, "img")
            discount_brands = sorted(_detect_from_imgs(imgs, BRAND_KEYWORDS))
            if not discount_brands:
                html_lower = (container.get_attribute("innerHTML") or "").lower()
                discount_brands = sorted(_detect_from_html(html_lower, BRAND_KEYWORDS))

        group_key = _infer_group_key(scope_title)
        if group_key == "diger":
            # Try to infer from discount_text if possible (e.g., Red/Freezone).
            group_key = _infer_group_key(container_text_norm)

        # Keep the richest block per group (more brands preferred, then longer discount text).
        existing = blocks.get(group_key)
        candidate = SectionCampaignBlock(
            scope_title=scope_title,
            discount_text=discount_text,
            discount_brands=sorted(set(discount_brands)),
            benefits=benefits,
        )
        if existing is None:
            blocks[group_key] = candidate
        else:
            if (len(candidate.discount_brands), len(candidate.benefits), len(candidate.discount_text)) > (
                len(existing.discount_brands),
                len(existing.benefits),
                len(existing.discount_text),
            ):
                blocks[group_key] = candidate

    return blocks


def scrape_vodafone(out_json_path: str, headless: bool, sleep_after_load: float) -> List[Dict[str, Any]]:
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    if headless:
        # New headless mode is more reliable with modern Chrome.
        options.add_argument("--headless=new")

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    wait = WebDriverWait(driver, 20)

    try:
        driver.get(URL)
        time.sleep(max(0.0, sleep_after_load))

        # Cookie accept (OneTrust)
        try:
            btn = driver.find_element(By.ID, "onetrust-accept-btn-handler")
            driver.execute_script("arguments[0].click();", btn)
            time.sleep(0.5)
        except Exception:
            pass

        # Dismiss possible promo popup ("İlgilenmiyorum")
        try:
            dismiss = driver.find_element(By.XPATH, "//a[contains(., 'İlgilenmiyorum') or contains(., 'Ilgilenmiyorum')]")
            driver.execute_script("arguments[0].click();", dismiss)
            time.sleep(0.5)
        except Exception:
            pass

        # Ensure tariff cards are present
        wait.until(EC.presence_of_all_elements_located((By.CSS_SELECTOR, "div[id^='tariff-']")))

        # Expand/load more (some groups paginate; we scroll to bottom and click "Daha Fazla" if present)
        last_height = driver.execute_script("return document.body.scrollHeight")
        for _ in range(20):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(1.2)
            try:
                btn = driver.find_element(By.XPATH, "//button[contains(., 'Daha Fazla') or contains(., 'Tümünü Gör')]")
                driver.execute_script("arguments[0].click();", btn)
                time.sleep(1.2)
            except Exception:
                pass
            new_height = driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height

        # Scrape section-level campaign blocks (discount + other benefits)
        section_campaign_blocks = _scrape_section_campaign_blocks(driver)

        cards = driver.find_elements(By.CSS_SELECTOR, "div[id^='tariff-']")

        results_by_id: Dict[str, Dict[str, Any]] = {}
        results_fallback_by_key: Dict[Tuple[str, str, str, str, str], Dict[str, Any]] = {}

        for card in cards:
            try:
                visible_text = card.text or ""
                lines = [l.strip() for l in visible_text.split("\n") if l.strip()]

                # Filter out non-tariff elements
                if not any(("₺" in x) or (" TL" in x) or x.endswith("TL") for x in lines):
                    continue

                html = card.get_attribute("innerHTML") or ""
                html_lower = html.lower()
                tariff_id = _extract_tariff_id_from_html(html_lower)

                # Title
                tarife_adi = "Belirlenemedi"
                try:
                    title_el = card.find_element(By.CSS_SELECTOR, "strong")
                    t = _maybe_get_text(title_el)
                    if t and ("₺" not in t) and ("TL" not in t) and len(t) >= 4:
                        tarife_adi = t
                except Exception:
                    pass
                if tarife_adi == "Belirlenemedi":
                    for l in lines:
                        if any(x in l for x in ["Tarife", "Paket", "Hattım", "Hattim", "Red", "Genç", "Genc", "Online", "Fırsat", "Firsat"]):
                            if len(l) <= 80 and ("₺" not in l) and ("TL" not in l):
                                tarife_adi = _norm(l)
                                break

                core = _parse_core_fields_from_lines(lines)

                images = card.find_elements(By.TAG_NAME, "img")
                unlimited_apps = sorted(_detect_from_imgs(images, APP_KEYWORDS))

                # Some apps may not be present as <img> in a given viewport; also detect by HTML keywords.
                unlimited_apps = sorted(set(unlimited_apps) | _detect_from_html(html_lower, APP_KEYWORDS))

                # Brand logos/keywords embedded around cards (if any)
                brands_in_card = sorted(_detect_from_imgs(images, BRAND_KEYWORDS) | _detect_from_html(html_lower, BRAND_KEYWORDS))

                group_key = _infer_group_key(tarife_adi)
                section_block = section_campaign_blocks.get(group_key)

                item: Dict[str, Any] = {
                    "tariff_id": tariff_id,
                    "tarife_adi": tarife_adi,
                    "fiyat": core["fiyat"],
                    "internet": core["internet"],
                    "dakika": core["dakika"],
                    "sms": core["sms"],
                    "sinirsiz_uygulamalar": unlimited_apps,
                    # Backwards-compatible: keep marka_indirimi, but now it also includes `benefits`
                    "marka_indirimi": section_block.to_dict() if section_block else None,
                    # Convenience alias: easy access to non-discount benefits
                    "kampanya_benefitleri": (section_block.benefits if section_block else []),
                    "markalar": brands_in_card,
                    "kaynak_url": URL,
                }

                # Dedupe by tariff_id if available
                if tariff_id:
                    existing = results_by_id.get(tariff_id)
                    if existing is None:
                        results_by_id[tariff_id] = item
                    else:
                        # Keep the richer record (more apps/brands, then longer name)
                        def score(x: Dict[str, Any]) -> Tuple[int, int, int]:
                            return (
                                len(x.get("sinirsiz_uygulamalar") or []),
                                len((x.get("marka_indirimi") or {}).get("brands") or []) if x.get("marka_indirimi") else 0,
                                len(x.get("tarife_adi") or ""),
                            )

                        if score(item) > score(existing):
                            results_by_id[tariff_id] = item
                else:
                    # Dedupe fallback by stable visible fields
                    k = (tarife_adi, core["fiyat"], core["internet"], core["dakika"], core["sms"])
                    existing = results_fallback_by_key.get(k)
                    if existing is None:
                        results_fallback_by_key[k] = item
                    else:
                        def score2(x: Dict[str, Any]) -> Tuple[int, int]:
                            return (len(x.get("sinirsiz_uygulamalar") or []), len((x.get("kampanya_benefitleri") or [])))

                        if score2(item) > score2(existing):
                            results_fallback_by_key[k] = item

            except Exception:
                continue

        # Combine deterministic (id-based) + fallback
        final = list(results_by_id.values()) + list(results_fallback_by_key.values())

        with open(out_json_path, "w", encoding="utf-8") as f:
            json.dump(final, f, ensure_ascii=False, indent=2)

        return final

    finally:
        try:
            driver.quit()
        except Exception:
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Vodafone postpaid tariff scraper (merged + brand discount blocks).")
    ap.add_argument("--out", default="vodafone_merged.json", help="Output JSON path")
    ap.add_argument("--headless", action="store_true", help="Run Chrome in headless mode")
    ap.add_argument("--sleep", type=float, default=4.0, help="Seconds to sleep after initial page load")
    args = ap.parse_args()

    data = scrape_vodafone(out_json_path=args.out, headless=args.headless, sleep_after_load=args.sleep)
    print(f"Done. Wrote {len(data)} items to {args.out}")


if __name__ == "__main__":
    main()

