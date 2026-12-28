"""Bütün adlar, numaralar ve yazışmalar uydurmadır."""
import json
import mailbox
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from yansi.metin import EMOJI, Hata, hitaplar, kokler, maskele, sade
from yansi.oku import ayikla, jsonl_oku, mail_oku, whatsapp_oku

KOK = Path(__file__).resolve().parent.parent
BEN = {"deniz arda", "deniz@ornek.com"}


def wp(metin, ad="", kisi=None):
    return whatsapp_oku(metin, BEN, ad, kisi)[0][0]


def yazilar(y):
    return [m[1] for m in y.mesajlar]


class WhatsApp(unittest.TestCase):
    def test_bicimler(self):
        beklenen = [(datetime(2026, 3, 25, 14, 6), "olur", "Masa hazır", True)]
        for ad, satirlar in {
            "android tr": ("25.03.2026 14:05 - Tuna Usta: Masa hazır", "25.03.2026 14:06 - Deniz Arda: olur"),
            "android tr virgül": ("25.03.2026, 14:05 - Tuna Usta: Masa hazır", "25.03.2026, 14:06 - Deniz Arda: olur"),
            "android en 12": ("3/25/26, 2:05\u202fPM - Tuna Usta: Masa hazır", "3/25/26, 2:06\u202fPM - Deniz Arda: olur"),
            "android en 24": ("25/03/2026, 14:05 - Tuna Usta: Masa hazır", "25/03/2026, 14:06 - Deniz Arda: olur"),
            "ios tr": ("[25.03.2026 14:05:33] Tuna Usta: Masa hazır", "[25.03.2026 14:06:10] Deniz Arda: olur"),
            "ios en 12": ("\u200e[3/25/26, 2:05:33 PM] Tuna Usta: Masa hazır", "[3/25/26, 2:06:10 PM] Deniz Arda: olur"),
            "ös önde": ("25.03.2026 ÖS 2:05 - Tuna Usta: Masa hazır", "25.03.2026 ÖS 2:06 - Deniz Arda: olur"),
            "ös sonda": ("25.03.2026 2:05 ÖS - Tuna Usta: Masa hazır", "25.03.2026 2:06 ös - Deniz Arda: olur"),
            "iso": ("2026-03-25, 14:05 - Tuna Usta: Masa hazır", "2026-03-25, 14:06 - Deniz Arda: olur"),
        }.items():
            with self.subTest(ad):
                self.assertEqual(wp("\r".join(satirlar)), wp("\n".join(satirlar)))
                y = wp("\r\n".join(satirlar))
                self.assertEqual((y.ad, [m[:4] for m in y.mesajlar]), ("Tuna Usta", beklenen))

    def test_gece_yarisi_12_saat(self):
        y = wp("3/25/26, 12:05 AM - Tuna: a\n3/25/26, 12:06 AM - Deniz Arda: b\n3/25/26, 12:07 PM - Deniz Arda: c")
        self.assertEqual([m[0].hour for m in y.mesajlar], [0, 12])

    def test_belirsiz_gun_ay_sirasi_akistan_bulunur(self):
        # Hiçbir sayı 12'yi geçmiyor; ay-gün okununca zaman geri sarar.
        y = wp("11/02/2026, 10:00 - Tuna: a\n12/02/2026, 10:00 - Deniz Arda: b\n01/03/2026, 10:00 - Deniz Arda: c")
        self.assertEqual(y.mesajlar[-1][0], datetime(2026, 3, 1, 10))

    def test_cok_satir_ve_icerideki_tarih(self):
        y = wp("25.03.2026 14:05 - Deniz Arda: liste:\n- masa\n\n25.03.2026 teslim\n25.03.2026 14:06 - Tuna: tamam")
        self.assertEqual(yazilar(y), ["liste:\n- masa\n\n25.03.2026 teslim"])

    def test_yapistirilan_konusma_benden_sayilmaz(self):
        y = wp("25.03.2026 14:05 - Deniz Arda: bak ne yazmış\n[25.03.2026 10:00:00] Ali: kopya\n"
               "25.03.2026 14:05 - Deniz Arda: 12.03.2025, 11:22 - Ali: kopya\n25.03.2026 14:06 - Deniz Arda: gördün mü\n"
               "25.03.2026 14:06 - Tuna: tamam")
        self.assertEqual(yazilar(y), ["gördün mü"])

    def test_tilde_hicbir_zaman_ben_degildir(self):
        y = wp("25.03.2026 14:05 - ~ Deniz Arda: başkasının sözü\n25.03.2026 14:05 - ~\u202fDeniz Arda: bu da\n"
               "25.03.2026 14:06 - Bora: ben\n25.03.2026 14:07 - Deniz Arda: ben de")
        self.assertTrue(y.grup)
        self.assertEqual(yazilar(y), ["ben de"])
        self.assertEqual(wp("25.03.2026 14:05 - ~ Tuna: a\n25.03.2026 14:06 - Deniz Arda: b").ad, "Tuna")

    def test_iki_noktali_ad(self):
        y = wp("25.03.2026 14:05 - Kargo: Şube: geldi\n25.03.2026 14:06 - Kargo: Şube: <Medya dahil edilmedi>\n25.03.2026 14:07 - Deniz Arda: tamam")
        self.assertEqual((y.ad, y.mesajlar[0][2]), ("Kargo: Şube", "geldi\n[medya]"))
        # Karşıdakinin adı benimkiyle başlıyor: onun sözü benden sayılmasın.
        y = wp("25.03.2026 14:05 - Deniz Arda: iş: rapor nerede\n25.03.2026 14:06 - Deniz Arda: yolladım")
        self.assertEqual((y.ad, yazilar(y)), ("Deniz Arda: iş", ["yolladım"]))
        y = wp("25.03.2026 14:05 - Deniz Arda: iş: rapor nerede\n25.03.2026 14:06 - Deniz Arda: iş: acil\n"
               "25.03.2026 14:06 - Bora: a\n25.03.2026 14:06 - Ege: b\n25.03.2026 14:07 - Deniz Arda: yolladım")
        self.assertEqual(yazilar(y), ["yolladım"])
        self.assertEqual(yazilar(wp("25.03.2026 14:05 - Bora: a\n25.03.2026 14:06 - Deniz Arda: Not: süt al\n25.03.2026 14:07 - Deniz Arda: Not: çay al")),
                         ["Not: süt al", "Not: çay al"])

    def test_yalniz_baglanti_ya_da_numara_olan_mesaj_alinmaz(self):
        y = wp("25.03.2026 14:05 - Tuna: a\n25.03.2026 14:06 - Deniz Arda: https://ornek.com/a\nhttps://ornek.com/b\n"
               "25.03.2026 14:06 - Deniz Arda: 0500 000 00 00\n25.03.2026 14:07 - Deniz Arda: 👍\n25.03.2026 14:08 - Deniz Arda: şuna bak https://ornek.com")
        self.assertEqual(yazilar(y), ["👍", "şuna bak https://ornek.com"])

    def test_gecersiz_saat_ve_belirsiz_tarih(self):
        with self.assertRaisesRegex(Hata, "2. satır"):
            wp("25.03.2026 14:05 - Tuna: a\n25.03.2026 24:08 - Deniz Arda: gizli")
        belirsiz = "3/5/26, 14:05 - Tuna: a\n3/5/26, 14:06 - Deniz Arda: b"
        self.assertIn("gün-ay", whatsapp_oku(belirsiz, BEN)[1][0])
        self.assertEqual(whatsapp_oku(belirsiz.replace("/", "."), BEN)[1], [])
        self.assertEqual(whatsapp_oku(belirsiz + "\n3/25/26, 14:06 - Deniz Arda: c", BEN)[1], [])

    def test_yazilmamis_satirlar_ayiklanir(self):
        b = "25.03.2026 14:05 - Deniz Arda: "
        y = wp("\n".join([
            "25.03.2026 14:00 - Mesajlar ve aramalar uçtan uca şifrelidir.",
            b + "<Medya dahil edilmedi>", b + "<Media omitted>", b + "Bu mesajı sildiniz", b + "You deleted this message",
            b + "\u200eIMG-20260325-WA0001.jpg (dosya ekli)\nmasanın son hâli", b + "PTT-1.opus (file attached)",
            b + "yarın gelirim <Bu mesaj düzenlendi>", b + "ok <This message was edited>", b + "null",
            b + "konum: https://maps.ornek.com/?q=1,2", b + "Konum: Çınar Parkı", b + "EVENT: Toplantı", b + "OYLAMA:\nNe zaman?\nSEÇENEK: Salı", b + "ETKİNLİK: Toplantı",
            b + "<View once voice message omitted>", b + "sesli mesaj dahil edilmedi", b + "<Tek seferlik fotoğraf>", b + "Medya dahil edilmedi mi sende de?", b + "bu mesaj silindi sandım",
            "25.03.2026 14:06 - Tuna: olur"]))
        self.assertEqual(yazilar(y), ["masanın son hâli", "yarın gelirim", "ok", "Medya dahil edilmedi mi sende de?",
                                      "bu mesaj silindi sandım"])

    def test_ios_sistem_ve_medya(self):
        y = wp("[25.03.2026 14:00:00] Tuna: \u200eMesajlar ve aramalar uçtan uca şifrelidir.\n"
               "\u200e[25.03.2026 14:01:00] Tuna: \u200egörüntü dahil edilmedi\n"
               "[25.03.2026 14:02:00] Deniz Arda: çok güzel\n"
               "[25.03.2026 14:03:00] Deniz Arda: şuna bak \u200e<attached: 0001.jpg>\n"
               "[25.03.2026 14:04:00] Deniz Arda: \u200eBu mesajı sildiniz.\n"
               "[25.03.2026 14:05:00] Deniz Arda: tamam \u200e<This message was edited>")
        self.assertFalse(y.grup)
        self.assertEqual([m[1:4] for m in y.mesajlar],
                         [("çok güzel", "[medya]", True), ("şuna bak", None, False), ("tamam", None, False)])

    def test_grup_es_uretmez(self):
        uc_kisi = ("25.03.2026 14:05 - Defne: kim gelir\n25.03.2026 14:06 - Bora: ben\n25.03.2026 14:07 - Deniz Arda: ben de")
        iki_konusan = ('25.03.2026 14:00 - Defne "Tez Grubu" grubunu oluşturdu\n'
                       "25.03.2026 14:05 - Defne: kim gelir\n25.03.2026 14:07 - Deniz Arda: ben")
        konu = ('3/25/26, 2:00 PM - Defne changed the subject to "Tez: son hal"\n'
                "3/25/26, 2:05 PM - Defne: kim gelir\n3/25/26, 2:07 PM - Deniz Arda: ben")
        ios = ("[25.03.2026 14:00:00] Tez Grubu: \u200eDefne bu grubu oluşturdu\n"
               "[25.03.2026 14:05:00] Defne: kim gelir\n[25.03.2026 14:07:00] Deniz Arda: ben")
        for metin in (uc_kisi, iki_konusan, konu, ios):
            y = wp(metin, "WhatsApp Sohbeti - Tez Grubu")
            self.assertTrue(y.grup)
            self.assertEqual(y.ad, "Tez Grubu")
            self.assertEqual([m[2] for m in y.mesajlar], [None])

    def test_es_yalniz_24_saat_icinde_ve_ilk_mesajda(self):
        y = wp("25.03.2026 14:05 - Tuna: bir\n25.03.2026 14:06 - Tuna: iki\n25.03.2026 14:07 - Deniz Arda: a\n"
               "25.03.2026 14:08 - Deniz Arda: b\n25.03.2026 15:00 - Tuna: üç\n27.03.2026 15:01 - Deniz Arda: c")
        self.assertEqual([m[2:4] for m in y.mesajlar], [("bir\niki", True), (None, False), (None, True)])

    def test_gunler_sonra_yazilan_ayri_mesajdir(self):
        y = wp("25.03.2026 14:05 - Tuna: mat mı\n25.03.2026 14:07 - Deniz Arda: mat\n27.03.2026 14:08 - Deniz Arda: ne durumda")
        self.assertEqual([m[1:4] for m in y.mesajlar], [("mat", "mat mı", True), ("ne durumda", None, True)])

    def test_ad_dosya_adindan(self):
        for dosya in ("WhatsApp Sohbeti - Tuna Işık", "WhatsApp Chat with Tuna Işık", "Tuna Işık ile WhatsApp Sohbeti"):
            self.assertEqual(wp("25.03.2026 14:05 - Deniz Arda: selam", dosya).ad, "Tuna Işık")

    def test_ben_yoksa_hata_ad_sizdirmaz(self):
        with self.assertRaises(Hata) as h:
            whatsapp_oku("25.03.2026 14:05 - Tuna: gizli söz", BEN)
        self.assertNotIn("Tuna", str(h.exception))
        self.assertNotIn("gizli", str(h.exception))


