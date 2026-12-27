"""Türkçe metin işleri: sadeleştirme, maskeleme, hitap ve emoji sayımı."""
import re
import unicodedata

GORUNMEZ = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_HARF = str.maketrans("İIıÇçĞğÖöŞşÜüÂâÎîÛû’‘", "iiiccggoossuuaaiiuu''")


class Hata(Exception):
    """Kullanıcıya gösterilecek hata. İçine kişisel veri yazılmaz."""


def temizle(s):
    s = s.encode("utf-8", "ignore").decode()  # yarım kalmış emoji
    # "i" + ayrı nokta (U+0307) da tek "i" sayılsın.
    return GORUNMEZ.sub("", unicodedata.normalize("NFC", s).replace("i\u0307", "i")).strip()


def sade(s):
    """Küçük harf, şapkasız ve noktasız biçim. Uzunluğu değiştirmez; konumlar aslıyla aynıdır."""
    return s.translate(_HARF).lower()


# --- Maskeleme. Kalıplar sade() metinde aranır, değişiklik asıl metinde yapılır. ---

_BIRIM = (r"(?:metre|m2?|cm|mm|km|kg|gr|lt|litre|saat|gun|hafta|ay|yil|puan|kat|kisi|adet|tane|derece|inc"
          r"|parca|koli|paket|sayfa|kelime|satir|ogrenci|insan|kere|kez|defa|adim|takipci|kosu)\b")
_SAYI = r"\d+(?:[.,]\d+)*"
_ARALIK = rf"{_SAYI}(?:\s?[-–]\s?{_SAYI})?"
_PARA = (r"(?:(?:tl(?:ye|den|lik|ydi|dir)?|try|lira\w*|kurus\w*|dolar\w*|euro\w*|avro\w*|sterlin\w*|usd|eur)\b"
         r"|[₺$€£])")
_YAZIYLA = ("bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|otuz|kirk|elli|altmis|yetmis|seksen|doksan"
            "|yuz|bin|milyon|bucuk|yarim")
_AY = ("ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik"
       "|january|february|march|april|may|june|july|august|september|october|november|december")
_KISA_AY = "oca|sub|mar|nis|haz|tem|agu|eyl|eki|kas|jan|feb|apr|jun|jul|aug|sep|oct|nov|dec"
_YOL = (r"(?:mah(?:allesi|\.)?|cad(?:desi|\.)?|cd\.|sok(?:ak|agi|\.)?|sk\.|bulvari|blv\.?"
        r"|apt\.?|apartmani|sitesi)(?!\w)")
_NO = r"(?:no|kat|daire|d|k|blok)\s?[.:]?\s?\d+[a-z]?\b(?:/\d+)?"
_KAPI = rf"\s\d+[a-z]?(?:/\d+[a-z]?)?\b(?!'|[.,]\d|\s?{_BIRIM})"
_ADRES = re.compile(
    rf"(?P<on>(?:\b[\w.]+\s){{1,3}})(?P<yol>{_YOL}(?:[\s,.-]*(?:(?:[\w.]+\s){{0,2}}{_YOL}|\b{_NO}))*(?P<kapi>{_KAPI})?)"
    rf"(?:[\s,]+[a-z]+\s?/\s?[a-z]+)?"
    rf"|\b{_NO}(?:[\s,/-]*\b{_NO})+")


def _adres_araligi(m, asil):
    """Gerçek adres mi? Öyleyse (baş, son); "ara sokak", "fişi sok" gibi sözler None."""
    if m["yol"] is None:
        # "masa no 5 kat 2" adres değildir; "No:5 Kat:2" ya da üçlü zincir adrestir.
        return m.span() if ":" in m[0] or len(re.findall(rf"\b{_NO}", m[0])) > 2 else None
    kelimeler = [(k.start() + m.start("on"), k[0]) for k in re.finditer(r"\S+", asil[m.start("on"):m.end("on")])]
    bas, son_kelime = kelimeler[-1]
    ozel = son_kelime[0].isupper() or son_kelime[0].isdigit()
    kesin = (re.search(rf"\b{_NO}", m["yol"]) or len(re.findall(rf"\b{_YOL}", m["yol"])) > 1
             or (ozel and re.match(r"mahallesi|caddesi|sokagi|bulvari", m["yol"]))
             or (m["kapi"] and (ozel or "/" in m["kapi"])))
    if not kesin:
        return None
    for konum, kelime in reversed(kelimeler[:-1]):
        if not (kelime[0].isupper() or kelime[0].isdigit()):
            break
        bas = konum
    return bas, m.end()


