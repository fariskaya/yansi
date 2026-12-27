"""Dosyadan yazışma okuma: WhatsApp dışa aktarımı, gönderilen mail, genel jsonl.

Her okuyucu Yazisma listesi döndürür. Yalnız kullanıcının mesajları kayıttır; karşınınki `gelen` alanındadır.
"""
import email
import email.policy
import json
import mailbox
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from .metin import GORUNMEZ, Hata, sade, temizle

CEVAP_SURESI = timedelta(hours=24)  # Daha geç yazılan, eski mesaja cevap sayılmaz.
AYNI_CEVAP = timedelta(hours=1)  # Arka arkaya yazılanlar bu arayla tek cevaptır; sonrası yeni konu.
GELEN_SINIR = 1000


@dataclass
class Yazisma:
    ad: str
    kanal: str  # "mesaj" | "mail"
    adres: str = ""
    grup: bool = False
    mesajlar: list = field(default_factory=list)  # (zaman, metin, gelen | None, sıra başı mı)


def oku(yol, ben, kisi=None):
    """ben: kullanıcının adları ve mail adresleri (sade biçimde küme)."""
    yol = Path(yol)
    if not yol.exists():
        raise Hata("Dosya bulunamadı. Yolu kontrol et; boşluk varsa tırnak içine al.")
    if yol.is_dir():
        kutu = yol / "mbox"  # Apple Mail dışa aktarımı
        return mail_oku(kutu if kutu.is_file() else yol, ben, kisi)
    if yol.suffix.lower() in (".eml", ".mbox"):
        return mail_oku(yol, ben, kisi)
    ham = yol.read_bytes()
    if ham.startswith(b"From "):
        return mail_oku(yol, ben, kisi)
    try:
        metin = ham.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Hata("Dosya UTF-8 değil. WhatsApp'tan yeniden dışa aktar ya da dosyayı UTF-8 olarak kaydet.") from None
    if yol.suffix.lower() == ".jsonl":
        return jsonl_oku(metin)
    return whatsapp_oku(metin, ben, yol.stem, kisi)


def _eslestir(akis):
    """(benden, zaman, metin) akışını (zaman, metin, gelen, sıra başı) kayıtlarına çevirir."""
    sonuc, gelen, son_gelen, benim_siram, son_benim = [], [], None, False, None
    for benden, zaman, metin in akis:
        if not benden:
            if benim_siram:
                gelen = []
            gelen.append(metin)
            son_gelen, benim_siram = zaman, False
            continue
        bas = not benim_siram or zaman - son_benim > AYNI_CEVAP
        eslesir = not benim_siram and gelen and zaman - son_gelen <= CEVAP_SURESI
        sonuc.append((zaman, metin, "\n".join(gelen)[-GELEN_SINIR:] if eslesir else None, bas))
        benim_siram, son_benim = True, zaman
    return sonuc


# --- WhatsApp ---

_AMPM = r"(?:[AaPp]\.?\s?[Mm]\.?|[Öö][ÖöSs])"
_TARIH = r"(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})\.?"
_SAAT = rf"(?:({_AMPM})\s?)?(\d{{1,2}})[:.](\d{{2}})(?:[:.]\d{{2}})?(?:\s?({_AMPM}))?"
_BICIMLER = [re.compile(rf"\[{_TARIH},?\s+{_SAAT}\]\s?(.*)", re.S),       # iOS
             re.compile(rf"{_TARIH},?\s+{_SAAT}\s[-–]\s(.*)", re.S)]      # Android

# Kalıplar sade() metinde aranır.
_MEDYA = re.compile(
    r"<?(?:media omitted|medya dahil edilmedi|medya atlandi)>?"
    r"|(?:.*\s)?(?:image|video|audio|sticker|gif|document|contact card|video note|goruntu|fotograf|resim|ses|cikartma"
    r"|belge|kisi karti|video notu) (?:omitted|dahil edilmedi|atlandi)"
    r"|<(?:attached|ekli|eklenen|eklendi):.*>|.+\.\w{2,5} \((?:file attached|dosya ekli|ekli dosya)\)")
