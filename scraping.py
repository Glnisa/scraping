import json
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException

def scrape_vodafone_tariffs():
    # Tarayıcı ayarları (Headless modda çalıştırmak isterseniz options ekleyebilirsiniz)
    options = webdriver.ChromeOptions()
    # options.add_argument("--headless") # Tarayıcıyı görmeden arka planda çalıştırmak için bu satırı açın
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")

    # Driver'ı başlat
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

    url = "https://www.vodafone.com.tr/numara-tasima-yeni-hat/tarifeler/MNP/postpaid/ALL?icmp=C2D_mobacq_tariffpage_all_tariffcard_redesigned"
    
    try:
        driver.get(url)
        print("Sayfa yükleniyor...")
        
        # Sayfanın tam yüklenmesi ve çerez uyarısı için kısa bir bekleme
        time.sleep(5) 
        
        # Çerez uyarısını kapatma (Varsa)
        try:
            cookie_btn = driver.find_element(By.ID, "onetrust-accept-btn-handler")
            cookie_btn.click()
            print("Çerezler kabul edildi.")
            time.sleep(2)
        except:
            pass

        # "Daha Fazla Göster" butonuna tıklayarak tüm tarifeleri yükle
        while True:
            try:
                # Butonu bul (Sınıf isimleri değişebilir, metin üzerinden aramak daha güvenlidir)
                # Genellikle "Daha Fazla Göster" veya benzeri bir metin olur.
                # Burada butonun olası XPath'ini kullanıyoruz. Sayfa yapısına göre güncellemek gerekebilir.
                load_more_btn = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Daha Fazla') or contains(text(), 'Tümünü Gör')]"))
                )
                
                # Butona tıkla
                driver.execute_script("arguments[0].click();", load_more_btn)
                print("Daha fazla tarife yükleniyor...")
                time.sleep(3) # Yeni içeriğin yüklenmesi için bekle
            except (TimeoutException, NoSuchElementException):
                print("Tüm tarifeler yüklendi veya buton bulunamadı.")
                break
            except Exception as e:
                print(f"Bir hata oluştu: {e}")
                break

        # Tarife kartlarını bul
        # Not: Vodafone sitesindeki kartların class isimleri sık sık değişebilir.
        # Genellikle bir container içindeki 'card' benzeri yapıları ararız.
        # Aşağıdaki selector genel bir yaklaşımdır, çalışmazsa tarayıcıda 'Öğeyi İncele' diyerek güncel class'ı bulmalısınız.
        tariff_cards = driver.find_elements(By.CSS_SELECTOR, "div[class*='TariffCard']") 
        
        if not tariff_cards:
            # Alternatif selector denemesi
            tariff_cards = driver.find_elements(By.CSS_SELECTOR, "div[class*='card-container']")

        print(f"Toplam {len(tariff_cards)} adet tarife bulundu. Veriler işleniyor...")

        tariffs_data = []

        for card in tariff_cards:
            try:
                # Veri çekme işlemleri (Text içeriğini alıp parçalayacağız)
                # Her bir kartın metnini alıp satır satır analiz etmek, class isimlerine bağımlılığı azaltır.
                text_content = card.text.split('\n')
                
                # Geçici veri yapısı
                tariff_info = {
                    "tarife_adi": "",
                    "fiyat": "",
                    "internet": "",
                    "dakika": "",
                    "sms": "",
                    "ek_ozellikler": []
                }
                
                # Basit metin analizi (Heuristic parsing)
                # Bu kısım sitenin metin yapısına göre özelleştirilebilir.
                full_text = card.text
                
                # Tarife Adı (Genellikle en üstteki metinlerden biridir)
                # HTML yapısından h3 veya h4 başlıklarını çekmek daha garantidir.
                try:
                    name_el = card.find_element(By.CSS_SELECTOR, "h3, h4, div[class*='title']")
                    tariff_info["tarife_adi"] = name_el.text.strip()
                except:
                    tariff_info["tarife_adi"] = text_content[0] if text_content else "Bilinmiyor"

                # Fiyat
                try:
                    price_el = card.find_element(By.XPATH, ".//*[contains(text(), 'TL') or contains(text(), '₺')]")
                    tariff_info["fiyat"] = price_el.text.replace('\n', ' ').strip()
                except:
                    tariff_info["fiyat"] = "Fiyat Bulunamadı"

                # İnternet (GB arama)
                try:
                    internet_el = card.find_element(By.XPATH, ".//*[contains(text(), 'GB')]")
                    tariff_info["internet"] = internet_el.text.strip()
                except:
                    pass

                # Dakika (DK arama)
                try:
                    dakika_el = card.find_element(By.XPATH, ".//*[contains(text(), 'DK')]")
                    tariff_info["dakika"] = dakika_el.text.strip()
                except:
                    pass
                
                # SMS
                try:
                    sms_el = card.find_element(By.XPATH, ".//*[contains(text(), 'SMS')]")
                    tariff_info["sms"] = sms_el.text.strip()
                except:
                    pass

                # Ek özellikler (Genellikle liste halindedir)
                # Kartın içindeki 'ul' veya belli keywordleri içeren metinleri alabiliriz.
                # Örn: "WhatsApp", "Sınırsız", "Hediye"
                extras = []
                keywords = ["Sınırsız", "Hediye", "İndirim", "Ücretsiz", "Whatsapp", "Spotify", "Youtube"]
                for line in text_content:
                    if any(k.lower() in line.lower() for k in keywords):
                        extras.append(line.strip())
                tariff_info["ek_ozellikler"] = list(set(extras)) # Tekrarları kaldır

                tariffs_data.append(tariff_info)
                
            except Exception as e:
                print(f"Bir kart işlenirken hata oluştu: {e}")
                continue

        # JSON olarak kaydet
        with open('vodafone_tarifeler.json', 'w', encoding='utf-8') as f:
            json.dump(tariffs_data, f, ensure_ascii=False, indent=4)
            
        print("İşlem tamamlandı! 'vodafone_tarifeler.json' dosyası oluşturuldu.")

    except Exception as main_e:
        print(f"Genel hata: {main_e}")
    finally:
        driver.quit()

if __name__ == "__main__":
    scrape_vodafone_tariffs()