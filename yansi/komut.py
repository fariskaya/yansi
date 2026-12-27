"""Komut satırı."""
import argparse
import json
import os
import shlex
import sqlite3
import sys

from . import __version__, depo
from .metin import Hata, sade, temizle
from .oku import oku
from .paket import hazirla


class _Ayristirici(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"Komut eksik ya da yanlış. Yardım: {self.prog} -h\n{self.format_usage()}")


def _bilinen(db, ad):
    kisi, aday = depo.kisi_bul(db, ad)
    if not kisi:
        raise Hata("Bu ada birden çok kişi uyuyor; tam adı yaz." if aday else "Bu kişi kayıtlı değil. Liste: yansi kisiler")
    return kisi


def _kume_yaz(k):
    if k["grup"]:
        return "grup"
    if not k["kume"]:
        return "belirsiz"
    return k["kume"] if k["onayli"] else f"{k['kume']} (tahmin)"


def _girdi_oku(a):
    """--girdi dosyasındaki alanları komut seçeneği yerine koyar; ad ve mesaj metni kabuktan geçmez.
    Dosya okununca silinir; tanınmayan dosya silinmez, çünkü yanlışlıkla verilmiş başka bir dosya olabilir."""
    try:
        with open(a.girdi, encoding="utf-8-sig") as f:
            g = json.load(f)
    except OSError:
        raise Hata("--girdi dosyası okunamadı. Yolu ve iznini denetle.") from None
    except ValueError:
        g = None
    alanlar = {"kisi", "gelen", "son", "kume", "dosya", "ben"} & set(vars(a))
    if not isinstance(g, dict) or not all(isinstance(v, str) for v in g.values()) or not set(g) <= alanlar:
        raise Hata(f"--girdi dosyası bir JSON nesnesi olmalı; alanları metin: {', '.join(sorted(alanlar))}. "
                   "Dosya silinmedi; düzeltip aynı yolla yeniden ver.")
    try:
        os.unlink(a.girdi)
    except OSError:
        print("Uyarı: --girdi dosyası silinemedi; içinde mesaj var, sen sil.", file=sys.stderr)
    for ad, deger in g.items():
        setattr(a, ad, [deger] if ad == "ben" else deger)


def ogren(db, a):
    ben = {r[0] for r in db.execute("SELECT anahtar FROM ben")}
    yeni = {sade(temizle(b)) for b in a.ben or []} - ben
    db.executemany("INSERT INTO ben VALUES(?)", [(b,) for b in yeni])
    if ben and yeni:
        print(f"Uyarı: artık şu adların hepsi sen sayılıyor: {', '.join(sorted(ben | yeni))}. "
              "Yanlış olan varsa: yansi ben --sil \"<ad>\"")
    yazismalar, uyari = oku(a.dosya, ben | yeni, a.kisi)
    for y in yazismalar:
        k, yeni_sayi, eski = depo.yukle(db, y)
        print(f"{k['ad']}: {yeni_sayi} yeni mesaj" + (f", {eski} zaten vardı" if eski else "") + f". Küme: {_kume_yaz(k)}")
        if y.grup:
            print("  Kime cevap verildiği belirsiz; yalnız genel üsluba katılır.")
    for u in uyari:
        print(f"Uyarı: {u}")


def ben(db, a):
    if a.sil:
        n = depo.ben_sil(db, a.sil)
        print(f"Ad silindi, onunla sen sayılan {n} mesaj da silindi. Doğru adla dosyayı yeniden yükle: yansi ogren <dosya> --ben \"<ad>\"")
        return
    adlar = sorted(r[0] for r in db.execute("SELECT anahtar FROM ben"))
    print("\n".join(adlar) or "Henüz ad yok. `yansi ogren <dosya> --ben \"Adın\"` ile verilir.")


