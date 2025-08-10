import telebot
import re
import psutil
import subprocess
import time
import sqlite3
import logging
import os
import platform
import threading
from datetime import datetime, timedelta
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import uuid

# Cấu hình logging
logging.basicConfig(filename='bot.log', level=logging.INFO, 
                   format='%(asctime)s - %(levelname)s - %(message)s')

# Lấy token từ biến môi trường
API_TOKEN = os.getenv('BOT_TOKEN')
if not API_TOKEN:
    logging.warning("BOT_TOKEN not set, using default token")
    API_TOKEN = '7857818163:AAED8iDP-tf3w9tbnxqYzepScmzCB43RuAM'

bot = telebot.TeleBot(API_TOKEN)

# Hằng số
ADMIN_IDS = [6322672691]  # Danh sách ID admin
GROUP_CHAT_ID = '-1002259054636'  # ID nhóm Telegram
COMMAND_COOLDOWN = 30  # giây
ACCOUNT_EXPIRY = 7 * 24 * 3600  # 7 ngày
MIN_ACCOUNT_AGE = 24 * 3600  # 1 ngày cho referral
CPU_THRESHOLD = 80  # % CPU per user
RAM_THRESHOLD = 1024  # MB RAM per user
VIOLATION_WINDOW = 10 * 60  # 10 phút
MAX_VIOLATIONS = 3  # Số lần vi phạm trước khi gửi cảnh báo
MONITOR_INTERVAL = 60  # Giây giữa các lần kiểm tra

