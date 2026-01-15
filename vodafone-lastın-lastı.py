import json
import time
import re
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

def scrape_vodafone_pro():
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_experimental_option("detach", True)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    
    # --- BURASI ÇOK ÖNEMLİ: KODUN GÖZLERİ ---
    # Sitede ikon olarak duran ama yazı olarak yazmayan her şeyi buraya tanımlıyoruz.
    # Sol taraf: Sitedeki resim adında veya linkinde geçen ipucu
    # Sağ taraf: JSON dosyasına yazılacak temiz isim
    KEYWORD_MAPPING = {
        # Sosyal Medya & İletişim
        "whatsapp": "WhatsApp (Sınırsız)",
        "instagram": "Instagram",
        "facebook": "Facebook",
        "twitter": "X (Twitter)",
        "youtube": "YouTube",
        "messenger": "Messenger",
        "tiktok": "TikTok",
        "twitch": "Twitch",
        "discord": "Discord",
        
        # Müzik & Video
        "spotify": "Spotify",
        "netflix": "Netflix",
        "amazon": "Amazon Prime",
        "prime": "Amazon Prime",
        "blutv": "BluTV",
        "karnaval": "Karnaval Radyo",
        "gain": "Gain",
        
        # Oyunlar
        "pubg": "PUBG Mobile",
        "wildrift": "LoL Wild Rift",
        "league": "League of Legends",
        "valorant": "Valorant",
        "zula": "Zula",
        "freefire": "Free Fire",
        "teamfight": "TFT",
        
        # Marka İndirimleri (Fırsatlar Dünyası)
        "migros": "Migros İndirimi",
        "defacto": "DeFacto İndirimi",
        "h&m": "H&M İndirimi",
        "hm_": "H&M İndirimi",
        "coffy": "Coffy Kahve İndirimi",
        "flo": "FLO İndirimi",
        "koctas": "Koçtaş İndirimi",
        "getir": "Getir Yemek/Çarşı",
        "yemek": "Yemeksepeti / GetirYemek",
        "seyahat": "Seyahat Yanımda",
        "hop": "HOP",
        "tikla": "Tıkla Gelsin",
        
        # Çocuk & Eğitim & Güvenlik
        "findmykids": "Find My Kids (Güvenlik)",
        "tonguc": "Tonguç Akademi",
        "funly": "Funly Games",
        "guvenli": "Güvenli Depo/Net"
    }

    url = "https://www.vodafone.com.tr/numara-tasima-yeni-hat/tarifeler/MNP/postpaid/ALL?icmp=C2D_mobacq_tariffpage_all_tariffcard_redesigned"
    
    try:
        driver.get(url)
        print("Site açılıyor, lütfen bekleyin...")
        time.sleep(5) 

        # Çerez kapat
        try:
            driver.find_element(By.ID, "onetrust-accept-btn-handler").click()
        except:
            pass

        # --- SAYFAYI AŞAĞI İNDİR VE TÜMÜNÜ YÜKLE ---
        print("Tüm tarifeler ve gizli ikonlar yükleniyor...")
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

        print("Veri analizi başlıyor...")

        cards = driver.find_elements(By.CSS_SELECTOR, "div[id^='tariff-']")
        tariffs_data = []

        for card in cards:
            try:
                # Kartın hem görünen yazısını hem de GİZLİ kodlarını (HTML) alıyoruz
                visible_text = card.text
                html_source = card.get_attribute("innerHTML").lower() # Küçük harfe çevir ki araması kolay olsun
                lines = [line.strip() for line in visible_text.split('\n') if line.strip()]

                # Fiyat yoksa boş karttır, geç
                if not any(("TL" in x or "₺" in x) for x in lines):
                    continue

                item = {
                    "tarife_adi": "Belirlenemedi",
                    "fiyat": "Belirlenemedi",
                    "internet": "Yok",
                    "dakika": "Yok",
                    "sms": "Yok",
                    "avantajlar": {
                        "uygulamalar": [],
                        "marka_firsatlari": []
                    },
                    "ekstra_bilgiler": []
                }

                # --- 1. GÖRÜNEN METİNLERİ AYIKLA (Fiyat, GB, DK) ---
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
                    elif any(x in line for x in ["Tarife", "Red", "Uyumlu", "Kolay", "Fırsat", "FreeZone", "Gamer"]) and len(line) < 50:
                         if item['tarife_adi'] == "Belirlenemedi": item['tarife_adi'] = line

                    # Metin içinde "7.000 TL indirim" gibi değerli bilgiler varsa yakala
                    if "indirim" in line.lower() or "hediye" in line.lower() or "ücretsiz" in line.lower():
                        if len(line) < 60 and "ayda" not in line.lower():
                            item['ekstra_bilgiler'].append(line)

                # --- 2. GİZLİ İKONLARI VE MARKALARI HTML'DEN BUL ---
                # HTML kodunun içinde "migros.png", "whatsapp.svg" gibi izler arıyoruz.
                
                detected_apps = set()
                detected_brands = set()

                for keyword, clean_name in KEYWORD_MAPPING.items():
                    # HTML içinde bu anahtar kelime (örn: 'migros') geçiyor mu?
                    if keyword in html_source:
                        # Bu bir marka mı yoksa uygulama mı? Basit bir mantıkla ayıralım.
                        if "indirim" in clean_name or "Getir" in clean_name or "Koçtaş" in clean_name or "HOP" in clean_name:
                            detected_brands.add(clean_name)
                        else:
                            detected_apps.add(clean_name)

                # Listeye çevirip ekle
                item["avantajlar"]["uygulamalar"] = list(detected_apps)
                item["avantajlar"]["marka_firsatlari"] = list(detected_brands)

                # İsim düzeltme
                if item['tarife_adi'] == "Tarifeyi seç":
                     # Kartın içindeki "Red'li", "Freezone" gibi kelimeleri tarayıp isim türetmeyi dene
                     if "freezone" in html_source:
                         item['tarife_adi'] = "Vodafone FreeZone Tarifesi"
                     elif "red" in html_source:
                         item['tarife_adi'] = "Vodafone Red Tarifesi"
                
                tariffs_data.append(item)

            except Exception as e:
                pass

        # JSON Kaydet
        with open('vodafone_full_paket.json', 'w', encoding='utf-8') as f:
            json.dump(tariffs_data, f, ensure_ascii=False, indent=4)

        print(f"İşlem tamam! {len(tariffs_data)} adet tarife 'vodafone_full_paket.json' dosyasına yazıldı.")
        
        # Örnek çıktı göster
        print("\n--- ÖRNEK VERİ ---")
        for t in tariffs_data:
            if t['avantajlar']['marka_firsatlari']: # Marka içeren bir tane bulup gösterelim
                print(f"Tarife: {t['tarife_adi']}")
                print(f"Fiyat: {t['fiyat']}")
                print(f"Markalar: {t['avantajlar']['marka_firsatlari']}")
                print(f"Uygulamalar: {t['avantajlar']['uygulamalar']}")
                break

    except Exception as e:
        print(f"Genel Hata: {e}")

if __name__ == "__main__":
    scrape_vodafone_pro()