"""Dosyadan yazışma okuma: WhatsApp dışa aktarımı, gönderilen mail, genel jsonl.

Her okuyucu (Yazisma listesi, uyarılar) döndürür. Yalnız kullanıcının mesajları kayıttır; karşınınki `gelen` alanındadır.
Kural: karşının sözü benden sayılmaz. Kimin yazdığı kesin değilse mesaj atılır.
"""
import email
import email.policy
import hashlib
import itertools
import json
import mailbox
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from .metin import GORUNMEZ, Hata, sade, temizle, yalniz_bilgi

CEVAP_SURESI = timedelta(hours=24)  # Daha geç yazılan, eski mesaja cevap sayılmaz.
AYNI_CEVAP = timedelta(hours=1)  # Arka arkaya yazılanlar bu arayla tek cevaptır; sonrası yeni konu.
GELEN_SINIR = 1000


@dataclass
class Yazisma:
    ad: str
    kanal: str  # "mesaj" | "mail"
    adres: str = ""
    grup: bool = False
    # (zaman, metin, gelen | None, sıra başı mı, "ben" sayılan ad, mail kimliği | None)
    mesajlar: list = field(default_factory=list)
    tarih_kesin: bool = True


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


# Mesajın içindeki "[14:05, 25.03.2026] Ali: ..." ya da "25.03.2026 14:05 - Ali: ..." yapıştırılmış konuşmadır.
_YAPISTIRMA = re.compile(
    r"^[^\w\n]*(?:\[[^\]\n]*\d[:.]\d\d[^\]\n]*\]|\d{1,4}[./-]\d{1,2}[./-]\d{1,4}\.?,?\s+\D{0,4}\d{1,2}[:.]\d\d.*? [-–] ).*:", re.M)


def _alinir(metin):
    return bool(metin) and not _YAPISTIRMA.search(metin) and not yalniz_bilgi(metin)


def _satirlar(metin):
    return metin.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _eslestir(akis):
    """(ben | None, zaman, metin) akışını Yazisma.mesajlar kayıtlarına çevirir."""
    sonuc, gelen, son_gelen, benim_siram, son_benim = [], [], None, False, None
    for ben, zaman, metin in akis:
        if ben is None:
            if benim_siram:
                gelen = []
            gelen.append(metin)
            son_gelen, benim_siram = zaman, False
            continue
        bas = not benim_siram or zaman - son_benim > AYNI_CEVAP
        eslesir = not benim_siram and gelen and zaman - son_gelen <= CEVAP_SURESI
        sonuc.append((zaman, metin, "\n".join(gelen)[-GELEN_SINIR:] if eslesir else None, bas, ben, None))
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
    r"<?(?:.{1,80} )?(?:omitted|dahil edilmedi|atlandi)>?\.?|<[^<>]+>"
    r"|.+\.\w{2,5} \((?:file attached|dosya ekli|ekli dosya)\)")
