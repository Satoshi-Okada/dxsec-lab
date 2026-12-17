#!/usr/bin/env bash
# 演習4：デプロイ（第6コマのスクリプト。deploy-only.sh に名前を変えて残しています）に、写真のテストを足したものです
# 新しいアプリが応答し始めたら /photo-check を開き、写真を明るくする処理が動かなければ、そこで失敗にします
# 使う環境変数：deploy-only.sh と同じ（IMAGE、SERVICE_ARN、SECRET_ARN）
set -euo pipefail
digest="${IMAGE##*@}"
out=$(mktemp)
url=""

# 0：通った、1：失敗、2：新しいアプリの返事ではない（切り替えの途中）
photo_test() {
  local code
  : > "$out"
  code=$(curl -sS --max-time 20 -o "$out" -w '%{http_code}' "$url/photo-check" || true)
  grep -q "$digest" "$out" || return 2
  [ "$code" = "200" ]
}

fail() {
  echo "写真のテストに失敗しました。次の行を Codex に渡してください"
  cat "$out"; echo
  echo "::error::写真のテストに失敗しました。この上の photo と書かれた行を、Codex に渡してください"
  exit 1
}

# デプロイを待つ間も、新しいアプリの返事が来たらテストする（失敗なら、待ち終わる前に知らせる）
while IFS= read -r line; do
  echo "$line"
  case "$line" in
    配置先：*) url="${line#配置先：}" ;;
    *"${digest:7:12}"*) r=0; photo_test || r=$?; [ "$r" != 1 ] || fail ;;
    デプロイの終了：0) ok=1 ;;
  esac
done < <(r=0; "$(dirname "$0")/deploy-only.sh" || r=$?; echo "デプロイの終了：$r")
[ "${ok:-}" = 1 ] || exit 1

echo "== 写真のテスト：$url/photo-check"
for _ in 1 2 3; do
  r=0; photo_test || r=$?
  [ "$r" != 0 ] || { echo "写真のテストに通りました"; exit 0; }
  sleep 3
done
fail
