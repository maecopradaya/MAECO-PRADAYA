
import os
import sys
import time
import base64
import requests
from io import BytesIO
from PIL import Image

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = "gemini-3.5-flash-lite"

if not API_KEY:
    print("API KEY TIDAK DITEMUKAN")
    raise SystemExit

if len(sys.argv) < 2:
    print("Gunakan: python test_gemini_gambar.py foto_label.jpg")
    raise SystemExit

try:
    # Buka dan kompres foto
    gambar = Image.open(sys.argv[1]).convert("RGB")
    print("Ukuran foto asli:", gambar.size)

    gambar.thumbnail((768, 768))

    buffer = BytesIO()
    gambar.save(buffer, format="JPEG", quality=65, optimize=True)

    image_base64 = base64.b64encode(
        buffer.getvalue()
    ).decode("utf-8")

    print("Ukuran foto setelah kompres:", len(buffer.getvalue()), "byte")
    print("Mengirim foto ke Gemini...")

    payload = {
        "contents": [{
            "parts": [
                {
                    "text": (
                        "Baca label pada gambar ini. "
                        "Sebutkan nama alat, daya Watt, "
                        "tegangan Volt, dan arus Ampere. "
                        "Jika tidak terbaca, katakan tidak terbaca."
                    )
                },
                {
                    "inline_data": {
                        "mime_type": "image/jpeg",
                        "data": image_base64
                    }
                }
            ]
        }],
        "generationConfig": {
            "maxOutputTokens": 150
        }
    }

    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{MODEL}:generateContent"
    )

    mulai = time.time()

    response = requests.post(
        url,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": API_KEY
        },
        json=payload,
        timeout=(15, 60)
    )

    print("Status:", response.status_code)
    print("Waktu:", round(time.time() - mulai, 2), "detik")

    if response.status_code == 200:
        hasil = response.json()
        teks = hasil["candidates"][0]["content"]["parts"][0]["text"]
        print("\nHASIL PEMBACAAN AI:")
        print(teks)
    else:
        print("ERROR:", response.text[:1000])

except requests.exceptions.Timeout:
    print("GEMINI GAMBAR TIMEOUT")

except Exception as e:
    print("ERROR:", str(e))
