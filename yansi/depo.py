"""Yerel kayıt: tek SQLite dosyası, yalnız kullanıcının veri klasöründe."""
import hashlib
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

from .metin import Hata, ad_parcalari, adlari_maskele, hitaplar, sade, temizle

KUMELER = {"aile": "aile", "arkadas": "arkadaş", "is": "iş", "musteri": "müşteri", "resmi": "resmî"}

_SEMA = """
CREATE TABLE IF NOT EXISTS ben(anahtar TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kisi(id INTEGER PRIMARY KEY, ad TEXT, kume TEXT, onayli INTEGER DEFAULT 0, grup INTEGER);
CREATE TABLE IF NOT EXISTS takma(anahtar TEXT PRIMARY KEY, kisi_id INTEGER);
CREATE TABLE IF NOT EXISTS mesaj(
  id INTEGER PRIMARY KEY, kisi_id INTEGER, kanal TEXT, zaman TEXT, metin TEXT, gelen TEXT,
  bas INTEGER, ben TEXT, duzeltme INTEGER DEFAULT 0, kimlik TEXT, UNIQUE(kisi_id, kimlik));
"""
DUZELTME_SURESI = timedelta(days=7)  # Düzeltme ile dışa aktarımda görülen aynı metin bu arada aynı mesajdır.


def klasor():
    if os.environ.get("YANSI_VERI"):
        return Path(os.environ["YANSI_VERI"])
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "yansi"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/yansi"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "yansi"


def ac():
    k = klasor()
    k.mkdir(parents=True, exist_ok=True, mode=0o700)  # Var olan klasörün izni değişmez; kayıt dosyası hep 600'dür.
    dosya = k / "yansi.db"
    os.close(os.open(dosya, os.O_CREAT | os.O_RDWR, 0o600))
    dosya.chmod(0o600)
    db = sqlite3.connect(dosya)
    db.row_factory = sqlite3.Row
    sutunlar = [r[1] for r in db.execute("PRAGMA table_info(mesaj)")]
    if sutunlar and "kimlik" not in sutunlar:
        raise Hata("Kayıt deneme sürümünden kalma. Veri klasöründeki yansi.db dosyasını sil, dosyalarını yeniden öğret.")
    # Silinen satırın içeriği sıfırlanır; geri alma günlüğü diske değil belleğe yazılır.
    db.executescript("PRAGMA secure_delete=ON; PRAGMA journal_mode=MEMORY; PRAGMA temp_store=MEMORY;" + _SEMA)
    return db


def anahtar(ad):
    return re.sub(r"\s+", " ", sade(temizle(ad))).strip()


def kisi_bul(db, ad):
    """Tam ad ya da adres; yoksa tek kişiyi gösteren ad parçası ("Tuna" -> "Tuna Usta"). Dönüş: (satır, aday sayısı)."""
    a = anahtar(ad)
    r = db.execute("SELECT k.* FROM takma t JOIN kisi k ON k.id=t.kisi_id WHERE t.anahtar=?", (a,)).fetchone()
    if r:
        return r, 1
    kelimeler = set(a.split())
    adaylar = [k for k in db.execute("SELECT * FROM kisi WHERE NOT grup")
               if kelimeler and kelimeler <= set(anahtar(k["ad"]).split())]
    return (adaylar[0] if len(adaylar) == 1 else None), len(adaylar)


def kisi_ac(db, ad, adres="", grup=False):
    """Kişiyi adresinden, yoksa adından bulur; yoksa açar."""
    kid = None
    for a in filter(None, (anahtar(adres), anahtar(ad))):
        r = db.execute("SELECT kisi_id FROM takma WHERE anahtar=?", (a,)).fetchone()
        kid = kid or (r and r[0])
    if kid is None:
        kid = db.execute("INSERT INTO kisi(ad, grup) VALUES(?,?)", (ad, int(grup))).lastrowid
    elif adres and ad != adres:  # Önce yalnız adresi bilinen kişinin adı sonradan gelebilir.
        db.execute("UPDATE kisi SET ad=? WHERE id=? AND ad LIKE '%@%'", (ad, kid))
    for a in filter(None, (anahtar(adres), anahtar(ad))):
        db.execute("INSERT OR IGNORE INTO takma VALUES(?,?)", (a, kid))
    return kid


