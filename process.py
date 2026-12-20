from openpyxl import load_workbook      #modul untuk mengedit berkas Excel (.xlsx)

def save_to_template(df):
    #memasukkan data dari Pandas DataFrame ke template Excel acuan.
    template_path = "static/Template_TK_Smile.xlsx"     #path template Excel utama
    wb = load_workbook(template_path)                   #membuka berkas workbook Excel
    ws = wb["upload TK"]                                #mengakses worksheet spesifik 'upload TK'
    start_row = 2                                       #baris awal pengisian data (setelah header)

    #pemetaan nama kolom DataFrame ke huruf kolom Excel
    EXCEL_COLUMN_MAP = {
        "NO": "A",
        "JENIS_IDENTITAS": "B",
        "NOMOR_IDENTITAS": "C",
        "NAMA_LENGKAP": "D",
        "JENIS_KELAMIN": "E",
        "TGL_LAHIR": "F",
        "TEMPAT_LAHIR": "G",
        "ALAMAT_TINGGAL": "H",
        "NAMA_IBU_KANDUNG": "I",
        "TGL_MULAI_BEKERJA": "J",
        "NO_HP": "K",
        "KODE_JENIS_PEKERJAAN": "L",
        "JENIS_PEKERJAAN": "M"
    }

    #looping setiap baris DataFrame dan menulis nilainya ke sel Excel yang sesuai
    for row_idx, (_, row) in enumerate(df.iterrows(),start=start_row):
        for column_name, excel_col in EXCEL_COLUMN_MAP.items():
            ws[f"{excel_col}{row_idx}"] = row[column_name]      #tulis nilai ke koordinat sel (misal: 'A2')

    output_file = "outputs/final_template.xlsx"
    wb.save(output_file)
    return output_file