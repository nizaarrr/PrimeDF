# PrimeDF vers. 0.5.1

PrimeDF adalah aplikasi untuk membaca dan menyunting PDF di Windows. Semua proses berjalan di komputer Anda. Aplikasi ini tidak mengirim berkas, teks, atau data apa pun ke internet, dan tidak memeriksa pembaruan secara otomatis. Internet hanya diperlukan untuk mengunduh pemasangnya.

Tampilannya memakai menu pita (ribbon) dengan tujuh tab. **Berkas** untuk membuka, menyimpan, dan berkas terbaru. **Beranda** untuk membaca: alat tangan, pilih teks, zoom, navigasi, dan pencarian. **Edit** untuk menyunting teks dan gambar langsung di halaman, menambah teks, menyisipkan gambar atau tanda tangan, menghapus isi suatu area, menutup area dengan warna putih, serta memilih, mengubah, dan menghapus anotasi. **Ulas** untuk stabilo, garis bawah, coret, catatan, stempel, dan bentuk (kotak, elips, awan, poligon, garis, panah, panah dua arah, garis berantai, dan pena). Tab **Format bentuk** muncul sendiri saat alat bentuk dipakai atau bentuk dipilih. **Halaman** untuk memutar, menghapus, memindah, menyisipkan, mengekstrak, dan memisahkan halaman. **Lindungi** untuk redaksi permanen, membersihkan metadata, dan password. **Alat** untuk konversi ke Word, Excel, dan gambar, kompres, OCR, serta alat banyak berkas (gabung dan susun, kompres, OCR).

Setiap tombol memakai ikon. Tombol yang simbolnya sudah umum dikenal, seperti simpan, urungkan, perbesar, perkecil, cari, salin, putar, garis bawah, coret, dan bentuk, hanya menampilkan ikon. Arahkan penunjuk ke tombol (atau pindah ke tombol dengan Tab) untuk melihat namanya beserta pintasan papan ketiknya.

Setiap PDF dibuka di tab dokumennya sendiri, tepat di bawah pita. Klik tanda silang pada tab untuk menutup dokumen itu. Tombol "Tutup lainnya" dan "Tutup semua" ada di ujung kanan baris tab. Klik kanan pada tab untuk pilihan Tutup, Tutup lainnya, Tutup yang di sebelah kanan, dan Tutup semua. Klik tengah pada tab juga menutupnya. Dokumen yang belum disimpan ditandai bintang dan selalu ditanyakan dulu sebelum ditutup.

Setiap PDF dibuka di tab dokumennya sendiri, dengan panel gambar mini halaman di sebelah kiri. Semua perubahan bisa diurungkan dengan Ctrl+Z dan diulangi dengan Ctrl+Y sampai 30 langkah ke belakang.

## Pemasangan

**Cara termudah: pemasang (tanpa Python).** Buka halaman Releases di https://github.com/nizaarrr/PrimeDF/releases, unduh `PrimeDF-Setup-X.Y.Z.exe` dari versi terbaru (pada rilis 0.4.0 namanya `PrimeDF.Setup.0.4.0.exe`), jalankan, lalu ikuti langkahnya seperti memasang aplikasi biasa. Di awal, pemasang menanyakan apakah PrimeDF dipasang untuk semua pengguna (butuh hak admin) atau hanya untuk akun Anda (tanpa hak admin). Pemasang membuat pintasan di menu Start, bisa membuat ikon di Desktop, dan bisa menambahkan PrimeDF ke menu "Buka dengan" untuk berkas PDF. PrimeDF bisa dicopot lewat Settings, Apps. Saat dicopot, data Anda di `%LOCALAPPDATA%\PrimeDF` (ID digital, stempel, berkas terbaru) sengaja tidak dihapus. Untuk memperbarui, jalankan pemasang versi baru; pemasangan lama ditimpa tanpa perlu dicopot dulu.

**Versi portabel.** Bila komputer tidak mengizinkan pemasangan, unduh `PrimeDF-X.Y.Z-portabel.zip` dari halaman yang sama (pada rilis 0.4.0 namanya `PrimeDF.vers.0.4.0.portabel.zip`), ekstrak ke lokasi yang bisa Anda tulis (misalnya Documents), lalu jalankan `PrimeDF.exe` di folder hasil ekstrak. Jangan memindahkan `PrimeDF.exe` sendirian, karena file itu membutuhkan isi folder `_internal` di sebelahnya.

Pemasang dan versi portabel dibangun otomatis oleh GitHub Actions di komputer Windows milik GitHub (berkas `.github/workflows/build.yml`), setelah semua uji otomatis lulus. Isi `requirements.txt` dan Python ikut terbungkus di dalamnya.

**Menjalankan dari kode sumber (untuk pengembangan).** Cara ini membutuhkan Python dan tidak membutuhkan hak admin.