def kisiler(db, a):
    satirlar = db.execute("SELECT k.*, COUNT(m.id) AS sayi FROM kisi k LEFT JOIN mesaj m ON m.kisi_id=k.id "
                          "GROUP BY k.id ORDER BY sayi DESC, k.ad").fetchall()
    if not satirlar:
        raise Hata("Henüz kimse yok. Önce: yansi ogren <dosya> --ben \"Adın\"")
    for k in satirlar:
        print(f"{k['sayi']:>6}  {k['ad']}  [{_kume_yaz(k)}]")
    onaysiz = [k for k in satirlar if not k["onayli"] and not k["grup"]]
    if onaysiz:
        print("\nKümeyi onaylamak için satırı kopyala; yanlışsa ya da KÜME yazıyorsa şunlardan biriyle değiştir: "
              + ", ".join(depo.KUMELER.values()))
        for k in onaysiz:
            print(f"  yansi kume {shlex.quote(k['ad'])} {k['kume'] or 'KÜME'}")


def kume(db, a):
    ad = depo.KUMELER.get(sade(a.kume))
    if not ad:
        raise Hata("Küme şunlardan biri olmalı: " + ", ".join(depo.KUMELER.values()))
    k = _bilinen(db, a.kisi)
    if k["grup"]:
        raise Hata("Grup sohbeti kümeye alınmaz; kişi seç.")
    db.execute("UPDATE kisi SET kume=?, onayli=1 WHERE id=?", (ad, k["id"]))
    print(f"{k['ad']}: {ad} (onaylı)")


def _ozet(p):
    s, h = p["sinirlar"], p["aliskanlik"]
    kume = p["kume"] and p["kume"] + ("" if p["kume_onayli"] else " (tahmin)")
    kaynak = {"kisi": "kişinin kendisi", "kume": "küme", "genel": "genel profil"}[p["kaynak"]]
    print(f"{p['kisi']}  [{kume or 'küme belirsiz'}]")
    print(f"  Kaynak: {kaynak}, {s['mesaj_sayisi']} mesaj")
    print(f"  Uzunluk: ortanca {s['ortanca_uzunluk']} harf, %80'i en çok {s['p80_uzunluk']} harf")
    print(f"  Hitap: {', '.join(h['hitap']) or 'yok'}")
    print(f"  Emoji: %{h['emoji_orani'] * 100:.0f}, büyük harfle başlama: %{h['buyuk_harf_orani'] * 100:.0f}")
    for u in p["uyari"]:
        print(f"  Uyarı: {u}")


def profil(db, a):
    _ozet(hazirla(db, _bilinen(db, a.kisi)["ad"], kanal=a.kanal))


def hazirla_komutu(db, a):
    p = hazirla(db, a.kisi, a.gelen, a.amac, a.kanal)
    if a.json:
        print(json.dumps(p, ensure_ascii=False, indent=2))
        return
    _ozet(p)
    for o in p["ornekler"]:
        print(f"\n  < {o['gelen'] or '(gelen mesaj yok)'}\n  > {o['cevap']}")


def duzelt(db, a):
    son, gelen = temizle(a.son), temizle(a.gelen or "") or None
    if not son:
        raise Hata("Son hâl boş. Gönderdiğin metni --son ile ver.")
    kisi, aday = depo.kisi_bul(db, a.kisi)
    if aday > 1:
        raise Hata("Bu ada birden çok kişi uyuyor; tam adı yaz.")
    kid = kisi["id"] if kisi else depo.kisi_ac(db, temizle(a.kisi))
    kanal = a.kanal or (db.execute("SELECT kanal FROM mesaj WHERE kisi_id=? GROUP BY kanal ORDER BY COUNT(*) DESC",
                                   (kid,)).fetchone() or ["mesaj"])[0]
    print("Kaydedildi. Benzer mesajda önce bu örnek kullanılır." if depo.duzelt(db, kid, gelen, son, kanal)
          else "Bu düzeltme zaten kayıtlı.")


