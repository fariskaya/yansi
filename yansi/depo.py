"""Yerel kayıt: tek SQLite dosyası, yalnız kullanıcının veri klasöründe."""
import os
import re
import sqlite3
import sys
from pathlib import Path

from .metin import Hata, hitaplar, sade

KUMELER = {"aile": "aile", "arkadas": "arkadaş", "is": "iş", "musteri": "müşteri", "resmi": "resmî"}

_SEMA = """
CREATE TABLE IF NOT EXISTS ben(anahtar TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kisi(id INTEGER PRIMARY KEY, ad TEXT, kume TEXT, onayli INTEGER DEFAULT 0, grup INTEGER);
CREATE TABLE IF NOT EXISTS takma(anahtar TEXT PRIMARY KEY, kisi_id INTEGER);
CREATE TABLE IF NOT EXISTS mesaj(
  id INTEGER PRIMARY KEY, kisi_id INTEGER, kanal TEXT, zaman TEXT, metin TEXT, gelen TEXT,
  bas INTEGER, n INTEGER, duzeltme INTEGER DEFAULT 0, UNIQUE(kisi_id, zaman, metin, n));
"""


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
    k.mkdir(parents=True, exist_ok=True, mode=0o700)
    k.chmod(0o700)
    dosya = k / "yansi.db"
    os.close(os.open(dosya, os.O_CREAT | os.O_RDWR, 0o600))
    dosya.chmod(0o600)
    db = sqlite3.connect(dosya)
    db.row_factory = sqlite3.Row
    # Silinen satırın içeriği sıfırlanır; geri alma günlüğü diske değil belleğe yazılır.
    db.executescript("PRAGMA secure_delete=ON; PRAGMA journal_mode=MEMORY; PRAGMA temp_store=MEMORY;" + _SEMA)
    return db


def anahtar(ad):
    return re.sub(r"\s+", " ", sade(ad)).strip()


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


def yukle(db, yazisma):
    """Mesajları ekler. Aynı mesaj ikinci kez gelirse atlanır. Dönüş: (kişi, yeni, eski)."""
    kid = kisi_ac(db, yazisma.ad, yazisma.adres, yazisma.grup)
    once, gorulen = db.total_changes, {}
    for zaman, metin, gelen, bas in yazisma.mesajlar:
        z = zaman.strftime("%Y-%m-%dT%H:%M")
        n = gorulen[z, metin] = gorulen.get((z, metin), -1) + 1  # aynı dakikada iki kez "tamam"
        db.execute("INSERT OR IGNORE INTO mesaj(kisi_id,kanal,zaman,metin,gelen,bas,n) VALUES(?,?,?,?,?,?,?)",
                   (kid, yazisma.kanal, z, metin, gelen, int(bas), n))
    yeni = db.total_changes - once
    _kume_tahmin(db, kid)
    return db.execute("SELECT * FROM kisi WHERE id=?", (kid,)).fetchone(), yeni, len(yazisma.mesajlar) - yeni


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


def unut(db, ad):
    """Kişiyi ve ona ait her şeyi siler, dosyadaki boş sayfaları da yok eder."""
    r = db.execute("SELECT k.* FROM takma t JOIN kisi k ON k.id=t.kisi_id WHERE t.anahtar=?", (anahtar(ad),)).fetchone()
    if not r:
        raise Hata("Bu adda kayıtlı kişi yok. Silmek için adı `yansi kisiler` çıktısındaki gibi tam yaz.")
    n = db.execute("DELETE FROM mesaj WHERE kisi_id=?", (r["id"],)).rowcount
    db.execute("DELETE FROM takma WHERE kisi_id=?", (r["id"],))
    db.execute("DELETE FROM kisi WHERE id=?", (r["id"],))
    db.commit()
    db.execute("VACUUM")
    return r["ad"], n


def hepsini_unut(db):
    for tablo in ("mesaj", "takma", "kisi", "ben"):
        db.execute(f"DELETE FROM {tablo}")
    db.commit()
    db.execute("VACUUM")
    db.close()
    (klasor() / "yansi.db").unlink()