**Langkah 1. Pasang Python (sekali saja).** Unduh "Windows installer (64-bit)" dari https://www.python.org/downloads/windows/. Saat memasang, centang **Add python.exe to PATH**, lalu pilih **Install Now**. Pilihan ini memasang Python untuk akun Anda sendiri sehingga tidak meminta hak admin. Bila muncul pilihan "Use admin privileges when installing py.exe", hilangkan centangnya.

**Langkah 2. Ambil kode sumbernya**, misalnya dengan `git clone https://github.com/nizaarrr/PrimeDF.git`, ke lokasi yang bisa Anda tulis, misalnya `Documents\PrimeDF`.

**Langkah 3. Klik dua kali `setup.bat`.** Skrip ini membuat lingkungan Python di folder `.venv` dan mengunduh pustaka yang dibutuhkan. Langkah inilah satu-satunya yang membutuhkan internet.

**Langkah 4. Pilih cara menjalankan.** Untuk langsung memakai aplikasinya, klik dua kali `jalankan.bat`. Untuk membuat file `.exe` sendiri, klik dua kali `buat_exe.bat`; hasilnya ada di folder `dist\PrimeDF`.

**Memperbarui kode sumber.** Klik dua kali `perbarui.bat`. Skrip ini mengambil versi terbaru dari GitHub dengan `git pull`, lalu menjalankan `setup.bat` bila daftar pustaka berubah. Folder `.venv` dan berkas pribadi Anda tidak tersentuh.

## Menjadikan PrimeDF pembuka PDF

Bila memakai pemasang dan Anda mencentang pilihan "Buka dengan", PrimeDF sudah muncul di daftar itu. Untuk menjadikannya pembuka bawaan, atau bila memakai versi portabel, klik kanan sebuah berkas PDF di File Explorer, pilih **Open with**, lalu **Choose another app**. Klik **Choose an app on your PC**, pilih PrimeDF atau arahkan ke `PrimeDF.exe`, lalu centang **Always**. Sejak itu, klik dua kali berkas PDF akan langsung membukanya di PrimeDF. Pengaturan ini berlaku untuk akun Anda saja dan tidak membutuhkan hak admin.

## Peringatan Windows saat pertama kali dibuka

Karena pemasang dan `PrimeDF.exe` tidak memiliki tanda tangan digital penerbit, Windows SmartScreen mungkin menampilkan pesan "Windows protected your PC" saat aplikasi pertama kali dibuka. Untuk melanjutkan, klik **More info**, lalu **Run anyway**. Bila komputer kantor memakai kebijakan yang hanya mengizinkan aplikasi tertentu (misalnya AppLocker), aplikasi ini akan diblokir. Dalam kondisi itu, mintalah izin kepada pengelola TI kantor dan jangan mencoba mengakali kebijakan tersebut.

## Cara memakai

**Membaca.** Buka PDF lewat tombol "Buka" di tab Berkas atau Ctrl+O. Gulir dengan roda mouse. Zoom diatur di pojok kanan bawah: tombol perkecil dan perbesar, serta kotak persentase yang bisa dipilih (50% sampai 400%, Lebar halaman, Satu halaman) atau diketik langsung, misalnya 130 lalu Enter. Ctrl+roda mouse, Ctrl+tanda tambah, dan Ctrl+tanda kurang juga mengubah zoom, dan Ctrl+0 kembali ke lebar halaman. Ketik nomor halaman di bilah status untuk melompat. Ctrl+F membuka kotak pencarian; Enter menuju hasil berikutnya, Shift+Enter hasil sebelumnya.

**Memilih dan menyalin teks.** Dengan alat "Pilih teks", tarik dari awal sampai akhir teks yang diinginkan, lalu tekan Ctrl+C. Klik kanan pada teks terpilih untuk memberi stabilo, garis bawah, atau coretan.

**Warna stabilo dan anotasi.** Di tab Ulas, tombol "Warna stabilo" berisi pilihan kuning, hijau, biru muda, merah muda, oranye, serta warna lain. Tombol "Warna" di kelompok Gaya mengatur warna garis bawah, coretan, catatan, bentuk, dan pena. Untuk mengganti warna anotasi yang sudah ada, klik kanan anotasinya lalu pilih "Warna", atau pilih anotasinya dengan alat "Pilih" lalu pilih warna dari tombol tadi. Stabilo pada beberapa kata sebaris dibuat menyambung, termasuk spasi di antaranya.

**Menambah teks.** Pilih "Teks" di kelompok Tambah pada tab Edit, klik posisi di halaman, lalu langsung ketik di tempat itu. Tidak ada jendela terpisah: kotak ketik muncul di halaman, dan tab **Format teks** muncul di pita untuk mengatur jenis, ukuran, warna, tebal, miring, dan perataan huruf. Ukuran dan warna awalnya diatur di kelompok "Teks baru" pada tab Edit. Tekan Ctrl+Enter atau klik di luar kotak untuk menempatkan teks, Esc untuk membatalkan. Teks yang sudah ditempatkan menjadi bagian halaman dan bisa diubah lagi dengan alat Edit. Kotak teks dari versi PrimeDF sebelumnya (anotasi) tetap bisa dipindah, diubah isinya langsung di halaman (klik ganda), atau dihapus dengan alat "Pilih" di kelompok Objek terpilih.

