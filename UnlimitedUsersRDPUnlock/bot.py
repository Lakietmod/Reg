import telebot
import re
import psutil
import subprocess
import time
import sqlite3
import logging
import os
import platform
from datetime import datetime, timedelta
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# Cấu hình logging
logging.basicConfig(filename='bot.log', level=logging.INFO, 
                   format='%(asctime)s - %(levelname)s - %(message)s')

# Lấy token từ biến môi trường
API_TOKEN = os.getenv('BOT_TOKEN')
if not API_TOKEN:
    logging.error("BOT_TOKEN not set in environment variables")
    raise ValueError("Please set BOT_TOKEN environment variable")

bot = telebot.TeleBot(API_TOKEN)

# Hằng số
ADMIN_IDS = [6528824512]  # Danh sách ID admin
GROUP_CHAT_ID = '-1002157129763'  # ID nhóm Telegram
COMMAND_COOLDOWN = 30  # giây
ACCOUNT_EXPIRY = 7 * 24 * 3600  # 7 ngày
MIN_ACCOUNT_AGE = 24 * 3600  # 1 ngày cho referral

# Biến lưu trạng thái
user_data = {}
last_command_time = {}
pending_requests = {}  # Lưu tạm các yêu cầu chờ duyệt

# Hỗ trợ đa ngôn ngữ
LANGUAGES = {
    'vi': {
        'welcome': "Chào mừng bạn đến với bot đăng ký VPS free!\nBản quyền thuộc về ducvps123",
        'join_group': "Vui lòng tham gia nhóm Telegram của chúng tôi để sử dụng bot!",
        'cooldown': "Vui lòng đợi {0} giây trước khi thử lại.",
        'username_prompt': "Vui lòng nhập tên user mới (3-15 ký tự, chỉ chữ cái và số):",
        'password_prompt': "Vui lòng nhập mật khẩu (ít nhất 8 ký tự, có chữ hoa, chữ thường, số, ký tự đặc biệt):",
        'invalid_username': "Tên user chỉ được chứa chữ cái, số, từ 3-15 ký tự. Vui lòng nhập lại:",
        'invalid_password': "Mật khẩu phải có ít nhất 8 ký tự, bao gồm chữ hoa, chữ thường, số và ký tự đặc biệt (ví dụ: !@#$). Vui lòng nhập lại:",
        'confirm_prompt': "Yêu cầu tạo tài khoản:\nUser: {0}\nMật khẩu: {1}****\nĐang chờ admin duyệt.",
        'request_submitted': "Yêu cầu tạo tài khoản đã được gửi. Vui lòng chờ admin duyệt.",
        'success_create': "User '{0}' đã được tạo thành công.\nIP: {1}\nUSER: {0}\nPASSWORD: {2}\nHết hạn: {3}\nHướng dẫn: Sử dụng Remote Desktop với IP, user và password trên.",
        'user_exists': "User '{0}' đã tồn tại. Vui lòng thử tên khác.",
        'no_accounts': "Bạn chưa tạo tài khoản nào.",
        'referral_link': "Link mời bạn bè của bạn:\n{0}\nMỗi bạn bè tham gia sẽ cho bạn +1 lượt tạo tài khoản!",
        'referral_success': "Bạn được mời bởi ID {0}. Họ nhận được +1 lượt tạo tài khoản!",
        'error': "Hệ thống gặp sự cố, vui lòng thử lại sau.",
        'admin_only': "Bạn không có quyền truy cập lệnh này.",
        'accounts_list': "Danh sách tài khoản của bạn:\n{0}",
        'admin_pending_request': "Yêu cầu tạo tài khoản mới:\nChat ID: {0}\nUser: {1}\nMật khẩu: {2}****\nChọn hành động:",
        'request_approved': "Yêu cầu tạo tài khoản '{0}' đã được duyệt.",
        'request_rejected': "Yêu cầu tạo tài khoản '{0}' đã bị từ chối.",
        'no_pending_requests': "Không có yêu cầu nào đang chờ duyệt.",
        'help_text': (
            "Chào mừng bạn đến với bot đăng ký VPS free!\n"
            "Bản quyền thuộc về https://mtdvps.com/\n"
            "Tham gia nhóm: https://t.me/+o6KRHMd59As0OTE1\n"
            "FB: https://www.facebook.com/ducvps123\n"
            "TELE: @ducvps123\n"
            "Các lệnh:\n"
            "/new - Gửi yêu cầu tạo VPS NAT mới\n"
            "/myaccounts - Xem tài khoản đã tạo\n"
            "/refer - Lấy link mời bạn bè\n"
            "/help - Hướng dẫn sử dụng\n"
            "Lưu ý:\n"
            "- Phải tham gia nhóm Telegram.\n"
            "- Yêu cầu tạo tài khoản cần admin duyệt.\n"
            "- Tài khoản hết hạn sau 7 ngày."
        )
    }
}