def mail(govde, kime="Defne Hoca <defne@okul.example>", konu="Tez", kimden="Deniz Arda <deniz@ornek.com>", html=False, **baslik):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = kimden, kime, konu
    m["Date"] = baslik.pop("tarih", "Wed, 25 Mar 2026 14:05:00 +0300")
    for k, v in baslik.items():
        m[k.replace("_", "-")] = v
    m.set_content(govde, subtype="html" if html else "plain")
    return m


class Mail(unittest.TestCase):
    def oku(self, *mailler):
        with tempfile.TemporaryDirectory() as k:
            for i, m in enumerate(mailler):
                (Path(k) / f"{i}.eml").write_bytes(m.as_bytes())
            klasor, self.uyari = mail_oku(Path(k), BEN)
            kutu = mailbox.mbox(Path(k) / "g.mbox")
            for m in mailler:
                kutu.add(m)
            kutu.close()
            self.assertEqual(klasor, mail_oku(Path(k) / "g.mbox", BEN)[0])
            return klasor

    def test_alinti_imza_ayiklanir(self):
        for ad, kuyruk in {
            "gmail tr": "\n\nDefne Hoca <defne@okul.example>, 24 Mar 2026 Sal, 10:00 tarihinde şunu yazdı:\n\n> Bölümü bekliyorum.\n> Defne",
            "gmail en iki satır": "\n\nOn Tue, Mar 24, 2026 at 10:00 AM Defne Hoca <defne@okul.example>\nwrote:\n\n> Bölümü bekliyorum.",
            "outlook": "\n\n________________________________\nKimden: Defne Hoca\nGönderildi: 24 Mart 2026\nKime: Deniz\nKonu: Tez\n\nBölümü bekliyorum.",
            "özgün ileti": "\n\n-----Özgün İleti-----\nKimden: Defne Hoca\nKonu: Tez\nBölümü bekliyorum.",
        }.items():
            with self.subTest(ad):
                m, = self.oku(mail("Hocam merhaba,\n\nBölümü ekte gönderiyorum." + kuyruk))[0].mesajlar
                self.assertEqual(m[1], "Hocam merhaba,\n\nBölümü ekte gönderiyorum.")
                self.assertIsNone(m[2])  # atılan kısım "gelen" olmaz

    def test_imza_bicimleri(self):
        g = "Merhaba,\n\nSandalyeler için teşekkür ederim."
        self.assertEqual(ayikla(g + "\n-- \nDeniz Arda\n0500 000 00 00")[0], g)
        self.assertEqual(ayikla(g + "\n\niPhone'umdan gönderildi")[0], g)
        self.assertEqual(ayikla(g + "\n\nSaygılarımla,\nDeniz Arda\nÇınar Mobilya")[0], g + "\n\nSaygılarımla,")

    def test_imzaya_benzeyen_govde_kalir(self):
        for g in ("Merhaba,\nPaket depodan gönderildi.\nTakip eder misiniz?",
                  "İyi günler,\nMasanın ölçüsünü soracaktım.",
                  "Merhaba,\nKolay gelsin,\nMasa ne zaman biter",
                  "Ürün bugün elime ulaştı.\nTeşekkür ederim.\nBir de renk sorum var.",
                  "Size şunu yazdım: masa hazır."):
            self.assertEqual(ayikla(g)[0], g)

    def test_alinti_sinirindan_sonrasi_benden_sayilmaz(self):
        for ad, kuyruk in {
            "işaretsiz metin sonra >": "On Tue, Mar 24, 2026 Defne wrote:\nbaşkasının sözü\n> eski",
            "sarılmış >": "> uzun satır\nbaşkasının sözü devamı\n> eski",
            "araya cevap": "24.03.2026 10:00 tarihinde Defne yazdı:\n> Ne zaman?\nbaşkasının sözü",
            "gönderme tarihi": "Kimden: Defne\nGönderme Tarihi: 24 Mart 2026\n\nbaşkasının sözü",
            "gönderilme tarihi": "Gönderen: Defne\nGönderilme Tarihi: 24 Mart 2026\n\nbaşkasının sözü",
            "bilinmeyen kimden": "Absender: Defne\nGönderilme Tarihi: 24 Mart 2026\n\nbaşkasının sözü",
            "tarih parantezde": "Defne Hoca <defne@okul.example> şunları yazdı (24 Mar 2026 10:00):\nbaşkasının sözü",
            "üç satır": "On Tue, Mar 24, 2026 at 10:00 AM\nDefne Hoca\n<defne@okul.example> wrote:\nbaşkasının sözü",
            "almanca": "Am 24.03.2026 um 10:00 schrieb Defne Hoca <defne@okul.example>:\nbaşkasının sözü",
            "almanca outlook": "Von: Defne\nGesendet: Dienstag, 24. März 2026\nBetreff: Tez\n\nbaşkasının sözü",
            "ursprüngliche": "-----Ursprüngliche Nachricht-----\nbaşkasının sözü",
            "fransızca": "De : Defne\nEnvoyé : mardi 24 mars\nbaşkasının sözü",
            "kime önce": "Kime: Deniz\nKimden: Defne\nbaşkasının sözü",
            "tanınmayan dil": "24.3.2026 kl. 10.00 kirjoitti Defne <defne@okul.example>:\n> başkasının sözü",
            "aynı satırda": "24.03.2026 Defne yazdı: başkasının sözü",
            "yazmış": "Defne Hoca yazmış:\nbaşkasının sözü",
            "apple": "İletilen ileti başlangıcı:\n\nKimden: Defne\nKonu: Tez\n\nbaşkasının sözü",
        }.items():
            with self.subTest(ad):
                self.assertEqual(ayikla("Olur hocam.\n" + kuyruk)[0], "Olur hocam.")
                self.assertEqual(ayikla("Olur hocam.\n\n" + kuyruk)[0], "Olur hocam.")

    def test_isaretsiz_yanit_atlanir_ve_soylenir(self):
        m = "Olur hocam.\n\nbaşkasının işaretsiz sözü"
        k = self.oku(mail(m, konu="Re: Tez"), mail(m, konu="YNT: Tez"), mail("Olur.", konu="AW: Tez"), mail(m, References="<9@o>"), mail(m, In_Reply_To="<9@o>"),
                     mail('<div>Olur hocam.</div><div style="border-left:1px solid">başkasının sözü</div>', html=True, konu="Re: Tez"),
                     mail("İyi çalışmalar dilerim,\nBölümü ekte yolluyorum.\n\n> eski", konu="Re: Tez"))
        self.assertEqual(yazilar(k[0]), ["İyi çalışmalar dilerim,\nBölümü ekte yolluyorum."])
        self.assertIn("6 yanıt ya da iletme maili atlandı", self.uyari[0])

    def test_isaretsiz_yeni_mail_oldugu_gibi_alinir(self):
        for g in ("Merhaba,\nKonu: iade talebi. Ürün kırık geldi, değişim istiyorum.\nSiparişi geçen hafta verdim.",
                  "Toplantı bilgisi:\nTarih: 5 Mart\nSaat: 14:00\nYer: atölye\nHerkesi bekliyoruz.",
                  "Ölçüler aşağıda.\n---\nMasa 180, sandalye 45.\n\nKolay gelsin.", "Kime: herkese\nNot: masa hazır.",
                  "İyi çalışmalar dilerim,\nBölümü ekte yolluyorum.", "Uzun bir açıklama yazıyorum. " * 40):
            self.assertEqual(yazilar(self.oku(mail(g))[0]), [g.strip()])
            self.assertEqual(self.uyari, [])

    def test_html_alintidan_sonrasi_ve_metin_eki(self):
        for h in ("<p>Olur hocam.</p><blockquote>eski</blockquote><p>başkasının sözü</p>",
                  '<div>Olur hocam.</div><hr><div id="divRplyFwdMsg"><p><b>Kimden:</b> Defne</p><p><b>Konu:</b> Tez</p></div><div>başkasının sözü</div>'):
            self.assertEqual(yazilar(self.oku(mail(h, html=True))[0]), ["Olur hocam."])
        m = mail("<p>Olur hocam.</p>", html=True)
        m.add_attachment("başkasının notu", disposition="inline", filename="not.txt")
        ic = mail("başkasının maili", kimden="bora@ornek.com")
        m.add_attachment(ic)
        self.assertEqual(yazilar(self.oku(m)[0]), ["Olur hocam."])

    def test_otomatik_ve_iletilen(self):
        kalan = self.oku(
            mail("Ofis dışındayım.", konu="Otomatik yanıt: Tez"), mail("Yokum.", Auto_Submitted="auto-replied"),
            mail("Bülten", Precedence="bulk"), mail("başkasının uzun metni", konu="Fwd: Teklif"),
            mail("---------- Forwarded message ---------\nFrom: Bora\nDate: dün\n\nbaşkasının metni", konu="Fwd: Teklif"),
            mail("Bilginize hocam.\n\n---------- Yönlendirilen ileti ---------\nGönderen: Bora\n\nbaşkasının metni", konu="İlt: Teklif"))
        self.assertEqual([m[1:3] for m in kalan[0].mesajlar], [("Bilginize hocam.", None)])

    def test_gelen_mail_ustun_sayilmaz_ama_es_olur(self):
        k = self.oku(mail("Kaynakça eksik, tamamlar mısınız?", kimden="defne@okul.example", kime="deniz@ornek.com", Message_ID="<1@o>"),
                     mail("Tamamladım hocam.\n\n> başka eski söz", In_Reply_To="<1@o>", Message_ID="<2@o>"),
                     mail("Tamamladım hocam.\n\n> başka eski söz", In_Reply_To="<1@o>", Message_ID="<2@o>"))
        self.assertEqual([m[1:3] for m in k[0].mesajlar], [("Tamamladım hocam.", "Kaynakça eksik, tamamlar mısınız?")])

    def test_kimliksiz_maillerden_es_uydurulmaz(self):
        k = self.oku(mail("Kaynakça eksik.", kimden="defne@okul.example", kime="deniz@ornek.com"), mail("Bölüm ekte hocam."))
        self.assertIsNone(k[0].mesajlar[0][2])

    def test_html_coklu_alici_tekrarlayan_imza(self):
        k = self.oku(mail("<style>p{}</style><p>Merhaba <b>hocam</b>,</p><p>Ekte.</p><blockquote>eski metin</blockquote>", html=True))
        self.assertNotIn("eski", k[0].mesajlar[0][1])
        self.assertIn("Merhaba hocam,", k[0].mesajlar[0][1])
        self.assertTrue(self.oku(mail("Toplantı notu ekte.", kime="a@o.example, b@o.example"))[0].grup)
        k = self.oku(*[mail(f"{i}. bölüm ekte hocam.\nÇınar Mobilya Atölyesi", tarih=f"Wed, {i} Mar 2026 10:00:00 +0300") for i in range(10, 14)])
        self.assertEqual(yazilar(k[0]), [f"{i}. bölüm ekte hocam." for i in range(10, 14)])

    def test_bozuk_baslik_digerlerini_durdurmaz(self):
        with tempfile.TemporaryDirectory() as k:
            iyi = mail("Ekte hocam.").as_bytes()
            (Path(k) / "a.eml").write_bytes(iyi)
            (Path(k) / "b.eml").write_bytes(b"From: deniz@ornek.com\nTo: <<bozuk\nDate: ???\nMessage-ID: <\nSubject: =?x?q?\n\nmerhaba")
            (Path(k) / "c.eml").write_bytes(iyi.replace(b'charset="utf-8"', b'charset="olmayan"'))
            self.assertEqual(sum(len(y.mesajlar) for y in mail_oku(Path(k), BEN)[0]), 2)


