import json
import time
import re  # Düzenli ifadeler (Regex) kütüphanesi eklendi
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

def scrape_vodafone_clean():
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    
    # Pencere kapansa bile arka planda hata vermemesi için
    options.add_experimental_option("detach", True)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

    url = "https://www.vodafone.com.tr/numara-tasima-yeni-hat/tarifeler/MNP/postpaid/ALL?icmp=C2D_mobacq_tariffpage_all_tariffcard_redesigned"
    
    try:
        driver.get(url)
        print("Siteye gidiliyor...")
        time.sleep(5) 

        # Çerez Geçme
        try:
            driver.find_element(By.ID, "onetrust-accept-btn-handler").click()
            time.sleep(1)
        except:
            pass

        # --- YÜKLEME DÖNGÜSÜ ---
        print("Tüm tarifeler yükleniyor...")
        last_height = driver.execute_script("return document.body.scrollHeight")
        
        while True:
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            try:
                load_more = driver.find_element(By.XPATH, "//button[contains(text(), 'Daha Fazla') or contains(text(), 'Tümünü Gör')]")
                driver.execute_script("arguments[0].click();", load_more)
                time.sleep(2)
            except:
                pass

            new_height = driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height

        print("Veri çekiliyor ve temizleniyor...")

        # Sadece 'tariff-' ile başlayanları al
        cards = driver.find_elements(By.CSS_SELECTOR, "div[id^='tariff-']")
        tariffs_data = []

        for card in cards:
            try:
                full_text = card.text
                lines = [line.strip() for line in full_text.split('\n') if line.strip()]

                # --- BOŞ KART FİLTRESİ ---
                # Eğer kartın içinde Fiyat veya GB yoksa muhtemelen boş bir kapsayıcıdır.
                # Bu kartı atla (continue)
                if not any(("TL" in x or "₺" in x) for x in lines):
                    continue

                item = {
                    "raw_id": card.get_attribute("id"),
                    "tarife_adi": "Belirlenemedi",
                    "internet": "Yok",
                    "dakika": "Yok",
                    "sms": "Yok",
                    "fiyat": "Belirlenemedi",
                    "ozellikler": []
                }
                
                features = []

                for line in lines:
                    # 1. FİYAT AYIKLAMA
                    if '₺' in line or 'TL' in line:
                        item['fiyat'] = line.replace('/ay', '').strip()
                    
                    # 2. İNTERNET (GB)
                    elif 'GB' in line and '+' in line: # "16 GB + 16 GB" gibi durumlar
                         if len(line) < 20: item['internet'] = line
                    elif 'GB' in line and item['internet'] == "Yok":
                        if len(line) < 15: item['internet'] = line
                    
                    # 3. DAKİKA VE SMS AYIKLAMA (Regex ile Ayırma)
                    # Örn: "1000 DK + 250 SMS" satırını parçalar
                    elif 'DK' in line or 'SMS' in line:
                        # Eğer satırda hem DK hem SMS varsa ayıralım
                        if 'DK' in line and 'SMS' in line:
                            # "+" işaretine göre böl
                            parts = line.split('+')
                            for part in parts:
                                part = part.strip()
                                if 'DK' in part:
                                    item['dakika'] = part
                                elif 'SMS' in part:
                                    item['sms'] = part
                        # Sadece DK varsa
                        elif 'DK' in line and item['dakika'] == "Yok":
                            item['dakika'] = line
                        # Sadece SMS varsa (Nadir durum)
                        elif 'SMS' in line and item['sms'] == "Yok":
                            item['sms'] = line
                        
                    # 4. TARİFE ADI
                    elif any(x in line for x in ["Tarife", "Red", "Uyumlu", "Kolay", "Fırsat"]) and len(line) < 40:
                         if item['tarife_adi'] == "Belirlenemedi":
                            item['tarife_adi'] = line
                    
                    # 5. DİĞER ÖZELLİKLER
                    else:
                        ignore_list = ["Detaylar", "Satın Al", "Hemen Başvur", "Ayda", "Taahhütsüz", "Devretme"]
                        # Kelime filtrelerini geçiyorsa özelliklere ekle
                        if not any(ign in line for ign in ignore_list):
                            features.append(line)

                # Tarife seçin gibi anlamsız isimleri düzelt
                if item['tarife_adi'] == "Tarifeyi seç":
                    # Genellikle listedeki ilk özellik aslında isimdir
                    if len(features) > 0:
                        potential_name = features[0]
                        # Çok uzun değilse isim yap
                        if len(potential_name) < 30:
                             item['tarife_adi'] = potential_name
                             features.pop(0) # Özelliklerden çıkar

                item['ozellikler'] = features
                tariffs_data.append(item)

            except Exception as e:
                pass

        # JSON Kaydet
        with open('vodafone_temiz.json', 'w', encoding='utf-8') as f:
            json.dump(tariffs_data, f, ensure_ascii=False, indent=4)

        print(f"Temizleme tamamlandı! {len(tariffs_data)} adet temiz veri 'vodafone_temiz.json' dosyasına kaydedildi.")

    except Exception as e:
        print(f"Hata: {e}")
    finally:
        driver.quit()

if __name__ == "__main__":
    scrape_vodafone_clean()
