"""Türkçe metin işleri: sadeleştirme, maskeleme, hitap ve emoji sayımı."""
import re
import unicodedata

GORUNMEZ = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_HARF = str.maketrans("İIıÇçĞğÖöŞşÜüÂâÎîÛû’‘", "iiiccggoossuuaaiiuu''")


class Hata(Exception):
    """Kullanıcıya gösterilecek hata. İçine kişisel veri yazılmaz."""


def temizle(s):
    # "i" + ayrı nokta (U+0307) da tek "i" sayılsın.
    return GORUNMEZ.sub("", unicodedata.normalize("NFC", s).replace("i\u0307", "i")).strip()


def sade(s):
    """Küçük harf, şapkasız ve noktasız biçim. Uzunluğu değiştirmez; konumlar aslıyla aynıdır."""
    return s.translate(_HARF).lower()


# --- Maskeleme. Kalıplar sade() metinde aranır, değişiklik asıl metinde yapılır. ---

_BIRIM = r"(?:metre|m2?|cm|mm|km|kg|gr|lt|litre|saat|gun|hafta|ay|yil|puan|kat|kisi|adet|tane|derece|inc)\b"
_SAYI = r"\d+(?:[.,]\d+)*"
_ARALIK = rf"{_SAYI}(?:\s?[-–]\s?{_SAYI})?"
_PARA = (r"(?:(?:tl(?:ye|den|lik|ydi|dir)?|try|lira\w*|kurus\w*|dolar\w*|euro\w*|avro\w*|sterlin\w*|usd|eur)\b"
         r"|[₺$€£])")
_YAZIYLA = ("bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|otuz|kirk|elli|altmis|yetmis|seksen|doksan"
            "|yuz|bin|milyon|bucuk|yarim")
_AY = ("ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik"
       "|january|february|march|april|may|june|july|august|september|october|november|december")
_YOL = (r"(?:mah(?:allesi|\.)?|cad(?:desi|\.)?|cd\.|sok(?:ak|agi|\.)?|sk\.|bulvari|blv\.?"
        r"|apt\.?|apartmani|sitesi)(?!\w)")
_NO = r"(?:no|kat|daire|d|k|blok)\s?[.:]?\s?\d+[a-z]?\b(?:/\d+)?"
_ADRES = re.compile(
    rf"(?P<on>(?:\b[\w.]+\s){{1,3}})(?P<yol>{_YOL}(?:[\s,.-]*(?:(?:[\w.]+\s){{0,2}}{_YOL}|\b{_NO}))*)"
    rf"(?:[\s,]+[a-z]+\s?/\s?[a-z]+)?"
    rf"|\b{_NO}(?:[\s,/-]*\b{_NO})+")


def _adres_araligi(m, asil):
    """Gerçek adres mi? Öyleyse (baş, son); "ara sokak", "fişi sok" gibi sözler None."""
    if m["yol"] is None:
        return m.span()
    kelimeler = [(k.start() + m.start("on"), k[0]) for k in re.finditer(r"\S+", asil[m.start("on"):m.end("on")])]
    bas, son_kelime = kelimeler[-1]
    ozel = son_kelime[0].isupper() or son_kelime[0].isdigit()
    kesin = (re.search(rf"\b{_NO}", m["yol"]) or len(re.findall(rf"\b{_YOL}", m["yol"])) > 1
             or (ozel and re.match(r"mahallesi|caddesi|sokagi|bulvari", m["yol"])))
    if not kesin:
        return None
    for konum, kelime in reversed(kelimeler[:-1]):
        if not (kelime[0].isupper() or kelime[0].isdigit()):
            break
        bas = konum
    return bas, m.end()


_KURALLAR = [(ad, re.compile(kalip)) for ad, kalip in [
    ("mail", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("bağlantı", r"(?:https?://|\bwww\.)\S*[^\s.,;:!?)]"
                 r"|\b(?:[\w-]+\.)+(?:com|net|org|edu|gov|info|shop|app|dev)(?:\.tr)?\b(?:/\S*[^\s.,;:!?)])?"
                 r"|\b(?:[\w-]+\.)+(?:me|be|gl|ly|io|co|gg|tr)/\S*[^\s.,;:!?)]"),
    ("iban", r"\btr\s?\d{2}(?:[\s-]?\d){22}\b|\b[a-z]{2}\d{2}(?:\s?\d{4}){3,7}(?:\s?\d{1,3})?\b"),
    ("adres", _ADRES.pattern),
    ("telefon", r"(?<![\w.,])(?:\+\d{1,3}[\s.-]?|(?:00)?90[\s.-]?)?\(?0?\s?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}(?!\d)"
                r"|\b444[\s-]?\d[\s-]?\d{3}\b|\+\d(?:[\s().-]?\d){7,14}"),
    ("tutar", rf"[₺$€£]\s?{_ARALIK}(?:\s?(?:bin|milyon|k)\b)?"
              rf"|\b{_ARALIK}\s?(?:bin|milyon|milyar|k)?\s?{_PARA}"
              rf"|\b{_ARALIK}\s?(?:bin|k)(?:e|den|lik)?\b(?!\s?(?:kere|kez|defa|adim|takipci|kosu|{_BIRIM}))"
              rf"|\b(?:(?:{_YAZIYLA})\s?)+(?:tl\b|lira\w*|dolar\w*|euro\w*)"),
    ("saat", r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::\d{2})?(?:\s?[ap]m\b)?(?!\d)"
             r"|(?<=\bsaat )\d{1,2}(?:\.\d{2})?\b(?:\s?bucuk\w*)?(?!\s(?:tane|adet|kisi))"
             r"|\b\d{1,2}\s?(?:[ap]m|bucuk(?:ta|da|a|tan))\b"
             r"|\b\d{1,2}(?:[.]\d{2})?'?(?:te|ta|de|da)\b(?!\s(?:\d|bir|iki|uc))"
             r"|\b\d{1,2}'(?:e|a|ye|ya)(?=\s(?:kadar|dogru)\b)|\b\d{1,2}(?=\s(?:gibi|sularinda)\b)"),
    ("tarih", rf"\b\d{{1,2}}[./-]\d{{1,2}}[./-](?:\d{{4}}|\d{{2}})\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b"
              rf"|\b\d{{1,2}}(?:\s?(?:-|–|ve)\s?\d{{1,2}})?\s(?:{_AY})(?:ta|te|da|de|a|e|in|tan|ten|dan|den)?\b(?:\s\d{{4}}\b)?"
              rf"|\b(?:{_AY})\s\d{{1,2}}(?:st|nd|rd|th)?\b(?!\s?{_BIRIM})"
              r"|\b(?:pazartesi|sali|carsamba|persembe|cumartesi|cuma)(?:ye|ya|den|dan|si|leri|lari)?\b(?:\sgunu)?"
              r"|\bpazar(?=\s(?:gunu|sabahi|aksami)\b)"
              r"|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b"
              rf"|\b(?:0?[1-9]|[12]\d|3[01])[./](?:0[1-9]|1[0-2])\b(?![.,:/]\d)(?!\s?{_BIRIM})"),
    ("saat", rf"\b(?:[01]?\d|2[0-3])\.[0-5]\d\b(?![.,]\d)(?!\s?{_BIRIM})"),
    ("numara", r"\b(?:\d[ -]?){12,18}\d\b|\b[a-z]{0,4}-?\d{5,}[a-z]?\b"),
]]