# Biến lưu trạng thái
user_data = {}
last_command_time = {}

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
        'overload_warning': "Cảnh báo: Tài khoản '{0}' của bạn đang sử dụng quá nhiều tài nguyên (CPU: {1}%, RAM: {2} MB). Vui lòng giảm tải để tránh bị khóa.",
        'admin_overload_alert': "Cảnh báo quá tải:\nUser: {0}\nChat ID: {1}\nIP: {2}\nCPU: {3}%\nRAM: {4} MB\nVi phạm: {5}/{6}\nChọn hành động:",
        'process_terminated': "Đã hủy các tiến trình của user '{0}'.",
        'account_disabled': "Tài khoản '{0}' đã bị khóa do sử dụng quá tải.",
        'user_deleted': "Tài khoản '{0}' đã bị xóa.",
        'all_users_deleted': "Đã xóa toàn bộ tài khoản người dùng.",
        'user_warned': "Đã gửi cảnh báo đến user '{0}'.",
        'reboot_request': "Yêu cầu reboot VPS đã được gửi. Vui lòng chờ admin duyệt.",
        'reboot_approved': "Yêu cầu reboot VPS cho '{0}' đã được duyệt.",
        'reboot_rejected': "Yêu cầu reboot VPS cho '{0}' đã bị từ chối.",
        'no_actions': "Không có hành động nào cho user '{0}'.",
        'commands_list': (
            "Danh sách lệnh admin:\n"
            "/pending - Xem yêu cầu tạo tài khoản đang chờ\n"
            "/user - Xem danh sách người dùng hệ thống\n"
            "/disk - Xem thông tin CPU, RAM, ổ đĩa\n"
            "/warn <username> - Gửi cảnh báo đến user\n"
            "/delete <username> - Xóa tài khoản user\n"
            "/deletealluser - Xóa toàn bộ tài khoản user\n"
            "/terminate <username> - Hủy tiến trình của user\n"
            "/disable <username> - Khóa tài khoản user\n"
            "/actions <username> - Xem lịch sử hành động của user"
        ),
        'help_text': (
            "Chào mừng bạn đến với bot đăng ký VPS free!\n"
            "Bản quyền thuộc về https://mtdvps.com/\n"
            "Tham gia nhóm: https://t.me/+o6KRHMd59As0OTE1\n"
            "FB: https://www.facebook.com/ducvps123\n"
            "TELE: @ducvps123\n"
            "Các lệnh:\n"
            "/new - Gửi yêu cầu tạo VPS NAT mới\n"
            "/reboot - Yêu cầu khởi động lại VPS\n"
            "/myaccounts - Xem tài khoản đã tạo\n"
            "/refer - Lấy link mời bạn bè\n"
            "/help - Hướng dẫn sử dụng\n"
            "Lưu ý:\n"
            "- Phải tham gia nhóm Telegram.\n"
            "- Yêu cầu tạo tài khoản cần admin duyệt.\n"
            "- Tài khoản hết hạn sau 7 ngày.\n"
            "- Sử dụng tài nguyên quá mức sẽ bị cảnh báo hoặc khóa."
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
    c.execute('''CREATE TABLE IF NOT EXISTS usage_violations
                 (chat_id TEXT, username TEXT, timestamp REAL, cpu REAL, ram REAL)''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_connections
                 (chat_id TEXT, username TEXT, ip TEXT, timestamp REAL)''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_actions
                 (chat_id TEXT, username TEXT, action TEXT, ip TEXT, timestamp REAL, details TEXT)''')
    conn.commit()
    conn.close()

# Tạo tài khoản admin
def create_admin_account():
    try:
        if platform.system() == "Windows":
            result = subprocess.run(['net', 'user'], capture_output=True, text=True, check=True)
            if 'admin' not in result.stdout:
                subprocess.run(['net', 'user', 'admin', 'ducvps1@', '/add'], check=True)
                subprocess.run(['net', 'localgroup', 'Administrators', 'admin', '/add'], check=True)
                subprocess.run(['net', 'localgroup', 'Remote Desktop Users', 'admin', '/add'], check=True)
                logging.info("Admin account created")
        else:
            result = subprocess.run(['getent', 'passwd', 'admin'], capture_output=True, text=True)
            if result.returncode != 0:
                subprocess.run(['useradd', '-m', '-p', 'ducvps1@', 'admin'], check=True)
                subprocess.run(['usermod', '-aG', 'sudo', 'admin'], check=True)
                logging.info("Admin account created")
    except subprocess.CalledProcessError as e:
        logging.error(f"Error creating admin account: {str(e)}")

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

# Lưu vi phạm tài nguyên
def save_violation(chat_id, username, timestamp, cpu, ram):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("INSERT INTO usage_violations (chat_id, username, timestamp, cpu, ram) VALUES (?, ?, ?, ?, ?)",
              (str(chat_id), username, timestamp, cpu, ram))
    conn.commit()
    conn.close()

# Lưu kết nối IP
def save_user_connection(chat_id, username, ip, timestamp):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("INSERT INTO user_connections (chat_id, username, ip, timestamp) VALUES (?, ?, ?, ?)",
              (str(chat_id), username, ip, timestamp))
    conn.commit()
    conn.close()

# Lưu hành động người dùng
def save_user_action(chat_id, username, action, ip, details=""):
    try:
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("INSERT INTO user_actions (chat_id, username, action, ip, timestamp, details) VALUES (?, ?, ?, ?, ?, ?)",
                  (str(chat_id), username, action, ip, time.time(), details))
        conn.commit()
        conn.close()
        logging.info(f"Saved action: {action} by {username} (chat_id: {chat_id}, IP: {ip})")
    except Exception as e:
        logging.error(f"Error saving user action: {str(e)}")

# Gửi thông báo hành động đến admin
def notify_admins_action(chat_id, username, action, ip, details=""):
    lang = 'vi'
    try:
        telegram_link = f"https://t.me/{chat_id}" if chat_id else "Không xác định"
        message = (
            f"📢 Hành động người dùng:\n"
            f"User: {username}\n"
            f"Chat ID: {chat_id}\n"
            f"Hành động: {action}\n"
            f"IP: {ip}\n"
            f"Thời gian: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"Chi tiết: {details if details else 'Không có'}\n"
            f"Liên kết Telegram: {telegram_link}"
        )
        markup = InlineKeyboardMarkup()
        markup.row(
            InlineKeyboardButton("Cảnh báo", callback_data=f"warn_{chat_id}_{username}"),
            InlineKeyboardButton("Khóa tài khoản", callback_data=f"disable_{chat_id}_{username}")
        )
        markup.row(
            InlineKeyboardButton("Xóa tài khoản", callback_data=f"delete_{chat_id}_{username}")
        )
        for admin_id in ADMIN_IDS:
            bot.send_message(admin_id, message, reply_markup=markup)
        logging.info(f"Sent action notification to admins for {username}: {action}")
    except Exception as e:
        logging.error(f"Error sending action notification: {str(e)}")

# Load IP gần nhất của user
def get_latest_ip(chat_id, username):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    c.execute("SELECT ip FROM user_connections WHERE chat_id = ? AND username = ? ORDER BY timestamp DESC LIMIT 1",
              (str(chat_id), username))
    result = c.fetchone()
    conn.close()
    return result[0] if result else "Không xác định"

# Đếm số lần vi phạm trong khoảng thời gian
def count_violations(chat_id, username):
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    current_time = time.time()
    c.execute("SELECT COUNT(*) FROM usage_violations WHERE chat_id = ? AND username = ? AND timestamp > ?",
              (str(chat_id), username, current_time - VIOLATION_WINDOW))
    count = c.fetchone()[0]
    conn.close()
    return count

# Xóa tài khoản hết hạn
def clean_expired_accounts():
    conn = sqlite3.connect('bot_data.db')
    c = conn.cursor()
    current_time = time.time()
    c.execute("SELECT chat_id, username, expiry FROM accounts")
    for row in c.fetchall():
        chat_id, username, expiry = row
        if current_time >= expiry:
            try:
                if platform.system() == "Windows":
                    subprocess.run(['net', 'user', username, '/delete'], check=True)
                else:
                    subprocess.run(['userdel', '-r', username], check=True)
                c.execute("DELETE FROM accounts WHERE chat_id = ? AND username = ?", (chat_id, username))
                logging.info(f"Deleted expired account {username} for chat_id {chat_id}")
            except subprocess.CalledProcessError as e:
                logging.error(f"Error deleting expired account {username}: {str(e)}")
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

# Hủy tiến trình của user
def terminate_user_processes(username):
    try:
        if platform.system() == "Windows":
            subprocess.run(['taskkill', '/F', '/FI', f'USERNAME eq {username}'], check=True)
        else:
            subprocess.run(['killall', '-u', username], check=True)
        logging.info(f"Terminated processes for user {username}")
        return True
    except subprocess.CalledProcessError as e:
        logging.error(f"Error terminating processes for {username}: {str(e)}")
        return False

# Khóa tài khoản user
def disable_user_account(username):
    try:
        if platform.system() == "Windows":
            subprocess.run(['net', 'user', username, '/active:no'], check=True)
        else:
            subprocess.run(['usermod', '-L', username], check=True)
        logging.info(f"Disabled account {username}")
        return True
    except subprocess.CalledProcessError as e:
        logging.error(f"Error disabling account {username}: {str(e)}")
        return False

# Xóa tài khoản user
def delete_user_account(username, chat_id):
    try:
        if platform.system() == "Windows":
            subprocess.run(['net', 'user', username, '/delete'], check=True)
        else:
            subprocess.run(['userdel', '-r', username], check=True)
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("DELETE FROM accounts WHERE chat_id = ? AND username = ?", (str(chat_id), username))
        conn.commit()
        conn.close()
        logging.info(f"Deleted account {username} for chat_id {chat_id}")
        return True
    except subprocess.CalledProcessError as e:
        logging.error(f"Error deleting account {username}: {str(e)}")
        return False

# Xóa toàn bộ tài khoản người dùng
def delete_all_users():
    try:
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT chat_id, username FROM accounts")
        users = c.fetchall()
        for chat_id, username in users:
            if username != 'admin':  # Không xóa tài khoản admin
                try:
                    if platform.system() == "Windows":
                        subprocess.run(['net', 'user', username, '/delete'], check=True)
                    else:
                        subprocess.run(['userdel', '-r', username], check=True)
                    c.execute("DELETE FROM accounts WHERE chat_id = ? AND username = ?", (chat_id, username))
                    logging.info(f"Deleted account {username} for chat_id {chat_id}")
                except subprocess.CalledProcessError as e:
                    logging.error(f"Error deleting account {username}: {str(e)}")
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        logging.error(f"Error deleting all users: {str(e)}")
        return False

# Kiểm tra kết nối IP
def check_user_connections():
    connections = {}
    try:
        if platform.system() == "Windows":
            result = subprocess.run(['netstat', '-ano'], capture_output=True, text=True, check=True)
            lines = result.stdout.splitlines()
            for line in lines:
                if ':3389' in line and 'ESTABLISHED' in line:
                    parts = line.split()
                    if len(parts) >= 4:
                        ip_port = parts[2]
                        ip = ip_port.split(':')[0]
                        if ip not in ['0.0.0.0', '127.0.0.1']:
                            connections[ip] = 'RDP'
        else:
            result = subprocess.run(['ss', '-tunap'], capture_output=True, text=True, check=True)
            lines = result.stdout.splitlines()
            for line in lines:
                if ':22' in line or ':3389' in line:
                    parts = line.split()
                    if len(parts) >= 5 and 'ESTABLISHED' in line:
                        ip_port = parts[4]
                        ip = ip_port.split(':')[0]
                        if ip not in ['0.0.0.0', '127.0.0.1']:
                            connections[ip] = 'SSH' if ':22' in line else 'RDP'
        return connections
    except subprocess.CalledProcessError as e:
        logging.error(f"Error checking connections: {str(e)}")
        return {}

# Giám sát tài nguyên và IP
def monitor_resources():
    while True:
        try:
            conn = sqlite3.connect('bot_data.db')
            c = conn.cursor()
            c.execute("SELECT chat_id, username FROM accounts")
            accounts = [(row[0], row[1]) for row in c.fetchall()]
            conn.close()

            connections = check_user_connections()

            for chat_id, username in accounts:
                total_cpu = 0
                total_ram = 0
                for proc in psutil.process_iter(['username', 'cpu_percent', 'memory_info']):
                    try:
                        if proc.info['username'] == username:
                            total_cpu += proc.info['cpu_percent']
                            total_ram += proc.info['memory_info'].rss / (1024 * 1024)  # Convert to MB
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue

                user_ip = None
                for ip, service in connections.items():
                    user_ip = ip
                    save_user_connection(chat_id, username, ip, time.time())
                    break

                if total_cpu > CPU_THRESHOLD or total_ram > RAM_THRESHOLD:
                    current_time = time.time()
                    save_violation(chat_id, username, current_time, total_cpu, total_ram)
                    violation_count = count_violations(chat_id, username)
                    details = f"CPU: {round(total_cpu, 2)}%, RAM: {round(total_ram, 2)} MB"
                    save_user_action(chat_id, username, "Overload Detected", user_ip or "Unknown", details)
                    notify_admins_action(chat_id, username, "Overload Detected", user_ip or "Unknown", details)
                    if violation_count >= MAX_VIOLATIONS:
                        bot.send_message(
                            chat_id,
                            LANGUAGES['vi']['overload_warning'].format(username, round(total_cpu, 2), round(total_ram, 2))
                        )
                        markup = InlineKeyboardMarkup()
                        markup.row(
                            InlineKeyboardButton("Cảnh báo", callback_data=f"warn_{chat_id}_{username}"),
                            InlineKeyboardButton("Hủy tiến trình", callback_data=f"terminate_{chat_id}_{username}")
                        )
                        markup.row(
                            InlineKeyboardButton("Khóa tài khoản", callback_data=f"disable_{chat_id}_{username}"),
                            InlineKeyboardButton("Xóa tài khoản", callback_data=f"delete_{chat_id}_{username}")
                        )
                        user_ip = get_latest_ip(chat_id, username)
                        for admin_id in ADMIN_IDS:
                            bot.send_message(
                                admin_id,
                                LANGUAGES['vi']['admin_overload_alert'].format(
                                    username, chat_id, user_ip, round(total_cpu, 2), round(total_ram, 2), violation_count, MAX_VIOLATIONS
                                ),
                                reply_markup=markup
                            )
                        logging.info(f"Overload detected for user {username}: CPU {total_cpu}%, RAM {total_ram} MB, IP {user_ip}")

            time.sleep(MONITOR_INTERVAL)
        except Exception as e:
            logging.error(f"Error in resource monitoring: {str(e)}")
            time.sleep(MONITOR_INTERVAL)

# Hàm tạo inline keyboard cho xác nhận yêu cầu admin
def get_admin_confirm_keyboard(chat_id, username):
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("Duyệt", callback_data=f"approve_{chat_id}_{username}"),
        InlineKeyboardButton("Từ chối", callback_data=f"reject_{chat_id}_{username}")
    )
    return markup

