#!/usr/bin/env python3
"""Pengunduh video Facebook dengan kualitas tertinggi yang tersedia.

Instal sekali:  pip install -U "yt-dlp[default]" imageio-ffmpeg
Jalankan:       python fb_downloader.py
                python fb_downloader.py "LINK_VIDEO"
Video yang butuh login (milik sendiri / grup yang Anda ikuti):
                python fb_downloader.py "LINK_VIDEO" --cookies cookies.txt
"""
import argparse
import shutil
import sys
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    sys.exit('yt-dlp belum ada. Jalankan: pip install -U "yt-dlp[default]" imageio-ffmpeg')

FOLDER = Path(__file__).resolve().parent / "hasil_download"


def cari_ffmpeg():
    """FFmpeg dipakai untuk menggabungkan video HD dengan audionya."""
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def unduh(link, cookies=None):
    ffmpeg = cari_ffmpeg()
    opsi = {
        # Video terbaik + audio terbaik. Tanpa FFmpeg hanya bisa file gabungan.
        "format": "bv*+ba/b" if ffmpeg else "b",
        # Resolusi tertinggi dulu; kalau sama, pilih H.264 agar bisa diputar di mana saja.
        "format_sort": ["res", "vcodec:h264", "br"],
        "merge_output_format": "mp4",
        "outtmpl": str(FOLDER / "%(title).60s [%(id)s].%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
    }
    if ffmpeg:
        opsi["ffmpeg_location"] = ffmpeg
    else:
        print("Peringatan: FFmpeg tidak ditemukan, kualitas mungkin tidak maksimal.")
    if cookies:
        opsi["cookiefile"] = cookies

    try:
        with yt_dlp.YoutubeDL(opsi) as ydl:
            info = ydl.extract_info(link, download=True)
    except yt_dlp.utils.DownloadError:
        print("\nGagal. Cek: linknya benar, videonya publik (atau pakai --cookies),")
        print('dan yt-dlp versi terbaru: pip install -U "yt-dlp[default]"')
        return False

    lebar, tinggi = info.get("width"), info.get("height")
    if lebar and tinggi:
        print(f"\nResolusi: {lebar}x{tinggi}")
    print(f"Selesai. File ada di: {FOLDER}")
    return True


def main():
    parser = argparse.ArgumentParser(description="Unduh video Facebook")
    parser.add_argument("link", nargs="?", help="link video Facebook")
    parser.add_argument("--cookies", help="file cookies.txt untuk video yang butuh login")
    args = parser.parse_args()

    if args.link:
        sys.exit(0 if unduh(args.link, args.cookies) else 1)

    while True:
        link = input("\nTempel link video (Enter kosong untuk keluar): ").strip().strip('"')
        if not link:
            break
        unduh(link, args.cookies)


if __name__ == "__main__":
    main()
