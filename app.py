"""Website pengunduh video Facebook.

Lokal:   pip install -r requirements.txt   lalu   python app.py
Hosting: gunicorn app:app --workers 1 --threads 8
(Harus 1 worker, karena status unduhan disimpan di memori.)
"""
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from flask import Flask, abort, jsonify, request, send_file

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 4096
log = logging.getLogger("fbweb")

SIMPAN = Path(tempfile.gettempdir()) / "fb_web"
DOMAIN = ("facebook.com", "fb.watch", "fb.com")
KUALITAS = ("max", "1080", "720", "480", "audio")
BATAS_UKURAN = 300 * 1024 * 1024
BATAS_PROSES = 2                  # unduhan bersamaan
BATAS_IP, BATAS_TOTAL = 5, 30     # permintaan per JENDELA
JENDELA = 600                     # detik
UMUR_FILE = 1800                  # detik

tugas = {}      # id -> status
riwayat = []    # (waktu, ip)
kunci = threading.Lock()


class TerlaluBesar(Exception):
    pass


def cari_ffmpeg():
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        return None


def link_valid(link):
    if len(link) > 2000:
        return False
    try:
        u = urlparse(link)
        host = (u.hostname or "").lower()
    except ValueError:
        return False
    return u.scheme in ("http", "https") and any(
        host == d or host.endswith("." + d) for d in DOMAIN
    )


def pesan_error(err):
    teks = str(err).lower()
    if any(k in teks for k in ("log in", "login", "private", "registered users", "cookies")):
        return "Video ini privat atau butuh login. Hanya video publik yang bisa diambil."
    if any(k in teks for k in ("403", "429", "rate-limit", "blocked")):
        return "Facebook sedang menolak server ini. Coba lagi beberapa menit lagi."
    if any(k in teks for k in ("404", "unsupported url", "not available", "no video")):
        return "Video tidak ditemukan. Cek linknya, pastikan menuju ke satu video."
    return "Video tidak bisa diambil. Coba lagi, atau yt-dlp di server perlu diperbarui."


