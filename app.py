import os
import cv2      #modul OpenCV untuk pra-pemrosesan gambar
import easyocr  #pustaka AI OCR untuk ekstraksi teks dari gambar
import re       #regular expression untuk pencarian pola string
import gc       #garbage collector untuk melepaskan resource memori terkunci
import pandas as pd
import numpy as np
from datetime import datetime
from openpyxl import load_workbook
from flask import Flask, render_template, request, jsonify, send_file
from process import save_to_template

app = Flask(__name__)
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)       #buat direktori sementara jika belum ada

#inisialisasi EasyOCR Reader sekali saja saat server berjalan
reader = easyocr.Reader(['en'])

def clean_nama(nama):
    #membersihkan string nama dari karakter simbol atau angka.
    nama = nama.strip()
    nama = re.sub(r'[^A-Za-z\s]', '', nama)     #hanya sisakan huruf alfabet dan spasi
    nama = re.sub(r'\s+', ' ', nama)            #hapus spasi berlebih
    return nama.strip()

def is_nama(text):
    #validasi apakah suatu string teks merupakan kandidat nama orang.
    text = text.strip().upper()
    if re.fullmatch(r"\d{16}", text) or re.fullmatch(r"\d{10,15}", text): return False
    if re.search(r"\d{2}[-/.]\d{2}[-/.]\d{4}", text): return False
    if text in ["LAKI-LAKI", "LAKI LAKI", "PEREMPUAN", "L", "P"]: return False
    
    forbidden = ["PEKERJA", "PEKERJA KEPALA", "BURUH", "KARYAWAN", "STAFF", "ADMIN", "PROGRAMMER"]
    if text in forbidden: return False

    alamat_keywords = ["JL", "JLN", "JALAN", "RT", "RW", "KEL", "KELURAHAN", "KEC", "KECAMATAN", "DSN", "DUSUN"]
    if any(k in text for k in alamat_keywords): return False

    return len(text.split()) >= 2       #nama minimal terdiri dari 2 kata

def score_alamat(text):
    #membobot string untuk menentukan seberapa cocok teks tersebut sebagai alamat.
    t = text.upper()
    score = 0
    if "JL" in t or "JALAN" in t: score += 3
    if "RT" in t or "RW" in t: score += 2
    if "KEL" in t or "KELURAHAN" in t: score += 2
    if "KEC" in t or "KECAMATAN" in t: score += 2
    if "DSN" in t or "DUSUN" in t: score += 2
    if "PERUM" in t or "PERUMAHAN" in t: score += 2
    if "NO" in t or "NOMOR" in t: score += 1
    if len(t.split()) > 4: score += 1
    return score

def extract_nik_info(nik):
    #mengekstrak tanggal lahir dan jenis kelamin otomatis dari 16 digit NIK.
    nik = re.sub(r"\D", "", str(nik))
    try:
        day_raw = int(nik[6:8])
        if day_raw > 40:        #jika digit tanggal > 40, berarti Perempuan
            gender = "P"
            day = day_raw - 40  #dikurangi 40 untuk mendapatkan tanggal lahir asli
        else:
            gender = "L"      
            day = day_raw
        month = int(nik[8:10])
        yy = int(nik[10:12])
        year = 1900 + yy if yy > 30 else 2000 + yy
        birth_date = datetime(year, month, day)
        return gender, birth_date.strftime("%d-%m-%Y")
    except Exception:
        return "-", "-" #fallback jika NIK tidak valid / corrupt

# --- FLASK ROUTES ---

@app.route('/')
def index():
    #merender halaman utama
    return render_template('index.html')

