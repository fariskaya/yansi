"""Ajan için üslup paketi: sayısal sınırlar, alışkanlık, benzer örnekler."""
import math
import re
from collections import Counter
from statistics import median

from .depo import kisi_bul
from .metin import EMOJI, Hata, ad_parcalari, adlari_maskele, hitaplar, kokler, maskele, sade

AZ_VERI = 15
ORNEK_SAYISI = 8
_HATIRLATMA = re.compile(
    r"hatirlat|haber (?:var|ver)|ne oldu|ne durumda|gelisme|bakabil|donus|donebil|bekliyor|unut|ses cikmadi"
    r"|reminder|follow.?up|any update|checking in")
_RICA = re.compile(r"\?|\bm[iu](?:sin|siniz|yiz|yim)?\b|lutfen|rica|ne zaman|could you|can you|please")


def _sinirlar(metinler):
    boylar = sorted(len(re.sub(r"https?://\S+", "[bağlantı]", m)) for m in metinler)
    return {"ortanca_uzunluk": round(median(boylar)), "p80_uzunluk": boylar[math.ceil(0.8 * len(boylar)) - 1],
            "mesaj_sayisi": len(boylar)}


def _aliskanlik(metinler):
    sayim, yazim = Counter(), {}
    for m in metinler:
        for h in hitaplar(m):
            sayim[sade(h)] += 1
            yazim.setdefault(sade(h), Counter())[h] += 1
    esik = max(2, 0.01 * len(metinler))
    ilk_harf = [h for h in (next((c for c in m if c.isalpha()), None) for m in metinler) if h]
    return {"hitap": [yazim[h].most_common(1)[0][0] for h, n in sayim.most_common(5) if n >= esik],
            "emoji_orani": round(sum(bool(EMOJI.search(m)) for m in metinler) / len(metinler), 2),
            "buyuk_harf_orani": round(sum(h.isupper() for h in ilk_harf) / len(ilk_harf), 2) if ilk_harf else 0.0}


def _cevaplar(satirlar):
    """Art arda yazılan mesajları tek cevapta toplar: [(kişi, zaman, düzeltme mi, gelen, cevap)], eskiden yeniye."""
    cikti = []
    for r in satirlar:
        if r["bas"] or not cikti or cikti[-1][0] != r["kisi_id"]:
            cikti.append([r["kisi_id"], r["zaman"], r["duzeltme"], r["gelen"], r["metin"]])
        else:
            cikti[-1][4] += "\n" + r["metin"]
    return sorted(cikti, key=lambda c: c[1])