**Menyunting teks dan gambar yang sudah ada.** Pilih "Edit teks & gambar" di tab Edit (juga tersedia di tab Beranda sebagai "Edit"). Setiap blok teks dan gambar di halaman diberi garis bantu putus-putus. Klik sebuah blok teks untuk membuka kotak penyuntingan tepat di atas teks tersebut dengan kursor di titik yang diklik, lalu ketik perubahan seperti menyunting dokumen biasa. Seret di atas teks untuk memilih sebagian teksnya. Tekan Ctrl+Enter atau klik di luar kotak untuk menerapkan, Esc untuk membatalkan.

Selama kotak penyuntingan terbuka, tab **Format teks** muncul di pita, seperti di Word. Isinya: jenis huruf, ukuran huruf, tombol perbesar dan perkecil huruf, ubah huruf besar-kecil, hapus format, tebal, miring, garis bawah, coret, subskrip, superskrip, warna huruf, stabilo, rata kiri, rata tengah, rata kanan, rata kanan-kiri, dan spasi baris. Format berlaku untuk teks yang dipilih. Bila tidak ada yang dipilih dan kursor berada di tengah kata, format berlaku untuk kata itu; bila kursor berada di spasi, format berlaku untuk huruf yang diketik berikutnya. Perataan berlaku per paragraf, sedangkan spasi baris berlaku untuk seluruh blok. Tab ini hilang lagi setelah suntingan diterapkan atau dibatalkan. Untuk memindahkan paragraf, arahkan tetikus ke bloknya, lalu seret pegangan kecil bertitik di kiri atas blok ke posisi baru. Klik kanan pada blok teks untuk pilihan "Hapus blok teks".

Gambar di dalam PDF dapat diklik untuk dipilih. Tarik gambar untuk memindahkannya, tarik salah satu sudutnya untuk mengubah ukuran (perbandingan sisi tetap terjaga), dan tekan Delete untuk menghapusnya. Klik kanan pada gambar untuk mengganti gambar dengan berkas lain atau menyimpannya ke komputer. Penghapusan dan perubahan gambar hanya berlaku pada halaman tersebut, sehingga logo yang sama di halaman lain tetap utuh. Semua perubahan bisa dibatalkan dengan Ctrl+Z.

Huruf hasil suntingan diambil dari huruf asli yang tertanam di PDF bila tertanam lengkap. Bila hanya tertanam sebagian, aplikasi mencari huruf dengan nama yang sama di folder Fonts Windows, dan bila tidak ada, memakai huruf standar PDF yang paling mirip (Helvetica, Times, atau Courier). Nama huruf yang dipakai ditampilkan di bilah status. Teks yang berdampingan, misalnya dua kolom tanda tangan, dikenali sebagai blok terpisah walaupun di dalam berkas tersimpan sebagai satu kelompok. Dalam satu blok, setiap baris mempertahankan warna dan ketebalannya sendiri (misalnya surel biru di atas nama hitam), dan garis bawah serta tautan surel ikut terjaga dan ikut berpindah bila bloknya digeser. Format di dalam kalimat, misalnya satu kata tebal atau berwarna, dibaca dari dokumen asli dan dipertahankan saat teks disunting.

**Menghapus isi suatu area.** "Hapus isi area" menghapus semua isi di dalam kotak yang ditarik, termasuk teks, bagian gambar, garis, dan bentuk vektor seperti tabel atau stempel yang tidak bisa dipilih sebagai gambar. Baris di atas dan di bawah kotak tidak ikut terpotong.

**Halaman hasil scan.** Halaman scan pada dasarnya satu gambar utuh, sehingga tulisannya tidak bisa disunting sebagai teks walaupun sudah di-OCR (teks hasil OCR sengaja tidak ditampilkan sebagai blok yang dapat disunting). Untuk mengubah isinya, gunakan "Hapus isi area" atau "Tutup putih", lalu "Teks" di kelompok Tambah.

**Gambar dan tanda tangan.** Pilih "Gambar" di kelompok Tambah, klik atau tarik kotak di halaman, lalu pilih berkas gambar. Untuk tanda tangan, gunakan gambar PNG berlatar transparan agar menyatu dengan dokumen.