# Khởi tạo SQLite
def init_db():
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS accounts
                 (chat_id TEXT, username TEXT, timestamp REAL, expiry REAL)''')
    c.execute('''CREATE TABLE IF NOT EXISTS referrals
                 (inviter_id TEXT, invited_id TEXT, bonus INTEGER)''')
    c.execute('''CREATE TABLE IF NOT EXISTS pending_requests
                 (chat_id TEXT, username TEXT, password TEXT, timestamp REAL)''')
    conn.commit()
    conn.close()

# Lưu yêu cầu chờ duyệt
def save_pending_request(chat_id, username, password, timestamp):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("INSERT INTO pending_requests (chat_id, username, password, timestamp) VALUES (?, ?, ?, ?)",
              (str(chat_id), username, password, timestamp))
    conn.commit()
    conn.close()

# Load danh sách yêu cầu chờ duyệt
def load_pending_requests():
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("SELECT chat_id, username, password, timestamp FROM pending_requests")
    requests = [{'chat_id': row[0], 'username': row[1], 'password': row[2], 'timestamp': row[3]} for row in c.fetchall()]
    conn.close()
    return requests

# Xóa yêu cầu chờ duyệt
def delete_pending_request(chat_id, username):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("DELETE FROM pending_requests WHERE chat_id = ? AND username = ?", (str(chat_id), username))
    conn.commit()
    conn.close()

# Lưu lịch sử tài khoản
def save_account(chat_id, username, timestamp, expiry):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("INSERT INTO accounts (chat_id, username, timestamp, expiry) VALUES (?, ?, ?, ?)",
              (str(chat_id), username, timestamp, expiry))
    conn.commit()
    conn.close()

# Load lịch sử tài khoản
def load_accounts(chat_id):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("SELECT username, timestamp, expiry FROM accounts WHERE chat_id = ?", (str(chat_id),))
    accounts = [{'username': row[0], 'timestamp': row[1], 'expiry': row[2]} for row in c.fetchall()]
    conn.close()
    return accounts

# Lưu dữ liệu referral
def save_referral(inviter_id, invited_id):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("SELECT bonus FROM referrals WHERE inviter_id = ?", (str(inviter_id),))
    result = c.fetchone()
    if result:
        bonus = result[0] + 1
        c.execute("UPDATE referrals SET bonus = ? WHERE inviter_id = ?", (bonus, str(inviter_id)))
    else:
        bonus = 1
        c.execute("INSERT INTO referrals (inviter_id, invited_id, bonus) VALUES (?, ?, ?)",
                  (str(inviter_id), str(invited_id), bonus))
    conn.commit()
    conn.close()
    return bonus

# Xóa tài khoản hết hạn
def clean_expired_accounts():
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    current_time = time.time()
    c.execute("SELECT chat_id, username, expiry FROM accounts")
    for row in c.fetchall():
        chat_id, username, expiry = row
        if current_time >= expiry:
            if platform.system() == "Windows":
                subprocess.run(['net', 'user', username, '/delete'], check=True)
            else:
                subprocess.run(['userdel', '-r', username], check=True)
            c.execute("DELETE FROM accounts WHERE chat_id = ? AND username = ?", (chat_id, username))
            logging.info(f"Deleted expired account {username} for chat_id {chat_id}")
    conn.commit()
    conn.close()

# Kiểm tra thành viên nhóm
def is_group_member(chat_id):
    try:
        member = bot.get_chat_member(GROUP_CHAT_ID, chat_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        logging.error(f"Error checking group membership: {str(e)}")
        return False

# Kiểm tra mật khẩu mạnh
def is_strong_password(password):
    return (len(password) >= 8 and
            re.search(r'[A-Z]', password) and
            re.search(r'[a-z]', password) and
            re.search(r'[0-9]', password) and
            re.search(r'[!@#$%^&*]', password))

# Kiểm tra tuổi tài khoản Telegram
def check_account_age(user_id):
    try:
        user = bot.get_chat(user_id)
        if hasattr(user, 'date'):
            account_age = time.time() - user.date
            return account_age >= MIN_ACCOUNT_AGE
        return False
    except Exception as e:
        logging.error(f"Error checking account age: {str(e)}")
        return False

# Hàm tạo inline keyboard cho xác nhận yêu cầu admin
def get_admin_confirm_keyboard(chat_id, username):
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("Duyệt", callback_data=f"approve_{chat_id}_{username}"),
        InlineKeyboardButton("Từ chối", callback_data=f"reject_{chat_id}_{username}")
    )
    return markup

# Khởi tạo DB
init_db()

# Hàm khởi động bot
@bot.message_handler(commands=['start'])
def start(message):
    lang = 'vi'
    args = message.text.split()
    if len(args) > 1:
        inviter_id = args[1]
        if str(message.chat.id) != inviter_id and is_group_member(message.chat.id):
            if check_account_age(message.chat.id):
                save_referral(inviter_id, message.chat.id)
                bot.reply_to(message, LANGUAGES[lang]['referral_success'].format(inviter_id))
            else:
                bot.reply_to(message, "Tài khoản Telegram của bạn quá mới để tham gia chương trình giới thiệu.")
    
    bot.reply_to(message, LANGUAGES[lang]['welcome'] + "\n" +
                 "FB: https://www.facebook.com/ducvps123\n" +
                 "TELE: @ducvps123\n" +
                 "Các lệnh: /new, /myaccounts, /refer, /help")

# Hàm xử lý lệnh /help
@bot.message_handler(commands=['help'])
def help_command(message):
    bot.reply_to(message, LANGUAGES['vi']['help_text'])

# Hàm xử lý lệnh /refer
@bot.message_handler(commands=['refer'])
def refer_command(message):
    lang = 'vi'
    chat_id = message.chat.id
    referral_link = f"https://t.me/{bot.get_me().username}?start={chat_id}"
    bot.reply_to(message, LANGUAGES[lang]['referral_link'].format(referral_link))

# Hàm xử lý lệnh /user (chỉ admin)
@bot.message_handler(commands=['user'])
def list_users(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        if platform.system() == "Windows":
            result = subprocess.run(['net', 'user'], capture_output=True, text=True, check=True)
            users = result.stdout.splitlines()[3:]
        else:
            result = subprocess.run(['getent', 'passwd'], capture_output=True, text=True, check=True)
            users = [line.split(':')[0] for line in result.stdout.splitlines()]
        user_list = "Danh sách người dùng:\n" + "\n".join(user.strip() for user in users if user.strip())
        bot.reply_to(message, user_list)
    except subprocess.CalledProcessError as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error listing users: {str(e)}")

# Hàm xử lý lệnh /pending (chỉ admin)
@bot.message_handler(commands=['pending'])
def list_pending_requests(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    requests = load_pending_requests()
    if not requests:
        bot.reply_to(message, LANGUAGES[lang]['no_pending_requests'])
        return
    for req in requests:
        bot.send_message(
            message.chat.id,
            LANGUAGES[lang]['admin_pending_request'].format(req['chat_id'], req['username'], req['password'][:2]),
            reply_markup=get_admin_confirm_keyboard(req['chat_id'], req['username'])
        )

# Hàm xử lý lệnh /myaccounts
@bot.message_handler(commands=['myaccounts'])
def my_accounts(message):
    lang = 'vi'
    chat_id = str(message.chat.id)
    accounts = load_accounts(chat_id)
    if not accounts:
        bot.reply_to(message, LANGUAGES[lang]['no_accounts'])
        return
    response = LANGUAGES[lang]['accounts_list'].format("")
    for entry in accounts:
        expiry_date = datetime.fromtimestamp(entry['expiry']).strftime('%Y-%m-%d %H:%M:%S')
        response += f"User: {entry['username']}, Tạo: {datetime.fromtimestamp(entry['timestamp']).strftime('%Y-%m-%d %H:%M:%S')}, Hết hạn: {expiry_date}\n"
    bot.reply_to(message, response)

# Hàm xử lý lệnh /new
@bot.message_handler(commands=['new'])
def new_user(message):
    lang = 'vi'
    chat_id = message.chat.id
    if not is_group_member(chat_id):
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("Tham gia nhóm", url="https://t.me/+o6KRHMd59As0OTE1"))
        bot.reply_to(message, LANGUAGES[lang]['join_group'], reply_markup=markup)
        return
    
    current_time = time.time()
    if chat_id in last_command_time and current_time - last_command_time[chat_id] < COMMAND_COOLDOWN:
        bot.reply_to(message, LANGUAGES[lang]['cooldown'].format(COMMAND_COOLDOWN))
        return
    last_command_time[chat_id] = current_time

    bot.reply_to(message, LANGUAGES[lang]['username_prompt'])
    user_data[chat_id] = {'step': 'username', 'lang': lang}
    logging.info(f"User {chat_id}_started request for new account")

# Hàm xử lý lệnh /disk (chỉ admin)
@bot.message_handler(commands=['disk'])
def disk_info(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        cpu_load = f"{psutil.cpu_percent(interval=1)}%"
        ram = psutil.virtual_memory()
        free_memory = f"{ram.available / (1024 ** 3):.2f} GB"
        disk_info_text = "Thông tin ổ đĩa:\n"
        for partition in psutil.disk_partitions():
            usage = psutil.disk_usage(partition.mountpoint)
            free_space_gb = usage.free / (1024 ** 3)
            total_size_gb = usage.total / (1024 ** 3)
            disk_info_text += f"{partition.device}: {free_space_gb:.2f} GB trống / {total_size_gb:.2f} GB tổng\n"
        response = f"CPU: {cpu_load}\nRAM còn trống: {free_memory}\n{disk_info_text}"
        bot.reply_to(message, response)
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error fetching disk info: {str(e)}")

# Hàm xử lý tin nhắn
@bot.message_handler(func=lambda message: True)
def handle_message(message):
    chat_id = message.chat.id
    if chat_id not in user_data:
        return
    lang = user_data[chat_id]['lang']
    step = user_data[chat_id]['step']

    if step == 'username':
        username = message.text.strip()
        if not re.match(r'^[a-zA-Z0-9]{3,15}$', username):
            bot.reply_to(message, LANGUAGES[lang]['invalid_username'])
            return
        user_data[chat_id]['username'] = username
        user_data[chat_id]['step'] = 'password'
        bot.reply_to(message, LANGUAGES[lang]['password_prompt'])
    
    elif step == 'password':
        password = message.text
        if not is_strong_password(password):
            bot.reply_to(message, LANGUAGES[lang]['invalid_password'])
            return
        user_data[chat_id]['password'] = password
        user_data[chat_id]['step'] = 'submitted'
        save_pending_request(chat_id, user_data[chat_id]['username'], password, time.time())
        bot.reply_to(message, LANGUAGES[lang]['request_submitted'])
        for admin_id in ADMIN_IDS:
            bot.send_message(
                admin_id,
                LANGUAGES[lang]['admin_pending_request'].format(chat_id, user_data[chat_id]['username'], password[:2]),
                reply_markup=get_admin_confirm_keyboard(chat_id, user_data[chat_id]['username'])
            )
        del user_data[chat_id]

# Xử lý inline keyboard
@bot.callback_query_handler(func=lambda call: True)
def callback_query(call):
    lang = 'vi'
    if call.data.startswith("approve_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_")
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT password FROM pending_requests WHERE chat_id = ? AND username = ?", (chat_id, username))
        result = c.fetchone()
        if not result:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="Yêu cầu không còn tồn tại."
            )
            return
        password = result[0]
        ip_address = "free.ducvps.com:8002"
        if create_user(username, password, chat_id):
            expiry_time = time.time() + ACCOUNT_EXPIRY
            save_account(chat_id, username, time.time(), expiry_time)
            expiry_date = datetime.fromtimestamp(expiry_time).strftime('%Y-%m-%d %H:%M:%S')
            bot.send_message(
                chat_id,
                LANGUAGES[lang]['success_create'].format(username, ip_address, password, expiry_date)
            )
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=LANGUAGES[lang]['request_approved'].format(username)
            )
            delete_pending_request(chat_id, username)
            logging.info(f"User {username} approved by admin {call.from_user.id}")
        else:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=LANGUAGES[lang]['user_exists'].format(username)
            )
    
    elif call.data.startswith("reject_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_")
        bot.send_message(
            chat_id,
            LANGUAGES[lang]['request_rejected'].format(username)
        )
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=LANGUAGES[lang]['request_rejected'].format(username)
        )
        delete_pending_request(chat_id, username)
        logging.info(f"User {username} rejected by admin {call.from_user.id}")

# Hàm tạo user
def create_user(username, password, chat_id):
    try:
        if platform.system() == "Windows":
            result = subprocess.run(['net', 'user'], capture_output=True, text=True, check=True)
            if username in result.stdout:
                logging.warning(f"Attempt to create existing user {username} by chat_id {chat_id}")
                return False
            subprocess.run(['net', 'user', username, password, '/add'], check=True)
            subprocess.run(['net', 'localgroup', 'Remote Desktop Users', username, '/add'], check=True)
            logging.info(f"User {username} created and added to Remote Desktop Users by chat_id {chat_id}")
            return True
        else:
            result = subprocess.run(['getent', 'passwd', username], capture_output=True, text=True)
            if result.returncode == 0:
                return False
            subprocess.run(['useradd', '-m', '-p', password, username], check=True)
            return True
    except subprocess.CalledProcessError as e:
        logging.error(f"Error creating user {username}: {str(e)}")
        return False

# Hàm kiểm tra và thông báo tài khoản sắp hết hạn
def check_expiry_notifications():
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    current_time = time.time()
    c.execute("SELECT chat_id, username, expiry FROM accounts")
    for row in c.fetchall():
        chat_id, username, expiry = row
        if expiry - current_time <= 24 * 3600 and expiry - current_time > 0:
            bot.send_message(
                chat_id,
                f"Tài khoản {username} của bạn sẽ hết hạn vào {datetime.fromtimestamp(expiry).strftime('%Y-%m-%d %H:%M:%S')}."
            )
    conn.close()

# Hàm chạy bot
if __name__ == '__main__':
    try:
        while True:
            clean_expired_accounts()
            check_expiry_notifications()
            bot.polling(none_stop=True, interval=0, timeout=60)
    except Exception as e:
        logging.error(f"Bot crashed: {str(e)}")
        time.sleep(5)
        bot.polling(none_stop=True, interval=0, timeout=60)