_ATLA = re.compile(
    r"(?:bu mesaj silindi|bu mesaji sildiniz|this message was deleted|you deleted this message"
    r"|this message was deleted by .*|bu mesaj .* tarafindan silindi)\.?|null"
    r"|(?:missed (?:voice|video) call|cevapsiz (?:sesli|goruntulu) arama).*"
    r"|(?:voice|video) call, .*|(?:sesli|goruntulu) arama, .*"
    r"|(?:location|konum): https?://.*|(?:live location shared|canli konum paylasildi).*|(?:poll|anket):.*"
    r"|waiting for this message.*|bu mesaj bekleniyor.*", re.S)
_DUZENLENDI = re.compile(r"\s*<(?:bu mesaj duzenlendi|this message was edited)>$")
_GRUP = re.compile(
    r"grubu(?:nu)? olustur|gruba |gruptan |grubun |bu grup|created (?:this )?group|this group|you added|added you"
    r"|sizi ekledi|\bjoined\b|\bleft$|ayrildi$|katildi$|changed the (?:subject|group)")
_DOSYA_ADI = re.compile(
    r"whatsapp chat (?:with|-) (?P<a>.+)|whatsapp sohbeti - (?P<b>.+)|(?P<c>.+?) ile whatsapp sohbeti.*")


def _tarih_sirasi(uclu_listesi):
    """Dosyanın gün/ay sırasını bulur: geçerli olan ve zamanı en az geriye saran sıra."""
    adaylar = []
    for sira in ("gay", "agy", "yag"):  # gün-ay-yıl, ay-gün-yıl, yıl-ay-gün
        try:
            gunler = [_gun(u, sira) for u in uclu_listesi]
        except ValueError:
            continue
        geri = sum(a > b for a, b in zip(gunler, gunler[1:]))
        adaylar.append((geri, sira))
    if not adaylar:
        raise Hata("Tarih biçimi çözülemedi. Sohbeti telefondan yeniden dışa aktar.")
    return [s for g, s in adaylar if g == min(adaylar)[0]]


def _gun(uclu, sira):
    if (len(uclu[0]) == 4) != (sira == "yag"):
        raise ValueError
    g, a, y = (int(uclu[sira.index(h)]) for h in "gay")
    return datetime(y + 2000 if y < 100 else y, a, g)


def whatsapp_oku(metin, ben, dosya_adi="", kisi=None):
    satirlar = metin.replace("\r\n", "\n").split("\n")
    ilk = next((b for s in satirlar for b in _BICIMLER if b.match(GORUNMEZ.sub("", s))), None)
    if ilk is None:
        raise Hata("Bu dosya WhatsApp dışa aktarımına benzemiyor. Sohbeti 'Medya olmadan' dışa aktarıp .txt dosyasını ver.")

    ham = []  # [tarih üçlüsü, öğleden önce/sonra, saat, dakika, içerik]
    for s in satirlar:
        # Satır başındaki görünmez işaret atılır; içerikteki kalır, çünkü sistem satırını o gösterir.
        m = ilk.fullmatch(re.sub(rf"^{GORUNMEZ.pattern}+", "", s))
        if m:
            g1, g2, g3, once, saat, dk, sonra, icerik = m.groups()
            ham.append([(g1, g2, g3), sade(once or sonra or ""), int(saat), int(dk), icerik])
        elif ham:
            ham[-1][4] += "\n" + s

    siralar = _tarih_sirasi([h[0] for h in ham])
    ingiliz = any(h[1][:1] in ("a", "p") for h in ham)
    sira = "agy" if ingiliz and "agy" in siralar else siralar[0]

    mesajlar, grup, grup_adi = [], False, None
    for uclu, dilim, saat, dk, icerik in ham:
        if dilim:
            saat = saat % 12 + (12 if dilim[0] == "p" or dilim == "os" else 0)
        zaman = _gun(uclu, sira).replace(hour=saat, minute=dk)
        m = re.match(r"([^:\n]{1,80}): ?(.*)", icerik, re.S)
        gonderen = temizle(m[1]).removeprefix("~").strip() if m else ""
        # 'X changed the subject to "Tez: son"' satırındaki iki nokta gönderen adı değildir.
        if not m or gonderen.count('"') % 2 or "“" in gonderen:
            grup = grup or bool(_GRUP.search(sade(temizle(icerik))))
            continue
        govde = m[2]
        ilk_satir, _, kalan = govde.partition("\n")
        tur = "yazi"
        if _MEDYA.fullmatch(sade(temizle(ilk_satir))):
            tur, govde = ("yazi", kalan) if temizle(kalan) else ("medya", "")
        elif govde.startswith("\u200e"):  # iOS sistem satırı; gönderen yerine sohbetin adı yazar
            if _GRUP.search(sade(temizle(govde))):
                grup, grup_adi = True, gonderen
            continue
        else:
            on, isaret, ek = govde.rpartition("\u200e")  # "açıklama <LRM>görüntü dahil edilmedi"
            if isaret and _MEDYA.fullmatch(sade(temizle(ek))):
                govde = on
        govde = temizle(govde)
        duzen = _DUZENLENDI.search(sade(govde))
        if duzen:
            govde = govde[:duzen.start()]
        if tur == "yazi" and (not govde or _ATLA.fullmatch(sade(govde))):
            continue
        mesajlar.append((gonderen, zaman, govde if tur == "yazi" else None))

    digerleri = {g for g, _, _ in mesajlar if sade(g) not in ben}
    if len(digerleri) == len({g for g, _, _ in mesajlar}):
        raise Hata("Bu sohbette senin mesajını bulamadım. Dosyayı aç, kendi mesajlarının başında yazan adı "
                   "--ben \"Ad Soyad\" ile ver.")
    dosyadan = _DOSYA_ADI.fullmatch(sade(temizle(dosya_adi)))
    if dosyadan:
        bas, son = dosyadan.span(dosyadan.lastgroup)
        dosyadan = temizle(dosya_adi)[bas:son]
    if grup or len(digerleri) > 1:
        # Grupta kime cevap verildiği belli değil: eş üretilmez.
        y = Yazisma(kisi or grup_adi or dosyadan or f"Grup {dosya_adi}", "mesaj", grup=True)
        y.mesajlar = [(z, t, None, True) for g, z, t in mesajlar if sade(g) in ben and t]
        return [y]
    ad = kisi or next(iter(digerleri), None) or dosyadan
    if not ad:
        raise Hata("Karşındakinin adı dosyada yok. --kisi \"Ad\" ile ver.")
    akis = [(sade(g) in ben, z, t or "[medya]") for g, z, t in mesajlar if t or sade(g) not in ben]
    return [Yazisma(ad, "mesaj", mesajlar=_eslestir(akis))]


