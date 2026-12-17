"""演習4：写真を明るくする処理（photo_light.py）を、app/app.py から使えるようにします（run.sh が動かします）"""
import re
import sys

path = sys.argv[1]
text = open(path, encoding="utf-8").read()
if "PhotoCheck" not in text:
    add = (
        "# 演習4：写真を明るくする処理と、そのテスト（photo_light.py）\n"
        "from photo_light import PhotoCheck  # noqa: E402\n\n"
        "app.wsgi_app = PhotoCheck(app.wsgi_app)\n"
    )
    m = re.search(r"^if __name__ == ['\"]__main__['\"]", text, re.M)
    if m:
        text = text[: m.start()] + add + "\n\n" + text[m.start():]
    else:
        text = text.rstrip("\n") + "\n\n\n" + add
    open(path, "w", encoding="utf-8", newline="\n").write(text)