class Jsonl(unittest.TestCase):
    def test_sira_ve_hata(self):
        s = '{"kisi":"Bora","benden":%s,"zaman":"%s","metin":"%s"}'
        (y,), _ = jsonl_oku("\n".join([s % ("true", "2026-03-01T10:05:00Z", "geldim"), s % ("false", "2026-03-01T10:00", "nerdesin")]))
        self.assertEqual(y.mesajlar[0][1:3], ("geldim", "nerdesin"))
        for bozuk in ('{"kisi":"Bora"}', "gizli söz", s % ('"false"', "2026-03-01", "gizli söz"), s % ("true", "dün", "gizli söz")):
            with self.assertRaises(Hata) as h:
                jsonl_oku(bozuk)
            self.assertIn("1. satır", str(h.exception))
            self.assertNotIn("gizli", str(h.exception))


class Metin(unittest.TestCase):
    def test_turkce_harf(self):
        self.assertEqual(sade("İSTANBUL Işık ÇAĞRI"), "istanbul isik cagri")
        self.assertEqual(len(sade("İIıŞğ’â")), 7)
        self.assertEqual(kokler("Sandalyeleri"), kokler("SANDALYE"))

    def test_hitap(self):
        for metin, beklenen in {
            "Hocam merhaba, ekte": {"hocam"}, "tamam ABİ": {"abi"}, "sağ ol abicim": {"abicim"}, "günaydın": set(),
            "Merhaba Defne Hanım,\nekte": {"hanım"}, "canım, yarın gel": {"canım"}, "tamam usta": {"usta"}, "teşekkürler": set(),
            "KANKA geldin mi": {"kanka"}, "olur ustam": {"ustam"}, "Merhaba Selim Bey": {"bey"}, "Sayın Defne Hanım,": {"sayın", "hanım"},
            "ya kanka dün ne oldu": {"kanka"}, "yok kankaaa gelmem": {"kanka"}, "geliyorum knk bekle": {"knk"}, "bro nerdesin": {"bro"},
            # En yakın yanlışlar: hitap değil, söz edilen kişi ya da başka anlam.
            "hocama sordum": set(), "abime söyledim": set(), "canım sıkıldı": set(), "kankamla gittik": set(), "annem geldi": set(),
            "Selin Hanım aradı": set(), "usta geldi mi": set(), "hala gelmedi": set(), "Hocam'a sor": set(),
            "Tuna Bora Defne": set(), "bugün hocam yoktu orada": set(),
        }.items():
            with self.subTest(metin):
                self.assertEqual(hitaplar(metin), beklenen)

    def test_emoji(self):
        self.assertTrue(EMOJI.search("olur 👍🏽") and EMOJI.search("❤️") and EMOJI.search("🇹🇷"))
        self.assertFalse(EMOJI.search("2 kişi :) ₺ © → 1️".replace("\ufe0f", "")))

    def test_maske(self):
        for metin, beklenen in {
            "12.03.2026'da gel": "[tarih]'da gel", "12 Mart 2026 olsun": "[tarih] olsun", "5 mayısta": "[tarih]",
            "3-5 Ekim arası": "[tarih] arası", "perşembe günü": "[tarih]", "PAZARTESİ gelirim": "[tarih] gelirim",
            "14:30'da evdeyim": "[saat]'da evdeyim", "saat 5 gibi": "saat [saat] gibi", "8 buçukta": "[saat]",
            "saat 14.30": "saat [saat]", "5'te orada": "[saat] orada" , "2:30 PM olur": "[saat] olur",
            "8.500 TL'yi attım": "[tutar]'yi attım", "₺1.200": "[tutar]", "500-600 lira": "[tutar]", "15 bine bıraktı": "[tutar] bıraktı",
            "beş yüz lira": "[tutar]", "40 euroya": "[tutar]", "1500tl": "[tutar]",
            "0500 000 00 00 ara": "[telefon] ara", "+90 (500) 000 00 00": "[telefon]", "05000000000": "[telefon]",
            "444 0 000": "[telefon]", "+49 151 00000000": "[telefon]",
            "TR00 0000 0000 0000 0000 0000 00": "[iban]", "tr000000000000000000000000": "[iban]",
            "https://ornek.com/a?b=1.": "[bağlantı].", "www.ornek.com": "[bağlantı]", "ornek.com.tr de var": "[bağlantı] de var",
            "deniz@ornek.com'a at": "[mail]'a at", "takip no KRG1234567": "takip no [numara]", "kart 4000 0000 0000 0000": "kart [numara]",
            "adres Çınar Mah. 5. Sok. No:12 D:3 Kadıköy/İstanbul": "adres [adres]", "Çınar Caddesi üstünde": "[adres] üstünde",
            "saat üçte gel": "saat [saat] gel", "saat dokuz buçukta": "saat [saat]", "15 Şub olsun": "[tarih] olsun", "3 Ara 2026": "[tarih]",
            "on beş bin olur": "[tutar] olur", "2 milyon verdi": "[tutar] verdi", "Gül Sokak 12/4": "[adres]", "gül sokak 12/4": "[adres]",
            "Çınar Mah. Gül Sok. 12": "[adres]", "0500 00 00 000": "[telefon]", "500 00 00 000": "[telefon]", "34 ABC 123 geldi": "[plaka] geldi",
            "06abc12": "[plaka]", "34 abc 123": "[plaka]", "@tunausta yazdı": "[kullanıcı] yazdı", "şifre 4821": "şifre [şifre]", "kodu: 4821 gir": "kodu: [şifre] gir",
            "parola=kedicik": "parola=[şifre]", "4821 kodu ile": "[şifre] kodu ile", "00 0000 0000 0000 0000 0000 00": "[iban]",
            "000000000000000000000000": "[iban]",
            "ÇINAR MAHALLESİ NO 4": "[adres]", "No:5 Kat:2 Daire:7": "[adres]",
        }.items():
            with self.subTest(metin):
                self.assertEqual(maskele(metin), beklenen)

    def test_maskelenmeyen_yakinlar(self):
        for metin in ("2 kişi geliyoruz", "3 sandalye 1 masa", "2 saat sürer", "3.5 metre", "180'e 90", "5 bin adım attım",
                      "10'da 1", "2 buçuk metre", "ara sokak karanlık", "fişi prize sok", "bizim mahalle güzel", "2. kat boyası",
                      "pazara gidiyorum", "lira değer kaybetti", "geldim.sonra gittim", "%20 fazla", "16:9 ekran", "bin kere söyledim",
                      "saat 2 tane aldım", "1. bölüm bitti", "ve/veya", "No problem",
                      "Cuma abi geldi", "2 bin parça", "masa no 5 kat 2", "10 ve 20 olsun", "20 x 30", "saat bir türlü geçmedi", "kod 2 satır",
                      "5 ara verdik", "iki bin kişi", "15 gün 20 gece", "20 li 30", "15 yaş 40", "sokak 12 metre"):
            with self.subTest(metin):
                self.assertEqual(maskele(metin), metin)