**Tutup putih.** Pilih "Tutup putih" di kelompok Hapus & tutup pada tab Edit, lalu tarik kotak di halaman. Kotak putih yang terbentuk adalah objek: setelah dibuat ia langsung terpilih, sehingga ukurannya bisa diubah lewat pegangan di pojok dan sisinya. Kapan saja, termasuk setelah berkas disimpan dan dibuka lagi, kotak itu bisa dipilih dengan alat "Pilih objek" (tab Beranda) atau "Pilih" (tab Edit) untuk dipindah, diganti warna isinya di tab Format bentuk bila latar halamannya tidak putih, atau dihapus dengan Delete maupun tombol Hapus. Tutup putih yang dibuat dengan PrimeDF 0.5.0 ke bawah tergambar langsung di halaman; klik sekali dengan alat Pilih untuk mengubahnya menjadi objek, lalu hapus atau pindah seperti biasa.

**Tutup putih bukan redaksi.** "Tutup putih" hanya menutupi tampilan. Teks di bawahnya masih ada di dalam berkas dan bisa disalin orang lain, dan kotaknya bisa dihapus di aplikasi PDF mana pun. Untuk menghilangkan data seperti NIK atau NPWP secara permanen, gunakan "Hapus isi area" di tab Edit atau "Redaksi permanen" di tab Lindungi. Perlu diketahui juga bahwa "Whiteout" di Nitro PDF bekerja seperti "Hapus isi area", yaitu menghapus isi secara permanen.

**Pilih, Ubah isi, dan Hapus.** Alat "Pilih" hanya memilih anotasi: stabilo, garis bawah, coretan, catatan, bentuk, stempel, dan tutup putih. Tombol "Ubah isi" dan "Hapus" baru aktif setelah ada yang terpilih; "Ubah isi" khusus untuk catatan dan kotak teks. Teks dan gambar asli halaman bukan anotasi, sehingga tidak bisa dipilih dengan alat ini: klik ganda pada teks atau gambar itu untuk langsung membukanya di mode Edit.

**Redaksi permanen.** Simpan dokumen terlebih dahulu, lalu klik "Redaksi permanen" di tab Lindungi. Di jendela redaksi, centang jenis data yang dicari (NIK, NPWP 15 dan 16 digit, surel, nomor telepon), ketik kata atau frasa tambahan bila perlu, lalu klik "Cari data sensitif". Untuk data yang tidak terdeteksi otomatis, klik "Tandai area manual…". Terakhir, klik "Terapkan redaksi dan simpan…". Aplikasi menghapus teks dan piksel gambar di bawah kotak hitam, lalu memeriksa ulang berkas hasil. Berkas asli tidak diubah.

**Halaman.** Tombol di tab Halaman bekerja pada halaman yang sedang tampil di tengah layar. "Ekstrak" dan "Pisahkan" menerima rentang seperti `1-3, 7, 10-`.

**Password.** "Simpan" biasa mempertahankan password berkas yang sudah ada. "Kunci dengan password" di tab Lindungi membuat salinan yang terkunci dengan enkripsi AES-256. "Buka kunci" membuat salinan tanpa kunci untuk berkas yang tadinya berpassword.

**Konversi ke Word, Excel, dan gambar.** Di tab Alat, kelompok Konversi, pilih "Ke Word", "Ke Excel", atau "Ke gambar". Di jendela yang muncul, jenis hasil masih bisa diganti, lalu tentukan halamannya: semua, halaman yang sedang tampil, atau rentang seperti `1-3, 7`. Perubahan yang belum disimpan, stabilo, kotak teks, dan tanda tangan ikut terbawa. Berkas PDF aslinya tidak diubah.

"Ke Word" menyusun ulang paragraf, tabel, gambar, dan tautan surel menjadi .docx yang bisa disunting. Dokumen ketikan seperti surat, invoice, dan surat kuasa umumnya tersusun rapi. Tata letak yang rumit, misalnya kotak teks melayang, mungkin tidak sama persis sehingga perlu dirapikan sedikit di Word.

"Ke Excel" mengambil tabel bergaris ke lembar kerja. Tabel yang bersambung ke halaman berikutnya disatukan tanpa judul kolom ganda. Nominal seperti "Rp 1.500.000,00", persentase, dan tanggal berformat hari/bulan/tahun diubah menjadi angka atau tanggal sehingga bisa dijumlahkan dan diurutkan. NIK, NPWP, nomor telepon, dan kode berawalan nol tetap disimpan sebagai teks, karena Excel hanya menyimpan 15 digit angka dan akan mengubah digit terakhir NIK menjadi nol. Halaman tanpa tabel bergaris diambil per baris teks, dipecah menjadi kolom di celah yang lebar. Hasil Excel sebaiknya selalu diperiksa sebelum dipakai.

"Ke gambar" menyimpan setiap halaman sebagai PNG (tajam, cocok untuk dokumen) atau JPG (lebih kecil), dengan resolusi 96 dpi untuk layar dan pesan, 150 dpi standar, atau 300 dpi untuk cetak. Berkas yang sudah ada tidak ditimpa.

Halaman hasil scan tidak berisi teks, jadi untuk Word dan Excel jalankan "OCR" dulu. Konversi pertama dalam satu sesi butuh beberapa detik lebih lama karena pustaka konversi baru dimuat saat itu.