def proses(kode, link, kualitas):
    folder = SIMPAN / kode
    ukuran = {}

    def pantau(d):
        ukuran[d.get("filename")] = d.get("downloaded_bytes") or 0
        if sum(ukuran.values()) > BATAS_UKURAN:
            raise TerlaluBesar
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        persen = min(100, int(ukuran[d.get("filename")] * 100 / total)) if total else None
        tugas[kode].update(persen=persen, bagian=len(ukuran))

    try:
        folder.mkdir(parents=True)
        ffmpeg = cari_ffmpeg()
        opsi = {
            "format": "bv*+ba/b" if ffmpeg else "b",
            "format_sort": ["res" if kualitas in ("max", "audio") else f"res:{kualitas}",
                            "vcodec:h264", "br"],
            "merge_output_format": "mp4",
            "outtmpl": str(folder / "%(title).50s [%(id)s].%(ext)s"),
            "windowsfilenames": True,
            "noplaylist": True,
            "playlist_items": "1",
            "socket_timeout": 30,
            "progress_hooks": [pantau],
            "quiet": True,
            "noprogress": True,
        }
        if ffmpeg:
            opsi["ffmpeg_location"] = ffmpeg
        if kualitas == "audio":
            if not ffmpeg:
                raise RuntimeError("ffmpeg tidak ada")
            opsi["format"] = "ba/b"
            opsi["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]

        with yt_dlp.YoutubeDL(opsi) as ydl:
            info = ydl.extract_info(link, download=True)
        if info.get("entries") is not None:
            info = next(iter(info["entries"]))
        hasil = Path(info["requested_downloads"][0]["filepath"])
        if hasil.stat().st_size > BATAS_UKURAN:
            raise TerlaluBesar
        lebar, tinggi = info.get("width"), info.get("height")
        keterangan = "audio" if kualitas == "audio" else (
            f"{lebar}x{tinggi}" if lebar and tinggi else "")
        tugas[kode].update(status="selesai", file=hasil, keterangan=keterangan, waktu=time.time())
    except Exception as err:  # apa pun errornya, status tidak boleh menggantung
        log.warning("Gagal %s: %r", kode, err)
        shutil.rmtree(folder, ignore_errors=True)
        pesan = (f"Video lebih besar dari {BATAS_UKURAN // 1048576} MB. Pilih kualitas lebih rendah."
                 if isinstance(err, TerlaluBesar) else pesan_error(err))
        tugas[kode].update(status="gagal", pesan=pesan, waktu=time.time())


def bersihkan():
    batas = time.time() - UMUR_FILE
    with kunci:
        for kode, t in list(tugas.items()):
            if t["status"] != "jalan" and t["waktu"] < batas:
                del tugas[kode]
        if SIMPAN.exists():
            for folder in SIMPAN.iterdir():
                if folder.name not in tugas and folder.stat().st_mtime < batas:
                    shutil.rmtree(folder, ignore_errors=True)


def pembersih():
    while True:
        try:
            bersihkan()
        except OSError as err:
            log.warning("Pembersihan gagal: %r", err)
        time.sleep(300)


threading.Thread(target=pembersih, daemon=True).start()

HALAMAN = """<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Unduh Video Facebook</title>
<style>
:root{color-scheme:light dark;--latar:#e9eef6;--teks:#10213a;--kotak:#fff;--aksen:#1456d9;--garis:#9fb0c9}
@media (prefers-color-scheme:dark){:root{--latar:#0e1726;--teks:#e6edf8;--kotak:#172338;--aksen:#4c86f0;--garis:#3b4d6d}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:var(--latar);color:var(--teks);font:16px/1.5 "Trebuchet MS",system-ui,sans-serif}
main{width:100%;max-width:560px}
h1{font-size:2rem;line-height:1.15;margin:0 0 8px}
.layar{aspect-ratio:16/9;margin:24px 0 12px;border-radius:6px;background:var(--kotak);border:2px dashed var(--garis);display:grid;place-items:center;padding:16px;text-align:center}
video{width:100%;height:100%;min-height:0;object-fit:contain}
.layar.isi{padding:0;border-style:solid;background:#000;overflow:hidden}
progress{width:100%;accent-color:var(--aksen)}
input,select,button,.simpan{width:100%;padding:14px;border-radius:6px;font:inherit;margin-top:10px}
input,select{background:var(--kotak);color:var(--teks);border:2px solid var(--garis)}
button,.simpan{background:var(--aksen);color:#fff;border:0;font-weight:bold;cursor:pointer;display:block;text-align:center;text-decoration:none}
button:disabled{opacity:.6;cursor:wait}
:focus-visible{outline:3px solid var(--aksen);outline-offset:2px}
details{margin-top:20px}
[hidden]{display:none}
</style>
</head>
<body>
<main>
<h1>Unduh video Facebook</h1>
<p>Tempel link video publik, pilih kualitas, lalu simpan.</p>
<div class="layar" id="layar" aria-live="polite">Video Anda akan tampil di sini.</div>
<progress id="bar" max="100" hidden></progress>
<form id="form">
<input id="link" type="url" required placeholder="https://www.facebook.com/..." aria-label="Link video Facebook">
<select id="kualitas" aria-label="Kualitas">
<option value="max">Tertinggi yang tersedia</option>
<option value="1080">Full HD (1080p)</option>
<option value="720">HD (720p)</option>
<option value="480">Hemat kuota (480p)</option>
<option value="audio">Audio saja (M4A)</option>
</select>
<button id="tombol">Ambil video</button>
</form>
<a class="simpan" id="simpan" hidden>Simpan file</a>
<details><summary>Cara pakai dan privasi</summary>
<p>Di Facebook, pilih Bagikan lalu Salin tautan. Tempel di atas. Unduh hanya video milik Anda atau yang diizinkan pemiliknya.</p>
<p>File di server dihapus otomatis sekitar 30 menit kemudian. Alamat IP disimpan sementara di memori untuk membatasi permintaan.</p>
</details>
</main>
<script>
const $ = id => document.getElementById(id);
const jeda = ms => new Promise(r => setTimeout(r, ms));
async function panggil(url, opsi) {
  let res, data;
  try { res = await fetch(url, opsi); data = await res.json(); }
  catch { throw new Error("Server tidak merespons. Coba lagi."); }
  if (!res.ok) throw new Error(data.pesan);
  return data;
}
$("form").onsubmit = async e => {
  e.preventDefault();
  $("tombol").disabled = true;
  $("simpan").hidden = true;
  $("bar").hidden = false;
  $("bar").removeAttribute("value");
  $("layar").className = "layar";
  $("layar").textContent = "Mencari video...";
  try {
    const { id } = await panggil("/ambil", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({link: $("link").value.trim(), kualitas: $("kualitas").value})});
    let t, gagal = 0;
    while (true) {
      await jeda(1000);
      try { t = await panggil("/status/" + id); gagal = 0; }
      catch (err) { if (++gagal > 4) throw err; continue; }
      if (t.status !== "jalan") break;
      if (t.persen != null) {
        $("bar").value = t.persen;
        $("layar").textContent = "Mengunduh bagian " + t.bagian + ": " + t.persen + "%";
        if (t.persen === 100) $("layar").textContent = "Memproses file...";
      }
    }
    if (t.status === "gagal") throw new Error(t.pesan);
    const v = document.createElement("video");
    v.controls = true;
    v.playsInline = true;
    v.src = "/file/" + id;
    $("layar").className = "layar isi";
    $("layar").replaceChildren(v);
    $("simpan").href = "/file/" + id + "?unduh=1";
    $("simpan").textContent = "Simpan file" + (t.keterangan ? " (" + t.keterangan + ")" : "");
    $("simpan").hidden = false;
  } catch (err) {
    $("layar").textContent = err.message;
  }
  $("bar").hidden = true;
  $("tombol").disabled = false;
};
</script>
</body>
</html>"""


@app.get("/")
def beranda():
    return HALAMAN


@app.post("/ambil")
def ambil():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(pesan="Permintaan tidak valid."), 400
    link = str(data.get("link", "")).strip()
    kualitas = str(data.get("kualitas", "max"))
    if not link_valid(link) or kualitas not in KUALITAS:
        return jsonify(pesan="Masukkan link video Facebook yang benar."), 400

    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
    with kunci:
        sekarang = time.time()
        riwayat[:] = [r for r in riwayat if sekarang - r[0] < JENDELA]
        if len(riwayat) >= BATAS_TOTAL or sum(r[1] == ip for r in riwayat) >= BATAS_IP:
            return jsonify(pesan="Terlalu banyak permintaan. Coba lagi dalam 10 menit."), 429
        if sum(t["status"] == "jalan" for t in tugas.values()) >= BATAS_PROSES:
            return jsonify(pesan="Server sedang penuh. Coba lagi sebentar lagi."), 503
        riwayat.append((sekarang, ip))
        kode = uuid.uuid4().hex
        tugas[kode] = {"status": "jalan", "persen": None, "bagian": 1, "waktu": sekarang}
    threading.Thread(target=proses, args=(kode, link, kualitas), daemon=True).start()
    return jsonify(id=kode), 202


@app.get("/status/<kode>")
def status(kode):
    t = tugas.get(kode)
    if not t:
        return jsonify(pesan="Proses hilang, mungkin server baru dimulai ulang. Coba lagi."), 404
    return jsonify({k: v for k, v in t.items() if k not in ("file", "waktu")})


@app.get("/file/<kode>")
def berkas(kode):
    t = tugas.get(kode)
    if not t or t["status"] != "selesai" or not t["file"].is_file():
        abort(404)
    return send_file(t["file"], as_attachment="unduh" in request.args, conditional=True)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), threaded=True)