_KURALLAR = [(ad, re.compile(kalip)) for ad, kalip in [
    ("mail", r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("bağlantı", r"(?:https?://|\bwww\.)\S*[^\s.,;:!?)]"
                 r"|(?<![\w.-])(?:[\w-]+\.)+(?:com|net|org|edu|gov|info|shop|app|dev)(?:\.tr)?\b(?:/\S*[^\s.,;:!?)])?"
                 r"|(?<![\w.-])(?:[\w-]+\.)+(?:me|be|gl|ly|io|co|gg|tr)/\S*[^\s.,;:!?)]"),
    # Yalnız "d" grubu gizlenir. Rakamsız parola ancak ":" ya da "=" ile yazılmışsa tanınır.
    ("şifre", r"\b(?:sifre|parola|pin|otp|kod)(?:si|su|u|m|n|niz|unuz|umuz)?\b(?:\s?[:=]\s?(?P<d>[^\s,;]{4,})|\s(?P<d2>(?=\S*\d)[\w-]{4,}))"
              r"|(?P<d3>\b\d{4,8})(?=\s(?:kod|sifre))"),
    ("kullanıcı", r"(?<![\w.])@\w[\w.]*\w"),
    ("iban", r"(?<!\d)\d{2}(?:\s?\d{4}){5}\s?\d{2}(?!\d)|\btr\s?\d{2}(?:[\s-]?\d){22}\b|\b[a-z]{2}\d{2}(?:\s?\d{4}){3,7}(?:\s?\d{1,3})?\b"),
    ("adres", _ADRES.pattern),
    ("telefon", r"(?<!\d)0(?:[\s().-]{0,2}\d){10}(?!\d)|(?<![\d.,])5\d{2}(?:[\s().-]{0,2}\d){7}(?!\d)|"
                r"(?<![\w.,])(?:\+\d{1,3}[\s.-]?|(?:00)?90[\s.-]?)?\(?0?\s?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}(?!\d)"
                r"|\b444[\s-]?\d[\s-]?\d{3}\b|\+\d(?:[\s().-]?\d){7,14}"),
    ("tutar", rf"[₺$€£]\s?{_ARALIK}(?:\s?(?:bin|milyon|k)\b)?"
              rf"|\b{_ARALIK}\s?(?:bin|milyon|milyar|k)?\s?{_PARA}"
              rf"|\b{_ARALIK}\s?(?:bin|k)(?:e|den|lik)?\b(?!\s?{_BIRIM})"
              rf"|\b{_ARALIK}\s?(?:milyon|milyar)\b(?!\s?{_BIRIM})"
              rf"|\b(?:(?:{_YAZIYLA})\s?)+(?:tl\b|lira\w*|dolar\w*|euro\w*)"
              rf"|\b(?:(?:{_YAZIYLA})\s)+(?:bin|milyon|milyar)(?:e|den|lik)?\b(?!\s?{_BIRIM})"),
    ("saat", r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::\d{2})?(?:\s?[ap]m\b)?(?!\d)"
             r"|(?<=\bsaat )\d{1,2}(?:\.\d{2})?\b(?:\s?bucuk\w*)?(?!\s(?:tane|adet|kisi))"
             rf"|(?<=\bsaat )(?:(?:{_YAZIYLA})\s?)?(?:{_YAZIYLA})(?:te|ta|de|da|e|a|ye|ya|i|u)\b"
             r"|(?<=\bsaat )(?:iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on(?:\s(?:bir|iki))?)\b(?:\sbucuk\w*)?(?!\s(?:tane|adet|kisi))"
             r"|\b\d{1,2}\s?(?:[ap]m|bucuk(?:ta|da|a|tan))\b"
             r"|\b\d{1,2}(?:[.]\d{2})?'?(?:te|ta|de|da)\b(?!\s(?:\d|bir|iki|uc))"
             r"|\b\d{1,2}'(?:e|a|ye|ya)(?=\s(?:kadar|dogru)\b)|\b\d{1,2}(?=\s(?:gibi|sularinda)\b)"),
    ("tarih", rf"\b\d{{1,2}}[./-]\d{{1,2}}[./-](?:\d{{4}}|\d{{2}})\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b"
              rf"|\b\d{{1,2}}(?:\s?(?:-|–|ve)\s?\d{{1,2}})?\s(?:{_AY})(?:ta|te|da|de|a|e|in|tan|ten|dan|den)?\b(?:\s\d{{4}}\b)?"
              rf"|\b\d{{1,2}}\s(?:{_KISA_AY})\b\.?(?:\s\d{{4}}\b)?|\b\d{{1,2}}\s(?:ara|may)\.?\s\d{{4}}\b"
              rf"|\b(?:{_AY})\s\d{{1,2}}(?:st|nd|rd|th)?\b(?!\s?{_BIRIM})"
              r"|\b(?:pazartesi|sali|carsamba|persembe|cumartesi|cuma)(?:ye|ya|den|dan|si|leri|lari)?\b(?:\sgunu)?"
              r"(?!\s(?:abi|abla|usta|bey|hanim|hoca|amca|dayi|teyze))"
              r"|\bpazar(?=\s(?:gunu|sabahi|aksami)\b)"
              r"|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b"
              rf"|\b(?:0?[1-9]|[12]\d|3[01])[./](?:0[1-9]|1[0-2])\b(?![.,:/]\d)(?!\s?{_BIRIM})"),
    ("saat", rf"\b(?:[01]?\d|2[0-3])\.[0-5]\d\b(?![.,]\d)(?!\s?{_BIRIM})"),
    ("plaka", r"(?<![\d.,'])(?:0[1-9]|[1-7]\d|8[01])\s?(?!(?:ve|ila|ile|en|x|e|a|da|de|den|dan|te|ta|cm|mm|km|m|kg|gr|g|lt|l|k|bin"
              r"|gun|ay|yil|kat|alt|bir|iki|uc|on|tam|tl)\b|(?:cm|mm|kg|tl|x|k|m)\d)[a-z]{1,3}\s?\d{2,5}\b"),
    ("numara", r"\b(?:\d[ -]?){12,18}\d\b|\b[a-z]{0,4}-?\d{5,}[a-z]?\b"),
]]