def _kimlik(zaman, metin):
    """Mesajın kimliği. Gün ile ay sıralı yazılır: 3/5/26 bir dosyada 3 Mayıs, öbüründe 5 Mart okunsa da aynıdır."""
    gun_ay = sorted((zaman.day, zaman.month))
    return hashlib.sha256(f"{zaman.year} {gun_ay} {zaman:%H:%M} {anahtar(metin)}".encode()).hexdigest()


def _duzeltilenler(db, kid):
    """Düzeltme olarak zaten kayıtlı metinler: [(zaman, {bütün metin ve satırları})]."""
    return [(datetime.fromisoformat(r["zaman"]), {anahtar(s) for s in [r["metin"], *r["metin"].split("\n")]})
            for r in db.execute("SELECT zaman, metin FROM mesaj WHERE kisi_id=? AND duzeltme", (kid,))]


def yukle(db, yazisma):
    """Mesajları ekler. Aynı mesaj ikinci kez gelirse atlanır. Dönüş: (kişi, yeni, eski)."""
    kid = kisi_ac(db, yazisma.ad, yazisma.adres, yazisma.grup)
    say = "SELECT COUNT(*) FROM mesaj WHERE kisi_id=?"
    once, gorulen, duzeltilen = db.execute(say, (kid,)).fetchone()[0], {}, _duzeltilenler(db, kid)
    for zaman, metin, gelen, bas, ben, kimlik in yazisma.mesajlar:
        if any(anahtar(metin) in metinler and abs(zaman - z) <= DUZELTME_SURESI for z, metinler in duzeltilen):
            continue
        if kimlik is None:
            kimlik = _kimlik(zaman, metin)
            gorulen[kimlik] = gorulen.get(kimlik, 0) + 1  # aynı dakikada iki kez "tamam"
            kimlik += f"-{gorulen[kimlik]}"
        # Aynı mesaj yeniden gelirse yalnız eksiği tamamlanır: eşi ve belirsiz okunmuş tarihi.
        db.execute("INSERT INTO mesaj(kisi_id,kanal,zaman,metin,gelen,bas,ben,kimlik) VALUES(?,?,?,?,?,?,?,?) "
                   "ON CONFLICT DO UPDATE SET gelen=COALESCE(gelen, excluded.gelen), bas=MAX(bas, excluded.bas)"
                   + (", zaman=excluded.zaman" if yazisma.tarih_kesin else ""),
                   (kid, yazisma.kanal, zaman.strftime("%Y-%m-%dT%H:%M"), metin, gelen, int(bas), ben, kimlik))
    yeni = db.execute(say, (kid,)).fetchone()[0] - once
    _kume_tahmin(db, kid)
    return db.execute("SELECT * FROM kisi WHERE id=?", (kid,)).fetchone(), yeni, len(yazisma.mesajlar) - yeni


def duzelt(db, kid, gelen, son, kanal):
    """Gönderilen son hâli ekler; aynı metin yakında yüklenmişse o satırı düzeltme sayar. Zaten kayıtlıysa False."""
    simdi = datetime.now()
    ayni = [r for r in db.execute("SELECT * FROM mesaj WHERE kisi_id=? ORDER BY id DESC", (kid,))
            if anahtar(r["metin"]) == anahtar(son) and simdi - datetime.fromisoformat(r["zaman"]) <= DUZELTME_SURESI]
    if any(r["duzeltme"] and r["gelen"] == gelen for r in ayni):
        return False
    yuklenen = next((r for r in ayni if not r["duzeltme"]), None)
    if yuklenen:
        db.execute("UPDATE mesaj SET duzeltme=1, bas=1, gelen=COALESCE(?, gelen) WHERE id=?", (gelen, yuklenen["id"]))
    else:
        db.execute("INSERT INTO mesaj(kisi_id,kanal,zaman,metin,gelen,bas,ben,duzeltme) VALUES(?,?,?,?,?,1,'',1)",
                   (kid, kanal, simdi.isoformat(timespec="seconds"), son, gelen))
    return True


_AILE_AD = set("anne annem baba babam esim kardesim ablam abim teyzem halam dayim amcam yengem dedem anneannem "
               "babaannem kuzenim oglum kizim".split())
