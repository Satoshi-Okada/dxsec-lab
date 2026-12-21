import secrets
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from app import app, initialize, USERS


def post(client, path, **fields):
    with client.session_transaction() as session:
        fields["csrf"] = session["csrf"]
    return client.post(path, data=fields)


def save(client, path="/records/new", **fields):
    data = dict(equipment="ポンプA", day="2026-12-20", result="正常", notes="良好")
    data.update(fields)
    return post(client, path, **data)


def test_inspections(tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "DATABASE", tmp_path / "test.db")
    monkeypatch.setitem(app.config, "SECRET_KEY", secrets.token_hex())
    monkeypatch.delenv("SMTP_HOST", raising=False)
    values = {user: secrets.token_urlsafe() for user in USERS}
    for user, value in values.items():
        monkeypatch.setenv(user.upper() + "_PASSWORD", value)
    initialize()
    clients = []
    for user in USERS:
        client = app.test_client()
        assert client.get("/login").status_code == 200
        assert post(client, "/login", user=user, password=values[user]).status_code == 302
        assert client.get("/").status_code == 200
        clients.append(client)
    admin, owner, other = clients
    for name, data in [("a.png", b"fake"), ("b.exe", b"x"), ("c.jpg", b"x"*2097153)]:
        assert save(owner, photo=(BytesIO(data), name)).status_code == 400
    assert save(owner, result="unknown").status_code == 400
    assert save(owner, day="2026-02-30").status_code == 400
    photo = BytesIO()
    Image.new("RGB", (2000, 500)).save(photo, "PNG")
    photo.seek(0)
    assert owner.get("/records/new").status_code == 200
    assert save(owner, photo=(photo, "../../test.png")).status_code == 302
    path = "/records/1"
    anon = app.test_client()
    for url in ["/api/records", path, path+"/photo"]:
        assert anon.get(url).status_code == 302
    for url in ["/admin", path, path+"/edit", path+"/photo"]:
        assert other.get(url).status_code == 403
    assert save(other, path+"/edit").status_code == 403
    assert post(owner, path+"/delete").status_code == 403
    assert admin.post(path+"/delete").status_code == 400
    assert other.get("/api/records").json == []
    assert owner.get(path+"/edit").status_code == 200
    assert save(owner, path+"/edit", equipment="ファン").status_code == 302
    assert owner.get("/api/records?q=ポンプ").json == []
    assert admin.get("/api/records?q=ファ").json[0]["equipment"] == "ファン"
    for client in [owner, admin]:
        assert client.get(path).status_code == 200
        image = Image.open(BytesIO(client.get(path+"/photo").data))
        assert image.format == "JPEG" and image.size == (1600, 400)
    assert post(admin, path+"/delete").status_code == 302
    assert owner.get(path).status_code == 404
    assert save(owner, result="異常").status_code == 302
    assert "未送信" in admin.get("/admin").text
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.org")
    monkeypatch.setenv("SMTP_FROM", "app@example.org")
    monkeypatch.delenv("SMTP_USER", raising=False)
    with patch("app.smtplib.SMTP_SSL") as smtp:
        send = smtp.return_value.__enter__.return_value.send_message
        assert save(owner, result="要注意").status_code == 302
        send.assert_not_called()
        assert save(owner, "/records/3/edit", result="異常").status_code == 302
        message = send.call_args.args[0]
        assert message["To"] == "admin@example.org"
        assert "ポンプA" in message.get_content()
        send.side_effect = OSError
        assert save(owner, result="異常").status_code == 302
        assert "送信失敗" in admin.get("/").text
        assert len(admin.get("/api/records").json) == 3