@app.route('/api/process-ocr', methods=['POST'])
def process_ocr():
    #endpoint API untuk memproses gambar dokumen dan menjalankan OCR.
    if 'file' not in request.files:
        return jsonify({"error": "Tidak ada file yang diunggah"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "Nama file kosong"}), 400

    file_path = os.path.join(UPLOAD_FOLDER, file.filename)
    file.save(file_path)

    try:
        #read file menggunakan numpy buffer agar file-handle langsung lepas di disk Windows
        with open(file_path, 'rb') as f:
            file_bytes = np.frombuffer(f.read(), dtype=np.uint8)
        img = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)

        if img is None:
            safe_remove(file_path)
            return jsonify({"error": "Format gambar tidak valid atau rusak."}), 400

        #pra-pemrosesan Gambar (Resize, Grayscale, Denoising, Thresholding)
        #resize gambar ke 200%
        scale_percent = 200
        width = int(img.shape[1] * scale_percent / 100)
        height = int(img.shape[0] * scale_percent / 100)
        img = cv2.resize(img, (width, height), interpolation=cv2.INTER_LANCZOS4)

        #konversi warna ke Grayscale
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        #pembersihan noise (bintik pengganggu)
        gray = cv2.fastNlMeansDenoising(gray)
        #adaptive Thresholding (membuat background putih dan teks hitam tajam)
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)

        #membaca teks pada gambar/ jalankan ekstraksi teks dengan EasyOCR
        results = reader.readtext(thresh)

        extracted_rows = []
        for i, r_tuple in enumerate(results):
            text = r_tuple[1].strip()
            #mencari teks 16 digit angka sebagai acuan NIK
            if re.fullmatch(r"\d{16}", text):     #jika ada teks 16 digit angka dianggap sebagai NIK 
                nik = text
                nama = ""

                #cari baris di dekat NIK yang cocok dengan kriteria nama
                for offset in [-1, 1, -2, 2, -3, 3]:        #misalnya 1 baris sebelum/sesudah, 2 baris sebelum/sesudah, dan 3 baris sebelum/sesudah
                    idx = i + offset
                    if 0 <= idx < len(results):
                        candidate = results[idx][1]
                        if is_nama(candidate):              #validasi kandidat nama tersebut dengan fungsi is_nama()
                            nama = clean_nama(candidate)    #Jika cocok, teks dibersihkan dengan clean_nama(candidate)
                            break

                #cari baris teks di sekitarnya dengan skor alamat tertinggi
                best_score = 0
                best_alamat = ""
                for j in range(max(0, i - 3), min(i + 12, len(results))):       #cari baris alamat dalam jangkauan dari 3 baris sebelum NIK hingga 11 baris setelah NIK
                    candidate = results[j][1]
                    score = score_alamat(candidate)         #fungsi pembobotan skor kata kunci alamat
                    if score > best_score:
                        best_score = score                    
                        best_alamat = candidate             #skor tertinggi dianggap sebagai baris alamat yang paling akurat

                alamat = best_alamat
                gender, tgl_lahir = extract_nik_info(nik)   #ekstraksi Informasi Otomatis dari NIK

                #menyimpan data ke dalam format terstruktur
                extracted_rows.append({
                    "NOMOR_IDENTITAS": nik,
                    "NAMA_LENGKAP": nama,
                    "JENIS_KELAMIN": gender,
                    "TGL_LAHIR": tgl_lahir,
                    "ALAMAT_TINGGAL": alamat,
                    "TGL_MULAI_BEKERJA": datetime.now().strftime("%d-%m-%Y"),
                    "KODE_JENIS_PEKERJAAN": "3",
                    "JENIS_PEKERJAAN": "PEKERJA"
                })

        #hapus file sementara dengan fungsi penanganan khusus Windows
        safe_remove(file_path)

        return jsonify({"data": extracted_rows})

    except Exception as e:
        print("ERROR OCR:", str(e))
        safe_remove(file_path)
        return jsonify({"error": f"Error Backend: {str(e)}"}), 500


def safe_remove(file_path):
    #fungsi pembantu untuk menghapus file tanpa membuat aplikasi crash jika file terkunci di Windows.
    if os.path.exists(file_path):
        try:
            gc.collect() #bersihkan garbage collection untuk melepas pointer file PyTorch/OpenCV
            os.remove(file_path)
        except Exception as e:
            print(f"Warning: Gagal menghapus file sementara '{file_path}': {e}")

def cleanup_uploads_folder():
    #pembersihan massal seluruh isi folder uploads saat server dimulai.
    if os.path.exists(UPLOAD_FOLDER):
        for filename in os.listdir(UPLOAD_FOLDER):
            file_path = os.path.join(UPLOAD_FOLDER, filename)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
            except Exception:
                pass

@app.route('/api/save-excel', methods=['POST'])
def save_excel():
    #endpoint untuk menerima data JSON tabel hasil edit dan memasukannya ke template Excel.
    req_data = request.json
    table_data = req_data["table_data"]

    df = pd.DataFrame(table_data)

    #tambahkan kolom yang dibutuhkan template
    df["NO"] = range(1, len(df)+1)
    df["JENIS_IDENTITAS"] = "KTP"
    if "TEMPAT_LAHIR" not in df.columns:
        df["TEMPAT_LAHIR"] = ""
    if "NAMA_IBU_KANDUNG" not in df.columns:
        df["NAMA_IBU_KANDUNG"] = ""
    if "NO_HP" not in df.columns:
        df["NO_HP"] = ""

    #urutan kolom HARUS sama dengan template
    df = df[
        [
            "NO",
            "JENIS_IDENTITAS",
            "NOMOR_IDENTITAS",
            "NAMA_LENGKAP",
            "JENIS_KELAMIN",
            "TGL_LAHIR",
            "TEMPAT_LAHIR",
            "ALAMAT_TINGGAL",
            "NAMA_IBU_KANDUNG",
            "TGL_MULAI_BEKERJA",
            "NO_HP",
            "KODE_JENIS_PEKERJAAN",
            "JENIS_PEKERJAAN"
        ]
    ]

    output_file = save_to_template(df)      #tulis dataframe ke template .xlsx

    return jsonify({
        "success": True,
        "download_url": "/api/download-file"
    })

@app.route('/api/download-file')
def download_file():
    #endpoint untuk mengunduh berkas Excel yang telah siap.
    output_file = os.path.join(
        app.root_path, "outputs", "final_template.xlsx"
    )

    if not os.path.exists(output_file):
        return jsonify({"error": "File Excel belum tersedia."}), 404

    return send_file(
        output_file,
        as_attachment=True,
        download_name="Hasil_TK_Smile.xlsx"
    )

if __name__ == '__main__':
    app.run(debug=True, port=5000)