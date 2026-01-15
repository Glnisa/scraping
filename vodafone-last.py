import json
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

def scrape_vodafone_apps():
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_experimental_option("detach", True)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    url = "https://www.vodafone.com.tr/numara-tasima-yeni-hat/tarifeler/MNP/postpaid/ALL?icmp=C2D_mobacq_tariffpage_all_tariffcard_redesigned"
    
    # Bilinen uygulamaların anahtar kelimeleri (Site dosya isminde ne kullanıyorsa)
    KNOWN_APPS = {
        "whatsapp": "WhatsApp",
        "instagram": "Instagram",
        "facebook": "Facebook",
        "twitter": "Twitter", # X
        "youtube": "YouTube",
        "spotify": "Spotify",
        "messenger": "Messenger",
        "discord": "Discord",
        "twitch": "Twitch",
        "pubg": "PUBG Mobile",
        "freefire": "Free Fire",
        "league": "LoL",
        "wildrift": "Wild Rift",
        "tft": "TFT",
        "valorant": "Valorant",
        "zula": "Zula",
        "tiktok": "TikTok"
    }

    try:
        driver.get(url)
        print("Site yükleniyor...")
        time.sleep(5) 

        # Çerez geçme
        try:
            driver.find_element(By.ID, "onetrust-accept-btn-handler").click()
            time.sleep(1)
        except:
            pass

        # --- SCROLL ve YÜKLEME ---
        print("Tüm ikonların görünmesi için sayfa yükleniyor...")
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

        print("Tarifeler ve İkonlar Analiz Ediliyor...")

        cards = driver.find_elements(By.CSS_SELECTOR, "div[id^='tariff-']")
        tariffs_data = []

        for card in cards:
            try:
                full_text = card.text
                lines = [line.strip() for line in full_text.split('\n') if line.strip()]

                # Boş kart kontrolü
                if not any(("TL" in x or "₺" in x) for x in lines):
                    continue

                item = {
                    "tarife_adi": "Belirlenemedi",
                    "fiyat": "Belirlenemedi",
                    "internet": "Yok",
                    "dakika": "Yok",
                    "sms": "Yok",
                    "sinirsiz_uygulamalar": [], # Yeni alan
                    "diger_ozellikler": []
                }

                # --- 1. İKON (RESİM) ANALİZİ ---
                # Kartın içindeki tüm <img> etiketlerini bul
                images = card.find_elements(By.TAG_NAME, "img")
                detected_apps = set() # Aynı uygulamayı iki kere eklememek için set kullanıyoruz

                for img in images:
                    # Resmin linkini (src) ve açıklamasını (alt) al
                    src = img.get_attribute("src") or ""
                    alt = img.get_attribute("alt") or ""
                    
                    combined_info = (src + " " + alt).lower()
                    
                    # Bilinen uygulamalar listemizde var mı diye kontrol et
                    for key, app_name in KNOWN_APPS.items():
                        if key in combined_info:
                            detected_apps.add(app_name)

                item["sinirsiz_uygulamalar"] = list(detected_apps)

                # --- 2. METİN ANALİZİ (Önceki kodun aynısı) ---
                features = []
                for line in lines:
                    if '₺' in line or 'TL' in line:
                        item['fiyat'] = line.replace('/ay', '').strip()
                    elif 'GB' in line and '+' in line:
                         if len(line) < 20: item['internet'] = line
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
                    elif any(x in line for x in ["Tarife", "Red", "Uyumlu", "Kolay", "Fırsat"]) and len(line) < 40:
                         if item['tarife_adi'] == "Belirlenemedi": item['tarife_adi'] = line
                    else:
                        ignore = ["Detaylar", "Satın Al", "Hemen Başvur", "Ayda", "Taahhütsüz"]
                        if not any(ign in line for ign in ignore):
                            features.append(line)

                # İsim düzeltme
                if item['tarife_adi'] == "Tarifeyi seç" and len(features) > 0:
                    item['tarife_adi'] = features[0]
                    features.pop(0)

                item['diger_ozellikler'] = features
                tariffs_data.append(item)

            except Exception as e:
                pass

        with open('vodafone_detayli.json', 'w', encoding='utf-8') as f:
            json.dump(tariffs_data, f, ensure_ascii=False, indent=4)

        print(f"İşlem tamam! {len(tariffs_data)} tarife bulundu.")
        print("Örnek bir 'Sınırsız Uygulama' çıktısı:")
        # Varsa örnek bir tane gösterelim
        for t in tariffs_data:
            if t['sinirsiz_uygulamalar']:
                print(f"Tarife: {t['tarife_adi']} -> Uygulamalar: {t['sinirsiz_uygulamalar']}")
                break

    except Exception as e:
        print(f"Hata: {e}")

if __name__ == "__main__":
    scrape_vodafone_apps()
    