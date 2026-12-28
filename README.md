# Yansı

Yapay zekâ ajanın senin deyişinle yazsın: ustaya ayrı, hocana ayrı, arkadaşına ayrı.

Yansı eski yazışmalarından kime nasıl yazdığını çıkarır ve ajana küçük bir üslup paketi verir. Metni ajan yazar, sen gönderirsin. Cevap senin vereceğin bir kararı istiyorsa ajan uydurmaz, sorar:

```text
Sen:   Tuna Usta yazdı: "Sandalyeler hazır, hangi gün getirelim". Benim gibi cevap yaz.
Ajan:  Hangi gün uygun olduğunu bilmiyorum.
       1. Gün ver (hangi gün, saat kaçta?)   2. Onlardan gün öner iste   3. Sonra döneceğim
```

Bir kişiye nasıl yazdığını kendin de görebilirsin:

```text
$ yansi profil "Tuna Usta"
Tuna Usta  [müşteri]
  Kaynak: kişinin kendisi, 15 mesaj
  Uzunluk: ortanca 25 harf, %80'i en çok 38 harf
  Hitap: ustam
  Emoji: %7, büyük harfle başlama: %7
```

## Kurulum

Python 3.10 ya da üstü ve [pipx](https://pipx.pypa.io) yeter; başka bağımlılık yok.

```bash
git clone https://github.com/fariskaya/yansi.git
cd yansi
pipx install .
```

Ajanına tanıt (Claude Code için ilk satır, Codex için ikinci):

```bash
mkdir -p ~/.claude/skills && cp -r skills/yansi ~/.claude/skills/
mkdir -p ~/.agents/skills && cp -r skills/yansi ~/.agents/skills/
```

## Uydurma veriyle dene

```bash
export YANSI_VERI=/tmp/yansi-deneme
yansi ogren "ornek/WhatsApp Sohbeti - Tuna Usta.txt" --ben "Deniz Arda"
yansi ogren ornek/mesajlar.jsonl
yansi kisiler
yansi kume "Tuna Usta" müşteri
yansi profil "Tuna Usta"
yansi hazirla --kisi "Tuna Usta" --gelen "Vernik mat mı olsun?"
yansi hazirla --kisi "Tuna Usta" --amac hatirlatma --json
yansi duzelt --kisi "Tuna Usta" --gelen "Vernik mat mı olsun?" --son "mat olsun ustam"
yansi unut "Tuna Usta"
yansi unut --hepsi
unset YANSI_VERI
```

## Kendi yazışmandan öğret

| Kaynak | Nasıl alınır |
|---|---|
| WhatsApp | Sohbeti aç, "Sohbeti dışa aktar", "Medya olmadan". Dosya `.zip` gelirse içindeki `.txt` dosyasını çıkar. Türkçe ve İngilizce, Android ve iPhone biçimi okunur. |
| Mail | Gönderilenleri `.mbox` olarak ya da `.eml` klasörü olarak dışa aktar. |
| Başka her şey | Satır başına bir kayıt olan `.jsonl`: `{"kisi": "Ad", "benden": true, "zaman": "2026-03-01T14:05", "metin": "..."}` |

`--ben` dosyada geçen kendi adın ya da mail adresindir; bir kez vermen yeter, birden çok kez de yazabilirsin. Yanlış ad verdiysen `yansi ben` listeyi gösterir, `yansi ben --sil "Ad"` adı ve o adla sen sayılan mesajları siler. Aynı kişi bir dosyada başka adla geçiyorsa o dosyayı `--kisi "Ad"` ile yükle. Aynı dosyayı ya da daha uzun hâlini yeniden yüklemek mesajları çiftlemez.

Yansı kişileri aile, arkadaş, iş, müşteri ve resmî diye kümeler. İlk küme tahmindir ve öyle yazar; `yansi kisiler` onaylaman için hazır komut satırlarını sonda gösterir.

## Nasıl çalışır

- **Yalnız senin yazdıkların üsluptur.** Karşının mesajı "neye cevap verdin" bilgisi için durur. WhatsApp'ta medya ve sistem satırları, `~ Ad` diye görünen kişiler ve içine tarihli konuşma yapıştırılmış mesajlar atılır.
- **Mailde üç kural var.** Yeni yazdığın mail, içinde alıntı işareti yoksa olduğu gibi alınır. Tanınmayan biçimdeki bir alıntı seyrek de olsa senin sözün sayılabilir. Alıntı işareti (`>`, "... yazdı:", Kimden/Konu başlıkları) varsa işaretten öncesi alınır, sonrası atılır; araya yazdığın cevaplar da gider. Yanıt ya da iletme olup işareti olmayan mail tümden atlanır, `ogren` sayısını yazar. İmza ve otomatik cevap da ayıklanır.
- **WhatsApp'ta iletilen mesaj ayıklanamaz.** Dışa aktarılan dosya "iletildi" bilgisini taşımaz; ilettiğin yazı senin sayılır. Yanlış bir örnek görürsen o kişiyi `unut`.
- **Bilgi üsluptan ayrıdır.** Örneklerdeki tarih, saat, tutar, telefon, IBAN, adres, bağlantı, mail, plaka, kullanıcı adı, şifre ve uzun numara `[tarih]`, `[tutar]` gibi yer tutucuya döner. Maskeleme kalıplarla yapılır ve her şeyi yakalamaz.
- **Maskede kalanlar:** mesajda adı geçen üçüncü kişiler, "yarın" gibi göreli günler, "yan dükkân" gibi yer tarifleri, birimi yazılmamış tutarlar ("8500 gönderdim", "300'e anlaştık", "yüz elli olur"), yazıyla ya da "ayın" ile söylenen günler ("on beşinde", "ayın 15'inde"), "saat" denmeden yazıyla söylenen saatler ("üçte orada"), küçük harfle yazılmış adresler, `:` konmadan yazılmış rakamsız şifreler. Hassas bir yazışman varsa o kişiyi hiç öğretme.
- **Veri azsa söyler.** Bir kişiye 15'ten az mesajın varsa sınırlar kümesinden, o da azsa bütün mesajlarından alınır ve `uyari` alanında yazar.
- **Başkasına yazdığın metin kendiliğinden taşınmaz.** Az mesajlı kişiye başkasından örnek, ancak ikisini de aynı kümeye sen onayladıysan verilir. O zaman da yalnız senin yazdığın girer, karşının sözü girmez, kayıtlı kişi adları `[kişi]` olur. Küme tahminse ya da genel profile düşülmüşse yalnız sayılar gider.
- **Grup sohbetinde** kime cevap verdiğin belli olmadığı için eş kurulmaz; yazdıkların yalnız genel sayılara girer.

Paketin alanları: `surum`, `kisi`, `kume`, `kume_onayli`, `sinirlar` (`ortanca_uzunluk`, `p80_uzunluk`: harf; `mesaj_sayisi`: bu sınırların kaç mesajdan çıktığı), `aliskanlik` (`hitap`, `emoji_orani`, `buyuk_harf_orani`: 0-1 arası), `ornekler` (en çok 8; konuşmayı sen başlattıysan ya da örnek başka kişiye yazıldıysa `gelen` boştur), `kaynak` (`kisi`, `kume`, `genel`), `uyari`.

[Yanıtay](https://github.com/fariskaya/yanitay) kuruluysa hatırlatma metnini Yansı'nın paketiyle hazırlatır. İkisi de tek başına çalışır.

## Gizlilik

- **Yerel olan araçtır, model değil.** `hazirla` çıktısı (en çok 8 maskeli örnek) ve gelen mesaj, kullandığın ajanın modeline gider. Bunu istemediğin kişiyi hiç öğretme ya da `yansi unut` ile sil.
- Yansı ağa bağlanmaz, mesaj göndermez, model çağırmaz, kullanım verisi toplamaz.
- Kayıt tek dosyadır, şifreli değildir, yalnız senin kullanıcına açıktır: Linux `~/.local/share/yansi`, macOS `~/Library/Application Support/yansi`, Windows `%LOCALAPPDATA%\yansi`. `YANSI_VERI` ile değişir.
- `unut` kişinin mesajlarını veritabanının boş sayfalarından da siler. Tam adını kalan mesajlarda `[kişi]` yapar; adın tek başına geçen parçası ("Umut'a sor") yalnız büyük harfle yazılmışsa değişir, küçük harfle yazdığın ad kalabilir. Takma adlar, dışa aktardığın dosyalar, yedeklerin ve sonradan yükleyeceğin dosyalar buna dahil değildir.
- Ajan kişi adını ve mesajı komut satırına yazmaz, `--girdi` ile geçici bir JSON dosyasından verir. Yansı bu dosyayı okuyunca **siler**; içeriğini tanımadığı dosyaya (bozuk JSON, başka alanlar) dokunmaz ve hatada "silinmedi" der. Mesajın içindeki işaretler böylece bilgisayarında komut olarak çalışamaz.

## Sınırları

Kısa şahsi sohbeti senin yerine yürütmez; o an ne yaptığını bilemez. Üslubu sayılarla ve örnekle anlatır, taslağı yine sen okumalısın.

## Geliştirme

```bash
python3 -m unittest discover -s tests
```

Testler Linux ve Windows'ta geçti; macOS'ta henüz denenmedi.

## Teşekkür

Kod alınmadı, şu fikirlerden yararlanıldı: otomatik ve alıntı metni ayıklama, bilgiyi örnekten ayırma [email-voice](https://github.com/DEX-XL/email-voice); düzeltmeden öğrenme ve bağlama göre ayrı üslup [reword](https://github.com/starrybodies/reword); benzer eski yazışmayı örnek verme [digital_twin_bot](https://github.com/najmabegum-dev/digital_twin_bot); Türkçe WhatsApp dosyasından üslup çıkarma [digitaltwin](https://github.com/kkdrhn/digitaltwin).

## English

Yansı ("reflection") helps your AI agent draft messages in your own voice, adapted to each recipient. It learns locally from WhatsApp exports, sent mail or JSONL, then gives the agent a small package: typical length, forms of address, emoji and capitalisation habits, and up to 8 similar past replies with dates, amounts, phone numbers and addresses masked. If a reply needs a fact or decision you have not given, the bundled skill tells the agent to ask instead of inventing it. The tool never sends messages and makes no network calls, but the package does go to whichever model your agent uses. Python 3.10+, standard library only. Tuned for Turkish.

MIT, Faris Kaya