def maskele(s):
    """Bilgiyi yer tutucuya çevirir: [tarih], [saat], [tutar], [telefon], [iban], [adres]..."""
    for ad, kalip in _KURALLAR:
        parca, son = [], 0
        for m in kalip.finditer(sade(s)):
            grup = m.lastgroup if m.lastgroup and m.lastgroup[0] == "d" else 0
            aralik = _adres_araligi(m, s) if ad == "adres" else m.span(grup)
            if ad == "plaka" and re.fullmatch(r"\d+ ?[a-zçğıöşü]+ \d\d", s[slice(*aralik)]):
                aralik = None  # "20 li 30" plaka değildir; küçük harfli plaka bitişik ya da üç rakamlı sayılır.
            if aralik:
                parca += [s[son:aralik[0]], f"[{ad}]"]
                son = aralik[1]
        s = "".join(parca) + s[son:]
    return s


_YALNIZ_BILGI = re.compile(r"(?:\[[^\W\d]+\]|[^\w\[\]])*")


def yalniz_bilgi(s):
    """Maskelenince geriye söz kalmayan mesaj ("https://...", telefon numarası). Yalnız emoji üsluptur."""
    m = maskele(s)
    return "[" in m and bool(_YALNIZ_BILGI.fullmatch(m)) and not EMOJI.search(m)


_EK = (r"(?:n?[iu]n|y?[iu]|y?[ea]|[dt][ea]n?|n[dt][ea]n?|y?l[ea]|l[ea]r\w*)?")


