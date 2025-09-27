import os
import uuid
import imaplib
from concurrent.futures import ThreadPoolExecutor, as_completed
from flask import Flask, render_template, request, url_for, send_file, redirect, flash
import pandas as pd

app = Flask(__name__)
app.secret_key = "replace-this-for-prod"  # ubah untuk deployment

# CONFIG mail server
IMAP_SERVER = "mail.purwakartakab.go.id"   # ganti kalau beda
IMAP_PORT = 993

# folder untuk menyimpan hasil sementara
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = os.path.join(BASE_DIR, "tmp")
os.makedirs(TMP_DIR, exist_ok=True)

def check_login_imap(email, password):
    """Return 'Valid' or 'Invalid' after trying IMAP login."""
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(str(email), str(password))
        mail.logout()
        return "Valid"
    except Exception as e:
        print(f"[ERROR] {email}: {e}")  # debug
        return "Invalid"

def validate_accounts(df, max_workers=10):
    """Validate accounts in parallel (IO-bound) and return df with Status column."""
    emails = df["Email"].astype(str).tolist()
    passwords = df["Password"].astype(str).tolist()

    statuses = ["Invalid"] * len(emails)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(check_login_imap, e, p): idx for idx, (e, p) in enumerate(zip(emails, passwords))}
        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                statuses[idx] = fut.result()
            except Exception:
                statuses[idx] = "Invalid"

    df = df.copy()
    # tambahkan nomor urut (mulai dari 1)
    df.insert(0, "No", range(1, len(df) + 1))
    df["Status"] = statuses
    return df

@app.route("/", methods=["GET", "POST"])
def index():
    table_html = None
    download_link = None
    if request.method == "POST":
        file = request.files.get("file")
        if not file:
            flash("File tidak diunggah", "danger")
            return redirect(request.url)

        try:
            df = pd.read_excel(file)
        except Exception as e:
            flash("Gagal membaca Excel. Pastikan file .xlsx dan kolom 'Email' dan 'Password' ada.", "danger")
            return redirect(request.url)

        if not {"Email", "Password"}.issubset(df.columns):
            flash("Excel harus memiliki kolom: Email dan Password", "danger")
            return redirect(request.url)

        df_result = validate_accounts(df, max_workers=10)

        # simpan hasil ke file sementara dengan UUID
        fid = str(uuid.uuid4())
        out_path = os.path.join(TMP_DIR, f"hasil_validasi_{fid}.xlsx")
        df_result.to_excel(out_path, index=False)

        # HTML tabel hasil (tanpa index default pandas)
        table_html = df_result.to_html(classes="table table-bordered table-striped", index=False)

        # buat link download
        download_link = url_for("download", fid=fid)

    return render_template("index.html", tables=table_html, download=download_link)

@app.route("/download/<fid>", methods=["GET"])
def download(fid):
    filename = f"hasil_validasi_{fid}.xlsx"
    path = os.path.join(TMP_DIR, filename)
    if not os.path.exists(path):
        flash("File tidak ditemukan atau sudah kadaluarsa.", "danger")
        return redirect(url_for("index"))
    return send_file(
        path,
        as_attachment=True,
        download_name="hasil_validasi.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

if __name__ == "__main__":
    app.run(debug=True)