**Mencetak.** Klik "Cetak" di tab Berkas, ikon printer di bagian atas, atau tekan Ctrl+P. Dialog cetak Windows muncul untuk memilih printer, jumlah salinan, dan halaman. Halaman yang lebih besar dari kertas diperkecil agar muat, halaman mendatar diputar otomatis, dan halaman kecil tidak diperbesar. Stabilo, stempel, kotak teks, dan perubahan yang belum disimpan ikut tercetak. Bila printer menolak, aplikasi menawarkan membuka salinan dokumen di Microsoft Edge untuk dicetak dari sana.

**Membuat PDF dari berkas lain.** Klik "Buat PDF" di tab Berkas (atau di layar awal), tambahkan foto, hasil scan, dokumen Word, Excel, PowerPoint, atau PDF, atur urutannya, lalu klik "Buat PDF…". Semua berkas digabung menjadi satu PDF baru yang langsung dibuka. Gambar ditaruh di kertas A4, F4 (folio), atau ukuran aslinya, dan foto dari ponsel diputar otomatis sesuai orientasinya. "Tempel gambar" mengambil gambar atau tangkapan layar yang sedang ada di clipboard. Dokumen Office diubah memakai Microsoft Office yang terpasang, atau LibreOffice bila Office tidak ada; dokumen yang sedang Anda buka di Office tidak ikut tertutup.

**Header, footer, nomor halaman, Bates, dan watermark.** Tombolnya ada di tab Halaman, kelompok Tanda halaman. Isi kotak kiri, tengah, atau kanan di bagian atas dan bawah, lalu sisipkan kode yang diganti otomatis di setiap halaman: `{halaman}`, `{jumlah}`, `{tanggal}`, `{berkas}`, dan `{bates}`. Nomor Bates terdiri dari awalan, nomor awal, dan jumlah digit, misalnya `KPP-000001`. Watermark bisa berupa teks atau gambar, dengan kepekatan, sudut, dan pilihan di atas atau di belakang isi halaman. Pratinjau di sisi kanan menunjukkan hasilnya sebelum diterapkan. Halaman yang diputar tetap mendapat header dan footer yang tegak. Semua tanda yang dipasang PrimeDF bisa dihapus lagi lewat tombol "Hapus yang sudah ada", termasuk setelah dokumen disimpan atau diredaksi.

**Stempel.** Klik "Stempel" di tab Ulas, pilih stempel, lalu klik di halaman, atau tarik kotak untuk mengatur ukurannya. Tersedia DISETUJUI, DITOLAK, TELAH DIPERIKSA, DITERIMA (dengan tanggal hari itu), RAHASIA, SEGERA, SALINAN, DRAF, dan ARSIP. "Buat stempel teks…" membuat stempel sendiri dengan pilihan warna dan tanggal. "Tambah stempel dari gambar…" memakai gambar seperti scan cap kantor; latar putih hasil scan bisa dibuat transparan. Stempel buatan sendiri disimpan di komputer ini dan tersedia untuk dokumen berikutnya.

"Kelola stempel…" di menu yang sama membuka daftar semua stempel dengan pratinjaunya. Di sana stempel buatan sendiri bisa diubah (tulisan, warna, tanggal, atau nama stempel gambar), disalin lalu diubah, diurutkan, dan dihapus. Stempel bawaan tidak bisa dihapus, tetapi bisa disembunyikan dari menu dan dimunculkan lagi. Mengubah daftar ini tidak mengubah stempel yang sudah ditempel di dokumen.

Stempel yang baru ditempel langsung terpilih. Seret pojoknya untuk mengubah ukuran (perbandingan sisinya tetap), seret bagian tengahnya dengan alat "Pilih" untuk memindah, tekan Delete untuk menghapus, atau atur kepekatannya di tab Format bentuk.

**Bentuk.** Kelompok "Gambar bentuk" di tab Ulas berisi kotak, elips, awan (kotak bertepi bergelombang), poligon, garis, panah, panah dua arah, garis berantai, dan pena bebas. Tarik di halaman untuk kotak, elips, awan, garis, dan panah; tahan Shift agar kotak menjadi persegi dan elips menjadi lingkaran. Untuk poligon dan garis berantai, klik setiap titik sudutnya, lalu klik ganda atau tekan Enter untuk selesai; Esc membatalkan, dan mengklik titik pertama menutup poligon.

Bentuk yang baru dibuat langsung terpilih, dan tab **Format bentuk** muncul di pita, seperti Shape Format di Word. Isinya: warna garis, tebal dan jenis garis (penuh, putus-putus, titik-titik), warna isi atau tanpa isian, tepi awan, ujung garis di awal dan akhir (tanpa ujung, panah terbuka, panah penuh, bulatan, kotak), kepekatan (100%, 75%, 50%, 25%), serta lebar dan tinggi dalam milimeter. Pilihan di tab ini berlaku untuk bentuk yang sedang dipilih dan untuk bentuk berikutnya. Bentuk yang sudah ada dipilih dengan alat "Pilih": seret bagian tengahnya untuk memindah, seret pegangan di pojok atau sisi untuk mengubah ukuran, dan tekan Delete untuk menghapus. Semua perubahan bisa diurungkan dengan Ctrl+Z.

