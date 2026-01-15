import json
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

def scrape_vodafone_master():
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_experimental_option("detach", True)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    
    # --- İKON VE MARKA SÖZLÜĞÜ (Genişletildi) ---
    KEYWORD_MAPPING = {
        # İletişim & Sosyal
        "whatsapp": "WhatsApp (Sınırsız)",
        "instagram": "Instagram",
        "facebook": "Facebook",
        "twitter": "X (Twitter)",
        "youtube": "YouTube",
        "messenger": "Messenger",
        "telegram": "Telegram",
        
        # Oyun & Çocuk & Güvenlik (Ekran görüntülerinden eklendi)
        "tonguc": "Tonguç Akademi",
        "funly": "Funly Games",
        "findmykids": "Find My Kids (Güvenlik)",
        "guvenli": "Güvenli Depo/İnternet",
        "pubg": "PUBG Mobile",
        "lol": "League of Legends",
        "wildrift": "Wild Rift",
        "valorant": "Valorant",
        
        # Marka Fırsatları
        "migros": "Migros",
        "defacto": "DeFacto",
        "h&m": "H&M",
        "hm_": "H&M",
        "coffy": "Coffy",
        "flo": "FLO",
        "koctas": "Koçtaş",
        "getir": "Getir",
        "yemek": "Yemeksepeti",
        "hop": "HOP Scooter",
        "tikla": "Tıkla Gelsin"
    }

    url = "https://www.vodafone.com.tr/numara-tasima-yeni-hat/tarifeler/MNP/postpaid/ALL?icmp=C2D_mobacq_tariffpage_all_tariffcard_redesigned"
    
    try:
        driver.get(url)
        print("Site açılıyor...")
        time.sleep(5) 

        try:
            driver.find_element(By.ID, "onetrust-accept-btn-handler").click()
        except:
            pass

        # --- TÜMÜNÜ YÜKLE ---
        print("Sayfa aşağı kaydırılıyor...")
        last_height = driver.execute_script("return document.body.scrollHeight")
        while True:
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            try:
                btn = driver.find_element(By.XPATH, "//button[contains(text(), 'Daha Fazla') or contains(text(), 'Tümünü Gör')]")
                driver.execute_script("arguments[0].click();", btn)
                time.sleep(2)
            except:
                pass
            new_height = driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height

        print("Analiz Başlıyor...")

        # --- 1. GENEL KAMPANYA BANNERLARINI BUL (Sarı Kutular) ---
        # Sayfadaki "Tüm ... tarifelerinde geçerli" kutularını tarayıp not alalım
        general_campaigns = []
        try:
            banners = driver.find_elements(By.XPATH, "//*[contains(text(), 'tarifelerinde geçerli')]")
            for banner in banners:
                # Bannerın içindeki veya yakınındaki ikonları bulmak zor olabilir
                # ama en azından metni alalım.
                parent = banner.find_element(By.XPATH, "./..") # Bir üst kapsayıcı
                banner_text = parent.text.replace("\n", " ")
                # Bannerın HTML'ine bakıp marka var mı diye kontrol edelim
                banner_html = parent.get_attribute("innerHTML").lower()
                found_brands = []
                for k, v in KEYWORD_MAPPING.items():
                    if k in banner_html:
                        found_brands.append(v)
                
                general_campaigns.append({
                    "baslik": banner.text,
                    "markalar": list(set(found_brands))
                })
        except:
            pass
        
        print(f"Genel Kampanyalar Bulundu: {len(general_campaigns)}")

        # --- 2. TARİFE KARTLARINI ANALİZ ET ---
        cards = driver.find_elements(By.CSS_SELECTOR, "div[id^='tariff-']")
        tariffs_data = []

        for card in cards:
            try:
                visible_text = card.text
                html_source = card.get_attribute("innerHTML").lower()
                lines = [line.strip() for line in visible_text.split('\n') if line.strip()]

                if not any(("TL" in x or "₺" in x) for x in lines):
                    continue

                item = {
                    "tarife_adi": "Belirlenemedi",
                    "fiyat": "Belirlenemedi",
                    "internet": "Yok",
                    "dakika": "Yok",
                    "sms": "Yok",
                    "uygulamalar": [],
                    "markalar": [],
                    "genel_kampanya_notu": "Bu tarife genel bir kampanyaya dahil olabilir."
                }

                # --- İSİM BULMA (GÜNCELLENDİ) ---
                # "2025 İlk Hattım" gibi başlıklar genellikle strong veya h3 içindedir.
                try:
                    # Kartın içindeki İLK kalın (strong) yazıyı almayı dene
                    title_el = card.find_element(By.CSS_SELECTOR, "strong")
                    possible_title = title_el.text.strip()
                    if len(possible_title) > 3 and "TL" not in possible_title:
                        item["tarife_adi"] = possible_title
                    else:
                        # Eğer strong fiyat ise, satırlardan bulmaya çalış
                        for l in lines:
                            # İçinde Tarife, Paket, Red, Hattım geçen ilk satırı al
                            if any(x in l for x in ["Tarife", "Paket", "Hattım", "Red", "Uyumlu"]) and len(l) < 50:
                                item["tarife_adi"] = l
                                break
                except:
                    pass

                # --- VERİ AYIKLAMA ---
                for line in lines:
                    if '₺' in line or 'TL' in line:
                         item['fiyat'] = line.replace('/ay', '').strip()
                    elif 'GB' in line and '+' in line:
                         if len(line) < 25: item['internet'] = line
                    elif 'GB' in line and item['internet'] == "Yok":
                        if len(line) < 15: item['internet'] = line
                    elif 'DK' in line or 'SMS' in line:
                        if 'DK' in line and 'SMS' in line:
                            parts = line.split('+')
                            for part in parts:
                                if 'DK' in part: item['dakika'] = part.strip()
                                elif 'SMS' in part: item['sms'] = part.strip()
                        elif 'DK' in line: item['dakika'] = line
                        elif 'SMS' in line: item['sms'] = line

                # --- GİZLİ İKONLARI HTML'DEN BUL ---
                detected_apps = set()
                detected_brands = set()

                for keyword, clean_name in KEYWORD_MAPPING.items():
                    if keyword in html_source:
                        # Eğer indirim markasıysa markalara, değilse uygulamalara ekle
                        if any(x in clean_name for x in ["İndirimi", "Migros", "H&M", "DeFacto", "Getir", "Koçtaş"]):
                            detected_brands.add(clean_name)
                        else:
                            detected_apps.add(clean_name)

                item["uygulamalar"] = list(detected_apps)
                item["markalar"] = list(detected_brands)

                # --- GENEL KAMPANYA EŞLEŞTİRMESİ ---
                # Eğer tarife adında "İlk Hattım" geçiyorsa ve biz "İlk Hattım" bannerı bulduysak markaları ekle
                if "ilk hattım" in item["tarife_adi"].lower():
                    for camp in general_campaigns:
                        if "ilk hattım" in camp["baslik"].lower():
                            item["markalar"].extend(camp["markalar"])
                            
                elif "freezone" in item["tarife_adi"].lower() or "gnç" in item["tarife_adi"].lower():
                     for camp in general_campaigns:
                        if "freezone" in camp["baslik"].lower():
                            item["markalar"].extend(camp["markalar"])

                # Tekrar edenleri temizle
                item["markalar"] = list(set(item["markalar"]))

                tariffs_data.append(item)

            except Exception as e:
                continue

        # KAYDET
        with open('vodafone_son.json', 'w', encoding='utf-8') as f:
            json.dump(tariffs_data, f, ensure_ascii=False, indent=4)

        print(f"İşlem Tamam! {len(tariffs_data)} tarife 'vodafone_son.json' dosyasına kaydedildi.")

    except Exception as e:
        print(f"Ana Hata: {e}")

if __name__ == "__main__":
    scrape_vodafone_master()