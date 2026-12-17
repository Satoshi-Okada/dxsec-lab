#!/usr/bin/env bash
# Cloud9 で最初に1回だけ実行します（第3コマのはじめ）
#   1. GitHub にログインする（手元のブラウザでコードを入れる）。ユーザー名を、講師の AWS に登録する
#   2. 自分の dxsec-lab を Cloud9 に取ってくる
#   3. 道具が入っていなければ入れる
#   4. Codex にログインする（手元のブラウザでコードを入れる）
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd ~/environment

step() { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }

if ! command -v gh >/dev/null || ! command -v codex >/dev/null; then
  step "ツールをインストールします（数分かかります）"
  tmp=$(mktemp -d)
  curl -fsSL "https://github.com/${DXSEC_TEMPLATE:-Uki-Wata/dxsec-lab}/archive/refs/heads/main.tar.gz" -o "$tmp/t.tgz" 2>/dev/null \
    && tar -xzf "$tmp/t.tgz" -C "$tmp" && bash "$tmp"/*/setup/cloud9-setup.sh --no-login \
    || { echo "ツールをインストールできませんでした。講師に声をかけてください"; exit 1; }
fi

step "1/4 GitHub にログインします"
if ! gh auth status >/dev/null 2>&1; then
  echo "このあと表示される8けたのコードを、手元のブラウザで https://github.com/login/device に入れてください"
  echo "途中で2回 Enter を求められたら、どちらもそのまま Enter を押してください。コードの有効期限は15分です"
  gh auth login --hostname github.com --git-protocol https --web
fi
gh auth setup-git
login=$(gh api user --jq .login)
uid=$(gh api user --jq .id)
echo "ログインしました：$login"

# GitHub のユーザー名を、講師の AWS（SSM のパラメーター）に登録する。第6コマの配置先の準備に使う
# Cloud9 の一時的な認証情報は、受講者の IAM ユーザーの権限で動く。書けるのは、自分の番号のパラメーターだけ
register_github_user() {
  local arn user region tok
  arn=$(aws sts get-caller-identity --query Arn --output text 2>/dev/null) || return 1
  case "$arn" in arn:aws:iam::*:user/*) user="${arn##*/}";; *) return 1;; esac
  region=$(aws configure get region 2>/dev/null || true)
  if [ -z "$region" ]; then
    tok=$(curl -fsS -m 3 -X PUT -H "X-aws-ec2-metadata-token-ttl-seconds: 60" http://169.254.169.254/latest/api/token 2>/dev/null) || return 1
    region=$(curl -fsS -m 3 -H "X-aws-ec2-metadata-token: $tok" http://169.254.169.254/latest/meta-data/placement/region 2>/dev/null) || return 1
  fi
  # 登録先は /dxsec-github/<ユーザー名>。前の作りの環境では /<ユーザー名の頭>-github/<ユーザー名> なので、だめならそちらに書く
  aws ssm put-parameter --region "$region" --name "/dxsec-github/${user}" --type String --value "$1" --overwrite >/dev/null 2>&1 \
    || aws ssm put-parameter --region "$region" --name "/${user%-*}-github/${user}" --type String --value "$1" --overwrite >/dev/null 2>&1
}
if register_github_user "$login"; then
  echo "GitHub のユーザー名が登録されました"
else
  # 登録できなくても、準備は止めない
  echo "GitHub のユーザー名を自動で登録できませんでした。あとで、講師に受講者番号とユーザー名（$login）を伝えてください"
fi

step "2/4 自分のリポジトリを取ってきます"
if [ ! -d dxsec-lab ]; then
  gh repo clone "$login/dxsec-lab" dxsec-lab || { echo "github.com/$login/dxsec-lab が見つかりません。第1コマでテンプレートから作ったか確かめてください"; exit 1; }
fi
git config --global user.name "$login"
git config --global user.email "${uid}+${login}@users.noreply.github.com"

step "3/4 ツールを確認します"
for t in codex betterleaks semgrep grype syft zizmor actionlint pre-commit; do
  if command -v "$t" >/dev/null; then echo "  ok  $t"; else echo "  なし $t"; missing=1; fi
done
if [ "${missing:-0}" = 1 ]; then bash dxsec-lab/setup/cloud9-setup.sh --no-login; fi

step "4/4 Codex にログインします"
if [ ! -f ~/.codex/auth.json ]; then
  echo "このあと表示されるURLを手元のブラウザで開き、配布済みのアカウントでログインしてから、コードを入れてください"
  echo "コードの有効期限は15分です。切れたときは、コマンド集の最初のコマンドをもう一度貼り付けてください"
  codex login --device-auth
fi

printf '\n\033[1;32m準備ができました。\033[0m 以降のコマンドは、ブラウザで開いた「コマンド集」からコピーして貼り付けてください\n'
echo "  https://github.com/$login/dxsec-lab/blob/main/コマンド集.md"