def adlari_maskele(s, adlar, yalniz_buyuk=False):
    """Bilinen kişi adlarını ("Bora", "boraya", "Bora'nın") gizler; yalniz_buyuk ise "umutla" kalır. adlar: sade biçimde küme."""
    if not adlar:
        return s
    parca, son = [], 0
    for m in re.finditer(rf"\b(?:{'|'.join(map(re.escape, sorted(adlar)))}){_EK}\b", sade(s)):
        if yalniz_buyuk and not s[m.start()].isupper():
            continue
        parca += [s[son:m.start()], "[kişi]"]
        son = m.end()
    return "".join(parca) + s[son:]


def ad_parcalari(ad):
    """Addaki ayırt edici sözler; "usta", "hoca" gibi unvanlar ad sayılmaz."""
    return {k for k in re.findall(r"\w+", sade(ad)) if len(k) > 2 and k not in UNVAN}


# --- Alışkanlık ---

EMOJI = re.compile("[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF\u2600-\u27BF\u2B50\u2B55\u2763\u2764]")

SELAM = set("merhaba merhabalar selam selamlar slm gunaydin hello hi dear".split())
_ONAY = set("tamam tamamdir tmm evet hayir yok olur peki sagol sagolun saol eyvallah tesekkurler tesekkur ederim "
            "gunler aksamlar geceler calismalar gelsin".split()) | SELAM
# Nerede geçerse geçsin hitap olanlar.
_KESIN = set("kanka kankam kankacim kanki kanks knk moruk lan ulan bro kardo panpa birader".split())
# Başta ya da sonda geçince hitap sayılanlar.
_GUCLU = set("abi abicim abicigim agabey abla ablacim ablacigim hocam reis dostum sayin aga "
             "anne annecim annecigim baba babacim babacigim askim tatlim bebegim cnm ustam ustat ustad mudurum patronum "
             "sefim kardesim beyefendi hanimefendi canimcim teyzecim halacim dayicim amcacim".split())
# "canım sıkıldı", "annem geldi", "Selin Hanım aradı": hitap olması için virgül ya da selam/onay komşusu gerekir.
_ZAYIF = set("annem babam abim ablam canim hayatim guzelim oglum kizim usta hoca patron sef mudur bey hanim dayi amca "
             "teyze yenge dede anneanne babaanne efendim kardes".split())
UNVAN = _KESIN | _GUCLU | _ZAYIF


def hitaplar(metin):
    """Mesajdaki hitap sözleri (kullanıcının yazdığı biçimde, küçük harf). Selam, teşekkür ve özel ad dönmez."""
    bulunan = set()
    for satir in metin.split("\n"):
        asil = [re.sub(r"(\w)\1{2,}$", r"\1", k) for k in re.findall(r"\w+|[^\w\s]", satir)]  # "kankaaa"
        s = [sade(k) for k in asil]
        kelime_yeri = [i for i, k in enumerate(s) if k[0].isalnum()]
        for i in kelime_yeri:
            k = s[i]
            once, sonra = (s[i - 1] if i else ""), (s[i + 1] if i + 1 < len(s) else "")
            if sonra == "'":  # "Hocam'a", "Bey'in": ek almış, hitap değil
                continue
            uc = i in (kelime_yeri[0], kelime_yeri[-1])
            komsu = (once == "," or sonra == "," or once in _ONAY or once == "sayin" or sonra in SELAM or len(kelime_yeri) == 1
                     or (s[0] in SELAM and i == kelime_yeri[-1]))
            if k in _KESIN or (k in _GUCLU and (uc or komsu)) or (k in _ZAYIF and komsu):
                bulunan.add(asil[i].replace("İ", "i").replace("I", "ı").lower())
    return bulunan


def kokler(metin):
    """Benzerlik için kaba kök: sadeleşmiş kelimenin ilk 5 harfi. Ekler çoğunlukla ondan sonra gelir."""
    return {k[:5] for k in re.findall(r"[a-z]{3,}", sade(metin))}
