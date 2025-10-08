from flask import Flask, render_template, request, redirect, session
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import logging
import os
#LOGGING------------
os.makedirs('logs', exist_ok=True)

# Hem dosyaya hem konsola log yaz
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Dosya loglayıcısı
file_handler = logging.FileHandler('logs/app.log')
file_handler.setLevel(logging.INFO)
file_formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
file_handler.setFormatter(file_formatter)

# Konsol loglayıcısı
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_formatter = logging.Formatter('%(message)s')  # Daha sade görünüm
console_handler.setFormatter(console_formatter)

# Önceki handler'ları temizle (tekrarlı log engeli)
if logger.hasHandlers():
    logger.handlers.clear()

# Yeni handler'ları ekle
logger.addHandler(file_handler)
logger.addHandler(console_handler)
#LOGGING-------------
app = Flask(__name__)
app.secret_key = 'gizli_anahtar'  # Oturumlar için gerekli

def init_db():
    conn = sqlite3.connect('login.db')
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS kisiler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ad TEXT NOT NULL,
            soyad TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            telefon TEXT NOT NULL UNIQUE,
            cinsiyet TEXT NOT NULL,
            sifre TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cart_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product_name TEXT,
            quantity INTEGER,
            unit_price REAL,
            image_url TEXT,
            FOREIGN KEY (user_id) REFERENCES kisiler(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            order_date TEXT,
            FOREIGN KEY (user_id) REFERENCES kisiler(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            product_name TEXT,
            quantity INTEGER,
            unit_price REAL,
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    ''')

    conn.commit()
    conn.close()

def get_db():
    try:
        conn = sqlite3.connect('login.db')
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error as e:
        logging.error("Veritabanına bağlanırken hata: %s", e)
        return None


@app.route('/')
def index():
    return render_template('index.html')

@app.route('/personal', methods=['GET', 'POST'])
def personal():
    if request.method == 'POST':
        try:
            ad = request.form['ad']
            soyad = request.form['soyad']
            email = request.form['email']
            telefon = request.form['telefon']
            cinsiyet = request.form['cinsiyet']
            sifre = generate_password_hash(request.form['sifre'])

            conn = sqlite3.connect('login.db')
            cursor = conn.cursor()

            cursor.execute('SELECT * FROM kisiler WHERE email = ? OR telefon = ?', (email, telefon))
            mevcut_kayit = cursor.fetchone()

            if mevcut_kayit:
                conn.close()
                return render_template("personal.html", hata="Bu e-posta veya telefon numarası zaten kayıtlı.")

            cursor.execute('''
                INSERT INTO kisiler (ad, soyad, email, telefon, cinsiyet, sifre)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (ad, soyad, email, telefon, cinsiyet, sifre))
            conn.commit()
            conn.close()

            logging.info("Yeni kullanıcı kaydedildi: %s", email)
            return redirect('/login')

        except Exception as e:
            logging.error("Kayıt sırasında hata: %s", e)
            return render_template("personal.html", hata="Bir hata oluştu. Lütfen tekrar deneyin.")

    return render_template('personal.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        try:
            email = request.form['email']
            sifre = request.form['sifre']

            conn = sqlite3.connect('login.db')
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM kisiler WHERE email=?', (email,))
            user = cursor.fetchone()
            conn.close()

            if user and check_password_hash(user[6], sifre):
                session['user_id'] = user[0]
                session['user'] = user[1]
                session['giris_basarili'] = True
                logging.info("Başarılı giriş: %s", email)
                return redirect('/products')
            else:
                error = "E-posta veya şifre bilgileri hatalı."
                logging.warning("Başarısız giriş denemesi: %s", email)

        except Exception as e:
            logging.error("Giriş sırasında hata: %s", e)
            error = "Bir hata oluştu. Lütfen tekrar deneyin."

    return render_template('login.html', error=error)

@app.route('/products')
def products():
    giris_basarili = session.pop('giris_basarili', False)  # Sadece 1 kez gösterilsin
    return render_template('products.html',giris_basarili=giris_basarili)

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return redirect('/')

@app.route('/cart')
def cart():
    if 'user_id' not in session:
        return redirect('/login')

    try:
        db = get_db()
        sepet = db.execute(
            'SELECT product_name, quantity, unit_price, image_url FROM cart_items WHERE user_id = ?',
            (session['user_id'],)
        ).fetchall()
        return render_template('cart.html', items=sepet)
    except Exception as e:
        logging.error("Sepet görüntüleme hatası: %s", e)
        return render_template('cart.html', items=[], hata="Sepet görüntülenemedi.")


# Yeni checkout route'u
@app.route('/checkout')
def checkout():
    if 'user_id' not in session:
        return redirect('/login')

    try:
        db = get_db()
        sepet = db.execute(
            'SELECT product_name, quantity, unit_price FROM cart_items WHERE user_id = ?',
            (session['user_id'],)
        ).fetchall()
        
        if not sepet:
            return redirect('/cart')
            
        return render_template('checkout.html')
    except Exception as e:
        logging.error("Checkout sayfası hatası: %s", e)
        return redirect('/cart')

# Yeni process-checkout route'u (Eski /checkout route'unun yerine)
@app.route('/process-checkout', methods=['POST'])
def process_checkout():
    if 'user_id' not in session:
        return redirect('/login')

    try:
        db = get_db()
        user_id = session['user_id']
        sepet = db.execute('SELECT product_name, quantity, unit_price FROM cart_items WHERE user_id = ?', (user_id,)).fetchall()
        if not sepet:
            return {'message': 'Sepet boş, lütfen önce ürün ekleyin.'}

        cursor = db.execute('INSERT INTO orders (user_id, order_date) VALUES (?, CURRENT_TIMESTAMP)', (user_id,))
        order_id = cursor.lastrowid
        logging.info("Oluşturulan order_id: %s", order_id)  # Log ekleyin

        for urun in sepet:
            db.execute(
                'INSERT INTO order_items (order_id, product_name, quantity, unit_price) VALUES (?, ?, ?, ?)',
                (order_id, urun['product_name'], urun['quantity'], urun['unit_price'])
            )

        db.execute('DELETE FROM cart_items WHERE user_id = ?', (user_id,))
        db.commit()

        logging.info("Sipariş tamamlandı. Sipariş No: %s", order_id)
        return redirect(f'/tesekkur?siparis_no={order_id}')
    except Exception as e:
        logging.error("Checkout işlemi hatası: %s", e)
        return {'message': 'Bir hata oluştu. Lütfen tekrar deneyin.'}, 500


@app.route('/odeme', methods=['POST'])
def odeme():
    return render_template("thank-you.html")

@app.route('/api/add-to-cart', methods=['POST'])
def add_to_cart():
    if 'user_id' not in session:
        return {'error': 'Yetkisiz erişim'}, 401

    try:
        data = request.get_json()
        user_id = session['user_id']
        product_name = data['product_name']
        quantity = data['quantity']
        unit_price = data['unit_price']
        image_url = data.get('image_url', '')

        db = get_db()
        cursor = db.cursor()

        cursor.execute(
            'SELECT id, quantity FROM cart_items WHERE user_id = ? AND product_name = ?',
            (user_id, product_name)
        )
        mevcut = cursor.fetchone()

        if mevcut:
            yeni_miktar = mevcut['quantity'] + quantity
            cursor.execute(
                'UPDATE cart_items SET quantity = ? WHERE id = ?',
                (yeni_miktar, mevcut['id'])
            )
        else:
            cursor.execute(
                '''
                INSERT INTO cart_items (user_id, product_name, quantity, unit_price, image_url)
                VALUES (?, ?, ?, ?, ?)
                ''',
                (user_id, product_name, quantity, unit_price, image_url)
            )

        db.commit()
        logging.info("Sepete ürün eklendi: %s", product_name)
        return {'message': 'Ürün sepete eklendi'}
    except Exception as e:
        logging.error("Ürün ekleme hatası: %s", e)
        return {'error': 'Bir hata oluştu'}, 500

@app.route('/tesekkur')
def tesekkur():
    siparis_no = request.args.get('siparis_no')
    return render_template("thank-you.html", siparis_no=siparis_no)

@app.route('/remove-from-cart', methods=['POST'])
def remove_from_cart():
    if 'user_id' not in session:
        return redirect('/login')

    try:
        product_name = request.form['product_name']
        db = get_db()
        db.execute(
            'DELETE FROM cart_items WHERE user_id = ? AND product_name = ?',
            (session['user_id'], product_name)
        )
        db.commit()
        logging.info("Sepetten ürün silindi: %s", product_name)
    except Exception as e:
        logging.error("Ürün silme hatası: %s", e)

    return redirect('/cart')

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='127.0.0.1', port=5000)

