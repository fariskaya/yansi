"""Komut satırı."""
import argparse
import json
import sys
from datetime import datetime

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


def ogren(db, a):
    for b in a.ben or []:
        db.execute("INSERT OR IGNORE INTO ben VALUES(?)", (sade(temizle(b)),))
    ben = {r[0] for r in db.execute("SELECT anahtar FROM ben")}
    for y in oku(a.dosya, ben, a.kisi):
        k, yeni, eski = depo.yukle(db, y)
        print(f"{k['ad']}: {yeni} yeni mesaj" + (f", {eski} zaten vardı" if eski else "") + f". Küme: {_kume_yaz(k)}")
        if y.grup:
            print("  Kime cevap verildiği belirsiz; yalnız genel üsluba katılır.")


def kisiler(db, a):
    satirlar = db.execute("SELECT k.*, COUNT(m.id) AS sayi FROM kisi k LEFT JOIN mesaj m ON m.kisi_id=k.id "
                          "GROUP BY k.id ORDER BY sayi DESC, k.ad").fetchall()
    if not satirlar:
        raise Hata("Henüz kimse yok. Önce: yansi ogren <dosya> --ben \"Adın\"")
    for k in satirlar:
        print(f"{k['sayi']:>6}  {k['ad']}  [{_kume_yaz(k)}]")
    if any(k["kume"] and not k["onayli"] for k in satirlar):
        print("\nTahmini onaylamak ya da değiştirmek için: yansi kume \"<kişi>\" <küme>")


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
    p = hazirla(db, a.kisi, sys.stdin.read() if a.gelen == "-" else a.gelen, a.amac, a.kanal)
    if a.json:
        print(json.dumps(p, ensure_ascii=False, indent=2))
        return
    _ozet(p)
    for o in p["ornekler"]:
        print(f"\n  < {o['gelen'] or '(kendin başlattın)'}\n  > {o['cevap']}")


def duzelt(db, a):
    gelen, son = a.gelen, a.son
    if son == "-":
        son = sys.stdin.read()
        if gelen == "-":
            gelen, ayrac, son = son.partition("\n===\n")
            if not ayrac:
                raise Hata("Gelen mesajdan sonra tek başına === satırı, altına son hâli yaz.")
    son, gelen = temizle(son), temizle(gelen or "") or None
    if not son:
        raise Hata("Son hâl boş. Gönderdiğin metni --son ile ver.")
    kisi, aday = depo.kisi_bul(db, a.kisi)
    if aday > 1:
        raise Hata("Bu ada birden çok kişi uyuyor; tam adı yaz.")
    kid = kisi["id"] if kisi else depo.kisi_ac(db, a.kisi)
    if db.execute("SELECT 1 FROM mesaj WHERE kisi_id=? AND duzeltme AND metin=? AND gelen IS ?", (kid, son, gelen)).fetchone():
        print("Bu düzeltme zaten kayıtlı.")
        return
    kanal = a.kanal or (db.execute("SELECT kanal FROM mesaj WHERE kisi_id=? GROUP BY kanal ORDER BY COUNT(*) DESC",
                                   (kid,)).fetchone() or ["mesaj"])[0]
    db.execute("INSERT INTO mesaj(kisi_id,kanal,zaman,metin,gelen,bas,n,duzeltme) VALUES(?,?,?,?,?,1,0,1)",
               (kid, kanal, datetime.now().isoformat(timespec="seconds"), son, gelen))
    print("Kaydedildi. Benzer mesajda önce bu örnek kullanılır.")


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

    def komut(ad, is_, yardim, *kisi):
        k = alt.add_parser(ad, help=yardim, description=yardim)
        k.set_defaults(is_=is_)
        for x in kisi:
            k.add_argument(x)
        return k

    k = komut("ogren", ogren, "WhatsApp .txt, .mbox, .eml klasörü ya da .jsonl dosyasından öğren", "dosya")
    k.add_argument("--ben", action="append", help="dosyada senin adın ya da mail adresin; bir kez verince hatırlanır")
    k.add_argument("--kisi", help="karşındakinin adı (dosyadaki addan farklı olsun istersen)")
    komut("kisiler", kisiler, "kişileri ve kümelerini listele")
    komut("kume", kume, "kişinin kümesini onayla: aile, arkadaş, iş, müşteri, resmî", "kisi", "kume")
    k = komut("profil", profil, "kişiye nasıl yazdığını göster", "kisi")
    k.add_argument("--kanal", choices=["mesaj", "mail"])
    k = komut("hazirla", hazirla_komutu, "ajan için üslup paketi hazırla")
    k.add_argument("--kisi", required=True)
    k.add_argument("--gelen", help="cevap verilecek mesaj; - yazarsan standart girdiden okunur")
    k.add_argument("--amac", choices=["cevap", "hatirlatma"], default="cevap")
    k.add_argument("--kanal", choices=["mesaj", "mail"])
    k.add_argument("--json", action="store_true")
    k = komut("duzelt", duzelt, "gönderdiğin son hâli örneklere ekle")
    k.add_argument("--kisi", required=True)
    k.add_argument("--gelen", help="cevap verdiğin mesaj; - ise standart girdinin === satırından önceki kısmı")
    k.add_argument("--son", required=True, help="gönderdiğin metin; - ise standart girdiden okunur")
    k.add_argument("--kanal", choices=["mesaj", "mail"])
    k = komut("unut", unut, "kişiyi ya da her şeyi kalıcı sil")
    k.add_argument("kisi", nargs="?")
    k.add_argument("--hepsi", action="store_true")

    a = p.parse_args(argv)
    try:
        db = depo.ac()
        a.is_(db, a)
        if not getattr(a, "hepsi", False):
            db.commit()
            db.close()
    except Hata as h:
        sys.exit(f"Hata: {h}")