# Inline keyboard cho xác nhận reboot
def get_reboot_confirm_keyboard(chat_id, username):
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("Duyệt", callback_data=f"approve_reboot_{chat_id}_{username}"),
        InlineKeyboardButton("Từ chối", callback_data=f"reject_reboot_{chat_id}_{username}")
    )
    return markup

# Khởi tạo DB và tài khoản admin
init_db()
create_admin_account()

# Khởi động giám sát tài nguyên
threading.Thread(target=monitor_resources, daemon=True).start()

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
                 "Các lệnh: /new, /reboot, /myaccounts, /refer, /help")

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

# Hàm xử lý lệnh /commands (chỉ admin)
@bot.message_handler(commands=['commands'])
def commands_list(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    bot.reply_to(message, LANGUAGES[lang]['commands_list'])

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

# Hàm xử lý lệnh /warn (chỉ admin)
@bot.message_handler(commands=['warn'])
def warn_user(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        username = message.text.split()[1]
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT chat_id FROM accounts WHERE username = ?", (username,))
        result = c.fetchone()
        conn.close()
        if result:
            chat_id = result[0]
            bot.send_message(
                chat_id,
                LANGUAGES['vi']['overload_warning'].format(username, "N/A", "N/A")
            )
            bot.reply_to(message, LANGUAGES['vi']['user_warned'].format(username))
            logging.info(f"Warning sent to user {username} by admin {message.chat.id}")
        else:
            bot.reply_to(message, f"User '{username}' không tồn tại.")
    except IndexError:
        bot.reply_to(message, "Vui lòng cung cấp tên user: /warn <username>")
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error warning user: {str(e)}")

# Hàm xử lý lệnh /delete (chỉ admin)
@bot.message_handler(commands=['delete'])
def delete_user(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        username = message.text.split()[1]
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT chat_id FROM accounts WHERE username = ?", (username,))
        result = c.fetchone()
        conn.close()
        if result:
            chat_id = result[0]
            if delete_user_account(username, chat_id):
                bot.send_message(
                    chat_id,
                    LANGUAGES['vi']['user_deleted'].format(username)
                )
                bot.reply_to(message, LANGUAGES['vi']['user_deleted'].format(username))
                logging.info(f"User {username} deleted by admin {message.chat.id}")
            else:
                bot.reply_to(message, LANGUAGES[lang]['error'])
        else:
            bot.reply_to(message, f"User '{username}' không tồn tại.")
    except IndexError:
        bot.reply_to(message, "Vui lòng cung cấp tên user: /delete <username>")
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error deleting user: {str(e)}")

# Hàm xử lý lệnh /deletealluser (chỉ admin)
@bot.message_handler(commands=['deletealluser'])
def delete_all_users_command(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        if delete_all_users():
            bot.reply_to(message, LANGUAGES['vi']['all_users_deleted'])
            logging.info(f"All user accounts deleted by admin {message.chat.id}")
        else:
            bot.reply_to(message, LANGUAGES[lang]['error'])
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error deleting all users: {str(e)}")

# Hàm xử lý lệnh /terminate (chỉ admin)
@bot.message_handler(commands=['terminate'])
def terminate_user(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        username = message.text.split()[1]
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT chat_id FROM accounts WHERE username = ?", (username,))
        result = c.fetchone()
        conn.close()
        if result:
            chat_id = result[0]
            if terminate_user_processes(username):
                bot.send_message(
                    chat_id,
                    LANGUAGES['vi']['process_terminated'].format(username)
                )
                bot.reply_to(message, LANGUAGES['vi']['process_terminated'].format(username))
                logging.info(f"Processes for {username} terminated by admin {message.chat.id}")
            else:
                bot.reply_to(message, LANGUAGES[lang]['error'])
        else:
            bot.reply_to(message, f"User '{username}' không tồn tại.")
    except IndexError:
        bot.reply_to(message, "Vui lòng cung cấp tên user: /terminate <username>")
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error terminating user processes: {str(e)}")

# Hàm xử lý lệnh /disable (chỉ admin)
@bot.message_handler(commands=['disable'])
def disable_user(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        username = message.text.split()[1]
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT chat_id FROM accounts WHERE username = ?", (username,))
        result = c.fetchone()
        conn.close()
        if result:
            chat_id = result[0]
            if disable_user_account(username):
                bot.send_message(
                    chat_id,
                    LANGUAGES['vi']['account_disabled'].format(username)
                )
                bot.reply_to(message, LANGUAGES['vi']['account_disabled'].format(username))
                logging.info(f"Account {username} disabled by admin {message.chat.id}")
            else:
                bot.reply_to(message, LANGUAGES[lang]['error'])
        else:
            bot.reply_to(message, f"User '{username}' không tồn tại.")
    except IndexError:
        bot.reply_to(message, "Vui lòng cung cấp tên user: /disable <username>")
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error disabling user: {str(e)}")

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
    logging.info(f"User {chat_id} started request for new account")

# Hàm xử lý lệnh /reboot
@bot.message_handler(commands=['reboot'])
def reboot_vps(message):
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

    accounts = load_accounts(str(chat_id))
    if not accounts:
        bot.reply_to(message, LANGUAGES[lang]['no_accounts'])
        return

    username = accounts[0]['username']
    save_pending_request(chat_id, username, "reboot", time.time())
    bot.reply_to(message, LANGUAGES[lang]['reboot_request'])

    ip = get_latest_ip(str(chat_id), username)
    for admin_id in ADMIN_IDS:
        bot.send_message(
            admin_id,
            f"Yêu cầu reboot VPS:\nChat ID: {chat_id}\nUser: {username}\nIP: {ip}",
            reply_markup=get_reboot_confirm_keyboard(chat_id, username)
        )
    logging.info(f"User {chat_id} requested VPS reboot for {username}")

# Hàm xử lý lệnh /actions (chỉ admin)
@bot.message_handler(commands=['actions'])
def list_user_actions(message):
    lang = 'vi'
    if message.chat.id not in ADMIN_IDS:
        bot.reply_to(message, LANGUAGES[lang]['admin_only'])
        return
    try:
        args = message.text.split()
        if len(args) < 2:
            bot.reply_to(message, "Vui lòng cung cấp tên user: /actions <username>")
            return
        username = args[1]
        conn = sqlite3.connect('bot_data.db')
        c = conn.cursor()
        c.execute("SELECT action, ip, timestamp, details FROM user_actions WHERE username = ?", (username,))
        actions = c.fetchall()
        conn.close()
        if not actions:
            bot.reply_to(message, LANGUAGES[lang]['no_actions'].format(username))
            return
        response = f"Lịch sử hành động của {username}:\n"
        for action in actions:
            action_time = datetime.fromtimestamp(action[2]).strftime('%Y-%m-%d %H:%M:%S')
            response += f"- {action_time}: {action[0]} (IP: {action[1]}, Chi tiết: {action[3]})\n"
        bot.reply_to(message, response)
    except Exception as e:
        bot.reply_to(message, LANGUAGES[lang]['error'])
        logging.error(f"Error listing user actions: {str(e)}")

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
        bot.reply_to(message, LANGUAGES[lang]['confirm_prompt'].format(user_data[chat_id]['username'], password[:2]))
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
        ip_address = "free.ducvps.com:12345"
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
            ip = get_latest_ip(chat_id, username)
            save_user_action(chat_id, username, "Account Created", ip, "Approved by admin")
            notify_admins_action(chat_id, username, "Account Created", ip, "Approved by admin")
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
    
    elif call.data.startswith("approve_reboot_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_", 2)
        try:
            if platform.system() == "Windows":
                subprocess.run(['shutdown', '/r', '/t', '0'], check=True)
            else:
                subprocess.run(['reboot'], check=True)
            
            ip = get_latest_ip(chat_id, username)
            save_user_action(chat_id, username, "Reboot VPS", ip, "Approved by admin")
            notify_admins_action(chat_id, username, "Reboot VPS", ip, "Approved by admin")
            
            bot.send_message(chat_id, f"Tài khoản {username}: VPS đã được khởi động lại.")
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=LANGUAGES[lang]['reboot_approved'].format(username)
            )
            delete_pending_request(chat_id, username)
            logging.info(f"VPS reboot approved for {username} by admin {call.from_user.id}")
        except subprocess.CalledProcessError as e:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="Lỗi khi thực hiện reboot VPS."
            )
            logging.error(f"Error rebooting VPS for {username}: {str(e)}")
    
    elif call.data.startswith("reject_reboot_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_", 2)
        bot.send_message(chat_id, LANGUAGES[lang]['reboot_rejected'].format(username))
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=LANGUAGES[lang]['reboot_rejected'].format(username)
        )
        delete_pending_request(chat_id, username)
        logging.info(f"VPS reboot rejected for {username} by admin {call.from_user.id}")
    
    elif call.data.startswith("warn_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_")
        bot.send_message(
            chat_id,
            LANGUAGES['vi']['overload_warning'].format(username, "N/A", "N/A")
        )
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=LANGUAGES['vi']['user_warned'].format(username)
        )
        logging.info(f"Warning sent to user {username} by admin {call.from_user.id}")
    
    elif call.data.startswith("terminate_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_")
        if terminate_user_processes(username):
            bot.send_message(
                chat_id,
                LANGUAGES['vi']['process_terminated'].format(username)
            )
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=LANGUAGES['vi']['process_terminated'].format(username)
            )
            logging.info(f"Processes for {username} terminated by admin {call.from_user.id}")
    
    elif call.data.startswith("disable_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_")
        if disable_user_account(username):
            bot.send_message(
                chat_id,
                LANGUAGES['vi']['account_disabled'].format(username)
            )
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=LANGUAGES['vi']['account_disabled'].format(username)
            )
            logging.info(f"Account {username} disabled by admin {call.from_user.id}")
    
    elif call.data.startswith("delete_"):
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, LANGUAGES[lang]['admin_only'])
            return
        _, chat_id, username = call.data.split("_")
        if delete_user_account(username, chat_id):
            bot.send_message(
                chat_id,
                LANGUAGES['vi']['user_deleted'].format(username)
            )
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=LANGUAGES['vi']['user_deleted'].format(username)
            )
            logging.info(f"User {username} deleted by admin {call.from_user.id}")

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
                logging.warning(f"Attempt to create existing user {username} by chat_id {chat_id}")
                return False
            subprocess.run(['useradd', '-m', '-p', password, username], check=True)
            logging.info(f"User {username} created by chat_id {chat_id}")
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
            try:
                bot.send_message(
                    chat_id,
                    f"Tài khoản {username} của bạn sẽ hết hạn vào {datetime.fromtimestamp(expiry).strftime('%Y-%m-%d %H:%M:%S')}."
                )
            except Exception as e:
                logging.error(f"Error sending expiry notification to {chat_id}: {str(e)}")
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