**Mengisi formulir.** PDF yang punya kolom isian langsung bisa diisi: klik kolomnya dengan alat Tangan atau Pilih teks. Kolom teks berubah menjadi kotak ketik; Enter menyimpan (Ctrl+Enter untuk kolom beberapa baris), Tab pindah ke kolom berikutnya, Esc membatalkan. Kotak centang dan tombol pilihan berubah saat diklik, dan daftar pilihan membuka menu. Di tab Formulir, "Sorot kolom" memberi garis di sekitar setiap kolom, "Kosongkan" menghapus semua isian, dan "Ratakan" menjadikan isian bagian halaman sehingga tidak bisa diubah lagi. Kolom yang dikunci pembuat formulir (hanya-baca) tidak bisa diisi.

**Tautan.** Klik tautan dengan alat Tangan atau Pilih teks untuk mengikutinya. Tautan ke halaman lain di dokumen langsung berpindah halaman. Alamat web atau surel dibuka di peramban atau aplikasi surel setelah Anda setujui; PrimeDF sendiri tidak mengakses internet. Tautan yang menjalankan berkas atau program lain tidak dibuka. Untuk membuat tautan, pilih alat "Tautan" di tab Formulir lalu tarik kotak di halaman. Dengan alat itu, tautan yang ada tampak bergaris biru dan bisa diklik untuk diubah atau dihapus. "Tautan otomatis" menjadikan setiap alamat web dan surel yang tertulis di halaman bisa diklik.

**Bookmark.** Bilah samping punya dua tampilan: "Halaman" untuk gambar mini dan "Bookmark" untuk daftar isi dokumen. Klik bookmark untuk pindah ke halamannya. Ctrl+B atau tombol "Tambah" di tab Formulir menambah bookmark untuk halaman yang sedang tampil; bila ada teks terpilih, teks itu dipakai sebagai judul. Klik kanan bookmark untuk mengganti nama, memindah, menjadikannya sub-bookmark, mengarahkannya ke halaman yang sedang tampil, atau menghapusnya. Sub-bookmark ikut pindah atau terhapus bersama induknya.

**Memotong halaman.** Pilih alat "Potong" di tab Halaman, tarik kotak bagian halaman yang ingin dipertahankan, lalu pilih halaman yang dipotong: halaman itu saja, semua halaman, atau rentang tertentu. Bagian di luar kotak hanya disembunyikan, sehingga "Batalkan potongan" bisa mengembalikannya. Untuk menghapus data sensitif secara permanen, gunakan Redaksi, bukan potong.

**Password dan izin.** "Kunci & batasi" di tab Lindungi menyimpan salinan berenkripsi AES-256. Isi password pembuka bila berkas hanya boleh dibuka orang tertentu, dan hilangkan centang izin (mencetak, menyalin, mengubah, berkomentar, mengisi formulir, menyusun halaman) untuk membatasi apa yang boleh dilakukan pembacanya. Larangan izin memerlukan password pemilik yang berbeda dari password pembuka. Saat membuka dokumen yang dibatasi, PrimeDF menyebutkan batasannya di baris status dan mematuhinya. Bila Anda memegang password pemiliknya, "Buka izin" membuka semua batasan untuk sesi itu; batasan tetap tersimpan di berkas saat disimpan. Izin dipatuhi oleh aplikasi PDF yang mengikuti standar, tetapi bukan pengaman mutlak, jadi data yang benar-benar rahasia tetap perlu password pembuka.

**Tanda tangan digital.** Tanda tangan digital bersertifikat membuktikan siapa yang menandatangani dan bahwa dokumen tidak berubah sesudahnya. Anda butuh ID digital: buat sendiri lewat "ID digital" di tab Lindungi, atau impor berkas PFX/P12 yang sudah Anda punya. Untuk menandatangani, pilih "Tandatangani" di tab Lindungi, tarik kotak tempat tanda tangan di halaman (atau klik untuk ukuran bawaan), isi password ID, alasan, dan lokasi, lalu pilih nama berkas baru. Gambar tanda tangan basah hasil scan bisa ditambahkan ke tampilannya. Hasilnya selalu disimpan sebagai berkas baru dan langsung dibuka; berkas aslinya tidak berubah. Kolom tanda tangan kosong yang sudah disiapkan di formulir bisa ditandatangani dengan mengkliknya. Dokumen yang sudah ditandatangani bisa ditandatangani lagi oleh orang lain tanpa merusak tanda tangan pertama, asalkan tidak ada perubahan lain.