# --- jsonl ---

def jsonl_oku(metin):
    kisiler = defaultdict(list)
    for no, satir in enumerate(metin.splitlines(), 1):
        if not satir.strip():
            continue
        try:
            k = json.loads(satir)
            zaman = datetime.fromisoformat(k["zaman"].replace("Z", "+00:00"))
            if zaman.tzinfo:
                zaman = zaman.astimezone(timezone.utc).replace(tzinfo=None)
            ad, yazi = temizle(k["kisi"]), temizle(k["metin"])
            if not ad or not isinstance(k["benden"], bool):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            raise Hata(f"{no}. satır okunamadı. Her satır şöyle olmalı: "
                       '{"kisi": "Ad", "benden": true, "zaman": "2026-03-01T14:05", "metin": "..."}') from None
        if yazi:
            kisiler[ad].append((k["benden"], zaman, yazi))
    return [Yazisma(ad, "mesaj", mesajlar=_eslestir(sorted(akis, key=lambda x: x[1])))
            for ad, akis in kisiler.items()]


# --- Mail ---

class _Html(HTMLParser):
    """HTML gövdeyi düz metne çevirir; blockquote içi "> " ile işaretlenir."""
    def __init__(self):
        super().__init__()
        self.cikti, self.alinti, self.gizli = [], 0, 0

    def _yeni_satir(self):
        self.cikti.append("\n" + "> " * bool(self.alinti))

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.gizli += 1
        if tag == "blockquote":
            self.alinti += 1
        if tag in ("br", "p", "div", "tr", "li", "blockquote"):
            self._yeni_satir()

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.gizli -= 1
        if tag == "blockquote":
            self.alinti -= 1
        if tag in ("p", "div", "blockquote"):
            self._yeni_satir()

    def handle_data(self, data):
        if not self.gizli:
            self.cikti.append(re.sub(r"\s+", " ", data))


_ILETI = re.compile(
    r"-{2,}\s*(?:forwarded message|yonlendirilen ileti|iletilen (?:mesaj|ileti)|original message"
    r"|(?:ozgun|orijinal) (?:ileti|mesaj|e-posta))\s*-{2,}|begin forwarded message:|_{10,}")
