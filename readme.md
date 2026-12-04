# Yahoo News Archive
Yahoo!ニュースのRSSを定期取得し、SQLiteに保存するアーカイブツール。検索・カテゴリ絞り込み・削除に対応。PWA対応。

## セットアップ
```bash
git clone https://github.com/rucyxyz/yahoonews-archive.git
cd yahoonews-archive
```

## PCで起動（Windows）
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend:app --host 0.0.0.0 --port 8000
```
ブラウザで `http://localhost:8000` を開く。Chrome・EdgeからPWAとしてインストール可能。

## Androidで起動
Termuxをインストールして実行。
```bash
pkg update && pkg upgrade -y
pkg install python git -y
git clone https://github.com/rucyxyx/yahoonews-archive.git
cd yahoonews-archive
pip install -r requirements.txt
uvicorn backend:app --host 127.0.0.1 --port 8000
```
Chromeで `http://127.0.0.1:8000` を開く。
