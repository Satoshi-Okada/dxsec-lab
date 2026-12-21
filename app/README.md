# 設備点検台帳

app ディレクトリで実行します。初回は Python 3.11 で専用の仮想環境を作ります。CI では Python 3.12 を使用します。

```bash
python3.11 -m venv "$HOME/.venvs/dxsec-lab"
```

起動時は仮想環境を有効にし、指定の版をインストールします。

```bash
source "$HOME/.venvs/dxsec-lab/bin/activate"
python3 -m pip install -r requirements.txt
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
python3 app.py
```

http://127.0.0.1:8080/ を開きます。起動端末には一時パスワードが表示されるため、会議で共有するのはブラウザだけにしてください。ADMIN_PASSWORD、WORKER1_PASSWORD、WORKER2_PASSWORD を環境変数で指定したアカウントは、その値を使用し、端末にも表示しません。未指定の場合は起動ごとに新しい値になります。記録と写真は inspections.db に残ります。

## 会議での確認例

1. worker1 で「送水ポンプ」を登録します。結果を「異常」、所見を「運転時に振動あり」とし、写真を添付します。
2. 詳細画面で写真を確認します。一覧に戻り「ポンプ」で検索します。
3. ログアウトし、worker2 で同じ検索をしても前の担当者の記録が表示されないことを確認します。
4. admin で「異常通知・メール送信状況」を開きます。記録を開き、不要になったら「記録を削除」から確定します。削除すると関連する通知も消えます。

## メール

外部送信する場合は起動前に環境変数 SMTP_HOST、SMTP_FROM、ADMIN_EMAIL を設定します。暗黙の TLS を使い、SMTP_PORT の既定値は 465 です。認証が必要なら SMTP_USER と SMTP_PASSWORD も設定します。異常として保存するたびに通知します。未設定時や送信失敗時の通知は自動再送されません。管理者画面には最新10件を表示します。