def unut(db, a):
    if a.hepsi == bool(a.kisi):
        raise Hata("Ya kişi adı ver ya da --hepsi yaz.")
    if a.hepsi:
        depo.hepsini_unut(db)
        print("Bütün kayıt silindi.")
    else:
        ad, n = depo.unut(db, a.kisi)
        print(f"{ad} silindi ({n} mesaj).")


def main(argv=None):
    for akis in (sys.stdin, sys.stdout, sys.stderr):
        akis.reconfigure(encoding="utf-8")  # Windows'ta varsayılan farklı
    p = _Ayristirici(prog="yansi", description="Ajanın senin deyişinle yazması için yerel üslup paketi.")
    p.add_argument("--version", action="version", version=__version__)
    alt = p.add_subparsers(required=True, metavar="komut")

    def komut(ad, is_, yardim, zorunlu=(), girdi=True):
        k = alt.add_parser(ad, help=yardim, description=yardim)
        k.set_defaults(is_=is_, zorunlu=zorunlu)
        if girdi:
            k.add_argument("--girdi", metavar="DOSYA", help="seçenekleri JSON dosyasından oku ve DOSYAYI SİL (ajanlar için)")
        return k

    k = komut("ogren", ogren, "WhatsApp .txt, .mbox, .eml klasörü ya da .jsonl dosyasından öğren", ["dosya"])
    k.add_argument("dosya", nargs="?")
    k.add_argument("--ben", action="append", help="dosyada senin adın ya da mail adresin; bir kez verince hatırlanır")
    k.add_argument("--kisi", help="karşındakinin adı (dosyadaki addan farklı olsun istersen)")
    k = komut("ben", ben, "sen sayılan adları göster ya da yanlış olanı sil", girdi=False)
    k.add_argument("--sil", metavar="AD", help="adı ve o adla sen sayılan mesajları sil")
    komut("kisiler", kisiler, "kişileri ve kümelerini listele", girdi=False)
    k = komut("kume", kume, "kişinin kümesini onayla: aile, arkadaş, iş, müşteri, resmî", ["kisi", "kume"])
    k.add_argument("kisi", nargs="?")
    k.add_argument("kume", nargs="?")
    k = komut("profil", profil, "kişiye nasıl yazdığını göster", ["kisi"])
    k.add_argument("kisi", nargs="?")
    k.add_argument("--kanal", choices=["mesaj", "mail"])
    k = komut("hazirla", hazirla_komutu, "ajan için üslup paketi hazırla", ["kisi"])
    k.add_argument("--kisi")
    k.add_argument("--gelen", help="cevap verilecek mesaj")
    k.add_argument("--amac", choices=["cevap", "hatirlatma"], default="cevap")
    k.add_argument("--kanal", choices=["mesaj", "mail"])
    k.add_argument("--json", action="store_true")
    k = komut("duzelt", duzelt, "gönderdiğin son hâli örneklere ekle", ["kisi", "son"])
    k.add_argument("--kisi")
    k.add_argument("--gelen", help="cevap verdiğin mesaj")
    k.add_argument("--son", help="gönderdiğin metin")
    k.add_argument("--kanal", choices=["mesaj", "mail"])
    k = komut("unut", unut, "kişiyi ya da her şeyi kalıcı sil", girdi=False)
    k.add_argument("kisi", nargs="?")
    k.add_argument("--hepsi", action="store_true")

    a = p.parse_args(argv)
    try:
        if getattr(a, "girdi", None):
            _girdi_oku(a)
        eksik = [z for z in a.zorunlu if not getattr(a, z)]
        if eksik:
            raise Hata(f"Eksik: {', '.join(eksik)}. Yardım: yansi <komut> -h")
        db = depo.ac()
        a.is_(db, a)
        if not getattr(a, "hepsi", False):
            db.commit()
            db.close()
    except Hata as h:
        sys.exit(f"Hata: {h}")
    except (OSError, sqlite3.Error):
        sys.exit("Hata: Dosyaya ya da kayda erişilemedi. İkisinin de iznini ve diskte yer olduğunu denetle; başka bir yansi "
                 "çalışıyorsa bitmesini bekle.")