def maskele(s):
    """Bilgiyi yer tutucuya çevirir: [tarih], [saat], [tutar], [telefon], [iban], [adres]..."""
    for ad, kalip in _KURALLAR:
        parca, son = [], 0
        for m in kalip.finditer(sade(s)):
            aralik = _adres_araligi(m, s) if ad == "adres" else m.span()
            if aralik:
                parca += [s[son:aralik[0]], f"[{ad}]"]
                son = aralik[1]
        s = "".join(parca) + s[son:]
    return s


def adlari_maskele(s, adlar):
    """Başka kişiye yazılmış örnekte bilinen kişi adlarını gizler. adlar: sade biçimde küme."""
    parca, son = [], 0
    for m in re.finditer(r"\w+", sade(s)):
        if m[0] in adlar:
            parca += [s[son:m.start()], "[kişi]"]
            son = m.end()
    return "".join(parca) + s[son:]


# --- Alışkanlık ---

EMOJI = re.compile("[\U0001F300-\U0001FAFF\U0001F1E6-\U0001F1FF\u2600-\u27BF\u2B50\u2B55\u2763\u2764]")

SELAM = set("merhaba merhabalar selam selamlar slm gunaydin hello hi dear sayin".split())
_ONAY = set("tamam tamamdir tmm evet hayir yok olur peki sagol sagolun saol eyvallah tesekkurler tesekkur ederim "
            "gunler aksamlar geceler calismalar gelsin".split()) | SELAM
# Başta ya da sonda geçince hitap sayılanlar.
_GUCLU = set("abi abicim abicigim agabey abla ablacim ablacigim hocam kanka kankam kanki knk moruk lan ulan reis dostum "
             "anne annecim annecigim baba babacim babacigim askim tatlim bebegim cnm ustam ustat ustad mudurum patronum "
             "sefim kardesim beyefendi hanimefendi canimcim teyzecim halacim dayicim amcacim".split())
# "canım sıkıldı", "annem geldi", "Selin Hanım aradı": hitap olması için virgül ya da selam/onay komşusu gerekir.
_ZAYIF = set("annem babam abim ablam canim hayatim guzelim oglum kizim usta hoca patron sef mudur bey hanim dayi amca "
             "teyze yenge dede anneanne babaanne efendim kardes".split())
UNVAN = _GUCLU | _ZAYIF


def hitaplar(metin):
    """Mesajdaki hitap ve selam sözleri (kullanıcının yazdığı biçimde, küçük harf). Özel ad dönmez."""
    bulunan = set()
    for satir in metin.split("\n"):
        asil = re.findall(r"\w+|[^\w\s]", satir)
        s = [sade(k) for k in asil]
        kelime_yeri = [i for i, k in enumerate(s) if k[0].isalnum()]
        for i in kelime_yeri:
            k = s[i]
            once, sonra = (s[i - 1] if i else ""), (s[i + 1] if i + 1 < len(s) else "")
            if sonra == "'":  # "Hocam'a", "Bey'in": ek almış, hitap değil
                continue
            uc = i in (kelime_yeri[0], kelime_yeri[-1])
            komsu = (once == "," or sonra == "," or once in _ONAY or sonra in SELAM or len(kelime_yeri) == 1
                     or (s[0] in SELAM and i == kelime_yeri[-1]))
            if (k in SELAM and (uc or komsu or once in UNVAN)) or (k in _GUCLU and (uc or komsu)) or (k in _ZAYIF and komsu):
                bulunan.add(asil[i].replace("İ", "i").replace("I", "ı").lower())
    return bulunan


def kokler(metin):
    """Benzerlik için kaba kök: sadeleşmiş kelimenin ilk 5 harfi. Ekler çoğunlukla ondan sonra gelir."""
    return {k[:5] for k in re.findall(r"[a-z]{3,}", sade(metin))}