def _ornekler(cevaplar, kid, gelen, amac, adlar, p80):
    """En yararlıdan başlayarak en çok 8 örnek. Dönüş: (örnekler, başkasından var mı, hatırlatma örneği var mı)."""
    puanlar = []
    sorgu = kokler(gelen or "")
    gelen_kok = [kokler(c[3] or "") for c in cevaplar]
    siklik = Counter(k for s in gelen_kok for k in s)
    hatirlatma_var = False
    for i, (c, kok) in enumerate(zip(cevaplar, gelen_kok)):
        if amac == "hatirlatma":  # Uzun ve konusuz sohbet açılışı değil, kısa ve bir şey soran mesaj.
            kisa, s = len(c[4]) <= max(80, 1.5 * p80), sade(c[4])
            hatirlatma, rica = kisa and bool(_HATIRLATMA.search(s)), kisa and bool(_RICA.search(s))
            hatirlatma_var |= hatirlatma
            puan = kisa, hatirlatma + rica, hatirlatma, c[3] is None
        else:
            benzer = (sum(math.log(1 + len(cevaplar) / siklik[k]) for k in sorted(sorgu & kok)) / math.sqrt(len(kok))
                      if sorgu & kok else 0)
            puan = benzer * (1.5 if c[2] else 1), c[2]  # Kullanıcının düzelttiği hâl en güvenilir örnektir.
        puanlar.append(((puan, i), c))
    sirali = [c for _, c in sorted(puanlar, key=lambda x: x[0], reverse=True)]
    # Ödünç örnek varsa kişinin kendi örnekleri öne geçer; yarısı benzer durumlara kalır.
    kendi = [c for c in sirali if c[0] == kid][:ORNEK_SAYISI // 2]
    if any(c[0] != kid for c in sirali):
        sirali = kendi + [c for c in sirali if c not in kendi]
    secilen, gorulen, baskasi = [], set(), False
    for c in sirali:
        # Önce maskele, sonra kısalt: yarım kalan numara maskeden kaçmasın.
        g, y = maskele(c[3])[:300] if c[3] else None, maskele(c[4])[:800]
        if c[0] != kid:  # Başkasının sözü bu pakete girmez; kullanıcınınki adlar gizlenerek girer.
            g, y = None, adlari_maskele(y, adlar)
        if (g, sade(y)) in gorulen:
            continue
        gorulen.add((g, sade(y)))
        baskasi |= c[0] != kid
        secilen.append({"gelen": g, "cevap": y})
        if len(secilen) == ORNEK_SAYISI:
            break
    return secilen, baskasi, hatirlatma_var


def hazirla(db, ad, gelen=None, amac="cevap", kanal=None):
    satirlar = db.execute("SELECT * FROM mesaj ORDER BY kisi_id, zaman, id").fetchall()
    if not satirlar:
        raise Hata("Henüz öğrenilmiş mesaj yok. Önce: yansi ogren <dosya> --ben \"Adın\"")
    kisi, aday = kisi_bul(db, ad)
    uyari = []
    if not kisi:
        uyari.append(f"Bu ada uyan {aday} kişi var; tam adı yaz." if aday
                     else "Bu kişi kayıtlı değil; ona yazılmış mesaj yok.")
    kid = kisi["id"] if kisi else None
    kanallar = Counter(r["kanal"] for r in satirlar if r["kisi_id"] == kid)
    if len(kanallar) > 1 and not kanal:
        uyari.append(f"Bu kişiyle hem mesaj hem mail var; {kanallar.most_common(1)[0][0]} üslubu seçildi (--kanal ile değişir).")
    kanal = kanal or (kanallar.most_common(1)[0][0] if kanallar else None)
    if kanal:
        satirlar = [r for r in satirlar if r["kanal"] == kanal] or satirlar

    kisinin = [r for r in satirlar if r["kisi_id"] == kid]
    kaynak, secili = "kisi", kisinin
    if len(kisinin) < AZ_VERI:
        kume = kisi["kume"] if kisi else None
        kumedekiler = {r[0] for r in db.execute("SELECT id FROM kisi WHERE kume=?", (kume,))}
        kaynak, secili = "kume", [r for r in satirlar if r["kisi_id"] in kumedekiler]
        if len(secili) < AZ_VERI:
            kaynak, secili = "genel", satirlar
        if kisi:
            uyari.append(f"Bu kişiye yazılmış yalnız {len(kisinin)} mesaj var; sınırlar ve alışkanlık "
                         + (f"\"{kume}\" kümesinden." if kaynak == "kume" else "genel profilden."))
        if len(secili) < AZ_VERI:
            uyari.append(f"Genel profil de az: toplam {len(secili)} mesaj. Üsluba güvenme.")
    if kisi and kisi["kume"] and not kisi["onayli"]:
        uyari.append("Küme tahmin, onaylanmadı (yansi kume ile onayla).")

    # Başkasına yazılmış metin ancak iki kişinin de kümesi onaylıysa ödünç alınır; öbür durumda yalnız sayılar gider.
    onayli_kume = kaynak == "kume" and kisi["onayli"]
    odunc = set()
    if onayli_kume:
        odunc = {r[0] for r in db.execute("SELECT id FROM kisi WHERE kume=? AND onayli AND id!=?", (kisi["kume"], kid))}
    metinler = [r["metin"] for r in secili]
    sinirlar = _sinirlar(metinler)
    adlar = set().union(*(ad_parcalari(r[0]) for r in db.execute("SELECT ad FROM kisi WHERE NOT grup")))
    ornekler, baskasi, hatirlatma_var = _ornekler(
        _cevaplar(r for r in satirlar if r["kisi_id"] == kid or r["kisi_id"] in odunc), kid, gelen, amac, adlar,
        sinirlar["p80_uzunluk"])
    if not ornekler:
        uyari.append("Örnek verilmedi: bu kişiye yazılmış mesaj ya da onaylı kümesinde başka kişi yok.")
    if baskasi:
        uyari.append("Örneklerin bir kısmı başka kişilere yazıldı; içlerindeki bilgi bu kişiye taşınmaz.")
    if amac == "hatirlatma" and not hatirlatma_var:
        uyari.append("Geçmişte hatırlatma örneği bulunamadı; örnekler yalnız genel üslubu gösterir.")
    aliskanlik = _aliskanlik(metinler)
    if kaynak != "kisi":  # Başkasına kullanılan hitap bu kişiye taşınmaz; kendisine yazılmış olan varsa o geçerlidir.
        kendi_hitap = sorted({h for r in kisinin for h in hitaplar(r["metin"])})
        aliskanlik["hitap"] = kendi_hitap or (aliskanlik["hitap"] if onayli_kume else [])
    return {"surum": 1, "kisi": kisi["ad"] if kisi else ad, "kume": kisi["kume"] if kisi else None,
            "kume_onayli": bool(kisi and kisi["onayli"]), "sinirlar": sinirlar,
            "aliskanlik": aliskanlik, "ornekler": ornekler, "kaynak": kaynak, "uyari": uyari}