Setelah ditandatangani, perubahan apa pun pada isi dokumen membuat tanda tangan tidak sah. Karena itu PrimeDF tidak menimpa berkas bertanda tangan: "Simpan" menawarkan berkas baru bila ada perubahan.

**Memeriksa tanda tangan.** Klik tanda tangan di halaman, atau pilih "Periksa" di tab Lindungi. Setiap tanda tangan mendapat salah satu dari tiga status. "Sah" berarti dokumen utuh dan sertifikatnya dipercaya. "Utuh, identitas belum dipercaya" berarti dokumen tidak berubah, tetapi sertifikat penanda tangan belum dikenal komputer ini; pastikan langsung kepada penanda tangan, lalu pilih "Percayai sertifikat ini" setelah sidik jarinya cocok. "Tidak sah" berarti dokumen diubah sesudah ditandatangani. Pemeriksaan berjalan tanpa internet, sehingga status pencabutan sertifikat tidak diperiksa, dan waktu tanda tangan berasal dari jam komputer penanda tangan.

ID digital buatan PrimeDF dibuat sendiri (self-signed): sah untuk membuktikan keutuhan dokumen, tetapi penerima perlu memercayainya lebih dulu. Penerima yang memakai PrimeDF cukup memilih "Percayai sertifikat ini" setelah mencocokkan sidik jarinya dengan Anda. Untuk penerima yang memakai Adobe Acrobat, bagikan berkas sertifikat (.cer) dari "ID digital", "Simpan sertifikat", lalu mereka mengimpornya sebagai sertifikat tepercaya. Untuk tanda tangan elektronik tersertifikasi, gunakan sertifikat dari Penyelenggara Sertifikasi Elektronik (PSrE) bila PSrE Anda menyediakannya dalam bentuk berkas PFX/P12. Kunci ID buatan PrimeDF disimpan terenkripsi di `%LOCALAPPDATA%\PrimeDF\id_digital`; password-nya tidak disimpan dan tidak bisa dipulihkan bila lupa.

**Membandingkan dokumen.** "Bandingkan dokumen" di tab Alat membandingkan teks dokumen yang sedang dibuka dengan PDF lain, kata demi kata. Hasilnya berupa PDF baru: halaman ringkasan berisi jumlah dan rincian perubahan, lalu setiap pasangan halaman berdampingan dengan stabilo merah untuk teks yang dihapus dan hijau untuk teks yang ditambahkan. Pilih apakah dokumen yang dibuka adalah versi lama atau baru. Perbedaan gambar, warna, dan tata letak tidak diperiksa, dan halaman hasil scan perlu di-OCR dulu.

**Kompres dan OCR.** Di tab Alat, "Kompres" menyimpan versi yang lebih kecil sebagai berkas baru. "OCR" membaca halaman hasil scan sehingga isinya bisa dicari, disalin, dan diberi stabilo; simpan dokumen untuk menerapkan hasilnya. Untuk banyak berkas sekaligus, gunakan tombol di kelompok "Banyak berkas".

## Pintasan papan ketik

