# Smart City Miniature

Prototype dashboard untuk memantau kebersihan lima zona miniatur kota. Backend
FastAPI menerima foto, membandingkannya dengan baseline bersih menggunakan
OpenCV, lalu menyimpan status, riwayat, dan bukti foto di SQLite.

## Menjalankan aplikasi

Gunakan Python 3.10 atau lebih baru.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```

Buka `http://127.0.0.1:8000` untuk dashboard dan
`http://127.0.0.1:8000/docs` untuk dokumentasi API interaktif. Data lokal
disimpan di folder `data/`; atur `SCM_DATA_DIR` untuk memilih lokasi lain.
Ambang perubahan default adalah 5% area gambar dan dapat diubah dengan
`SCM_CHANGE_THRESHOLD_PERCENT`.

## Bagian-bagian kode

- `main.py`: backend FastAPI, endpoint API, database SQLite, penyimpanan foto,
  serta fungsi perbandingan gambar `compare_images`.
- `static/index.html`: struktur dashboard, peta miniatur, formulir unggah foto,
  status zona, dan riwayat.
- `static/styles.css`: warna, tata letak, dan penyesuaian tampilan untuk layar
  kecil maupun besar.
- `static/app.js`: meminta data dari API, menggambar peta dan kartu zona,
  memperbarui dashboard setiap 15 detik, dan mengirim foto dari formulir.
- `layout.smart-city.json`: posisi kamera dan zona A–E; layout ini dibaca API
  `/api/layout` dan ditampilkan oleh dashboard.
- `requirements.txt`: daftar pustaka Python yang dibutuhkan.
- `tests/test_image_comparison.py`: tes untuk gambar identik, ukuran gambar
  berbeda, dan perubahan visual besar.
- `.gitignore`: mencegah file lingkungan, database, foto runtime, dan dataset
  lokal ikut masuk ke Git.

Di `main.py`, `initialize_database()` menyiapkan tabel zona dan kejadian.
`decode_upload()` memeriksa serta membaca foto, `store_image()` menyimpannya,
dan `compare_images()` menghitung luas perubahan. Endpoint baseline menyimpan
foto acuan; endpoint capture menerima foto baru, memperbarui status zona, dan
mencatat hasil ke riwayat. Endpoint GET mengirim ringkasan atau menyajikan
kembali foto yang tersimpan.

## Cara kerja deteksi

Alur yang digunakan sekarang adalah **deteksi perubahan gambar**, bukan
pengenalan objek sampah:

1. Pilih zona dan unggah foto miniatur saat bersih, lalu klik **Simpan baseline**.
2. Sistem menyimpan foto tersebut sebagai baseline zona.
3. ESP32-CAM atau pengguna mengirim foto baru ke endpoint capture.
4. OpenCV mengubah baseline dan foto baru menjadi grayscale, menyamarkan
   gangguan kecil dengan Gaussian blur, lalu menghitung selisih piksel.
5. Selisih di atas intensitas 30 dianggap berubah. Sistem menghitung persentase
   piksel berubah dari seluruh area gambar.
6. Jika persentasenya mencapai ambang (default 5%), zona diberi status
   **Perlu diperiksa** dan kejadian serta bukti foto dicatat. Jika tidak,
   statusnya **Bersih**.

Karena algoritme hanya membandingkan tampilan, bayangan, perubahan cahaya,
pergeseran kamera, atau objek lain juga dapat memicu peringatan. Peringatan
berarti ada perubahan visual yang perlu diperiksa, **bukan bukti bahwa sampah
telah dikenali**. Jaga posisi dan pencahayaan kamera tetap, dan kalibrasikan
ambang untuk miniatur yang digunakan.

## Lokasi baseline dan dataset

Baseline tidak perlu disalin atau dimasukkan manual ke folder kode. Simpan
baseline per zona melalui tombol **Simpan baseline** di dashboard, atau unggah
foto melalui:

```powershell
curl.exe -X POST -F "image=@C:\foto\baseline-zona-a.jpg" http://127.0.0.1:8000/api/zones/A/baseline
```

Dengan pengaturan default, aplikasi membuat struktur lokal berikut saat
pertama kali dijalankan:

```text
data/
  smart_city.db       # metadata zona, status, riwayat, dan path gambar
  images/
    <id-acak>.jpg     # baseline, foto terbaru, dan bukti foto yang diunggah
```

Database menyimpan path baseline untuk setiap zona; file gambarnya sendiri
berada di `data/images/`. Foto baru juga disimpan di sana, sehingga bukti
kejadian dapat dibuka dari riwayat. Folder `data/` diabaikan Git. Jangan hapus
folder ini jika ingin mempertahankan baseline dan riwayat. Lokasi dapat
dipindahkan dengan mengatur variabel lingkungan `SCM_DATA_DIR` sebelum server
dijalankan.

Untuk **versi kode saat ini, dataset pelatihan tidak digunakan dan tidak
diperlukan**: sistem tidak melatih atau menjalankan model pengenal sampah.
Folder `dataset/` dapat dipakai untuk mengumpulkan foto berlabel jika nanti
ingin menambahkan model object detection; misalnya kelompokkan gambar dan
label sesuai format model yang dipilih. Folder itu terpisah dari `data/images/`,
yang hanya dipakai aplikasi untuk baseline dan foto pemantauan. Menaruh dataset
di `dataset/` saja tidak membuat aplikasi otomatis memakainya.

## API

Semua endpoint memakai prefix `/api`.

| Method | Endpoint | Fungsi |
| --- | --- | --- |
| `GET` | `/health` | Status layanan |
| `GET` | `/layout` | Layout miniatur dari `layout.smart-city.json` |
| `GET` | `/dashboard` | Ringkasan status zona dan aktivitas terbaru |
| `GET` | `/zones` | Status setiap zona |
| `GET` | `/events?limit=20` | Riwayat deteksi (limit 1–100) |
| `POST` | `/zones/{A-E}/baseline` | Simpan/perbarui foto kondisi bersih |
| `POST` | `/captures/{A-E}` | Kirim foto baru untuk dibandingkan |
| `GET` | `/zones/{A-E}/baseline-image` | Lihat gambar baseline zona |
| `GET` | `/zones/{A-E}/latest-image` | Lihat gambar terbaru zona |
| `GET` | `/events/{id}/before` | Lihat gambar baseline bukti deteksi |
| `GET` | `/events/{id}/after` | Lihat gambar hasil tangkapan |

Endpoint unggah menerima `multipart/form-data` dengan field file bernama
`image`. JPG, PNG, atau format gambar yang didukung OpenCV diterima hingga
8 MB per gambar.

Contoh mengirim baseline dan gambar pemantauan dari ESP32-CAM atau komputer:

```sh
curl -X POST -F "image=@baseline.jpg" http://localhost:8000/api/zones/A/baseline
curl -X POST -F "image=@capture.jpg" http://localhost:8000/api/captures/A
```

Jika sebuah zona belum punya baseline, unggahan pertama ke endpoint capture
otomatis dijadikan baseline. Persentase perubahan dihitung dari jumlah piksel
yang berbeda setelah grayscale, Gaussian blur, dan threshold. Ini pendekatan
baseline sederhana untuk prototipe; pencahayaan dan posisi kamera perlu
distabilkan, dan hasilnya perlu dikalibrasi sebelum dipakai di luar demo.

## Layout

`layout.smart-city.json` mempertahankan bentuk umum contoh komponen (`language`,
`components`, `wires`, `code`, dan `version`) serta menambahkan dimensi kanvas
dan metadata zona. Dashboard mengambil layout ini melalui API dan menampilkan
ESP32-CAM serta zona A–E.

## Pengujian

```powershell
python -m unittest discover -s tests
```