_AILE_HITAP = set("anne annecim annecigim baba babacim babacigim teyzecim halacim dayicim amcacim".split())
_KUME_SOZ = {
    "arkadaş": r"\b(?:kanka\w*|kanki|knk|moruk|lan|dostum)\b",
    "resmî": r"\b(?:hocam|sayin|saygilarim\w*|arz ederim|geregini|dilekce\w*)\b",
    "müşteri": r"\b(?:siparis\w*|fiyat\w*|teklif\w*|teslim\w*|olcu\w*|fatura\w*|iade\w*)\b",
    "iş": r"\b(?:toplanti\w*|rapor\w*|sunum\w*|revize\w*|mesai\w*|proje\w*)\b",
}


def _kume_tahmin(db, kid):
    k = db.execute("SELECT * FROM kisi WHERE id=?", (kid,)).fetchone()
    if k["onayli"] or k["grup"]:
        return
    metinler = [r[0] for r in db.execute("SELECT metin FROM mesaj WHERE kisi_id=?", (kid,))]
    hitap = {sade(h) for m in metinler for h in hitaplar(m)}
    kume = None
    if set(anahtar(k["ad"]).split()) & _AILE_AD or hitap & _AILE_HITAP:
        kume = "aile"
    else:
        puan = {ad: sum(bool(re.search(kalip, sade(m))) for m in metinler) for ad, kalip in _KUME_SOZ.items()}
        en_iyi = max(puan, key=puan.get)
        if puan[en_iyi] >= 2 and puan[en_iyi] >= 0.05 * len(metinler):
            kume = en_iyi
        elif db.execute("SELECT 1 FROM takma WHERE kisi_id=? AND (anahtar LIKE '%.gov.tr' OR anahtar LIKE '%.edu.tr' "
                        "OR anahtar LIKE '%.bel.tr')", (kid,)).fetchone():
            kume = "resmî"
    db.execute("UPDATE kisi SET kume=? WHERE id=?", (kume, kid))


def _kisi_sil(db, kid):
    for tablo, alan in (("mesaj", "kisi_id"), ("takma", "kisi_id"), ("kisi", "id")):
        db.execute(f"DELETE FROM {tablo} WHERE {alan}=?", (kid,))


def _bosalt(db):
    db.commit()
    db.execute("VACUUM")


def unut(db, ad):
    """Kişiyi ve ona ait her şeyi siler, adını kalan mesajlarda gizler, dosyadaki boş sayfaları da yok eder."""
    r = db.execute("SELECT k.* FROM takma t JOIN kisi k ON k.id=t.kisi_id WHERE t.anahtar=?", (anahtar(ad),)).fetchone()
    if not r:
        raise Hata("Bu adda kayıtlı kişi yok. Silmek için adı `yansi kisiler` çıktısındaki gibi tam yaz.")
    n = db.execute("SELECT COUNT(*) FROM mesaj WHERE kisi_id=?", (r["id"],)).fetchone()[0]
    takma = [t[0] for t in db.execute("SELECT anahtar FROM takma WHERE kisi_id=?", (r["id"],))]
    _kisi_sil(db, r["id"])
    if not r["grup"]:
        adlar = {t for t in takma if "@" in t}.union(*(ad_parcalari(t) for t in takma if "@" not in t))
        for m in db.execute("SELECT id, metin, gelen FROM mesaj").fetchall():
            yeni = adlari_maskele(m["metin"], adlar), m["gelen"] and adlari_maskele(m["gelen"], adlar)
            if yeni != (m["metin"], m["gelen"]):
                db.execute("UPDATE mesaj SET metin=?, gelen=? WHERE id=?", (*yeni, m["id"]))
    _bosalt(db)
    return r["ad"], n


def ben_sil(db, ad):
    """Yanlış verilen adı ve o adla "ben" sayılmış mesajları siler. Dönüş: silinen mesaj sayısı."""
    if not db.execute("DELETE FROM ben WHERE anahtar=?", (sade(temizle(ad)),)).rowcount:
        raise Hata("Bu ad kayıtlı değil. Liste: yansi ben")
    n = db.execute("DELETE FROM mesaj WHERE ben=?", (sade(temizle(ad)),)).rowcount
    for r in db.execute("SELECT id FROM kisi WHERE id NOT IN (SELECT kisi_id FROM mesaj)").fetchall():
        _kisi_sil(db, r[0])
    _bosalt(db)
    return n


def hepsini_unut(db):
    for tablo in ("mesaj", "takma", "kisi", "ben"):
        db.execute(f"DELETE FROM {tablo}")
    _bosalt(db)
    db.close()
    (klasor() / "yansi.db").unlink()
