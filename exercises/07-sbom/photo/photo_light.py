"""演習4：暗い場所で撮った点検の写真を、明るくする機能です。

run.sh がアプリに足します。受講者ごとにアプリの中身が違っても、全員が同じ体験をできるように、
アプリのほかの処理とは分けてあります。

- /photo-light：利用者が写真を選んで送ると、明るくした写真を返します
- /photo-check：小さな見本の写真で、上の処理が動くかを返します。デプロイのあとの自動のテストが開きます
"""
import io
import json
import os
import traceback

from werkzeug.wrappers import Request, Response

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 25_000_000

PAGE = """<!doctype html>
<html lang="ja"><meta charset="utf-8"><title>点検写真を明るくする</title>
<h1>点検写真を明るくする</h1>
<form method="post" enctype="multipart/form-data">
<p><input type="file" name="photo" accept="image/*" required></p>
<p><button>明るくする</button></p>
</form>"""


def brighten(image):
    """写真を1.5倍の明るさにする"""
    from PIL import Image, ImageMath

    channels = [
        ImageMath.eval("convert(min(a * 3 / 2, 255), 'L')", a=channel)
        for channel in image.convert("RGB").split()
    ]
    return Image.merge("RGB", channels)


def read_and_brighten(stream):
    """送られてきた写真（JPEG、PNG、WebP など）を開いて、明るくする"""
    from PIL import Image

    with Image.open(stream) as photo:
        if photo.width * photo.height > MAX_PIXELS:
            raise ValueError("写真が大きすぎます")
        return brighten(photo)


def check():
    """見本の写真（WebP）を作って明るくし、本当に明るくなったかを調べる"""
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (16, 16), (100, 100, 100)).save(data, "WEBP", lossless=True)
    data.seek(0)
    result = read_and_brighten(data)
    # 直し方によって端数が変わっても通るように、少し幅を持たせる
    if result.size != (16, 16) or not all(140 <= v <= 160 for v in result.getpixel((0, 0))):
        raise ValueError("写真が明るくなっていません")


def photo_check():
    try:
        check()
        status, body = 200, {"photo": "ok"}
    except Exception as e:
        traceback.print_exc()
        status = 500
        body = {"photo": "ng", "file": "app/photo_light.py", "error": f"{type(e).__name__}: {e}"}
    body["version"] = os.environ.get("APP_VERSION")
    return Response(json.dumps(body, ensure_ascii=False), status, mimetype="application/json")


def photo_light(request):
    if request.method != "POST":
        return Response(PAGE, mimetype="text/html")
    if (request.content_length or MAX_BYTES + 1) > MAX_BYTES:
        return Response("写真は5MBまでです", 413, mimetype="text/plain")
    photo = request.files.get("photo")
    if photo is None:
        return Response("写真を選んでください", 400, mimetype="text/plain")
    try:
        result = read_and_brighten(photo.stream)
    except (OSError, ValueError):
        return Response("この写真は開けませんでした", 400, mimetype="text/plain")
    except Exception:
        traceback.print_exc()
        return Response("写真を明るくできませんでした", 500, mimetype="text/plain")
    out = io.BytesIO()
    result.save(out, "PNG")
    return Response(out.getvalue(), mimetype="image/png", headers={"X-Content-Type-Options": "nosniff"})


class PhotoCheck:
    """アプリの手前で /photo-light と /photo-check に答える。ほかのURLは、そのままアプリに渡す"""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO")
        if path == "/photo-check":
            response = photo_check()
        elif path == "/photo-light":
            response = photo_light(Request(environ))
        else:
            return self.wsgi_app(environ, start_response)
        response.headers["Cache-Control"] = "no-store"
        return response(environ, start_response)