_YAZDI = re.compile(r"(?:.*\d.*(?:yazdi|wrote)|on .*wrote):")
_BASLIK = re.compile(r"\*?(?:kimden|from)\*?:\s?.*")
_BASLIK2 = re.compile(r"\*?(?:gonderildi|gonderme tarihi|tarih|sent|date)\*?:.*")
_IMZA = re.compile(r"--|(?:iphone|ipad|android|samsung|galaxy|huawei|xiaomi|outlook|yahoo|telefonum)\S*(?: \S+){0,3} gonderildi\.?|sent from my .*|android icin outlook.*|get outlook for .*"
                   r"|bu e-?posta .*(?:gizli|yasal).*|this e-?mail .*confidential.*")
_KAPANIS = re.compile(r"(?:saygilarimla|saygilar(?:imizla)?|sevgiler(?:imle)?|selamlar|iyi (?:calismalar|gunler|haftalar|aksamlar)"
                      r"(?: dilerim)?|kolay gelsin|(?:best |kind |warm )?regards|sincerely|best)[\s,.!]*")
_TESEKKUR = re.compile(r"(?:cok )?(?:tesekkur\w*|sagolun|thanks|thank you)(?: eder\w*)?[\s,.!]*")
_OTOMATIK_KONU = re.compile(r"(?:otomatik (?:yanit|cevap)|automatic reply|auto(?:matic)?[- ]?(?:reply|response)|out of office"
                            r"|ofis disi|kabul edildi|reddedildi|accepted|declined|tentative|invitation|davet):?.*")
_ILETI_KONU = re.compile(r"(?:fwd?|ilt|iletilen)\s?:.*")


def ayikla(govde):
    """Mail gövdesini (yeni yazılan, alıntılanan) diye ayırır; imzayı atar."""
    satirlar = [temizle(s) for s in govde.replace("\r\n", "\n").split("\n")]
    # "On ... wrote:" bazen iki satıra bölünür.
    i, yeni, alinti = 0, [], []
    while i < len(satirlar):
        s = sade(satirlar[i])
        iki = s + " " + sade(satirlar[i + 1]) if i + 1 < len(satirlar) else s
        adim = 1 if _YAZDI.fullmatch(s) else 2 if s and _YAZDI.fullmatch(iki) and re.match(r"on |\d", s) else 0
        if adim:
            kalan = satirlar[i + adim:]
            if any(k.startswith(">") for k in kalan):
                i += adim  # Alıntı işaretli; altındaki yeni yazı kalsın.
                continue
            alinti += kalan
            break
        if _ILETI.fullmatch(s) or (_BASLIK.fullmatch(s) and any(_BASLIK2.fullmatch(sade(k)) for k in satirlar[i + 1:i + 4])):
            alinti += [k for k in satirlar[i + 1:]
                       if not re.match(r"\*?(?:kimden|kime|bilgi|konu|gonderildi|tarih|from|to|cc|subject|sent|date)\*?:", sade(k))]
            break
        if s.startswith(">"):
            alinti.append(satirlar[i][1:].strip())
        elif _IMZA.fullmatch(s):
            break
        else:
            yeni.append(satirlar[i])
        i += 1
    yeni = re.sub(r"\n{3,}", "\n\n", "\n".join(yeni)).strip().split("\n")
    # "Saygılarımla" satırından sonrası ad ve iletişim bilgisidir. Baştaki "İyi günler," selamdır.
    for i, s in enumerate(yeni):
        govde_basladi = any(len(k.split()) > 3 for k in yeni[:i])
        cumle_var = any(len(k.split()) > 4 and k[-1] in ".?!" for k in yeni[i + 1:])
        if govde_basladi and not cumle_var and len(yeni) - i <= 8 and _KAPANIS.fullmatch(sade(s)):
            yeni = yeni[:i + 1]
            break
    return "\n".join(yeni), "\n".join(alinti).strip()


def _govde(m):
    parca = m.get_body(preferencelist=("plain", "html"))
    if parca is None:
        return ""
    try:
        metin = parca.get_content()
    except LookupError:  # tanınmayan karakter kümesi
        metin = parca.get_payload(decode=True).decode("utf-8", "replace")
    if parca.get_content_subtype() == "html":
        h = _Html()
        h.feed(metin)
        metin = "".join(h.cikti)
    return metin