_ATLA = re.compile(
    r"(?:bu mesaj silindi|bu mesaji sildiniz|this message was deleted|you deleted this message"
    r"|this message was deleted by .*|bu mesaj .* tarafindan silindi)\.?|null"
    r"|(?:missed (?:voice|video) call|cevapsiz (?:sesli|goruntulu) arama).*"
    r"|(?:voice|video) call, .*|(?:sesli|goruntulu) arama, .*"
    r"|(?:live location shared|canli konum paylasildi).*|(?:location|konum|poll|anket|oylama|event|etkinlik)\s?:.*"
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


def _iki_noktali_ad(satirlar, ben, grup):
    """"Kargo: Şube: metin" satırında adın nerede bittiği belli değildir. satirlar: [ad, metin, ...]; yerinde düzeltir."""
    parcalar = defaultdict(Counter)
    for s in satirlar:
        m = re.match(r"([^:\n]{1,40}): ", s[1])
        parcalar[s[0]][m[1] if m else None] += 1
    baskasi_sayisi = sum(sade(ad) not in ben for ad in parcalar)
    for s in satirlar:
        for ek, n in parcalar[s[0]].items():
            if ek is None or not s[1].startswith(ek + ": "):
                continue
            if sade(s[0]) in ben:  # Karşıdakinin adı benimkiyle başlıyor olabilir. İkili sohbette karşıdaki belliyse söz benimdir.
                baskasi = not baskasi_sayisi or (n > 1 and (grup or baskasi_sayisi > 1))
            else:
                baskasi = n > 1 and len(parcalar[s[0]]) == 1
            if baskasi:
                s[1] = s[1][len(ek) + 2:]
                s[0] = None if sade(s[0]) in ben and baskasi_sayisi else f"{s[0]}: {ek}"
                break


def whatsapp_oku(metin, ben, dosya_adi="", kisi=None):
    satirlar = _satirlar(metin)
    ilk = next((b for s in satirlar for b in _BICIMLER if b.match(GORUNMEZ.sub("", s))), None)
    if ilk is None:
        raise Hata("Bu dosya WhatsApp dışa aktarımına benzemiyor. Sohbeti 'Medya olmadan' dışa aktarıp .txt dosyasını ver.")

    ham = []  # [tarih üçlüsü, öğleden önce/sonra, saat, dakika, içerik]
    for no, s in enumerate(satirlar, 1):
        # Satır başındaki görünmez işaret atılır; içerikteki kalır, çünkü sistem satırını o gösterir.
        m = ilk.fullmatch(re.sub(rf"^{GORUNMEZ.pattern}+", "", s))
        if m:
            g1, g2, g3, once, saat, dk, sonra, icerik = m.groups()
            if int(saat) > 23 or int(dk) > 59:
                raise Hata(f"{no}. satırdaki saat geçersiz. Satırı düzelt ya da sil, sonra yeniden yükle.")
            ham.append([(g1, g2, g3), sade(once or sonra or ""), int(saat), int(dk), icerik])
        elif ham:
            ham[-1][4] += "\n" + s

    siralar = _tarih_sirasi([h[0] for h in ham])
    ingiliz = any(h[1][:1] in ("a", "p") for h in ham)
    sira = "agy" if ingiliz and "agy" in siralar else siralar[0]
    noktali = bool(re.match(r"\W*\d+\.", next(s for s in satirlar if ilk.match(GORUNMEZ.sub("", s)))))
    kesin = noktali or len({tuple(_gun(h[0], s) for h in ham) for s in siralar}) == 1
    uyari = [] if kesin else [f"Tarihlerin sırası dosyadan kesin çıkmıyor; {'ay-gün' if sira == 'agy' else 'gün-ay'} sayıldı."]

    mesajlar, grup, grup_adi, satirlar = [], False, None, []
    for uclu, dilim, saat, dk, icerik in ham:
        if dilim:
            saat = saat % 12 + (12 if dilim[0] == "p" or dilim == "os" else 0)
        m = re.match(r"([^:\n]{1,80}): ?(.*)", icerik, re.S)
        gonderen = temizle(m[1]) if m else ""
        # 'X changed the subject to "Tez: son"' satırındaki iki nokta gönderen adı değildir.
        if not m or gonderen.count('"') % 2 or "“" in gonderen:
            grup = grup or bool(_GRUP.search(sade(temizle(icerik))))
            continue
        satirlar.append([gonderen, m[2], _gun(uclu, sira).replace(hour=saat, minute=dk)])
    _iki_noktali_ad(satirlar, ben, grup)

    for gonderen, govde, zaman in satirlar:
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

    # "~ Ad" rehberde olmayan birinin kendine verdiği addır; benimkiyle aynı olsa da ben değilim (sade("~ ad") != "ad").
    def benim(g):
        return g is not None and sade(g) in ben and not g.startswith("~")

    gonderenler = {g for g, _, _ in mesajlar}
    digerleri = {g for g in gonderenler if g is not None and not benim(g)}
    if not any(map(benim, gonderenler)):
        raise Hata("Bu sohbette senin mesajını bulamadım. Dosyayı aç, kendi mesajlarının başında yazan adı "
                   "--ben \"Ad Soyad\" ile ver.")
    dosyadan = _DOSYA_ADI.fullmatch(sade(temizle(dosya_adi)))
    if dosyadan:
        bas, son = dosyadan.span(dosyadan.lastgroup)
        dosyadan = temizle(dosya_adi)[bas:son]
    if grup or len(digerleri) > 1:
        # Grupta kime cevap verildiği belli değil: eş üretilmez.
        y = Yazisma(kisi or grup_adi or dosyadan or f"Grup {dosya_adi}", "mesaj", grup=True, tarih_kesin=kesin)
        y.mesajlar = [(z, t, None, True, sade(g), None) for g, z, t in mesajlar if benim(g) and _alinir(t)]
        return [y], uyari
    ad = kisi or next(iter(digerleri), "").removeprefix("~").strip() or dosyadan
    if not ad:
        raise Hata("Karşındakinin adı dosyada yok. --kisi \"Ad\" ile ver.")
    akis = [(sade(g) if benim(g) else None, z, t or "[medya]") for g, z, t in mesajlar
            if g is not None and (_alinir(t) or not benim(g))]
    return [Yazisma(ad, "mesaj", mesajlar=_eslestir(akis), tarih_kesin=kesin)], uyari


# --- jsonl ---

def jsonl_oku(metin):
    kisiler = defaultdict(list)
    for no, satir in enumerate(_satirlar(metin), 1):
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
        if _alinir(yazi) or (yazi and not k["benden"]):
            kisiler[ad].append(("" if k["benden"] else None, zaman, yazi))
    return [Yazisma(ad, "mesaj", mesajlar=_eslestir(sorted(akis, key=lambda x: x[1])))
            for ad, akis in kisiler.items()], []


# --- Mail ---

class _Html(HTMLParser):
    """HTML gövdeyi düz metne çevirir; ilk blockquote'tan sonraki her satır "> " ile başlar."""
    def __init__(self):
        super().__init__()
        self.cikti, self.alinti, self.gizli = [], False, 0

    def _yeni_satir(self):
        self.cikti.append("\n> " if self.alinti else "\n")

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.gizli += 1
        self.alinti = self.alinti or tag == "blockquote"
        if tag in ("br", "p", "div", "tr", "li", "hr", "blockquote"):
            self._yeni_satir()

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.gizli = max(0, self.gizli - 1)
        if tag in ("p", "div"):
            self._yeni_satir()

    def handle_data(self, data):
        if not self.gizli:
            self.cikti.append(re.sub(r"\s+", " ", data))


# Kesin alıntı işaretleri. sade() metinde aranır; işaretten sonrası bütünüyle karşınındır.
_YAZDI = re.compile(r".*\b(?:yazdi|yazmis|wrote|schrieb|ecrit|escribio)\b[^:,]{0,60}:.*")
_YAZDI_BASI = re.compile(r"(?:on|am|le|el)\s|.*(?:\b\d{4}\b|<\S+@\S+>|\d{1,2}[./]\d{1,2}[./]\d{2})")
_ILETI = re.compile(r"-{2,}.*\b(?:message|nachricht|ileti|mesaj|e-?posta|mail)\b.*-{2,}|begin forwarded message:"
                    r"|(?:iletilen|yonlendirilen) (?:ileti|mesaj|e-?posta) baslangici:")
_KIMDEN = re.compile(r"\*?(?:kimden|gonderen|from|von|absender|de|expediteur)\*?\s?:.*")
_BASLIK = re.compile(_KIMDEN.pattern + r"|\*?(?:kime|bilgi|konu|gonderil\w*(?: \w+)?|gonderme \w+|tarih|to|cc|subject|sent|date"
                     r"|an|betreff|gesendet|datum|objet|envoy.|para|asunto|enviado)\*?\s?:.*")
_IMZA = re.compile(r"--|(?:iphone|ipad|android|samsung|galaxy|huawei|xiaomi|outlook|yahoo|telefonum)\S*(?: \S+){0,3} gonderildi\.?|sent from my .*|android icin outlook.*|get outlook for .*"
                   r"|bu e-?posta .*(?:gizli|yasal).*|this e-?mail .*confidential.*")
_KAPANIS = re.compile(r"(?:saygilarimla|saygilar(?:imizla)?|sevgiler(?:imle)?|selamlar|iyi (?:calismalar|gunler|haftalar|aksamlar)"
                      r"(?: dilerim)?|kolay gelsin|(?:best |kind |warm )?regards|sincerely|best)[\s,.!]*")
_KALIR = re.compile(_KAPANIS.pattern + r"|(?:cok )?(?:tesekkur\w*|sagolun|thanks|thank you)(?: eder\w*)?[\s,.!]*")
_OTOMATIK_KONU = re.compile(r"(?:otomatik (?:yanit|cevap)|automatic reply|auto(?:matic)?[- ]?(?:reply|response)|out of office"
                            r"|ofis disi|kabul edildi|reddedildi|accepted|declined|tentative|invitation|davet):?.*")
_YANIT_KONU = re.compile(r"(?:re|ynt|aw|sv|antw|(?P<iletme>fwd?|ilt|wg))\s?(?:\[\d+\])?\s?:.*")


def _alinti_basi(satirlar):
    """Kesin alıntı işaretinin ilk satırı; işaret yoksa None."""
    dolu = [(i, sade(x)) for i, x in enumerate(satirlar) if x]
    for k, (i, s) in enumerate(dolu):
        if s[0] == ">":
            k -= bool(k and re.fullmatch(r".*[\d@].*:", dolu[k - 1][1]))  # Dili tanınmayan "... Ad <adres>:" satırı
        elif not _YAZDI.fullmatch(s):
            blok = list(itertools.takewhile(_BASLIK.fullmatch, (x for _, x in dolu[k:])))
            if _ILETI.fullmatch(s) or (len(blok) > 1 and any(map(_KIMDEN.fullmatch, blok))):
                return i
            continue
        bas = dolu[k][0]
        for j in range(bas - 1, max(-1, bas - 4), -1):  # "On ... / Ad / <adres> wrote:" birkaç satıra bölünebilir.
            if s[0] == ">" and bas == i or not satirlar[j]:
                break
            if _YAZDI_BASI.match(sade(satirlar[j])):
                bas = j
        return bas
    return None


def _imzasiz(satirlar):
    bitis = next((i for i, s in enumerate(satirlar) if _IMZA.fullmatch(sade(s))), len(satirlar))
    yeni = re.sub(r"\n{3,}", "\n\n", "\n".join(satirlar[:bitis])).strip().split("\n")
    # "Saygılarımla" satırından sonrası ad ve iletişim bilgisidir. Baştaki "İyi günler," selamdır.
    for i, s in enumerate(yeni):
        govde_basladi = any(len(k.split()) > 3 for k in yeni[:i])
        cumle_var = any(len(k.split()) > 4 and k[-1] in ".?!" for k in yeni[i + 1:])
        if govde_basladi and not cumle_var and len(yeni) - i <= 8 and _KAPANIS.fullmatch(sade(s)):
            yeni = yeni[:i + 1]
            break
    return "\n".join(yeni)


def ayikla(govde):
    """Mail gövdesinden (kullanıcının yazdığı, kesin alıntı işareti var mı). İmza ve işaretten sonrası atılır."""
    satirlar = [temizle(s) for s in _satirlar(govde)]
    bas = _alinti_basi(satirlar)
    yeni = satirlar if bas is None else "\n".join(satirlar[:bas]).rstrip("\n_-=*").split("\n")
    return _imzasiz(yeni), bas is not None


def _metin_parcalari(m):
    """Gövde parçaları. Ekler ve ekli mailler (message/rfc822) dışarıda kalır."""
    if m.is_multipart() and m.get_content_maintype() == "multipart":
        for p in m.iter_parts():
            yield from _metin_parcalari(p)
    elif m.get_content_type() in ("text/plain", "text/html") and not m.is_attachment() and not m.get_filename():
        yield m


def _govde(m):
    for parca in _metin_parcalari(m):
        try:
            metin = parca.get_content()
        except LookupError:  # tanınmayan karakter kümesi
            metin = parca.get_payload(decode=True).decode("utf-8", "replace")
        if parca.get_content_subtype() == "html":
            h = _Html()
            h.feed(metin)
            metin = "".join(h.cikti)
        if metin.strip():
            return metin
    return ""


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


def _kendi_sozu(m):
    """Maili yazanın kendi sözü. Yanıtta ya da iletmede kesin alıntı işareti yoksa kimin sözü olduğu bilinmez: None."""
    yeni, isaret = ayikla(_govde(m))
    yanit = _baslik(m, "In-Reply-To") or _baslik(m, "References") or _YANIT_KONU.fullmatch(sade(_baslik(m, "Subject")).strip())
    return yeni if isaret or not yanit else None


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

    benim, gelenler, gorulen, atlanan = [], {}, set(), 0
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
            benim.append((m, kimlik or hashlib.sha256(h).hexdigest(), next(a for a in gonderen if a in ben)))
    if not benim:
        raise Hata("Senin gönderdiğin mail bulamadım. Kendi adresini --ben ad@ornek.com ile ver.")

    kayitlar = []
    for m, kimlik, ben_ad in benim:
        alicilar = getaddresses([_baslik(m, "To")])
        try:
            zaman = parsedate_to_datetime(_baslik(m, "Date"))
        except (TypeError, ValueError):
            continue
        if zaman.tzinfo:
            zaman = zaman.astimezone(timezone.utc).replace(tzinfo=None)
        yeni = _kendi_sozu(m)
        if yeni is None:
            atlanan += 1
            continue
        asil = gelenler.get(_baslik(m, "In-Reply-To").strip())
        konu = _YANIT_KONU.fullmatch(sade(_baslik(m, "Subject")).strip())
        gelen = _kendi_sozu(asil) if asil and not (konu and konu["iletme"]) else None
        kayitlar.append((alicilar, zaman, yeni, gelen[:GELEN_SINIR] if gelen else None, ben_ad, kimlik))

    # "--" ile ayrılmamış otomatik imza: maillerin çoğunda aynı olan son satırlar.
    sayim = Counter(s for _, _, t, *_ in kayitlar for s in set(t.split("\n")[1:]) if s)
    esik = max(3, 0.3 * len(kayitlar))
    kisiler = {}
    for alicilar, zaman, metin, gelen, ben_ad, kimlik in sorted(kayitlar, key=lambda k: k[1]):
        satirlar = metin.split("\n")
        while len(satirlar) > 1 and (not satirlar[-1] or (
                sayim[satirlar[-1]] >= esik and not _KALIR.fullmatch(sade(satirlar[-1])))):
            satirlar.pop()
        metin = "\n".join(satirlar).strip()
        if not _alinir(metin) or not alicilar:
            continue
        if len(alicilar) > 1:  # Kime yazıldığı belirsiz: yalnız genel üsluba girer.
            ad, adres, grup, gelen = "(çok alıcılı mail)", "", True, None
        else:
            (ad, adres), grup = alicilar[0], False
            ad, adres = kisi or temizle(ad) or adres, sade(adres)
        y = kisiler.setdefault(adres or ad, Yazisma(ad, "mail", adres, grup))
        if y.ad == adres and ad != adres:
            y.ad = ad
        y.mesajlar.append((zaman, metin, gelen, True, ben_ad, kimlik))
    uyari = [f"{atlanan} yanıt ya da iletme maili atlandı: içinde alıntının başladığı yer işaretli değil, karşının sözü seninkine karışırdı."] if atlanan else []
    return list(kisiler.values()), uyari