class KayitDosyasi(unittest.TestCase):
    def test_acilinca_dosya_degismez(self):
        """Windows metin kipi dosya sonundaki 0x1A baytını siler; veritabanı o anda bozulur."""
        from unittest import mock
        from yansi import depo
        with tempfile.TemporaryDirectory() as k, mock.patch.object(depo, "klasor", lambda: Path(k)):
            depo.ac().close()
            dosya = Path(k) / "yansi.db"
            once = dosya.read_bytes()[:-1] + b"\x1a"
            dosya.write_bytes(once)
            with mock.patch.object(depo.sqlite3, "connect", side_effect=RuntimeError):
                self.assertRaises(RuntimeError, depo.ac)
            self.assertEqual(dosya.read_bytes(), once)


class Komut(unittest.TestCase):
    def setUp(self):
        self._k = tempfile.TemporaryDirectory()
        self.addCleanup(self._k.cleanup)
        self.k = Path(self._k.name)
        self.veri = self.k / "veri"

    def y(self, *arg, girdi=None, kod=0):
        s = subprocess.run([sys.executable, "-m", "yansi", *arg], input=girdi, capture_output=True, encoding="utf-8",
                           cwd=KOK, env={**os.environ, "YANSI_VERI": str(self.veri)})
        self.assertEqual(s.returncode, kod, s.stderr)
        self.assertNotIn("Traceback", s.stderr)
        return s.stdout if kod == 0 else s.stderr

    def paket(self, *arg, **k):
        return json.loads(self.y("hazirla", *arg, "--json", **k))

    def girdi(self, **k):
        (self.k / "girdi.json").write_text(json.dumps(k), encoding="utf-8")  # ascii kaçışlı: yarım emoji de yazılabilir
        return "--girdi", str(self.k / "girdi.json")

    def jsonl(self, kayitlar, ad="m.jsonl"):
        (self.k / ad).write_text("\n".join(json.dumps(dict(zip(("kisi", "benden", "zaman", "metin"), r)), ensure_ascii=False)
                                           for r in kayitlar), encoding="utf-8")
        self.y("ogren", str(self.k / ad))

    def konusma(self, kisi, n, metin="iş tamam {i}", gun=1):
        return [(kisi, True, f"2026-03-{gun:02}T{i // 60:02}:{i % 60:02}", metin.format(i=i)) for i in range(n)]

    def ornek(self):
        self.y("ogren", "ornek/WhatsApp Sohbeti - Tuna Usta.txt", "--ben", "Deniz Arda")

    def test_sozlesme_alanlari(self):
        self.ornek()
        p = self.paket("--kisi", "Tuna Usta", "--amac", "hatirlatma")
        self.assertEqual(list(p), ["surum", "kisi", "kume", "kume_onayli", "sinirlar", "aliskanlik", "ornekler", "kaynak", "uyari"])
        self.assertEqual(list(p["sinirlar"]), ["ortanca_uzunluk", "p80_uzunluk", "mesaj_sayisi"])
        self.assertEqual(list(p["aliskanlik"]), ["hitap", "emoji_orani", "buyuk_harf_orani"])
        self.assertEqual((p["surum"], p["kaynak"]), (1, "kisi"))
        self.assertLessEqual(len(p["ornekler"]), 8)
        for o in p["ornekler"]:
            self.assertEqual(list(o), ["gelen", "cevap"])
        self.assertIn("ustam", p["aliskanlik"]["hitap"])
        self.assertIn("ne durumda", " ".join(o["cevap"] for o in p["ornekler"][:3]))
        duz = json.dumps(p, ensure_ascii=False)
        for bilgi in ("14:30", "8.500", "Çınar", "12 Mart"):
            self.assertNotIn(bilgi, duz)

    def test_benzer_ornek_once_ve_girdiden(self):
        self.ornek()
        p = self.paket(*self.girdi(kisi="tuna", gelen="vernikler MAT mı olsun $(echo x) `ls` \"tırnak\"\nYANSI_SON\n==="))
        self.assertIn("mat olsun", p["ornekler"][0]["cevap"])

    def test_cift_yukleme_ve_ust_uste_binen_dosya(self):
        self.ornek()
        once = self.y("kisiler")
        self.assertIn("0 yeni mesaj", self.y("ogren", "ornek/WhatsApp Sohbeti - Tuna Usta.txt"))
        self.assertEqual(once, self.y("kisiler"))
        k = self.konusma("Bora", 3) + [("Bora", True, "2026-03-01T00:02", "iş tamam 2")]  # aynı dakikada iki kez
        self.jsonl(k)
        self.jsonl(k + self.konusma("Bora", 2, "yeni {i}", 2), "uzun.jsonl")
        self.assertIn("     6  Bora", self.y("kisiler"))

    def test_az_veri_zinciri(self):
        self.jsonl(self.konusma("Bora", 3, "geldim {i}") + self.konusma("Ege", 14, "kısa {i}") + self.konusma("Selim Bey", 20, "epey uzun bir mesaj {i}"))
        p = self.paket("--kisi", "Bora")
        self.assertEqual((p["kaynak"], p["sinirlar"]["mesaj_sayisi"]), ("genel", 37))
        self.assertIn("yalnız 3 mesaj", p["uyari"][0])
        self.y("kume", "Bora", "arkadas")
        self.y("kume", "Ege", "ARKADAŞ")
        p = self.paket("--kisi", "Bora")
        self.assertEqual((p["kaynak"], p["kume"], p["kume_onayli"], p["sinirlar"]["mesaj_sayisi"]), ("kume", "arkadaş", True, 17))
        self.assertTrue(p["ornekler"][0]["cevap"].startswith("geldim"))
        self.assertTrue(any("başka kişilere" in u for u in p["uyari"]))
        self.assertEqual(self.paket("--kisi", "Selim Bey")["uyari"], [])

    def test_baskasina_kullanilan_hitap_tasinmaz(self):
        self.ornek()
        self.y("ogren", "ornek/mesajlar.jsonl")
        self.assertEqual(self.paket("--kisi", "Defne Hoca")["aliskanlik"]["hitap"], ["hocam"])
        self.assertEqual(self.paket("--kisi", "Kargo Destek")["aliskanlik"]["hitap"], [])
        p = self.paket("--kisi", "Defne Hoca", "--gelen", "ne zaman biter")
        self.assertIn("hocam", p["ornekler"][0]["cevap"].lower())

    def test_on_bes_siniri(self):
        self.jsonl(self.konusma("Bora", 14) + self.konusma("Ege", 15))
        self.assertEqual(self.paket("--kisi", "Bora")["kaynak"], "genel")
        self.assertEqual(self.paket("--kisi", "Ege")["kaynak"], "kisi")

    def test_bilinmeyen_ve_belirsiz_kisi(self):
        self.jsonl(self.konusma("Tuna Usta", 3) + self.konusma("Tuna Kaptan", 3))
        p = self.paket("--kisi", "Tuna")
        self.assertEqual((p["kaynak"], p["kume"]), ("genel", None))
        self.assertIn("2 kişi", p["uyari"][0])
        self.assertIn("kayıtlı değil", self.paket("--kisi", "Yok Biri")["uyari"][0])
        self.y("profil", "Yok Biri", kod=1)

    def test_odunc_ornek_yalniz_onayli_kumeden_ve_gelensiz(self):
        k = []
        for i in range(20):
            k += [("Ege", False, f"2026-03-01T10:{i:02}", f"sır soru {i}"), ("Ege", True, f"2026-03-01T10:{i:02}", f"Selim'e selam, boraya da {i} kanka")]
        self.jsonl(k + self.konusma("Bora", 2, "kanka geldim {i}") + self.konusma("Selim", 1))
        def ornekler():
            return json.dumps(self.paket("--kisi", "Bora", "--gelen", "sır soru")["ornekler"], ensure_ascii=False)
        p = self.paket("--kisi", "Bora")
        self.assertEqual((p["kaynak"], p["kume_onayli"], p["sinirlar"]["mesaj_sayisi"]), ("kume", False, 22))
        self.assertNotIn("selam", ornekler())  # iki taraf da tahmin
        self.assertIn("geldim", ornekler())
        self.y("kume", "Bora", "arkadaş")
        self.assertNotIn("selam", ornekler())  # ödünç veren hâlâ tahmin
        self.y("kume", "Ege", "arkadaş")
        self.assertIn("[kişi]'e selam, [kişi] da", ornekler())
        self.assertNotIn("sır", ornekler())
        self.assertEqual(self.paket("--kisi", "Selim")["ornekler"], [{"gelen": None, "cevap": "iş tamam 0"}])  # genel profil
        self.assertEqual(self.paket("--kisi", "Yok Biri")["ornekler"], [])

    def test_uzun_ornekte_numara_yarim_kalmaz(self):
        self.jsonl([("Bora", True, "2026-03-01T10:00", "a" * 791 + " 0500 000 00 00")])
        self.assertNotIn("0500", self.paket("--kisi", "Bora")["ornekler"][0]["cevap"])

    def test_mail_ve_mesaj_ayri(self):
        self.jsonl(self.konusma("Defne Hoca", 20, "olur hocam"))
        (self.k / "m.eml").write_bytes(mail("Hocam merhaba,\n\n" + "Uzun bir açıklama yazıyorum. " * 10).as_bytes())
        self.y("ogren", str(self.k / "m.eml"), "--ben", "deniz@ornek.com")
        p = self.paket("--kisi", "defne@okul.example")
        self.assertEqual((p["kisi"], p["sinirlar"]["mesaj_sayisi"]), ("Defne Hoca", 20))
        self.assertIn("hem mesaj hem mail", p["uyari"][0])
        self.assertEqual(self.paket("--kisi", "Defne Hoca", "--kanal", "mail")["sinirlar"]["mesaj_sayisi"], 1)

    def test_duzelt_one_cikar(self):
        self.ornek()
        g = self.girdi(kisi="Tuna Usta", gelen="Cila mat mı atılsın\n===\nsatır", son="mat olsun ustam, güzel durur")
        self.y("duzelt", *g)
        g = self.girdi(kisi="Tuna Usta", gelen="Cila mat mı atılsın\n===\nsatır", son="mat olsun ustam, güzel durur")
        self.assertIn("zaten", self.y("duzelt", *g))
        self.assertEqual(self.paket("--kisi", "Tuna Usta", "--gelen", "cila mat mı olsun")["ornekler"][0],
                         {"gelen": "Cila mat mı atılsın\n===\nsatır", "cevap": "mat olsun ustam, güzel durur"})
        self.assertIn("son", self.y("duzelt", "--kisi", "Tuna Usta", kod=1))

    def test_girdi_hatalari(self):
        self.ornek()
        (self.k / "b.json").write_text("gizli söz", encoding="utf-8")
        self.assertNotIn("gizli", self.y("hazirla", "--girdi", str(self.k / "b.json"), kod=1))
        self.y("hazirla", *self.girdi(kisi=5), kod=1)
        self.y("hazirla", *self.girdi(gelen="a"), kod=1)
        self.y("hazirla", "--girdi", str(self.k / "yok.json"), kod=1)
        self.y("kume", *self.girdi(kisi="Tuna $(x) Usta", kume="iş"), kod=1)
        self.assertFalse((self.k / "girdi.json").exists())  # tanınan girdi, komut hata verse de silinir
        self.assertIn("onaylı", self.y("kume", *self.girdi(kisi="Tuna Usta", kume="müşteri")))
        self.assertFalse((self.k / "girdi.json").exists())
        self.assertTrue((self.k / "b.json").exists())  # yanlışlıkla verilmiş başka dosya silinmez
        (self.k / "not.json").write_text('{"baslik": "tez notum"}', encoding="utf-8")
        self.assertIn("silinmedi", self.y("hazirla", "--girdi", str(self.k / "not.json"), kod=1))
        self.assertTrue((self.k / "not.json").exists())

    def test_duzelt_ve_yukleme_ciftlemez(self):
        simdi = datetime.now().strftime("%Y-%m-%dT%H:%M")
        k = [("Bora", False, simdi, "selam"), ("Bora", False, simdi, "geliyor musun"), ("Bora", True, simdi, "geliyorum."), ("Bora", True, simdi, "yoldayım"),
             ("Bora", False, simdi, "ne yapayım"), ("Bora", True, simdi, "tamam"), ("Bora", False, simdi, "beklerim"), ("Bora", True, simdi, "tamam")]
        self.y("duzelt", "--kisi", "Bora", "--gelen", "geliyor musun", "--son", "Geliyorum.\nyoldayım")
        self.jsonl(k)
        self.jsonl(k)
        self.assertIn("     3  Bora", self.y("kisiler"))
        self.y("duzelt", "--kisi", "Bora", "--gelen", "ne yapayım", "--son", "tamam")  # yalnız o "tamam" düzeltme olur
        self.jsonl(k)
        self.assertIn("     3  Bora", self.y("kisiler"))
        self.y("duzelt", "--kisi", "Bora", "--gelen", "bambaşka soru", "--son", "tamam")
        self.assertIn("     4  Bora", self.y("kisiler"))

    def test_belirsiz_tarih_ve_imza_ciftlemez(self):
        d = self.k / "s.txt"
        d.write_text("3/5/26, 14:05 - Tuna: a\n3/5/26, 14:06 - Deniz Arda: olur", encoding="utf-8")
        self.assertIn("gün-ay", self.y("ogren", str(d), "--ben", "Deniz Arda"))
        d.write_text(d.read_text() + "\n3/25/26, 14:06 - Deniz Arda: tamam", encoding="utf-8")
        self.assertIn("1 yeni mesaj, 1 zaten", self.y("ogren", str(d)))
        import sqlite3
        with sqlite3.connect(self.veri / "yansi.db") as db:
            self.assertEqual(db.execute("SELECT zaman FROM mesaj ORDER BY zaman").fetchall(), [("2026-03-05T14:06",), ("2026-03-25T14:06",)])
        db.close()
        m = self.k / "m"
        m.mkdir()
        for i in range(1, 6):
            (m / f"{i}.eml").write_bytes(mail(f"{i}. bölüm ekte hocam.\nÇınar Atölyesi", tarih=f"Wed, {i} Mar 2026 10:00:00 +0300").as_bytes())
            if i in (1, 5):  # Tek mailde imza tanınmaz, beş mailde tanınır.
                self.y("ogren", str(m), "--ben", "deniz@ornek.com")
        self.assertIn("     5  Defne Hoca", self.y("kisiler"))

    def test_yanlis_ben_geri_alinir(self):
        d = "ornek/WhatsApp Sohbeti - Tuna Usta.txt"
        self.assertNotIn("Uyarı", self.y("ogren", d, "--ben", "Tuna Usta"))
        self.assertIn("deniz arda, tuna usta", self.y("ogren", "ornek/mesajlar.jsonl", "--ben", "Deniz Arda"))
        self.assertIn("tuna usta", self.y("ben"))
        self.assertIn("sil", self.y("ben", "--sil", "TUNA USTA"))
        self.assertEqual(self.y("ben").strip(), "deniz arda")
        self.assertNotIn("Deniz", self.y("kisiler"))
        self.assertNotIn("Tabla bitti".encode(), (self.veri / "yansi.db").read_bytes())
        self.y("ogren", d)
        self.assertIn("    15  Tuna Usta", self.y("kisiler"))
        self.assertIn("mat olsun", self.paket("--kisi", "Tuna Usta", "--gelen", "mat mı atalım")["ornekler"][0]["cevap"])
        self.y("ben", "--sil", "yok", kod=1)

    @unittest.skipIf(sys.platform == "win32", "POSIX izinleri")
    def test_yarim_emoji_izinsiz_dosya_ve_klasor_izni(self):
        self.veri.mkdir(mode=0o755)
        self.veri.chmod(0o755)
        (self.k / "e.jsonl").write_text('{"kisi":"Bora","benden":true,"zaman":"2026-03-01T10:00","metin":"olur \\ud83d"}', encoding="utf-8")
        self.y("ogren", str(self.k / "e.jsonl"))
        self.assertEqual(self.paket(*self.girdi(kisi="Bora", gelen="a \ud83d"))["ornekler"][0]["cevap"], "olur")
        self.assertEqual(stat.S_IMODE(self.veri.stat().st_mode), 0o755)
        if os.geteuid():  # root her dosyayı okur
            (self.k / "e.jsonl").chmod(0)
            self.assertIn("iznin", self.y("ogren", str(self.k / "e.jsonl"), kod=1))

    def test_hatirlatma_kisa_rica_one(self):
        k = [("Bora", True, f"2026-03-{g:02}T10:00", m) for g, m in enumerate(
            ["tamam"] * 14 + ["masa ne durumda haber verir misin", "faturayı atar mısın", "hafta sonu denize gittik çok güzeldi unutamam " * 6,
                              "bugün hava güzel", "dün maç izledim"], 1)]
        self.jsonl(k)
        o = [x["cevap"] for x in self.paket("--kisi", "Bora", "--amac", "hatirlatma")["ornekler"]]
        self.assertEqual(o[:2], ["masa ne durumda haber verir misin", "faturayı atar mısın"])
        self.assertNotIn("denize", " ".join(o[:4]))

    def test_unutulan_ad_kalanlarda_gorunmez(self):
        self.jsonl(self.konusma("Bora Kaya", 2) + self.konusma("Ege", 20, "Borayla konuştum, BORA KAYA geldi, bora kaya'ya da söyle {i}"))
        self.y("unut", "Bora Kaya")
        ham = (self.veri / "yansi.db").read_bytes().lower()
        self.assertNotIn(b"bora", ham)
        self.assertIn("[kişi] konuştum, [kişi] geldi, [kişi]'ya da söyle", self.paket("--kisi", "Ege")["ornekler"][0]["cevap"])

    def test_unut_siradan_sozcugu_bozmaz(self):
        self.jsonl(self.konusma("Kargo Destek", 1) + self.konusma("Umut", 1) + self.konusma("Ege", 15, "kargoyu iade ettim, umutla bekliyorum, Umut'a sor {i}"))
        self.y("unut", "Kargo Destek")
        self.y("unut", "Umut")
        self.assertIn("kargoyu iade ettim, umutla bekliyorum, [kişi]'a sor", self.paket("--kisi", "Ege")["ornekler"][0]["cevap"])

    def test_kisiler_hazir_kume_satiri(self):
        self.jsonl(self.konusma("Ege", 3) + self.konusma("Bora'nın $(x)", 3, "kanka {i}"))
        s = self.y("kisiler")
        self.assertIn("yansi kume Ege KÜME", s)
        self.assertIn("""yansi kume 'Bora'"'"'nın $(x)' arkadaş""", s)

    def test_unut_iz_birakmaz(self):
        self.jsonl(self.konusma("Bora", 400, "gizlikelime {i} " + "x" * 200) + self.konusma("Ege", 2))
        db = self.veri / "yansi.db"
        self.assertIn(b"gizlikelime", db.read_bytes())
        self.y("unut", "bor", kod=1)
        self.y("unut", "BORA")
        ham = db.read_bytes()
        self.assertNotIn(b"gizlikelime", ham)
        self.assertNotIn("Bora".encode(), ham)
        self.assertIn("Ege", self.y("kisiler"))
        self.y("unut", kod=1)
        self.y("unut", "--hepsi")
        self.assertEqual(list(self.veri.iterdir()), [])

    @unittest.skipIf(sys.platform == "win32", "POSIX izinleri")
    def test_izinler(self):
        self.ornek()
        self.assertEqual(stat.S_IMODE(self.veri.stat().st_mode), 0o700)
        self.assertEqual([stat.S_IMODE(f.stat().st_mode) for f in self.veri.iterdir()], [0o600])

    def test_kume_tahmini(self):
        self.jsonl(self.konusma("Annem", 3) + self.konusma("Bora", 3, "kanka geldim {i}") + self.konusma("Defne", 3, "hocam ekte {i}")
                   + self.konusma("Ege", 3, "tamamdır {i}"))
        s = self.y("kisiler")
        for beklenen in ("Annem  [aile (tahmin)]", "Bora  [arkadaş (tahmin)]", "Defne  [resmî (tahmin)]", "Ege  [belirsiz]"):
            self.assertIn(beklenen, s)
        self.y("kume", "Bora", "iş")
        self.jsonl(self.konusma("Bora", 3, "kanka yine {i}", 2))
        self.assertIn("Bora  [iş]", self.y("kisiler"))
        self.y("kume", "Bora", "komşu", kod=1)

    def test_bos_ve_yanlis_kullanim(self):
        self.assertIn("Önce", self.y("hazirla", "--kisi", "Bora", kod=1))
        self.assertIn("bulunamadı", self.y("ogren", "yok.txt", kod=1))
        self.assertIn("kisi", self.y("hazirla", kod=1))
        self.assertIn("Komut eksik", self.y("olmayan", kod=2))
        self.assertIn("--ben", self.y("ogren", "ornek/WhatsApp Sohbeti - Tuna Usta.txt", kod=1))

    def test_on_bin_mesaj_hizi(self):
        kayit = []
        for i in range(10000):
            kisi = f"Kişi{i % 40}"
            zaman = f"2026-{1 + i // 900:02}-{1 + i // 40 % 28:02}T{i % 24:02}:{i % 60:02}"
            kayit += [(kisi, False, zaman, f"masa {i} ne zaman biter, kargo geldi mi"), (kisi, True, zaman, f"hocam {i} yarın bakarım, haber veririm")]
        self.jsonl(kayit)
        for arg in (["--amac", "hatirlatma"], ["--gelen", "kargo ne zaman gelir"]):
            t = time.perf_counter()
            p = self.paket("--kisi", "Kişi1", *arg)
            sure = time.perf_counter() - t
            print(f"\n10.000 mesaj, {arg[0]}: {sure:.2f} sn", file=sys.stderr)
            self.assertEqual(p["kaynak"], "kisi")
            self.assertLess(sure, 2)


if __name__ == "__main__":
    unittest.main()