def _baslik(m, ad, yoksa=""):
    try:
        return str(m.get(ad, yoksa))
    except Exception:  # Eski Python sürümleri bozuk başlıkta türlü hata verir; tek mail yüklemeyi durdurmasın.
        return yoksa


def _otomatik(m):
    return (_baslik(m, "Auto-Submitted", "no").lower() != "no" or "X-Autoreply" in m or "X-Autorespond" in m
            or _baslik(m, "Precedence").lower() in ("bulk", "list", "junk", "auto_reply")
            or any(p.get_content_type() == "text/calendar" for p in m.walk())
            or bool(_OTOMATIK_KONU.fullmatch(sade(_baslik(m, "Subject")))))


def mail_oku(yol, ben, kisi=None):
    coz = email.message_from_bytes
    if yol.is_dir():
        ham = [p.read_bytes() for p in sorted(yol.rglob("*.eml"))]
    elif yol.suffix.lower() == ".eml":
        ham = [yol.read_bytes()]
    else:
        kutu = mailbox.mbox(yol, create=False)
        ham = [kutu.get_bytes(k) for k in kutu.keys()]
        kutu.close()
    if not ham:
        raise Hata("Burada mail bulamadım. .mbox dosyası ya da içinde .eml dosyaları olan klasör ver.")

    benim, gelenler, gorulen = [], {}, set()
    for h in ham:
        m = coz(h, policy=email.policy.default)
        kimlik = _baslik(m, "Message-ID").strip()
        if kimlik and kimlik in gorulen:
            continue
        gorulen.add(kimlik)
        gonderen = [sade(a) for _, a in getaddresses([_baslik(m, "From")])]
        if not set(gonderen) & ben:
            if kimlik:
                gelenler[kimlik] = m
        elif not _otomatik(m):
            benim.append(m)
    if not benim:
        raise Hata("Senin gönderdiğin mail bulamadım. Kendi adresini --ben ad@ornek.com ile ver.")

    kayitlar = []
    for m in benim:
        alicilar = getaddresses([_baslik(m, "To")])
        try:
            zaman = parsedate_to_datetime(_baslik(m, "Date"))
        except (TypeError, ValueError):
            continue
        if zaman.tzinfo:
            zaman = zaman.astimezone(timezone.utc).replace(tzinfo=None)
        yeni, alinti = ayikla(_govde(m))
        if _ILETI_KONU.fullmatch(sade(_baslik(m, "Subject"))) and not alinti:
            continue  # İletilen metnin nerede başladığı belli değil.
        asil = gelenler.get(_baslik(m, "In-Reply-To").strip())
        gelen = ayikla(_govde(asil) if asil else alinti)[0]
        if _ILETI_KONU.fullmatch(sade(_baslik(m, "Subject"))):
            gelen = ""
        kayitlar.append((alicilar, zaman, yeni, gelen[:GELEN_SINIR] or None))

    # "--" ile ayrılmamış otomatik imza: maillerin çoğunda aynı olan son satırlar.
    sayim = Counter(s for _, _, t, _ in kayitlar for s in set(t.split("\n")[1:]) if s)
    esik = max(3, 0.3 * len(kayitlar))
    kisiler = {}
    for alicilar, zaman, metin, gelen in sorted(kayitlar, key=lambda k: k[1]):
        satirlar = metin.split("\n")
        while len(satirlar) > 1 and (not satirlar[-1] or (
                sayim[satirlar[-1]] >= esik and not _KAPANIS.fullmatch(sade(satirlar[-1]))
                and not _TESEKKUR.fullmatch(sade(satirlar[-1])))):
            satirlar.pop()
        metin = "\n".join(satirlar).strip()
        if not metin or not alicilar:
            continue
        if len(alicilar) > 1:  # Kime yazıldığı belirsiz: yalnız genel üsluba girer.
            ad, adres, grup, gelen = "(çok alıcılı mail)", "", True, None
        else:
            (ad, adres), grup = alicilar[0], False
            ad, adres = kisi or temizle(ad) or adres, sade(adres)
        y = kisiler.setdefault(adres or ad, Yazisma(ad, "mail", adres, grup))
        if y.ad == adres and ad != adres:
            y.ad = ad
        y.mesajlar.append((zaman, metin, gelen, True))
    return list(kisiler.values())