| Pintasan | Fungsi |
|---|---|
| Ctrl+O | Buka PDF |
| Ctrl+S | Simpan |
| Ctrl+Shift+S | Simpan sebagai |
| Ctrl+W | Tutup dokumen |
| Ctrl+P | Cetak |
| Ctrl+Z / Ctrl+Y | Urungkan / ulangi |
| Ctrl+F | Cari teks |
| Ctrl+C | Salin teks terpilih |
| Ctrl+B | Tambah bookmark untuk halaman ini (di luar mode edit) |
| Enter / Tab / Esc | Simpan isian kolom / kolom berikutnya / batal (saat mengisi formulir) |
| Ctrl+tambah / Ctrl+kurang / Ctrl+0 | Perbesar / perkecil / lebar halaman |
| Page Up / Page Down / Home / End | Pindah halaman |
| Delete | Hapus objek atau gambar terpilih |
| Ctrl+Enter | Terapkan suntingan teks |
| Ctrl+B / Ctrl+I / Ctrl+U | Tebal / miring / garis bawah (saat menyunting teks) |
| Ctrl+L / Ctrl+E / Ctrl+R / Ctrl+J | Rata kiri / tengah / kanan / kanan-kiri (saat menyunting teks) |
| Ctrl+] / Ctrl+[ | Perbesar / perkecil huruf (saat menyunting teks) |
| Ctrl+Tab | Pindah antartab dokumen |
| Esc | Batalkan suntingan teks, pilihan, pencarian, atau dialog |

## Batasan

PrimeDF mengisi formulir yang sudah ada, tetapi belum bisa membuat kolom formulir baru. Tanda tangan digital belum bisa dipasang pada PDF berpassword, belum memakai stempel waktu dari server (TSA), dan belum memeriksa status pencabutan sertifikat, karena ketiganya memerlukan internet. Formulir XFA (format lama Adobe LiveCycle) dan skrip JavaScript di dalam formulir tidak dijalankan, sehingga hitungan otomatis di formulir seperti itu perlu diisi sendiri.

## Menambah bahasa OCR

Paket ini sudah berisi data bahasa Indonesia (`ind`) dan Inggris (`eng`). Untuk bahasa lain, unduh berkas `.traineddata` dari https://github.com/tesseract-ocr/tessdata_fast atau https://github.com/tesseract-ocr/tessdata_best (versi *best* lebih akurat tetapi lebih lambat), lalu letakkan di folder `tessdata`. Pada versi `.exe`, folder itu berada di `PrimeDF\_internal\tessdata`.

## Ikon aplikasi

Paket ini tidak menyertakan ikon aplikasi (ikon di menu pita sudah tersedia di folder `icons`), sehingga `PrimeDF.exe` memakai ikon bawaan Windows. Bila ingin memakai ikon sendiri, letakkan `icon.ico` (untuk berkas .exe) dan `icon.png` (untuk jendela aplikasi) di folder ini sebelum menjalankan `buat_exe.bat`.

## Lokasi berkas aplikasi

Catatan galat disimpan di `%LOCALAPPDATA%\PrimeDF\galat.log`, dan daftar berkas terbaru di `%LOCALAPPDATA%\PrimeDF\terbaru.json`. Keduanya hanya berisi pesan teknis dan lokasi berkas, bukan isi dokumen Anda. Folder yang sama menyimpan stempel buatan sendiri (`stempel`), ID digital buatan PrimeDF (`id_digital`), daftar ID digital (`id_digital.json`), sertifikat yang Anda percayai (`sertifikat_tepercaya`), dan pilihan terakhir di dialog tanda tangan (`tanda_tangan.json`). Salin folder `id_digital` ke tempat aman sebagai cadangan; tanpa berkas itu, ID digital tidak bisa dipakai lagi.

## Versi dan pembaruan

Nomor versi ditulis dalam tiga angka, X.Y.Z, dan tercantum di nama pemasang (misalnya `PrimeDF-Setup-0.4.1.exe`), di tag rilis GitHub (misalnya `v0.4.0`), serta di tab Berkas, tombol Tentang. Angka terakhir (Z) naik untuk perbaikan kecil dan penyesuaian tampilan. Angka tengah (Y) naik untuk fitur baru, dan angka terakhir kembali ke 0. Angka pertama (X) naik untuk perubahan besar yang mengubah cara kerja aplikasi. Penomoran dimulai dari 0.0.0.

Pengguna pemasang cukup menjalankan pemasang versi baru. Pengguna kode sumber cukup menjalankan `perbarui.bat`.

## Isi folder

`app.py` adalah jendela utama dengan menu pita, dan `tabbar.py` berisi baris tab dokumen. `docview.py` berisi penampil halaman, `editmode.py` berisi mode edit teks dan gambar langsung, `richtext.py` berisi kotak penyunting teks berformat, dan `formatbar.py` berisi tab Format teks. `icons.py` memuat ikon dari folder `icons` dan menampilkan tooltip. `printing.py` berisi pencetakan langsung, `create.py` dan `createui.py` pembuatan PDF dari berkas lain, `pagemarks.py` dan `pagemarksui.py` header, footer, Bates, dan watermark, serta `stamps.py` stempel dan pengelolanya. `shapes.py` berisi bentuk dan gayanya, dan `shapeui.py` tab Format bentuk. `forms.py` dan `formui.py` berisi pengisian formulir, tautan, dan potong halaman, `bookmarks.py` panel bookmark, dan `protect.py` dialog password dan izin. `signing.py` berisi ID digital, penandatanganan, dan pemeriksaan tanda tangan, `compare.py` perbandingan dokumen, dan `signui.py` jendela keduanya. `convert.py` berisi konversi ke Word, Excel, dan gambar, dan `convertui.py` berisi jendela pilihannya. `editing.py` berisi operasi penyuntingan, `core.py` berisi pemrosesan kompres, OCR, dan redaksi, dan `panels.py` berisi tema serta jendela alat. Tidak ada satu pun berkas yang membuka koneksi jaringan; tautan web di dalam PDF hanya diteruskan ke peramban setelah Anda setujui. `tessdata` berisi data bahasa OCR. Folder `tests` berisi uji otomatis (`test_core.py`, `test_editing.py`, `test_convert.py`, `test_v02.py`, `test_v03.py`, `test_v04.py`, `test_v041.py`, dan `test_v05.py`) yang dijalankan satu per satu, misalnya `.venv\Scripts\python.exe tests\test_v03.py`. Folder `installer` berisi naskah pemasang Inno Setup, `.github/workflows/build.yml` berisi langkah pembangunan otomatis di GitHub, dan `perbarui.bat` memperbarui kode sumber dari GitHub. `THIRD_PARTY.txt` berisi keterangan lisensi komponen pihak ketiga.
