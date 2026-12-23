<p align="center"><img src="gorsel/logo.svg" width="180" alt="Börü Code logosu"></p>

# Börü Code

Türkçe konuşan, hafif, açık kaynak kod ajanı. Ne istediğini yazarsın; kodunu okur, değiştirir, çalıştırır ve sonucu kontrol eder. Her değişikliği önce sana gösterir.

*English: [see below](#english)*

![Börü Code arayüzü](gorsel/arayuz.png)

![Koyu tema](gorsel/arayuz-koyu.png)

İki şekilde kullanılır:

- `boru` kendi penceresini açar.
- `boru --terminal` sadece terminalde çalışır.

<details>
<summary>Terminal modu nasıl görünüyor?</summary>

![Terminal modu](gorsel/oturum.svg)

</details>

## Neden Börü Code?

- **Hafif.** Terminal modu boşta yaklaşık 20 MB RAM kullanır. Python dışında hiçbir paket kurmaz.
- **Ücretsiz API'lere göre tasarlandı.** Groq gibi servislerin ücretsiz sınırları dardır. Börü Code konuşmayı bu sınıra sığdırır, eski çıktıları kendisi kısaltır, sınıra takılınca bekleyip devam eder.
- **İstediğin model.** Groq, Gemini, Claude, OpenAI, Grok, DeepSeek ya da bilgisayarındaki Ollama.
- **Geri alınabilir.** `/geri` yazınca ajanın son istekte değiştirdiği dosyalar eski hâline döner. Git gerekmez.
- **Türkçe.** Menüler, onaylar ve cevaplar Türkçe. Türkçe Windows'ta kaydedilmiş eski dosyaların harflerini de bozmaz.
- **Öğretir.** `/ogret` açıkken yaptığı değişikliğin mantığını küçük bir örnekle anlatır.

### RAM karşılaştırması

| | Boşta RAM | Kurulum boyutu |
|---|---|---|
| **Börü Code 0.1.0**, terminal modu | 20 MB | 0,13 MB (Python hariç) |
| OpenCode 1.19.6 | 600–1150 MB | 412 MB |

Pencereli arayüzde Börü Code'un kendisi yaklaşık 20 MB kullanır. Pencereyi bilgisayarındaki Edge ya da Chrome çizdiği için tarayıcının RAM'i buna eklenir. En az RAM için terminal modunu kullan.

Tablodaki iki program da aynı Linux makinede, açılıştan 60 saniye sonra ikişer kez ölçüldü (alt süreçler dahil, PSS). Ölçüm ortamının internet erişimi kısıtlıydı; senin bilgisayarında sayılar farklı olabilir. OpenCode'un LSP ve MCP desteği gibi Börü Code'da olmayan özellikleri var.

## Kurulum

Önce [Python](https://www.python.org/downloads/) 3.9 ya da üstünü kur. Windows'ta kurarken **Add python.exe to PATH** kutusunu işaretle.

### Windows: çift tıkla aç

1. [Börü Code'u indir](https://github.com/MehmetTheDev/boru-code/archive/refs/heads/main.zip).
2. Zip'e sağ tıklayıp **Tümünü ayıkla** de.
3. Klasördeki `BoruCode.bat` dosyasına çift tıkla.

Masaüstünde simgesi olsun istersen `MasaustuneEkle.bat` dosyasına bir kez çift tıkla. Windows, internetten inen dosya için uyarı gösterebilir; iki dosyayı da Not Defteri'yle açıp ne yaptığına bakabilirsin.

Son açtığın proje açılır. İlk seferde kullanıcı klasöründe `Boru Projeleri` adında boş bir klasör oluşturur; projeni sol menüden değiştirebilirsin.

### Komutla kur (Windows, macOS, Linux)

```
python -m pip install https://github.com/MehmetTheDev/boru-code/archive/refs/heads/main.zip
```

Sonra projenin klasöründe `boru` yaz. Komut bulunamazsa `python -m boru` yaz.

Pencereyi kapatınca Börü Code da yaklaşık yarım dakika içinde kapanır.

İlk açılışta hangi yapay zekâyı kullanacağını sorar, anahtarını ister ve model listesini gösterir.

## Yapay zekâ seçenekleri

| | Anahtar | Not |
|---|---|---|
| **Groq** | [console.groq.com/keys](https://console.groq.com/keys) | Ücretsiz katmanı var, hızlı. Günlük istek sayısı sınırlı |
| **Google Gemini** | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Ücretsiz katmanı var. Büyük dosyalar için daha rahat |
| **OpenRouter** | [openrouter.ai/keys](https://openrouter.ai/keys) | Adı `:free` ile biten modeller ücretsiz |
| **Claude, OpenAI, Grok, DeepSeek** | Kendi siteleri | Ücretli |
| **Ollama, LM Studio, llama.cpp** | Gerekmez | Kodun bilgisayarından çıkmaz |
| **Diğer** | Servise göre | OpenAI uyumlu her adres |

Ücretsiz katmanların sınırları ve veri kullanım koşulları değişebilir. Özel kod göndermeden önce servisin koşullarına bak.

**Yerel model kullanacaksan:** Araç çağırmayı (tool calling) destekleyen bir model seç. Modelin kendisi birkaç GB RAM ister; 20 MB sadece Börü Code'un kullandığıdır. Küçük modeller basit işlerde iyidir, büyük işlerde sık hata yapar.

## Kullanım

```
börü> @app.py dosyasındaki giriş hatasını bul ve düzelt
börü> bu projeye bir README yaz
börü> testleri çalıştır, kalanları düzelt
```

Pencerede bunların hepsi için düğmeler var. Tema da sol alttan seçilir: açık, koyu, gece mavisi ya da sisteme uy. Onay sorularını 1, 2, 3 tuşlarıyla cevaplayabilir, Esc ile modeli durdurabilirsin. Terminal modunda şu komutları kullanırsın:

| Komut | Ne yapar |
|---|---|
| `/model` | Modeli değiştirir |
| `/saglayici` | Başka bir yapay zekâya geçer |
| `/mod` | İzin modunu değiştirir |
| `/geri` | Son istekteki dosya değişikliklerini geri alır |
| `/fark` | Son istekte ne değiştiğini gösterir |
| `/ogret` | Öğretici modu açar, kapatır |
| `/devam` | Bu projedeki son oturumu yükler |
| `/yeni` | Konuşmayı sıfırlar |
| `/durum` | Modeli ve harcanan tokenı gösterir |
| `/baglam 30000` | Modele gönderilecek en fazla token |
| `/cikti 8000` | Modelin yazabileceği en fazla token |

`@dosya` iki modda da dosyayı isteğe ekler. Terminal modunda `!komut` komutu senin adına çalıştırır, terminalde Ctrl+C modeli durdurur.

Tek seferlik kullanım:

```
boru -p "bu kod ne yapıyor?" --mod plan
```

### İzin modları

| Mod | Dosya değiştirme | Komut çalıştırma |
|---|---|---|
| `plan` | Yapamaz | Yapamaz |
| `sor` (varsayılan) | Sorar | Sorar |
| `duzenle` | Sormaz | Sorar |
| `oto` | Sormaz | Riskli görünenleri sorar |

### Projeye özel kurallar

Proje klasörüne `BORU.md` koyarsan Börü Code her istekte ona uyar:

```
- Testler: pytest -q
- Değişken adları Türkçe
- veritabani/ klasörüne dokunma
```

`BORU.md` yoksa `AGENTS.md` dosyasına bakar.

## Güvenlik

- Dosya araçları proje klasörünün dışına çıkamaz ve `.git` içine yazamaz.
- `.env` gibi gizli dosyaları okumadan önce her modda sorar.
- API anahtarın `~/.boru/ayar.json` içinde durur, projene yazılmaz. `GROQ_API_KEY` gibi ortam değişkenlerini de kullanabilirsin.
- Pencereli arayüz sadece kendi bilgisayarından açılır ve tek kullanımlık bir kodla giriş yapar; başka siteler ona istek gönderemez.
- Anahtarların bulunduğu ortam değişkenleri, ajanın çalıştırdığı komutlara verilmez.

Bilmen gerekenler:

- Onayladığın komut senin yetkilerinle çalışır ve proje klasörünün dışına da erişebilir. Risk listesi her tehlikeyi yakalayamaz; `oto` modunu sadece güvendiğin projelerde kullan.
- `/geri` komutların yaptığı değişiklikleri geri alamaz.
- Konuşmalar ve dosya yedekleri `~/.boru` içinde tutulur.

## Geliştirme

```
python -m unittest
```

Testler internet ve API anahtarı istemez; servisleri taklit eden küçük bir sunucu kullanır.

```
boru/
├── cli.py         başlangıç ve terminal modu
├── sunucu.py      pencereli arayüzün yerel sunucusu
├── web/           arayüzün HTML, CSS ve JavaScript dosyaları
├── ajan.py        ajan döngüsü, izinler, konuşmayı sığdırma
├── araclar.py     dosya, arama ve komut araçları
├── saglayici.py   API bağlantıları
├── yedek.py       geri alma
├── arayuz.py      terminal görünümü
└── ayar.py        sağlayıcı listesi ve ayarlar
```

## Geri bildirim

Bu projeyi daha yeni yaptım, hatalar olabilir. Bir hata görürsen Issues bölümünden bildirirsen çok sevinirim. Öneri ve pull request'lere de açığım.

## English

Börü Code is a lightweight open source coding agent with a Turkish interface. `boru` opens its own window and `boru --terminal` runs in the terminal. It reads, edits and runs your code, shows every change before applying it, and can undo its last edits with `/geri`.

Terminal mode uses about 20 MB of RAM when idle. It has no dependencies besides Python 3.9+, and works with Groq, Gemini, OpenRouter, Claude, OpenAI, Grok, DeepSeek, Ollama, LM Studio, llama.cpp and any OpenAI-compatible API. It fits its requests into small free-tier limits. The agent answers in the language you write in; menus are in Turkish.

On Windows, download the zip, extract it and double-click `BoruCode.bat`. On any system:

```
python -m pip install https://github.com/MehmetTheDev/boru-code/archive/refs/heads/main.zip
boru
```

## Lisans

[AGPL-3.0](LICENSE) · Copyright (c) 2026 MehmetTheDev

Börü Code'u istediğin gibi kullanabilir ve değiştirebilirsin. Değiştirilmiş halini dağıtır ya da internet üzerinden hizmet olarak sunarsan, kaynak kodunu aynı lisansla açman gerekir. Bağlayıcı olan [LICENSE](LICENSE) metnidir.

You can use and modify Börü Code freely. If you distribute a modified version or offer it as a network service, you must release its source code under the same license. The [LICENSE](LICENSE) text is what applies.
